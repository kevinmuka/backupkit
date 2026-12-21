"""Recovery-format checks using disposable Alfred and Bartender data."""

from contextlib import closing, nullcontext, redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
import importlib
import json
import os
import plistlib
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import warnings
from zipfile import ZipFile, ZipInfo

from app import __version__, apps, archive, config, restore, scheduler
from app.apps import alfred, bartender, firefox
from app.apps._api import Command, Option
from app.common import BackupError, prune
from app.cli import _backup_args, completion_spec, main, parser


class LocalBackupTests(unittest.TestCase):
    def test_documented_version_matches_launcher(self):
        root = Path(__file__).resolve().parents[1]
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        result = subprocess.run(
            [sys.executable, str(root / "bin/localbackup"), "--version"],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(result.stdout.strip(), f"localbackup {__version__}")
        label = f"**Documented localbackup version: `{__version__}`.**"
        for document in (
            "README.md", "AGENTS.md", "docs/APP_MODULE_GUIDE.md",
            "docs/CHANGELOG.md", "docs/TODO.md",
        ):
            with self.subTest(document=document):
                self.assertIn(label, (root / document).read_text().splitlines())
        changelog = (root / "docs/CHANGELOG.md").read_text()
        self.assertRegex(changelog, r"(?m)^## \d{4}-\d{2}-\d{2} — .+ \("
                         + re.escape(__version__) + r"\)$")

    def test_new_app_module_registers_cli_config_scheduler_and_completion(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-plugin-") as temporary:
            root = Path(temporary)
            module = root / "sampleapp.py"
            module.write_text('''from ._api import App, Command, Option

def backup(settings, args):
    directory = args.output_dir or settings.output_dir
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "Sample Backup.zip"
    archive.write_bytes(b"sample")
    return [{"kind": "settings", "path": str(archive)}]

def restore(settings, args):
    return {"app": "sampleapp", "apply": args.apply, "archive": str(args.bundle)}

def sources(settings):
    return (("settings", settings.output_dir, "Sample Backup", ".zip"),)

def inspect_archive(settings, args):
    return {"archive": str(args.bundle), "verbose": args.verbose}

def parse_config(table):
    from ..config import path_setting
    return {"profile": path_setting(table["profile"], "sampleapp.profile")} if "profile" in table else {}

APP = App(
    name="sampleapp", default_subdir="apps/sampleapp", default_time="04:00",
    example_config="[sampleapp]\\nsubdir = \\"apps/sampleapp\\"\\n[sampleapp.schedule]\\ntime = \\"04:00\\"",
    backup=backup, restore=restore, archive_sources=sources,
    now_options=(
        Option("--profile", "Profile folder"),
        Option("--input-file", "Input file", "file"),
        Option("--dry-run", "Preview the source", "bool"),
    ),
    restore_options=(
        Option("--bundle", "Settings ZIP", "archive"),
        Option("--verify-only", "Verify the archive", "bool"),
    ),
    config_keys=("profile",), parse_config=parse_config,
    commands=(Command("inspect-archive", "Inspect a sample archive", inspect_archive, options=(
        Option("--bundle", "Settings ZIP", "archive"),
        Option("--verbose", "Show details", "bool"),
    )),),
)
''')
            apps.__path__.append(str(root))
            importlib.invalidate_caches()
            try:
                config_path = root / "config.toml"
                config_path.write_text(f'[storage]\nroot_dir = "{root}"\n[sampleapp]\nprofile = "{root}"\n')
                self.assertIn("sampleapp", config.load(config_path))
                self.assertIn("[sampleapp]", config.example())
                self.assertIn("app\tsampleapp", completion_spec())
                self.assertIn("--bundle", completion_spec())
                self.assertIn("--dry-run\tbool", completion_spec())
                self.assertIn("--input-file\tfile", completion_spec())
                self.assertIn("command\tinspect-archive\tsampleapp\tInspect a sample archive", completion_spec())
                self.assertIn("option\tinspect-archive\tsampleapp\t--verbose\tbool", completion_spec())
                output = StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(["list", "--json"]), 0)
                self.assertIn('"sampleapp"', output.getvalue())
                parsed = parser().parse_args([
                    "now", "sampleapp", "--profile", str(root),
                    "--input-file", str(module), "--dry-run",
                ])
                self.assertEqual(parsed.profile, root)
                self.assertEqual(parsed.input_file, module)
                self.assertTrue(parsed.dry_run)
                self.assertFalse(_backup_args(parser().parse_args(["start", "sampleapp"]), "sampleapp").dry_run)
                self.assertIsNone(_backup_args(parser().parse_args(["start", "sampleapp"]), "sampleapp").input_file)
                self.assertTrue(parser().parse_args([
                    "restore", "sampleapp", "--verify-only",
                ]).verify_only)
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    parser().parse_args(["now", "sampleapp", "--preferences-source", str(root)])
                output = StringIO()
                with redirect_stdout(output), patch("app.cli.app_lock", return_value=nullcontext()):
                    status = main(["--config", str(config_path), "now", "sampleapp", "--json"])
                self.assertEqual(status, 0, output.getvalue())
                self.assertIn('"app": "sampleapp"', output.getvalue())
                with (
                    redirect_stdout(StringIO()),
                    patch("app.cli.app_lock", return_value=nullcontext()),
                    patch("app.cli.scheduler.preflight"),
                    patch("app.cli.scheduler.start", return_value={"loaded": True}),
                ):
                    self.assertEqual(main(["--config", str(config_path), "start", "sampleapp", "--json"]), 0)
                settings = config.load(config_path)["sampleapp"]
                self.assertEqual(len(restore.archives(apps.discover()["sampleapp"], settings)), 1)
                self.assertEqual(scheduler.agent("sampleapp", settings, root / "launcher", config_path)["StartCalendarInterval"], {"Hour": 4, "Minute": 0, "Weekday": 1})
                with (
                    redirect_stdout(StringIO()),
                    patch("app.cli.scheduler.status", return_value={"app": "sampleapp"}),
                ):
                    self.assertEqual(main(["--config", str(config_path), "status", "sampleapp", "--json"]), 0)
                with (
                    redirect_stdout(StringIO()),
                    patch("app.cli.app_lock", return_value=nullcontext()),
                    patch("app.cli.scheduler.stop", return_value={"app": "sampleapp"}),
                ):
                    self.assertEqual(main(["stop", "sampleapp", "--json"]), 0)
                output = StringIO()
                with redirect_stdout(output), patch("app.cli.app_lock", return_value=nullcontext()):
                    self.assertEqual(main([
                        "--config", str(config_path), "restore", "sampleapp",
                        "--bundle", "Sample Backup.zip", "--json",
                    ]), 0)
                self.assertIn('"app": "sampleapp"', output.getvalue())
                self.assertIn(str(settings.output_dir / "Sample Backup.zip"), output.getvalue())
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as wrong_app:
                    parser().parse_args(["inspect-archive", "firefox", "--verbose"])
                self.assertEqual(wrong_app.exception.code, 2)
                output = StringIO()
                with redirect_stdout(output), patch("app.cli.app_lock", return_value=nullcontext()) as lock:
                    self.assertEqual(main([
                        "--config", str(config_path), "inspect-archive", "sampleapp",
                        "--bundle", "Sample Backup.zip", "--verbose", "--json",
                    ]), 0)
                    lock.assert_called_once_with("sampleapp")
                self.assertEqual(json.loads(output.getvalue()), {
                    "ok": True, "app": "sampleapp", "result": {
                        "archive": str(settings.output_dir / "Sample Backup.zip"), "verbose": True,
                    },
                })
            finally:
                apps.__path__.remove(str(root))
                sys.modules.pop("app.apps.sampleapp", None)
                importlib.invalidate_caches()

    def test_module_cannot_claim_core_commands_or_flags(self):
        with self.assertRaisesRegex(ValueError, "reserved application command"):
            Command("restore", "Conflicting command", lambda settings, args: {})
        with self.assertRaisesRegex(ValueError, "reserved by localbackup"):
            Option("--json", "Conflicting flag", "bool")

    def test_backup_archive_options_use_the_configured_source(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {"HOME": temporary}):
            home = Path(temporary)
            backup = Mock(return_value=[])
            app = replace(
                bartender.APP, name="exampleapp", default_subdir="example", backup=backup,
                now_options=(Option("--seed", "Seed archive", "archive", archive_kind="seed"),),
                archive_sources=lambda settings: (
                    ("settings", settings.output_dir, "Settings ", ".zip"),
                    ("seed", settings.output_dir / "seeds", "Seed ", ".snapshot"),
                ),
            )
            registered = {app.name: app}
            config_path = home / "config.toml"
            config_path.write_text(f'[storage]\nroot_dir = "{home / "storage"}"\n[exampleapp]\nsubdir = "inputs"\n')
            archive = "Seed archive.snapshot"
            expected = home / "storage/inputs/seeds" / archive
            command = ["--config", str(config_path)]
            with (
                patch.object(apps, "discover", return_value=registered),
                patch("app.cli.discover", return_value=registered),
                redirect_stdout(StringIO()) as output,
            ):
                for verb in ("now", "run"):
                    with self.subTest(verb=verb):
                        code = main([*command, verb, app.name, "--seed", archive,
                                     "--output-dir", str(home / "one-run"), "--json"])
                        self.assertEqual(code, 0, output.getvalue())
                        self.assertEqual(backup.call_args.args[1].seed, expected)
                elsewhere = home / archive
                self.assertEqual(main([*command, "now", app.name, "--seed", str(elsewhere), "--json"]), 0)
                self.assertEqual(backup.call_args.args[1].seed, elsewhere)
                backup.reset_mock()
                output.truncate(0)
                output.seek(0)
                self.assertEqual(main([*command, "run", app.name, "--seed", f"../{archive}", "--json"]), 1)
                backup.assert_not_called()
                self.assertIn("--seed must stay inside", json.loads(output.getvalue())["errors"][0]["message"])

    def test_module_command_reports_unserializable_results_as_json_errors(self):
        for value, reason in ((Path("test.zip"), "Path"), (float("nan"), "Out of range float")):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as temporary:
                command = Command("inspect-archive", "Inspect a test archive", Mock(return_value={"value": value}))
                app = replace(bartender.APP, commands=(command,))
                registered = {app.name: app}
                with (
                    patch.dict(os.environ, {"HOME": temporary}),
                    patch.object(apps, "discover", return_value=registered),
                    patch("app.cli.discover", return_value=registered),
                    redirect_stdout(StringIO()) as output,
                    redirect_stderr(StringIO()) as stderr,
                ):
                    code = main([command.name, app.name, "--json"])
                self.assertEqual(code, 1)
                self.assertEqual(stderr.getvalue(), "")
                report = json.loads(output.getvalue())
                self.assertFalse(report["ok"])
                self.assertEqual(report["results"], [])
                error, = report["errors"]
                self.assertEqual(error["app"], app.name)
                self.assertIn(f"{command.name} returned a result that cannot be encoded as JSON", error["message"])
                self.assertIn(reason, error["message"])

    def test_alfred_archives_preserve_restore_layout_and_recent_sqlite_data(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-test-") as temporary:
            home = Path(temporary)
            source = home / "Library/Application Support/Alfred"
            prefs = source / "Alfred.alfredpreferences"
            data = source / "Workflow Data/com.example.workflow"
            prefs.mkdir(parents=True)
            data.mkdir(parents=True)
            (prefs / "info.plist").write_bytes(plistlib.dumps({"name": "Test Workflow"}))
            database = data / "settings.db"
            with closing(sqlite3.connect(database)) as connection:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("CREATE TABLE settings (value TEXT)")
                connection.execute("INSERT INTO settings VALUES ('latest')")
                connection.commit()

                first = alfred.backup(home=home, machine="Test-Mac", keep=1)
                second = alfred.backup(home=home, machine="Test-Mac", keep=1)
            self.assertEqual([a["kind"] for a in second], ["preferences", "workflow_data"])
            self.assertEqual(len(list((home / ".backups/apps/customization/alfred/preferences").glob("*.zip"))), 1)
            self.assertEqual(len(list((home / ".backups/apps/customization/alfred/workflow-data").glob("*.zip"))), 1)

            with ZipFile(second[0]["path"]) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn("Alfred.alfredpreferences/info.plist", archive.namelist())
            with ZipFile(second[1]["path"]) as archive:
                self.assertIsNone(archive.testzip())
                root = "Alfred Workflow Data Backup/"
                readme = archive.read(root + "README.txt").decode()
                self.assertIn("HOW TO RESTORE", readme)
                with tempfile.TemporaryDirectory(prefix="localbackup-db-test-") as extracted:
                    copied = Path(extracted) / "settings.db"
                    copied.write_bytes(
                        archive.read(root + "Workflow Data/com.example.workflow/settings.db")
                    )
                    with closing(sqlite3.connect(copied)) as restored:
                        self.assertEqual(
                            restored.execute("SELECT value FROM settings").fetchone()[0],
                            "latest",
                        )
            self.assertEqual(stat.S_IMODE(Path(second[1]["path"]).stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(Path(second[0]["path"]).stat().st_mode), 0o600)
            self.assertNotEqual(first[0]["path"], second[0]["path"])

    def test_alfred_reports_ditto_failure_and_cleans_up_staging(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            base = home / "Library/Application Support/Alfred"
            (base / alfred.PREFERENCES_ROOT).mkdir(parents=True)
            (base / "Workflow Data").mkdir()
            destination = home / "archives/preferences"
            failure = subprocess.CompletedProcess([], 1, stderr="Could not compress preferences")
            with patch.object(alfred.subprocess, "run", return_value=failure) as ditto:
                with self.assertRaisesRegex(BackupError, "Could not compress preferences"):
                    alfred.backup(home=home, preferences_dir=destination, machine="Test-Mac")
            self.assertTrue(ditto.call_args.kwargs["capture_output"])
            self.assertEqual(list(destination.iterdir()), [])
            self.assertEqual(list((destination.parent / "workflow-data").iterdir()), [])

    def test_bartender_archive_contains_importable_preferences_and_database(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-test-") as temporary:
            home = Path(temporary)
            app_info = home / "Bartender.app/Contents/Info.plist"
            app_info.parent.mkdir(parents=True)
            app_info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": "7.0.4"}))
            data_dir = (
                home / "Library/Group Containers" / bartender.GROUP_CONTAINER
                / "Library/Application Support"
            )
            data_dir.mkdir(parents=True)
            database = data_dir / "default.store"
            with closing(sqlite3.connect(database)) as connection:
                connection.execute("CREATE TABLE layout (name TEXT)")
                connection.execute("INSERT INTO layout VALUES ('Compact')")
                connection.commit()

            archives = bartender.backup(
                home=home,
                app_info=app_info,
                preferences_bytes=plistlib.dumps({"Layout": "Compact"}),
            )
            self.assertEqual(len(archives), 1)
            self.assertEqual(stat.S_IMODE(Path(archives[0]["path"]).stat().st_mode), 0o600)
            with ZipFile(archives[0]["path"]) as archive:
                self.assertIsNone(archive.testzip())
                root = "Bartender 7 Backup/"
                self.assertIn("HOW TO RESTORE", archive.read(root + "README.txt").decode())
                self.assertEqual(
                    plistlib.loads(archive.read(root + "Preferences/" + bartender.DOMAIN + ".plist"))["Layout"],
                    "Compact",
                )
                self.assertTrue(
                    any(name.endswith("/default.store") for name in archive.namelist())
                )

    def test_cli_lists_available_modules_as_json(self):
        output = StringIO()
        with redirect_stdout(output):
            status = main(["list", "--json"])
        self.assertEqual(status, 0)
        self.assertEqual(output.getvalue().strip(), '{"apps": ["alfred", "bartender", "firefox"]}')

    def test_interrupted_all_keeps_completed_results_and_prior_errors(self):
        for json_output in (True, False):
            with self.subTest(json_output=json_output), tempfile.TemporaryDirectory() as temporary:
                archive = {"kind": "preferences", "path": str(Path(temporary) / "completed.zip")}
                skipped = Mock(return_value=[])
                registered = {
                    "alfred": replace(alfred.APP, backup=Mock(return_value=[archive])),
                    "bartender": replace(bartender.APP, backup=Mock(side_effect=BackupError("Earlier failure"))),
                    "firefox": replace(firefox.APP, backup=Mock(side_effect=KeyboardInterrupt)),
                    "later": replace(firefox.APP, name="later", default_subdir="apps/later", backup=skipped),
                }
                with (
                    patch.dict(os.environ, {"HOME": temporary}),
                    patch.object(apps, "discover", return_value=registered),
                    patch("app.cli.discover", return_value=registered),
                    redirect_stdout(StringIO()) as output,
                    redirect_stderr(StringIO()) as errors,
                ):
                    code = main(["now", "all", *(["--json"] if json_output else [])])
                self.assertEqual(code, 130)
                skipped.assert_not_called()
                if json_output:
                    self.assertEqual(json.loads(output.getvalue()), {
                        "ok": False,
                        "results": [{"app": "alfred", "archives": [archive]}],
                        "errors": [
                            {"app": "bartender", "message": "Earlier failure"},
                            {"app": "firefox", "message": "Interrupted"},
                        ],
                    })
                    self.assertEqual(errors.getvalue(), "")
                else:
                    self.assertIn(archive["path"], output.getvalue())
                    self.assertIn("bartender: Earlier failure", errors.getvalue())
                    self.assertIn("firefox: Interrupted", errors.getvalue())

    def test_stop_requires_an_explicit_app_or_all(self):
        with (
            patch("app.cli.app_lock", return_value=nullcontext()),
            patch.object(scheduler, "stop", side_effect=lambda app: {"app": app}) as stop,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            with self.assertRaises(SystemExit) as missing_target:
                main(["stop"])
            self.assertEqual(missing_target.exception.code, 2)
            stop.assert_not_called()

            self.assertEqual(main(["stop", "alfred"]), 0)
            stop.assert_called_once_with("alfred")
            stop.reset_mock()

            self.assertEqual(main(["stop", "all"]), 0)
            self.assertEqual([call.args[0] for call in stop.call_args_list], ["alfred", "bartender", "firefox"])

    def test_stop_shares_the_lock_used_by_start(self):
        from app.common import app_lock

        with tempfile.TemporaryDirectory() as temporary, patch.object(Path, "home", return_value=Path(temporary)):
            with (
                app_lock("alfred"),
                redirect_stdout(StringIO()) as output,
                patch.object(scheduler, "stop", side_effect=lambda app: {"app": app}) as stop,
            ):
                self.assertEqual(main(["stop", "alfred", "--json"]), 1)
                self.assertIn("already in progress", output.getvalue())
                stop.assert_not_called()
                self.assertEqual(main(["stop", "bartender", "--json"]), 0)
                stop.assert_called_once_with("bartender")

    def test_firefox_backup_and_restore_preserve_profiles_and_registration(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-firefox-test-") as directory:
            home = Path(directory)
            source = home / firefox.FIREFOX
            config_path = home / "config.toml"
            config_path.write_text(f'[storage]\nroot_dir = "{home / "archives"}"\n')
            files = {
                "profiles.ini": (
                    "[Profile0]\nName=Personal\nIsRelative=1\nPath=Profiles/a.default-release\n"
                    "[Profile1]\nName=Work\nIsRelative=1\nPath=Profiles/b.default\n"
                ),
                "installs.ini": "[test]\nDefault=Profiles/a.default-release\n",
                "Profiles/a.default-release/cookies.sqlite": "synthetic cookies",
                "Profiles/a.default-release/places.sqlite": "synthetic bookmarks",
                "Profiles/a.default-release/extensions/example.xpi": "synthetic extension",
                "Profiles/b.default/prefs.js": "synthetic preferences",
                "Profile Groups/profile-group.sqlite": "synthetic group registry",
                "Crash Reports/test": "excluded crash",
                "Pending Pings/test": "excluded telemetry",
            }
            for name, value in files.items():
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value)
            (source / "Profiles/a.default-release/.parentlock").symlink_to("stale-lock")

            def invoke(*args):
                output = StringIO()
                with redirect_stdout(output):
                    code = main(["--config", str(config_path), *args, "--json"])
                return code, output.getvalue()

            with patch.object(Path, "home", return_value=home), patch("app.common.subprocess.run") as process:
                code, failure = invoke("now", "firefox")
                self.assertEqual(code, 1)
                self.assertIn("Set firefox.profiles", failure)
                process.assert_not_called()
                base_config = config_path.read_text() + "\n[firefox]\n"
                config_path.write_text(base_config + 'profiles = "all"\n')
                process.return_value = subprocess.CompletedProcess([], 0)
                code, failure = invoke("now", "firefox")
                self.assertEqual(code, 1)
                self.assertIn("Quit Firefox", failure)
                self.assertFalse((home / "archives").exists())

                process.return_value = subprocess.CompletedProcess([], 1)
                code, result = invoke("now", "firefox")
                self.assertEqual(code, 0, result)
                backup = Path(json.loads(result)["results"][0]["archives"][0]["path"])
                self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
                with ZipFile(backup) as archive:
                    members = set(archive.namelist())
                    self.assertIn(f"{firefox.ROOT}/README.txt", members)
                    for name in files:
                        expected = f"{firefox.ROOT}/Firefox/{name}"
                        self.assertEqual(expected in members, not name.startswith(("Crash Reports/", "Pending Pings/")), name)
                    self.assertFalse(any(name.endswith("/.parentlock") for name in members))

                changed = source / "Profiles/b.default/prefs.js"
                changed.write_text("changed after backup")
                code, preview = invoke("restore", "firefox", "--archive", backup.name)
                self.assertEqual(code, 0, preview)
                self.assertEqual(changed.read_text(), "changed after backup")
                code, applied = invoke("restore", "firefox", "--archive", backup.name, "--apply")
                self.assertEqual(code, 0, applied)
                self.assertEqual(changed.read_text(), files["Profiles/b.default/prefs.js"])
                old = Path(json.loads(applied)["previous_copy"])
                self.assertEqual((old / "Profiles/b.default/prefs.js").read_text(), "changed after backup")

                config_path.write_text(base_config + 'profiles = ["Work"]\n')
                code, result = invoke("now", "firefox")
                self.assertEqual(code, 0, result)
                selected = Path(json.loads(result)["results"][0]["archives"][0]["path"])
                with ZipFile(selected) as archive:
                    members = set(archive.namelist())
                    self.assertIn(f"{firefox.ROOT}/Firefox/Profiles/b.default/prefs.js", members)
                    self.assertFalse(any("a.default-release" in name or "Profile Groups" in name for name in members))
                changed.write_text("changed again")
                unaffected = source / "Profiles/a.default-release/places.sqlite"
                unaffected.write_text("updated bookmarks")
                code, applied = invoke("restore", "firefox", "--archive", selected.name, "--apply")
                self.assertEqual(code, 0, applied)
                self.assertEqual(changed.read_text(), files["Profiles/b.default/prefs.js"])
                self.assertEqual(unaffected.read_text(), "updated bookmarks")
                self.assertEqual((source / "profiles.ini").read_text(), files["profiles.ini"])
                old_profile = Path(json.loads(applied)["previous_copies"][0])
                self.assertEqual((old_profile / "prefs.js").read_text(), "changed again")

    def test_firefox_selected_restore_rolls_back_after_second_profile_is_published(self):
        replace = os.replace
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            firefox_data = home / firefox.FIREFOX
            names = ("Personal", "Work")
            profile_registry = ""
            for index, name in enumerate(names):
                profile = firefox_data / "Profiles" / name
                profile.mkdir(parents=True)
                (profile / "settings").write_text(f"original {name}")
                profile_registry += f"[Profile{index}]\nName={name}\nIsRelative=1\nPath=Profiles/{name}\n"
            (firefox_data / "profiles.ini").write_text(profile_registry)
            archive_path = home / "selected-profiles.zip"
            with ZipFile(archive_path, "w") as archive:
                archive.writestr(f"{firefox.ROOT}/{firefox.SELECTED}", "")
                archive.writestr(f"{firefox.ROOT}/Firefox/profiles.ini", profile_registry)
                for name in names:
                    archive.writestr(f"{firefox.ROOT}/Firefox/Profiles/{name}/settings", f"backup {name}")

            work = firefox_data / "Profiles/Work"

            def interrupt_second_publish(source, destination):
                replace(source, destination)
                if destination == work and "extract" in source.parts:
                    raise KeyboardInterrupt

            output = StringIO()
            with (
                patch.object(Path, "home", return_value=home),
                patch.object(firefox, "_require_closed"),
                patch.object(restore.os, "replace", side_effect=interrupt_second_publish),
                redirect_stdout(output),
            ):
                status = main(["restore", "firefox", "--archive", str(archive_path), "--apply", "--json"])
            self.assertEqual(status, 130, output.getvalue())
            self.assertEqual((firefox_data / "profiles.ini").read_text(), profile_registry)
            for name in names:
                self.assertEqual((firefox_data / "Profiles" / name / "settings").read_text(), f"original {name}")
            self.assertEqual(list(firefox_data.parent.iterdir()), [firefox_data])

    def test_firefox_expands_output_tilde_before_checking_for_recursive_backup(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {"HOME": temporary}):
            home = Path(temporary)
            source = home / firefox.FIREFOX
            profile = source / "Profiles/test"
            profile.mkdir(parents=True)
            (profile / "settings").write_text("synthetic settings")
            (source / "profiles.ini").write_text(
                "[Profile0]\nName=Test\nIsRelative=1\nPath=Profiles/test\n"
            )
            settings = home / "config.toml"
            settings.write_text('[firefox]\nprofiles = ["Test"]\n')
            command = ["--config", str(settings), "now", "firefox", "--output-dir"]
            with patch.object(firefox, "_require_closed"), redirect_stdout(StringIO()) as output:
                code = main([*command, f"~/{firefox.FIREFOX}/nested", "--json"])
                self.assertEqual(code, 1, output.getvalue())
                self.assertIn("must be stored outside", output.getvalue())
                self.assertFalse((source / "nested").exists())
                output.truncate(0)
                output.seek(0)
                code = main([*command, "~/standalone-archives", "--json"])
            self.assertEqual(code, 0, output.getvalue())
            archive = Path(json.loads(output.getvalue())["results"][0]["archives"][0]["path"])
            self.assertEqual(archive.parent, home / "standalone-archives")
            self.assertTrue(archive.is_file())

    def test_restore_resolves_each_relative_archive_from_its_configured_folder(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-restore-paths-") as temporary:
            root = Path(temporary)
            settings = root / "config.toml"
            settings.write_text(f'[storage]\nroot_dir = "{root}"\n[alfred]\nsubdir = "alfred custom/prefs"\n')
            sources = (
                (root / "alfred custom/prefs/Backup 1.zip", "Alfred.alfredpreferences/settings"),
                (root / "alfred custom/workflow-data/Backup 1.zip", "Alfred Workflow Data Backup/Workflow Data/example/settings"),
            )
            for path, member in sources:
                path.parent.mkdir(parents=True)
                with ZipFile(path, "w") as archive:
                    archive.writestr(member, "example")
            output = StringIO()
            args = ["--config", str(settings), "restore", "alfred"]
            with (
                patch.object(Path, "home", return_value=root),
                patch("app.cli.app_lock", return_value=nullcontext()),
                redirect_stdout(output),
            ):
                self.assertEqual(main([*args, "--preferences", "Backup 1.zip", "--workflow-data", "Backup 1.zip", "--json"]), 0)
                for path, _ in sources:
                    self.assertIn(str(path), output.getvalue())
                output.truncate(0)
                output.seek(0)
                self.assertEqual(main([*args, "--preferences", "../workflow-data/Backup 1.zip", "--json"]), 1)
                self.assertIn("must stay inside", output.getvalue())

    def test_app_commands_only_accept_their_own_options(self):
        for app, available, unavailable in (
            ("alfred", "--preferences", "--archive"),
            ("bartender", "--archive", "--preferences"),
        ):
            with self.subTest(app=app):
                output = StringIO()
                with redirect_stdout(output), self.assertRaises(SystemExit) as help_exit:
                    parser().parse_args(["restore", app, "--help"])
                self.assertEqual(help_exit.exception.code, 0)
                self.assertIn(available, output.getvalue())
                self.assertNotIn(unavailable, output.getvalue())
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as invalid:
                    parser().parse_args(["restore", app, unavailable, "/tmp/archive"])
                self.assertEqual(invalid.exception.code, 2)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as invalid:
            parser().parse_args(["now", "bartender", "--preferences-source", "/tmp/prefs"])
        self.assertEqual(invalid.exception.code, 2)

    def test_alfred_output_dir_help_describes_the_sibling_archive_directory(self):
        output = StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as exit_help:
            parser().parse_args(["now", "alfred", "--help"])
        self.assertEqual(exit_help.exception.code, 0)
        self.assertIn("adjacent workflow-data directory", " ".join(output.getvalue().split()))
        self.assertIn(f"output-dir\talfred\t{alfred.APP.output_dir_help}", completion_spec())

    def test_toml_schedule_validation_and_launch_agent_calendar(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-config-") as temporary:
            path = Path(temporary) / "config.toml"
            path.write_text(config.example().replace('frequency = "weekly"', 'frequency = "daily"', 1))
            settings = config.load(path)
            self.assertEqual(settings["alfred"].schedule.calendar(), {"Hour": 3, "Minute": 0})
            self.assertEqual(
                settings["bartender"].schedule.calendar(),
                {"Hour": 3, "Minute": 15, "Weekday": 1},
            )
            plist = scheduler.agent("alfred", settings["alfred"], Path("/tmp/localbackup"), path, "/usr/bin/python3")
            self.assertEqual(plist["StartCalendarInterval"], {"Hour": 3, "Minute": 0})
            self.assertEqual(plist["ProgramArguments"][2:4], ["--config", str(path)])
            path.write_text(config.example() + "\n[unknown]\nkeep = 1\n")
            with self.assertRaises(BackupError):
                config.load(path)

    def test_config_distinguishes_an_absent_file_from_a_dangling_symlink(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {"HOME": temporary}):
            path = config.default_path()
            path.parent.mkdir(parents=True)
            self.assertIn("alfred", config.load())
            destination = Path(temporary) / "missing.toml"
            path.symlink_to(destination)
            with self.assertRaisesRegex(BackupError, "Configuration must be a regular file"):
                config.load()
            destination.write_text("[alfred]\nkeep = 5\n")
            with self.assertRaisesRegex(BackupError, "Configuration must be a regular file"):
                config.load(path)

    def test_single_root_moves_both_app_archives_and_rejects_escape(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-root-") as temporary:
            path = Path(temporary) / "config.toml"
            root = Path(temporary) / "new-base"
            path.write_text(config.example().replace(
                'root_dir = "~/.backups"',
                f'root_dir = "{root}"',
            ))
            settings = config.load(path)
            self.assertEqual(settings["alfred"].output_dir, root / "apps/customization/alfred/preferences")
            self.assertEqual(settings["bartender"].output_dir, root / "apps/customization/bartender")
            path.write_text(path.read_text().replace(
                'subdir = "apps/customization/bartender"', 'subdir = "../elsewhere"',
            ))
            with self.assertRaisesRegex(BackupError, "stay inside"):
                config.load(path)

    def test_start_and_stop_only_the_owned_launch_agent(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-agent-") as temporary:
            home = Path(temporary)
            launcher = home / "localbackup"
            launcher.write_text("#!/bin/sh\n")
            config_path = home / "config.toml"
            settings = config.AppConfig(
                output_dir=home / "archives", keep=12,
                schedule=config.Schedule("weekly", "03:15", "monday"),
            )
            with (
                patch("pathlib.Path.home", return_value=home),
                patch("app.scheduler._loaded", side_effect=[False, True, True]),
                patch("app.scheduler._launchctl") as launchctl,
            ):
                started = scheduler.start("bartender", settings, launcher, config_path)
                path = scheduler.plist_path("bartender", home)
                self.assertTrue(path.is_file())
                self.assertEqual(plistlib.loads(path.read_bytes())["StartCalendarInterval"]["Weekday"], 1)
                self.assertTrue(started["loaded"])
                stopped = scheduler.stop("bartender")
                self.assertFalse(stopped["loaded"])
                self.assertFalse(path.exists())
                self.assertEqual(launchctl.call_count, 2)

    def test_start_rejects_an_invalid_existing_agent_before_backup(self):
        cases = (
            ("symlink", "must not be a symbolic link"),
            ("damaged", "Could not read existing LaunchAgent"),
            ("foreign", "Refusing to replace a different LaunchAgent"),
            ("directory", "LaunchAgent must be a regular file"),
            ("loaded without plist", "Loaded LaunchAgent has no plist to recover"),
        )
        for invalid, message in cases:
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                launcher = home / "localbackup"
                launcher.touch()
                path = scheduler.plist_path("bartender", home)
                path.parent.mkdir(parents=True)
                if invalid == "symlink":
                    path.symlink_to(home / "missing.plist")
                elif invalid == "damaged":
                    path.write_bytes(b'<?xml version="1.0"?><plist><dict>')
                elif invalid == "foreign":
                    path.write_bytes(plistlib.dumps({"Label": "com.example.other-job"}))
                elif invalid == "directory":
                    path.mkdir()
                backup = Mock(return_value=[])
                app = replace(bartender.APP, backup=backup)
                with (
                    patch.dict(os.environ, {"HOME": temporary}),
                    patch("app.cli.discover", return_value={app.name: app}),
                    patch.object(scheduler, "_loaded", return_value=invalid == "loaded without plist"),
                    patch.object(scheduler, "_launchctl") as launchctl,
                    redirect_stdout(StringIO()) as output,
                ):
                    code = main(["start", app.name, "--json"], launcher=launcher)
                self.assertEqual(code, 1, output.getvalue())
                backup.assert_not_called()
                launchctl.assert_not_called()
                self.assertIn(message, json.loads(output.getvalue())["errors"][0]["message"])

    def test_status_reports_an_invalid_agent_and_stop_leaves_it_alone(self):
        cases = (
            ("damaged", "Could not read existing LaunchAgent"),
            ("array", "LaunchAgent plist must contain a dictionary"),
            ("directory", "LaunchAgent must be a regular file"),
            ("symlink", "must not be a symbolic link"),
            ("foreign", "Refusing to remove a different LaunchAgent"),
        )
        for invalid, message in cases:
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                app = "bartender"
                launcher = home / "localbackup"
                launcher.touch()
                path = scheduler.plist_path(app, home)
                path.parent.mkdir(parents=True)
                if invalid == "damaged":
                    path.write_bytes(b'<?xml version="1.0"?><plist><dict>')
                elif invalid == "array":
                    path.write_bytes(plistlib.dumps(["unexpected array"]))
                elif invalid == "directory":
                    path.mkdir()
                elif invalid == "symlink":
                    linked = home / "linked.plist"
                    linked.write_bytes(plistlib.dumps({"Label": scheduler.label(app)}))
                    path.symlink_to(linked)
                else:
                    path.write_bytes(plistlib.dumps({"Label": "com.example.other-job"}))
                original = path.lstat()
                with (
                    patch.dict(os.environ, {"HOME": temporary}),
                    patch.object(scheduler, "_loaded", return_value=True),
                    patch.object(scheduler, "_launchctl") as launchctl,
                    redirect_stdout(StringIO()) as output,
                ):
                    self.assertEqual(main(["status", app, "--json"], launcher=launcher), 0, output.getvalue())
                    report, = json.loads(output.getvalue())["results"]
                    self.assertTrue(report["loaded"])
                    self.assertTrue(report["installed"])
                    self.assertEqual(report["configured"], "weekly")
                    self.assertFalse(report["matches_config"])
                    with self.assertRaisesRegex(BackupError, message):
                        scheduler.stop(app)
                launchctl.assert_not_called()
                retained = path.lstat()
                self.assertEqual((retained.st_ino, retained.st_mode, retained.st_mtime_ns),
                                 (original.st_ino, original.st_mode, original.st_mtime_ns))

    def test_failed_schedule_update_restores_previous_plist_and_loaded_agent(self):
        replace = os.replace
        for failure in ("publish", "bootstrap", "interrupt"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                launcher = home / "localbackup"
                launcher.touch()
                config_path = home / "config.toml"
                app = "bartender"
                path = scheduler.plist_path(app, home)
                path.parent.mkdir(parents=True)
                previous = plistlib.dumps({"Label": scheduler.label(app), "StartCalendarInterval": {"Hour": 4}})
                path.write_bytes(previous)
                settings = config.AppConfig(home / "archives", 12, config.Schedule("weekly", "03:15", "monday"))
                active = True
                loaded_plist = previous

                def publish(source, destination):
                    if failure == "publish" and destination == path:
                        raise OSError("could not publish plist")
                    replace(source, destination)

                def launchctl(action, *args):
                    nonlocal active, loaded_plist
                    if action == "bootout":
                        active = False
                    else:
                        contents = path.read_bytes()
                        if failure == "bootstrap" and contents != previous:
                            raise BackupError("bootstrap failed")
                        active = True
                        loaded_plist = contents
                        if failure == "interrupt" and contents != previous:
                            raise KeyboardInterrupt

                errors = {"publish": OSError, "bootstrap": BackupError, "interrupt": KeyboardInterrupt}
                with (
                    patch.object(Path, "home", return_value=home),
                    patch.object(scheduler, "_loaded", side_effect=lambda _: active),
                    patch.object(scheduler, "_launchctl", side_effect=launchctl),
                    patch.object(scheduler.os, "replace", side_effect=publish),
                ):
                    with self.assertRaises(errors[failure]):
                        scheduler.start(app, settings, launcher, config_path)
                self.assertTrue(active)
                self.assertEqual(loaded_plist, previous)
                self.assertEqual(path.read_bytes(), previous)
                self.assertEqual(list(path.parent.iterdir()), [path])

    def test_schedule_matches_equivalent_launcher_links_only(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(Path, "home", return_value=Path(temporary)):
            home = Path(temporary)
            app = "alfred"
            launcher = home / "localbackup"
            launcher.touch()
            terminal = home / ".local/bin/localbackup"
            bridge = home / ".config/scripts/localbackup"
            for entry_point in (terminal, bridge):
                entry_point.parent.mkdir(parents=True)
                entry_point.symlink_to(launcher)
            path = scheduler.plist_path(app, home)
            path.parent.mkdir(parents=True)
            config_path = home / "config.toml"
            settings = config.AppConfig(home / "archives", 12, config.Schedule("weekly", "03:00", "monday"))
            plist = plistlib.dumps(scheduler.agent(app, settings, terminal, config_path))
            path.write_bytes(plist)
            with (
                patch.object(scheduler, "_loaded", side_effect=lambda name: name == scheduler.label(app)),
                patch.object(scheduler, "_launchctl") as launchctl,
            ):
                self.assertTrue(scheduler.status(app, settings, bridge, config_path)["matches_config"])
                self.assertTrue(scheduler.start(app, settings, bridge, config_path)["matches_config"])
                launchctl.assert_not_called()
                self.assertEqual(path.read_bytes(), plist)

                self.assertFalse(scheduler.status(app, settings, bridge, home / "other.toml")["matches_config"])
                changed = config.AppConfig(home / "archives", 12, config.Schedule("daily", "03:00", "monday"))
                self.assertFalse(scheduler.status(app, changed, bridge, config_path)["matches_config"])
                path.write_bytes(plistlib.dumps(scheduler.agent(app, settings, terminal, config_path, "/other/python3")))
                self.assertFalse(scheduler.status(app, settings, bridge, config_path)["matches_config"])

                path.write_bytes(plist)
                terminal.unlink()
                self.assertFalse(scheduler.status(app, settings, bridge, config_path)["matches_config"])
                other_launcher = home / "other-localbackup"
                other_launcher.touch()
                terminal.symlink_to(other_launcher)
                self.assertFalse(scheduler.status(app, settings, bridge, config_path)["matches_config"])

    def test_alfred_restore_previews_then_preserves_old_settings(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-restore-") as temporary:
            home = Path(temporary)
            base = home / "Library/Application Support/Alfred"
            target = base / "Alfred.alfredpreferences"
            target.mkdir(parents=True)
            (target / "old.txt").write_text("old")
            archive_path = home / "prefs.zip"
            with ZipFile(archive_path, "w") as archive:
                archive.writestr("Alfred.alfredpreferences/new.txt", "new")
                link = ZipInfo("Alfred.alfredpreferences/python")
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link, "/opt/homebrew/bin/python3")
            settings = config.load(home / "config.toml")["alfred"]
            with patch.object(alfred, "process_running", return_value=False):
                preview = alfred.restore_alfred(settings, preferences=archive_path, workflow_data=None, apply=False, home=home)
                self.assertFalse(preview["apply"])
                self.assertTrue((target / "old.txt").exists())
                applied = alfred.restore_alfred(settings, preferences=archive_path, workflow_data=None, apply=True, home=home)
            self.assertEqual((target / "new.txt").read_text(), "new")
            self.assertTrue((target / "python").is_symlink())
            self.assertEqual(Path(applied["previous_copies"][0]).joinpath("old.txt").read_text(), "old")

    def test_interrupted_tree_replacement_recovers_original_after_either_move(self):
        replace = os.replace
        for interrupted_move in (1, 2):
            with self.subTest(interrupted_move=interrupted_move), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                live, staged = root / "live", root / "staged"
                live.mkdir()
                staged.mkdir()
                (live / "settings").write_text("original")
                (staged / "settings").write_text("backup")
                moves = 0

                def interrupt_after_move(source, destination):
                    nonlocal moves
                    replace(source, destination)
                    moves += 1
                    if moves == interrupted_move:
                        raise KeyboardInterrupt

                with patch.object(restore.os, "replace", side_effect=interrupt_after_move):
                    with self.assertRaises(KeyboardInterrupt):
                        restore.replace_tree(live, staged, "test")
                self.assertEqual((live / "settings").read_text(), "original")
                self.assertEqual((staged / "settings").read_text(), "backup")
                self.assertFalse((root / "live.before-localbackup-test").exists())

    def test_alfred_restore_rolls_back_both_targets_if_second_publish_fails(self):
        replace = os.replace
        for failure, expected_code in ((OSError("publish failed"), 1), (KeyboardInterrupt(), 130)):
            with self.subTest(failure=type(failure).__name__), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                base = home / "Library/Application Support/Alfred"
                preferences, workflow_data = base / alfred.PREFERENCES_ROOT, base / "Workflow Data"
                for target in (preferences, workflow_data):
                    target.mkdir(parents=True)
                    (target / "settings").write_text(f"original {target.name}")
                preferences_zip, data_zip = home / "preferences.zip", home / "data.zip"
                with ZipFile(preferences_zip, "w") as archive:
                    archive.writestr(f"{alfred.PREFERENCES_ROOT}/settings", "backup preferences")
                with ZipFile(data_zip, "w") as archive:
                    archive.writestr(f"{alfred.DATA_ROOT}/Workflow Data/settings", "backup workflow data")

                def fail_second_publish(source, destination):
                    if destination == workflow_data and source.name.startswith(".Workflow Data.localbackup-"):
                        raise failure
                    replace(source, destination)

                output = StringIO()
                with (
                    patch.object(Path, "home", return_value=home),
                    patch.object(alfred, "process_running", return_value=False),
                    patch.object(restore.os, "replace", side_effect=fail_second_publish),
                    redirect_stdout(output),
                ):
                    status = main([
                        "restore", "alfred", "--preferences", str(preferences_zip),
                        "--workflow-data", str(data_zip), "--apply", "--json",
                    ])
                self.assertEqual(status, expected_code, output.getvalue())
                self.assertFalse(json.loads(output.getvalue())["ok"])
                self.assertEqual(set(base.iterdir()), {preferences, workflow_data})
                for target in (preferences, workflow_data):
                    self.assertEqual((target / "settings").read_text(), f"original {target.name}")

    def test_alfred_zip_restore_preserves_executables_and_workflow_data(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-zip-") as temporary:
            home = Path(temporary)
            base = home / "Library/Application Support/Alfred"
            preferences = base / "Alfred.alfredpreferences"
            preferences.mkdir(parents=True)
            workflow_data = base / "Workflow Data"
            workflow_data.mkdir()
            data_file = workflow_data / "settings"
            data_file.write_text("original workflow data")
            script = preferences / "run.sh"
            script.write_text("#!/bin/sh\necho original\n")
            script.chmod(0o755)
            archives = alfred.backup(home=home, machine="Test-Mac")
            archive = Path(archives[0]["path"])
            self.assertEqual(archive.suffix, ".zip")
            script.write_text("changed")
            script.chmod(0o644)
            data_file.write_text("changed workflow data")
            settings = config.AppConfig(
                output_dir=home / "archives", keep=12,
                schedule=config.Schedule("off", "03:00", "monday"),
            )
            with patch.object(alfred, "process_running", return_value=False):
                result = alfred.restore_alfred(
                    settings, preferences=archive, workflow_data=Path(archives[1]["path"]), apply=True, home=home,
                )
            self.assertIn("echo original", script.read_text())
            self.assertEqual(stat.S_IMODE(script.stat().st_mode), 0o755)
            self.assertEqual(
                (Path(result["previous_copies"][0]) / "run.sh").read_text(), "changed",
            )
            self.assertEqual(data_file.read_text(), "original workflow data")
            self.assertEqual(
                (Path(result["previous_copies"][1]) / "settings").read_text(), "changed workflow data",
            )

    def test_restore_rejects_archive_traversal(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-restore-") as temporary:
            home = Path(temporary)
            archive_path = home / "bad.zip"
            with ZipFile(archive_path, "w") as zip_file:
                zip_file.writestr("Alfred.alfredpreferences/../../outside", "x")
            with self.assertRaisesRegex(ValueError, "Unsafe archive path"):
                archive.validate_zip(archive_path, alfred.PREFERENCES_ROOT)
            settings = config.load(home / "config.toml")["alfred"]
            with self.assertRaisesRegex(BackupError, "Unsafe archive path"):
                alfred.restore_alfred(
                    settings, preferences=archive_path,
                    workflow_data=None, apply=False, home=home,
                )
            self.assertFalse((home / "outside").exists())

    def test_zip_validation_and_extraction_agree_on_invalid_entries(self):
        link = ZipInfo("Settings/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases = (
            ("Duplicate archive entry", [("Settings/folder/", ""), ("Settings/folder/", ""),
                                         ("Settings/file", "data")], True),
            ("non-directory", [("Settings/file/child", "data"), ("Settings/file", "parent")], True),
            ("symbolic link", [("Settings/link/child", "data"), (link, "somewhere")], True),
            ("symbolic link", [(link, "somewhere"), ("Settings/file", "data")], False),
            ("Archive root is not a folder", [("Settings", "file"), ("Settings/file", "data")], True),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for index, (message, entries, allow_symlinks) in enumerate(cases):
                with self.subTest(message=message, allow_symlinks=allow_symlinks):
                    source, destination = root / f"archive-{index}.zip", root / f"extract-{index}"
                    with ZipFile(source, "w") as bundle, warnings.catch_warnings():
                        warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
                        for member, data in entries:
                            bundle.writestr(member, data)
                    with self.assertRaisesRegex(ValueError, message):
                        archive.validate_zip(source, "Settings", allow_symlinks=allow_symlinks)
                    with self.assertRaisesRegex(BackupError, message):
                        restore.extract_zip_tree(source, destination, "Settings", allow_symlinks=allow_symlinks)
                    self.assertFalse(destination.exists())

    def test_zip_preserves_implicit_directories_and_ignores_root_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, destination = root / "settings.zip", root / "extracted"
            with ZipFile(source, "w") as bundle:
                bundle.writestr("._Settings", "macOS metadata")
                bundle.writestr("Settings/folder/file", "settings")
                bundle.writestr("Settings/folder/", "")
            archive.validate_zip(source, "Settings")
            restore.extract_zip_tree(source, destination, "Settings")
            self.assertEqual((destination / "folder/file").read_text(), "settings")
            self.assertEqual(list(destination.iterdir()), [destination / "folder"])

    def test_zip_applies_child_permissions_before_restricting_parent_access(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, destination = root / "settings.zip", root / "extract"
            parent = destination / "parent"
            child = parent / "child"
            with ZipFile(source, "w") as bundle:
                for name, mode in (("Settings/parent/child/", 0o750), ("Settings/parent/", 0o400)):
                    entry = ZipInfo(name)
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFDIR | mode) << 16
                    bundle.writestr(entry, "")
                bundle.writestr("Settings/parent/child/file", "settings")
            try:
                with patch.object(Path, "chmod", autospec=True, side_effect=Path.chmod) as chmod:
                    restore.extract_zip_tree(source, destination, "Settings")
                self.assertEqual([call.args for call in chmod.call_args_list[-2:]], [(child, 0o750), (parent, 0o400)])
                self.assertEqual(stat.S_IMODE(parent.stat().st_mode), 0o400)
            finally:
                if parent.is_dir():
                    parent.chmod(0o700)
            self.assertEqual(stat.S_IMODE(child.stat().st_mode), 0o750)
            self.assertEqual((child / "file").read_text(), "settings")

    def test_validation_and_restore_report_an_invalid_zip_consistently(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            source = home / "not-a-zip.zip"
            source.write_bytes(b"not a ZIP archive")
            with self.assertRaises(ValueError) as validation:
                archive.validate_zip(source, "Settings")
            with self.assertRaises(BackupError) as extraction:
                restore.extract_zip_tree(source, home / "extract", "Settings")
            target = home / "Library/Group Containers" / bartender.GROUP_CONTAINER / "Library/Application Support"
            target.mkdir(parents=True)
            settings = config.AppConfig(home / "archives", 12, config.Schedule("off", "03:15", "monday"))
            with self.assertRaises(BackupError) as bartender_restore:
                bartender.restore_bartender(settings, archive=source, apply=False, home=home)
            self.assertEqual(str(extraction.exception), str(validation.exception))
            self.assertEqual(str(bartender_restore.exception), str(validation.exception))
            self.assertFalse((home / "extract").exists())

    def test_old_tgz_archives_are_not_listed_or_restored(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-archive-") as temporary:
            home = Path(temporary)
            archive_dir = home / "preferences"
            archive_dir.mkdir()
            old = archive_dir / "Alfred Backup old.tgz"
            old.write_bytes(b"old")
            settings = config.AppConfig(
                output_dir=archive_dir, keep=12,
                schedule=config.Schedule("off", "03:00", "monday"),
            )
            self.assertEqual(restore.archives(alfred.APP, settings), [])
            with self.assertRaisesRegex(BackupError, "regular .zip"):
                alfred.restore_alfred(
                    settings, preferences=old, workflow_data=None, apply=False, home=home,
                )

    def test_archives_keep_newest_first_when_local_clock_goes_back(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-order-") as temporary:
            root = Path(temporary)
            older = root / "preferences/Alfred Backup A.zip"
            newer = root / "workflow-data/Alfred Workflow Data Z.zip"
            for path, hour, minute in ((older, 0, 55), (newer, 1, 5)):
                path.parent.mkdir()
                path.touch()
                timestamp = datetime(2026, 10, 25, hour, minute, tzinfo=timezone.utc).timestamp()
                os.utime(path, (timestamp, timestamp))
            settings = config.AppConfig(
                output_dir=older.parent, keep=12, schedule=config.Schedule("off", "03:00", "monday"),
            )
            try:
                with patch.dict(os.environ, {"TZ": "Europe/Rome"}):
                    time.tzset()
                    listed = restore.archives(alfred.APP, settings)
                    self.assertEqual([item["path"] for item in listed], [str(newer), str(older)])
                    self.assertLess(listed[0]["modified"], listed[1]["modified"])
            finally:
                time.tzset()

    def test_retention_uses_the_archive_list_order_and_leaves_symlinks_alone(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            newest = directory / f"{bartender.ARCHIVE_PREFIX}Z.zip"
            first = directory / f"{bartender.ARCHIVE_PREFIX}A.zip"
            second = directory / f"{bartender.ARCHIVE_PREFIX}B.zip"
            link = directory / f"{bartender.ARCHIVE_PREFIX}Link.zip"
            stamp = 1_767_225_600_000_000_000
            for path, modified in ((second, stamp), (first, stamp), (newest, stamp + 1)):
                path.touch()
                os.utime(path, ns=(modified, modified))
            link.symlink_to(newest)
            settings = config.AppConfig(directory, 2, config.Schedule("off", "03:15", "monday"))
            listed = restore.archives(bartender.APP, settings)
            self.assertEqual([entry["path"] for entry in listed], [str(newest), str(first), str(second)])
            prune(directory, bartender.ARCHIVE_PREFIX, ".zip", settings.keep)
            self.assertEqual(set(directory.iterdir()), {newest, first, link})
            self.assertTrue(link.is_symlink())

    def test_bartender_restore_applies_database_and_keeps_previous_copy(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-restore-") as temporary:
            home = Path(temporary)
            directory = (
                home / "Library/Group Containers" / bartender.GROUP_CONTAINER
                / "Library/Application Support"
            )
            directory.mkdir(parents=True)
            target = directory / "default.store"
            with closing(sqlite3.connect(target)) as database:
                database.execute("CREATE TABLE layout (value TEXT)")
                database.execute("INSERT INTO layout VALUES ('old')")
                database.commit()
            new_database = home / "new.store"
            with closing(sqlite3.connect(new_database)) as database:
                database.execute("CREATE TABLE layout (value TEXT)")
                database.execute("INSERT INTO layout VALUES ('new')")
                database.commit()
            archive_path = home / "Bartender 7 Settings test.zip"
            root = "Bartender 7 Backup/"
            with ZipFile(archive_path, "w") as archive:
                archive.writestr(root + "Preferences/" + bartender.DOMAIN + ".plist", plistlib.dumps({"Layout": "new"}))
                archive.write(
                    new_database,
                    root + "Group Containers/" + bartender.GROUP_CONTAINER
                    + "/Library/Application Support/default.store",
                )
            settings = config.AppConfig(
                output_dir=home / "backups", keep=12,
                schedule=config.Schedule("off", "03:00", "monday"),
            )
            old_preferences = plistlib.dumps({"Layout": "old"})
            def fake_defaults(argv, **kwargs):
                if argv[1] == "export":
                    return subprocess.CompletedProcess(argv, 0, stdout=old_preferences)
                return subprocess.CompletedProcess(argv, 0)
            with (
                patch.object(bartender, "process_running", return_value=False),
                patch.object(bartender.subprocess, "run", side_effect=fake_defaults) as defaults,
            ):
                result = bartender.restore_bartender(settings, archive=archive_path, apply=True, home=home)
            with closing(sqlite3.connect(target)) as database:
                self.assertEqual(database.execute("SELECT value FROM layout").fetchone()[0], "new")
            with closing(sqlite3.connect(Path(result["previous_copy"]) / "default.store")) as database:
                self.assertEqual(database.execute("SELECT value FROM layout").fetchone()[0], "old")
            self.assertEqual(defaults.call_count, 2)

    def test_bartender_reports_defaults_import_failure_through_json(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {"HOME": temporary}):
            home = Path(temporary)
            store_dir = home / "Library/Group Containers" / bartender.GROUP_CONTAINER / "Library/Application Support"
            store_dir.mkdir(parents=True)
            database_path = home / "settings.db"
            with closing(sqlite3.connect(database_path)) as database:
                database.execute("CREATE TABLE layout (value TEXT)")
            old_preferences = plistlib.dumps({"Layout": "old"})
            new_preferences = plistlib.dumps({"Layout": "new"})
            archive_path = home / "settings.zip"
            with ZipFile(archive_path, "w") as zip_file:
                zip_file.writestr(f"{bartender.ARCHIVE_ROOT}/{bartender.PREFERENCES_MEMBER}", new_preferences)
                zip_file.write(database_path, f"{bartender.ARCHIVE_ROOT}/{bartender.DATABASE_MEMBER}")
            imports = []

            def fake_defaults(argv, **kwargs):
                if argv[1] == "export":
                    return subprocess.CompletedProcess(argv, 0, stdout=old_preferences)
                preferences = Path(argv[-1]).read_bytes()
                imports.append(preferences)
                if preferences == new_preferences:
                    message = "defaults could not write the test domain"
                    if not kwargs.get("capture_output"):
                        print(message, file=sys.stderr)
                    if kwargs.get("check"):
                        raise subprocess.CalledProcessError(1, argv)
                    return subprocess.CompletedProcess(argv, 1, stderr=message)
                return subprocess.CompletedProcess(argv, 0, stderr="")

            with (
                patch.object(bartender, "process_running", return_value=False),
                patch.object(bartender.subprocess, "run", side_effect=fake_defaults),
                redirect_stdout(StringIO()) as output,
                redirect_stderr(StringIO()) as stderr,
            ):
                status = main(["restore", "bartender", "--archive", str(archive_path), "--apply", "--json"])
            self.assertEqual(status, 1, output.getvalue())
            self.assertEqual(imports, [new_preferences, old_preferences])
            self.assertEqual(stderr.getvalue(), "")
            error, = json.loads(output.getvalue())["errors"]
            self.assertIn("defaults could not write the test domain", error["message"])
            self.assertEqual(list(store_dir.iterdir()), [])

    def test_bartender_restore_recovers_preferences_and_store_after_interruption(self):
        replace = os.replace
        cases = (
            (False, True, False),
            (True, True, False),
            (True, False, False),
            (True, True, True),
        )
        for published, had_store, defaults_fail in cases:
            with (
                self.subTest(published=published, had_store=had_store, defaults_fail=defaults_fail),
                tempfile.TemporaryDirectory() as temporary,
            ):
                home = Path(temporary)
                directory = home / "Library/Group Containers" / bartender.GROUP_CONTAINER / "Library/Application Support"
                directory.mkdir(parents=True)
                target = directory / "default.store"
                originals = {name: name.encode() for name in ("default.store", "default.store-wal", "default.store-shm")}
                if had_store:
                    for name, data in originals.items():
                        (directory / name).write_bytes(data)
                database_path = home / "settings.db"
                with closing(sqlite3.connect(database_path)) as database:
                    database.execute("CREATE TABLE layout (value TEXT)")
                old_preferences = plistlib.dumps({"Layout": "old"})
                new_preferences = plistlib.dumps({"Layout": "new"})
                archive_path = home / "bartender.zip"
                with ZipFile(archive_path, "w") as archive:
                    archive.writestr(f"{bartender.ARCHIVE_ROOT}/{bartender.PREFERENCES_MEMBER}", new_preferences)
                    archive.write(database_path, f"{bartender.ARCHIVE_ROOT}/{bartender.DATABASE_MEMBER}")

                current_preferences = old_preferences
                interrupted = False

                def fake_defaults(argv, **kwargs):
                    nonlocal current_preferences
                    if argv[1] == "export":
                        return subprocess.CompletedProcess(argv, 0, stdout=current_preferences)
                    preferences = Path(argv[-1]).read_bytes()
                    if preferences == old_preferences and defaults_fail:
                        return subprocess.CompletedProcess(argv, 1, stderr="defaults rejected the previous plist")
                    current_preferences = preferences
                    return subprocess.CompletedProcess(argv, 0)

                def interrupt_publish(source, destination):
                    nonlocal interrupted
                    if destination == target and not interrupted:
                        interrupted = True
                        if published:
                            replace(source, destination)
                        raise KeyboardInterrupt
                    replace(source, destination)

                settings = config.AppConfig(home / "backups", 12, config.Schedule("off", "03:00", "monday"))
                with (
                    patch.object(bartender, "process_running", return_value=False),
                    patch.object(bartender.subprocess, "run", side_effect=fake_defaults),
                    patch.object(bartender.os, "replace", side_effect=interrupt_publish),
                    self.assertRaises(BaseException) as failure,
                ):
                    bartender.restore_bartender(settings, archive=archive_path, apply=True, home=home)
                saved, = (settings.output_dir / "pre-restore").iterdir()
                self.assertEqual((saved / "preferences.plist").read_bytes(), old_preferences)
                self.assertEqual(current_preferences, new_preferences if defaults_fail else old_preferences)
                if defaults_fail:
                    self.assertIsInstance(failure.exception, BackupError)
                    self.assertIn(str(saved), str(failure.exception))
                    self.assertIn("defaults rejected the previous plist", str(failure.exception))
                else:
                    self.assertIsInstance(failure.exception, KeyboardInterrupt)
                self.assertEqual({path.name for path in directory.iterdir()}, set(originals) if had_store else set())
                if had_store:
                    for name, data in originals.items():
                        self.assertEqual((directory / name).read_bytes(), data)


if __name__ == "__main__":
    unittest.main()

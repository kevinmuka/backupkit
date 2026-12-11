"""Back up Bartender 7 preferences and its group-container database."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import plistlib
import shutil
import sqlite3
import subprocess
import tempfile
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from ..common import BackupError, archive_path, check_zip, process_running, prune, restricted_directory, sqlite_snapshot
from .. import progress
from ..config import AppConfig, default_output_dir
from ..restore import validate_archive_path
from ._api import App, Option


DOMAIN = "com.surteesstudios.Bartender"
GROUP_CONTAINER = "24J875RH8J.com.surteesstudios.Bartender"
ARCHIVE_ROOT = "Bartender 7 Backup"
ARCHIVE_PREFIX = "Bartender 7 Settings "


def _readme(created: datetime, version: str) -> str:
    return f"""BARTENDER 7 SETTINGS BACKUP

Created: {created:%Y-%m-%d %H:%M:%S}
Bartender version: {version}

WHAT THIS ARCHIVE CONTAINS
- Preferences exported from the {DOMAIN} defaults domain.
- A consistent SQLite snapshot of the group-container default.store database.

This is a file-level snapshot of Bartender 7, not Bartender's native configuration
export. Use the same Bartender version when possible. The app itself, license,
macOS permissions, caches, and clipboard history are not guaranteed to be
recoverable from this archive.

HOW TO RESTORE
1. Install Bartender 7, then quit Bartender and its Settings window.
2. Keep a separate copy of your current preferences and group-container data.
3. Extract this ZIP. Import the enclosed preferences file with:
     defaults import {DOMAIN} "/path/to/{DOMAIN}.plist"
4. Copy the enclosed default.store into:
     ~/Library/Group Containers/{GROUP_CONTAINER}/Library/Application Support/
   Move any existing default.store, default.store-wal, and default.store-shm
   aside before copying. Do not copy this archive's enclosing folders into
   Group Containers.
5. Reopen Bartender, verify your layout and automations, and grant any macOS
   permissions or account access that the new installation requests.

The database was captured with SQLite's backup API. Do not overwrite live
Bartender data while the app is running. Bartender 7.1.0 and later also offer a
native configuration export in Advanced settings; use that for a supported
cross-Mac transfer when it is available.
"""


def backup(
    *,
    home: Path | None = None,
    output_dir: Path | None = None,
    app_info: Path | None = None,
    preferences_bytes: bytes | None = None,
    keep: int = 12,
) -> list[dict[str, str]]:
    if keep < 1:
        raise BackupError("The retention count must be at least 1")
    home = home or Path.home()
    app_info = app_info or Path("/Applications/Bartender 7.app/Contents/Info.plist")
    database = (
        home / "Library/Group Containers" / GROUP_CONTAINER
        / "Library/Application Support/default.store"
    )
    if not app_info.is_file() or not database.is_file():
        raise BackupError("Bartender 7 or its settings database is unavailable")
    if database.is_symlink():
        raise BackupError("Bartender's settings database must not be a symbolic link")
    version = str(plistlib.loads(app_info.read_bytes())["CFBundleShortVersionString"])
    if not version.startswith("7."):
        raise BackupError(f"Unsupported Bartender version: {version}")

    if preferences_bytes is None:
        progress.phase("Exporting preferences")
        preferences_bytes = subprocess.run(
            ["/usr/bin/defaults", "export", DOMAIN, "-"],
            capture_output=True,
            check=True,
        ).stdout
    if not isinstance(plistlib.loads(preferences_bytes), dict):
        raise BackupError("Bartender preferences export is invalid")

    os.umask(0o077)
    output_dir = restricted_directory(
        output_dir or default_output_dir("bartender", home)
    )
    created = datetime.now()
    output = archive_path(output_dir, ARCHIVE_PREFIX, ".zip", created)
    pending: Path | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="localbackup-bartender-") as temporary:
            snapshot = Path(temporary) / "default.store"
            progress.phase("Copying SQLite settings")
            sqlite_snapshot(database, snapshot)
            progress.phase("Compressing settings")
            with tempfile.NamedTemporaryFile(
                prefix=".bartender-", suffix=".pending", dir=output_dir, delete=False
            ) as pending_file:
                pending = Path(pending_file.name)
                with ZipFile(pending_file, "w", compression=ZIP_DEFLATED) as archive:
                    archive.writestr(f"{ARCHIVE_ROOT}/README.txt", _readme(created, version))
                    archive.writestr(
                        f"{ARCHIVE_ROOT}/Preferences/{DOMAIN}.plist", preferences_bytes
                    )
                    archive.write(
                        snapshot,
                        f"{ARCHIVE_ROOT}/Group Containers/{GROUP_CONTAINER}/"
                        "Library/Application Support/default.store",
                    )
        progress.phase("Verifying settings ZIP")
        check_zip(
            pending,
            (
                f"{ARCHIVE_ROOT}/README.txt",
                f"{ARCHIVE_ROOT}/Preferences/{DOMAIN}.plist",
                f"{ARCHIVE_ROOT}/Group Containers/{GROUP_CONTAINER}/"
                "Library/Application Support/default.store",
            ),
        )
        os.replace(pending, output)
        pending = None
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    progress.phase("Applying archive retention")
    prune(output_dir, ARCHIVE_PREFIX, ".zip", keep)
    return [{"kind": "settings", "path": str(output)}]


def _run_backup(settings, args):
    return backup(
        output_dir=getattr(args, "output_dir", None) or settings.output_dir,
        keep=settings.keep if getattr(args, "keep", None) is None else args.keep,
    )


def restore_bartender(
    config: AppConfig, *, archive: Path, apply: bool, home: Path | None = None,
) -> dict[str, object]:
    source = validate_archive_path(archive, ".zip")
    home = home or Path.home()
    target = home / "Library/Group Containers" / GROUP_CONTAINER / "Library/Application Support/default.store"
    if target.is_symlink() or not target.parent.is_dir():
        raise BackupError("Bartender settings destination is missing or is a symbolic link")
    if apply and process_running("Bartender", "Bartender 7"):
        raise BackupError("Quit Bartender and its Settings window before restoring")
    progress.phase("Checking settings ZIP")
    with ZipFile(source) as contents:
        required = (
            f"{ARCHIVE_ROOT}/Preferences/{DOMAIN}.plist",
            f"{ARCHIVE_ROOT}/Group Containers/{GROUP_CONTAINER}/Library/Application Support/default.store",
        )
        if contents.testzip() is not None or any(name not in contents.namelist() for name in required):
            raise BackupError("Bartender archive is incomplete or damaged")
        preferences = contents.read(required[0])
        if not isinstance(plistlib.loads(preferences), dict):
            raise BackupError("Bartender preferences are invalid")
        database_bytes = contents.read(required[1])
    with tempfile.TemporaryDirectory(prefix="localbackup-bartender-restore-") as temporary:
        staged = Path(temporary) / "default.store"
        staged.write_bytes(database_bytes)
        uri = "file:" + quote(str(staged), safe="/") + "?mode=ro"
        progress.phase("Verifying SQLite settings")
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise BackupError("Bartender database failed validation")
        plan = {"app": "bartender", "apply": apply, "archive": str(source), "destination": str(target)}
        if not apply:
            return plan
        progress.phase("Saving previous settings")
        token = datetime.now().strftime("%Y%m%d-%H%M%S")
        safety_root = restricted_directory(config.output_dir / "pre-restore")
        safety = Path(tempfile.mkdtemp(prefix=f"{token}-", dir=safety_root))
        safety.chmod(0o700)
        previous_preferences = subprocess.run(
            ["/usr/bin/defaults", "export", DOMAIN, "-"], capture_output=True, check=True,
        ).stdout
        (safety / "preferences.plist").write_bytes(previous_preferences)
        for name in ("default.store", "default.store-wal", "default.store-shm"):
            existing = target.with_name(name)
            if existing.exists():
                shutil.copy2(existing, safety / name)
        staged_preferences = Path(temporary) / "preferences.plist"
        staged_preferences.write_bytes(preferences)
        descriptor, replacement_name = tempfile.mkstemp(prefix=".default.store.localbackup-", dir=target.parent)
        os.close(descriptor)
        replacement = Path(replacement_name)
        try:
            progress.phase("Applying restored settings")
            subprocess.run(["/usr/bin/defaults", "import", DOMAIN, str(staged_preferences)], check=True)
            shutil.copy2(staged, replacement)
            for suffix in ("-wal", "-shm"):
                target.with_name("default.store" + suffix).unlink(missing_ok=True)
            os.replace(replacement, target)
        except Exception:
            subprocess.run(["/usr/bin/defaults", "import", DOMAIN, str(safety / "preferences.plist")], check=False)
            for name in ("default.store", "default.store-wal", "default.store-shm"):
                saved = safety / name
                if saved.exists():
                    shutil.copy2(saved, target.with_name(name))
            raise
        finally:
            replacement.unlink(missing_ok=True)
        plan["previous_copy"] = str(safety)
        return plan

def _run_restore(settings, args):
    if args.archive is None:
        raise BackupError("Select --archive for Bartender")
    return restore_bartender(settings, archive=args.archive, apply=args.apply)


def _archive_sources(settings):
    return (("settings", settings.output_dir, ARCHIVE_PREFIX, ".zip"),)


APP = App(
    name="bartender",
    default_subdir="apps/customization/bartender",
    default_time="03:15",
    example_config='''[bartender]
subdir = "apps/customization/bartender"
keep = 12

[bartender.schedule]
frequency = "weekly"
weekday = "monday"
time = "03:15"''',
    backup=_run_backup,
    restore=_run_restore,
    archive_sources=_archive_sources,
    restore_options=(Option("--archive", "Bartender settings .zip archive", "archive"),),
)

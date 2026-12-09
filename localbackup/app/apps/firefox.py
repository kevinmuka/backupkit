"""Back up and restore Firefox's local profiles on macOS."""

from __future__ import annotations

from configparser import Error as IniError, RawConfigParser
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from .. import progress
from ..archive import validate_zip
from ..common import BackupError, archive_path, prune, restricted_directory
from ._api import App, Option


ROOT = "Firefox Profile Backup"
PREFIX = "Firefox Profile "
FIREFOX = Path("Library/Application Support/Firefox")
PROFILE_LOCKS = {".parentlock", "parent.lock", "lock"}
ROOT_EXCLUSIONS = {"Crash Reports", "Pending Pings"}
SELECTED = "selected-profiles"
README = """FIREFOX PROFILE BACKUP

Contains Firefox's profiles, profile registration, and browser settings.
Treat this ZIP as confidential. It can contain cookies, active sessions, and
saved logins. Firefox's app bundle, disk cache, and Keychain are separate.

On macOS, quit Firefox completely. Preview and restore with localbackup:
  localbackup restore firefox --archive "/absolute/path/to/this.zip"
  localbackup restore firefox --archive "/absolute/path/to/this.zip" --apply

For manual recovery of a full backup, keep a copy of the current directory
and place the enclosed Firefox folder at ~/Library/Application Support/Firefox.
For a selected-profile backup, use localbackup to restore into existing
Firefox profiles with the same names.
Check the restored profiles in about:profiles. Some sites may require sign-in.
"""


def _require_closed() -> None:
    result = subprocess.run(
        ["/usr/bin/pgrep", "-ix", "firefox"], capture_output=True, text=True,
    )
    if result.returncode == 0:
        raise BackupError("Quit Firefox completely before backing up or restoring its profiles")
    if result.returncode != 1:
        raise BackupError("Could not check whether Firefox is running")


def _profiles(root: Path) -> dict[str, Path]:
    registry = root / "profiles.ini"
    if root.is_symlink() or not root.is_dir() or registry.is_symlink() or not registry.is_file():
        raise BackupError(f"Expected a Firefox profile directory with profiles.ini: {root}")
    config = RawConfigParser()
    try:
        with registry.open(encoding="utf-8-sig") as stream:
            config.read_file(stream)
    except (IniError, UnicodeError) as error:
        raise BackupError("Firefox profiles.ini is invalid") from error
    profiles = {}
    for section in config.sections():
        if not (section.startswith("Profile") and section.removeprefix("Profile").isdigit()):
            continue
        entry = config[section]
        name = entry.get("Name", "")
        relative = Path(entry.get("Path", ""))
        if entry.get("IsRelative") != "1" or relative.is_absolute() or ".." in relative.parts:
            raise BackupError("Firefox has a profile registered outside its standard data directory")
        path = root / relative
        if (
            not name or name in profiles or relative == Path(".")
            or not path.is_dir() or path.resolve() != root.resolve() / relative
            or any(path == other or path.is_relative_to(other) or other.is_relative_to(path)
                   for other in profiles.values())
        ):
            raise BackupError("Firefox profiles.ini points to a missing or invalid profile")
        profiles[name] = path
    if not profiles:
        raise BackupError("Firefox profiles.ini contains no registered profiles")
    return profiles


def _write_tree(archive: ZipFile, root: Path, profiles: set[Path], folder: Path) -> None:
    archive.write(folder, (Path(ROOT) / "Firefox" / folder.relative_to(root)).as_posix())
    for path in folder.iterdir():
        if (folder == root and path.name in ROOT_EXCLUSIONS) or (
            folder in profiles and path.name in PROFILE_LOCKS
        ):
            continue
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            _write_tree(archive, root, profiles, path)
        elif stat.S_ISREG(mode):
            archive.write(path, (Path(ROOT) / "Firefox" / path.relative_to(root)).as_posix())
        else:
            raise BackupError(f"Firefox data contains a symbolic link or special file: {path}")


def _write_selection(archive: ZipFile, root: Path, profiles: dict[str, Path]) -> None:
    config = RawConfigParser()
    for index, (name, folder) in enumerate(profiles.items()):
        config[f"Profile{index}"] = {"Name": name, "IsRelative": "1", "Path": folder.relative_to(root).as_posix()}
        _write_tree(archive, root, {folder}, folder)
    registry = StringIO()
    config.write(registry)
    archive.writestr(f"{ROOT}/Firefox/profiles.ini", registry.getvalue())
    archive.writestr(f"{ROOT}/{SELECTED}", "")


def backup(settings, args):
    names = settings.options.get("profiles")
    if names is None:
        raise BackupError('Set firefox.profiles to a list of profile names or the string "all" in the localbackup TOML')
    source = Path.home() / FIREFOX
    _require_closed()
    profiles = _profiles(source)
    selected = None
    prefix = PREFIX + "All "
    if names != "all":
        missing = [name for name in names if name not in profiles]
        if missing:
            raise BackupError(f"Unknown Firefox profile: {', '.join(missing)}. See about:profiles for profile names.")
        selected = {name: profiles[name] for name in names}
        selection_id = sha256(json.dumps(sorted(selected)).encode()).hexdigest()[:12]
        prefix = f"{PREFIX}Selected {selection_id} "
    destination = args.output_dir or settings.output_dir
    if destination.is_symlink() or destination.resolve().is_relative_to(source.resolve()):
        raise BackupError("Firefox archives must be stored outside the Firefox data directory")
    keep = settings.keep if args.keep is None else args.keep
    if keep < 1:
        raise BackupError("The retention count must be at least 1")
    directory = restricted_directory(destination)
    output = archive_path(directory, prefix, ".zip", datetime.now())
    progress.phase("Compressing Firefox profiles")
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".firefox-", delete=False) as stream:
        pending = Path(stream.name)
    try:
        with ZipFile(pending, "w", ZIP_DEFLATED) as archive:
            archive.writestr(f"{ROOT}/README.txt", README)
            if selected is None:
                _write_tree(archive, source, set(profiles.values()), source)
            else:
                _write_selection(archive, source, selected)
        progress.phase("Verifying Firefox ZIP")
        validate_zip(pending, ROOT)
        _require_closed()
        os.replace(pending, output)
    finally:
        pending.unlink(missing_ok=True)
    prune(directory, prefix, ".zip", keep)
    return [{"kind": "profiles", "path": str(output)}]


def restore(_settings, args):
    from ..restore import _archive, _extract_zip_tree, _replace_tree

    if args.archive is None:
        raise BackupError("Select --archive for Firefox")
    source = _archive(args.archive, ".zip")
    target = Path.home() / FIREFOX
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise BackupError(f"Unsafe Firefox restore destination: {target}")
    if args.apply:
        _require_closed()
        target.parent.mkdir(parents=True, exist_ok=True)
    plan = {"app": "firefox", "apply": args.apply, "archive": str(source), "destination": str(target)}
    with tempfile.TemporaryDirectory(
        prefix=".localbackup-firefox-", dir=target.parent if args.apply else None,
    ) as temporary:
        extracted = Path(temporary) / "extract"
        _extract_zip_tree(source, extracted, ROOT, allow_symlinks=False)
        staged = extracted / "Firefox"
        archived = _profiles(staged)
        if (extracted / SELECTED).is_file():
            return _restore_selection(source, target, archived, args.apply, plan)
        if args.apply:
            _require_closed()
            progress.phase("Replacing Firefox profiles and keeping previous settings")
            staged.chmod(0o700)
            previous = _replace_tree(target, staged, datetime.now().strftime("%Y%m%d-%H%M%S"))
            if previous is not None:
                plan["previous_copy"] = str(previous)
    return plan


def _restore_selection(source: Path, target: Path, archived: dict[str, Path], apply: bool, plan: dict) -> dict:
    from ..restore import _replace_tree

    installed = _profiles(target)
    missing = archived.keys() - installed.keys()
    if missing:
        names = ", ".join(sorted(missing))
        raise BackupError(f"Create matching Firefox profiles in about:profiles before restoring: {names}")
    plan["targets"] = [
        {"kind": name, "archive": str(source), "destination": str(installed[name])}
        for name in archived
    ]
    if not apply:
        return plan
    _require_closed()
    progress.phase("Replacing selected Firefox profiles and keeping previous settings")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    previous_root = Path(tempfile.mkdtemp(prefix=f"Firefox.before-localbackup-{stamp}-", dir=target.parent))
    replaced = []
    try:
        for index, (name, staged) in enumerate(archived.items(), 1):
            live = installed[name]
            staged.chmod(0o700)
            previous = _replace_tree(live, staged, stamp, previous_path=previous_root / f"{index}-{live.name}")
            replaced.append((live, staged, previous))
    except BaseException:
        for live, staged, previous in reversed(replaced):
            os.replace(live, staged)
            if previous is not None:
                os.replace(previous, live)
        if not any(previous_root.iterdir()):
            previous_root.rmdir()
        raise
    plan["previous_copies"] = [str(previous) for _, _, previous in replaced if previous is not None]
    return plan


def _parse_config(table):
    if "profiles" not in table:
        return {}
    names = table["profiles"]
    if names == "all":
        return {"profiles": names}
    if (
        not isinstance(names, list) or not names
        or any(not isinstance(name, str) or not name.strip() for name in names)
        or len(set(names)) != len(names)
    ):
        raise BackupError('firefox.profiles must be a nonempty list of distinct profile names or the string "all"')
    return {"profiles": tuple(names)}


APP = App(
    name="firefox",
    default_subdir="apps/customization/firefox",
    default_time="03:30",
    example_config='''[firefox]
subdir = "apps/customization/firefox"
keep = 12
# Select profile names from about:profiles before backing up.
# profiles = ["Personal", "Work"]
# profiles = "all"

[firefox.schedule]
frequency = "weekly"
weekday = "monday"
time = "03:30"''',
    backup=backup,
    restore=restore,
    archive_sources=lambda settings: (("profiles", settings.output_dir, PREFIX, ".zip"),),
    restore_options=(Option("--archive", "Firefox profiles ZIP", "archive"),),
    config_keys=("profiles",),
    parse_config=_parse_config,
)

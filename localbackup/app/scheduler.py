"""Manage one user LaunchAgent per local backup module."""

from __future__ import annotations

from pathlib import Path
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
from xml.parsers.expat import ExpatError

from .common import BackupError, restricted_directory
from .config import AppConfig


def label(app: str) -> str:
    return f"com.localbackup.user{os.getuid()}.{app}"


def plist_path(app: str, home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library/LaunchAgents" / f"{label(app)}.plist"


def service(app: str) -> str:
    return f"gui/{os.getuid()}/{label(app)}"


def _loaded(name: str) -> bool:
    return subprocess.run(
        ["/bin/launchctl", "print", f"gui/{os.getuid()}/{name}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def _launchctl(*args: str) -> None:
    result = subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True)
    if result.returncode:
        raise BackupError(result.stderr.strip() or f"launchctl {args[0]} failed")


def agent(app: str, config: AppConfig, launcher: Path, config_path: Path, python: str | None = None) -> dict[str, object]:
    if config.schedule.frequency == "off":
        raise BackupError(f"{app} has no automatic schedule; change its TOML frequency")
    logs = Path.home() / "Library/Logs/localbackup"
    return {
        "Label": label(app),
        "ProgramArguments": [python or sys.executable, str(launcher), "--config", str(config_path), "now", app, "--json"],
        "StartCalendarInterval": config.schedule.calendar(),
        "StandardOutPath": str(logs / f"{app}.out.log"),
        "StandardErrorPath": str(logs / f"{app}.err.log"),
        "RunAtLoad": False,
    }


def _matches_agent(actual: object, expected: dict[str, object] | None, launcher: Path) -> bool:
    if expected is None or not isinstance(actual, dict):
        return False
    if actual == expected:
        return True
    arguments = actual.get("ProgramArguments")
    if not isinstance(arguments, list) or len(arguments) < 2 or not isinstance(arguments[1], str):
        return False
    recorded_launcher = Path(arguments[1])
    if not recorded_launcher.is_absolute():
        return False
    # Only the launcher may differ. Compare the interpreter, TOML path and schedule exactly.
    with_current_launcher = [arguments[0], str(launcher), *arguments[2:]]
    if {**actual, "ProgramArguments": with_current_launcher} != expected:
        return False
    try:
        resolved = launcher.resolve(strict=True)
        return resolved.is_file() and recorded_launcher.resolve(strict=True) == resolved
    except (OSError, RuntimeError, ValueError):
        return False


def preflight(
    app: str, config: AppConfig, launcher: Path, config_path: Path,
) -> tuple[dict[str, object], bytes | None, dict[str, object] | None, bool]:
    """Check whether an agent can be installed and capture its rollback state."""
    from .apps import discover

    for name in discover()[app].conflicting_agents.values():
        if _loaded(name):
            raise BackupError(f"A conflicting schedule is loaded: {name}; stop it before enabling localbackup")
    if not launcher.is_file():
        raise BackupError(f"localbackup launcher is unavailable: {launcher}")
    expected = agent(app, config, launcher, config_path)
    path = plist_path(app)
    try:
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise BackupError(f"LaunchAgent path must not be a symbolic link: {path}")
        if not stat.S_ISREG(mode):
            raise BackupError(f"LaunchAgent must be a regular file: {path}")
        old_bytes = path.read_bytes()
    except FileNotFoundError:
        old_bytes = None
    except OSError as error:
        raise BackupError(f"Could not read existing LaunchAgent: {error}") from error
    previous = None
    if old_bytes is not None:
        try:
            previous = plistlib.loads(old_bytes)
        except (ValueError, TypeError, ExpatError) as error:
            raise BackupError(f"Could not read existing LaunchAgent: {error}") from error
        if not isinstance(previous, dict) or previous.get("Label") != expected["Label"]:
            raise BackupError(f"Refusing to replace a different LaunchAgent: {path}")
    was_loaded = _loaded(label(app))
    if was_loaded and old_bytes is None:
        raise BackupError(f"Loaded LaunchAgent has no plist to recover: {path}. Run stop before starting it again.")
    return expected, old_bytes, previous, was_loaded


def start(app: str, config: AppConfig, launcher: Path, config_path: Path) -> dict[str, object]:
    expected, old_bytes, previous, was_loaded = preflight(app, config, launcher, config_path)
    if was_loaded and _matches_agent(previous, expected, launcher):
        return status(app, config, launcher, config_path)
    path = plist_path(app)
    path.parent.mkdir(parents=True, exist_ok=True)
    restricted_directory(Path.home() / "Library/Logs/localbackup")
    staging = Path(tempfile.mkdtemp(dir=path.parent, prefix=f".{label(app)}-"))
    pending = staging / "new.plist"
    saved = staging / "previous.plist"
    domain = f"gui/{os.getuid()}"
    keep_staging = False
    try:
        pending.write_bytes(plistlib.dumps(expected))
        pending.chmod(0o600)
        if old_bytes is not None:
            saved.write_bytes(old_bytes)
            saved.chmod(0o600)
        try:
            if was_loaded:
                _launchctl("bootout", service(app))
            os.replace(pending, path)
            _launchctl("bootstrap", domain, str(path))
        except BaseException as error:
            try:
                # The rename or bootstrap may have completed before an interrupt arrived.
                if not pending.exists():
                    if _loaded(label(app)):
                        _launchctl("bootout", service(app))
                    if old_bytes is None:
                        path.unlink(missing_ok=True)
                    else:
                        os.replace(saved, path)
                if was_loaded and not _loaded(label(app)):
                    _launchctl("bootstrap", domain, str(path))
            except (BackupError, OSError) as rollback_error:
                keep_staging = not pending.exists() and saved.exists()
                original = f" Previous plist saved at {saved}." if keep_staging else ""
                cause = str(error) or type(error).__name__
                raise BackupError(
                    f"LaunchAgent update failed ({cause}). Rollback failed: {rollback_error}.{original}"
                ) from error
            raise
    finally:
        if not keep_staging:
            shutil.rmtree(staging)
    return status(app, config, launcher, config_path)


def stop(app: str) -> dict[str, object]:
    path = plist_path(app)
    if path.is_symlink():
        raise BackupError(f"LaunchAgent path must not be a symbolic link: {path}")
    if path.exists():
        try:
            if plistlib.loads(path.read_bytes()).get("Label") != label(app):
                raise BackupError(f"Refusing to remove a different LaunchAgent: {path}")
        except (ValueError, TypeError) as error:
            raise BackupError(f"Could not read existing LaunchAgent: {error}") from error
    if _loaded(label(app)):
        _launchctl("bootout", service(app))
    path.unlink(missing_ok=True)
    return {"app": app, "loaded": False, "installed": False}


def status(app: str, config: AppConfig, launcher: Path, config_path: Path) -> dict[str, object]:
    from .apps import discover

    path = plist_path(app)
    actual = None
    if path.is_file() and not path.is_symlink():
        try:
            actual = plistlib.loads(path.read_bytes())
        except (ValueError, TypeError, OSError):
            pass
    loaded = _loaded(label(app))
    expected = agent(app, config, launcher, config_path) if config.schedule.frequency != "off" else None
    result = {
        "app": app,
        "loaded": loaded,
        "installed": path.exists(),
        "configured": config.schedule.frequency,
        "time": config.schedule.time,
        "weekday": config.schedule.weekday if config.schedule.frequency == "weekly" else None,
        "matches_config": _matches_agent(actual, expected, launcher),
    }
    result.update({key: _loaded(name) for key, name in discover()[app].conflicting_agents.items()})
    return result

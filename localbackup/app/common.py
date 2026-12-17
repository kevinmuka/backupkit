"""Shared local backup operations; no cloud access."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import os
import fcntl
import socket
import sqlite3
import stat
import subprocess
import time
from urllib.parse import quote


class BackupError(Exception):
    """A local backup could not be completed or verified."""


def process_running(*names: str, ignore_case: bool = False) -> bool:
    """Check exact macOS process names supplied by a caller."""
    for name in names:
        result = subprocess.run(
            ["/usr/bin/pgrep", "-ix" if ignore_case else "-x", name],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            return True
        if result.returncode != 1:
            raise BackupError(f"Could not check whether {name} is running: {result.stderr.strip()}")
    return False


@contextmanager
def app_lock(app: str):
    """Prevent backup, restore, and schedule changes for the same app from overlapping."""
    directory = restricted_directory(Path.home() / ".local/state/localbackup")
    path = directory / f"{app}.lock"
    if path.is_symlink():
        raise BackupError(f"Lock path must not be a symbolic link: {path}")
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise BackupError(f"A {app} backup, restore, or schedule change is already in progress") from error
        yield
    finally:
        os.close(descriptor)


def restricted_directory(path: Path) -> Path:
    path = path.expanduser()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)
    return path


def archive_path(directory: Path, prefix: str, suffix: str, now: datetime) -> Path:
    base = f"{prefix}{now:%Y.%m.%d at %H.%M.%S}"
    path = directory / f"{base}{suffix}"
    counter = 2
    while path.exists():
        path = directory / f"{base}-{counter}{suffix}"
        counter += 1
    return path


def iter_archive_files(directory: Path, prefix: str, suffix: str) -> Iterator[tuple[Path, os.stat_result]]:
    """Yield matching regular files with their metadata, skipping symbolic links."""
    for path in directory.glob(f"{prefix}*{suffix}"):
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(metadata.st_mode):
            yield path, metadata


def prune(directory: Path, prefix: str, suffix: str, keep: int) -> None:
    if keep < 1:
        raise BackupError("The retention count must be at least 1")
    archives = sorted(
        iter_archive_files(directory, prefix, suffix), key=lambda item: (-item[1].st_mtime_ns, item[0]),
    )
    for old, _ in archives[keep:]:
        old.unlink(missing_ok=True)


def local_host_name() -> str:
    result = subprocess.run(
        ["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True
    )
    name = result.stdout.strip() if result.returncode == 0 else socket.gethostname().split(".")[0]
    if not name or any(char in name for char in ("/", "\\", "\x00")):
        raise BackupError("The Mac's local host name is invalid")
    return name


def sqlite_snapshot(source: Path, destination: Path) -> None:
    """Copy committed SQLite state, including active WAL transactions."""
    uri = "file:" + quote(str(source), safe="/") + "?mode=ro"
    deadline = time.monotonic() + 20

    def check_deadline(_status: int, _remaining: int, _total: int) -> None:
        if time.monotonic() > deadline:
            raise BackupError(f"Timed out while copying SQLite database: {source}")

    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as original:
        with closing(sqlite3.connect(destination)) as snapshot:
            original.backup(snapshot, pages=128, progress=check_deadline, sleep=0.1)
            if snapshot.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise BackupError(f"SQLite snapshot failed validation: {source}")

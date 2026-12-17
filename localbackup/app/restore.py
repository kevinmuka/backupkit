"""Validate local archives and restore settings with a recoverable old copy."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path, PurePosixPath
import os
import shutil
import stat
from zipfile import ZipFile

from . import progress
from .apps._api import App, Option
from .common import BackupError
from .config import AppConfig


def _safe_name(name: str, root: str) -> tuple[str, ...] | None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or "\x00" in name:
        raise BackupError(f"Archive contains an unsafe path: {name}")
    if path.parts == ("._" + root,):
        return None  # macOS metadata for the archive root
    if not path.parts or path.parts[0] != root:
        raise BackupError(f"Archive has an unexpected root: {name}")
    return path.parts[1:]


def _parent(destination: Path, root: Path) -> None:
    relative = destination.relative_to(root)
    cursor = root
    for part in relative.parts[:-1]:
        cursor /= part
        if cursor.is_symlink():
            raise BackupError(f"Archive tries to write through a symbolic link: {cursor}")
        cursor.mkdir(exist_ok=True)


def extract_zip_tree(source: Path, destination: Path, root: str, *, allow_symlinks: bool = True) -> None:
    destination.mkdir()
    count = 0
    directory_modes = []
    with ZipFile(source) as archive:
        progress.phase("Checking ZIP integrity")
        if archive.testzip() is not None:
            raise BackupError("ZIP integrity check failed")
        members = archive.infolist()
        extraction = progress.phase("Extracting ZIP entries", len(members))
        for index, member in enumerate(members):
            if extraction is not None:
                extraction.completed = index
            relative = _safe_name(member.filename, root)
            if relative is None or not relative:
                continue
            target = destination.joinpath(*relative)
            _parent(target, destination)
            mode = member.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if kind == stat.S_IFLNK and not allow_symlinks:
                raise BackupError(f"Archive contains a symbolic link: {member.filename}")
            if member.is_dir():
                if target.is_symlink():
                    raise BackupError(f"Archive tries to write through a symbolic link: {member.filename}")
                target.mkdir(exist_ok=True)
                if mode & 0o777:
                    directory_modes.append((target, mode & 0o777))
                continue
            if target.exists() or target.is_symlink():
                raise BackupError(f"Duplicate archive entry: {member.filename}")
            if kind == stat.S_IFLNK:
                target.symlink_to(archive.read(member).decode("utf-8"))
            elif kind in (0, stat.S_IFREG):
                with target.open("xb") as output, archive.open(member) as input_file:
                    shutil.copyfileobj(input_file, output)
                if mode & 0o777:
                    target.chmod(mode & 0o777)
                count += 1
            else:
                raise BackupError(f"Unsupported ZIP entry: {member.filename}")
        if extraction is not None:
            extraction.completed = len(members)
    for directory, mode in reversed(directory_modes):
        directory.chmod(mode)
    if count == 0:
        raise BackupError("ZIP contains no files")


def validate_archive_path(path: Path, suffix: str) -> Path:
    """Resolve a user-supplied path and require a regular archive file."""
    path = path.expanduser()
    if path.is_symlink() or not path.is_file() or path.suffix != suffix:
        raise BackupError(f"Expected a regular {suffix} archive: {path}")
    return path


def archive_location(app: App, settings: AppConfig, option: Option) -> tuple[Path, str]:
    sources = app.archive_sources(settings)
    matches = [
        (directory, suffix) for kind, directory, _, suffix in sources
        if kind == option.archive_kind or (option.archive_kind is None and len(sources) == 1)
    ]
    if len(matches) != 1:
        raise BackupError(f"{app.name} {option.flag} must select one archive kind")
    return matches[0]


def archive_argument(app: App, settings: AppConfig, option: Option, value: Path) -> Path:
    path = value.expanduser()
    if path.is_absolute():
        return path
    directory, _ = archive_location(app, settings, option)
    candidate = directory / path
    if ".." in path.parts or not candidate.resolve().is_relative_to(directory.resolve()):
        raise BackupError(f"{option.flag} must stay inside {directory}")
    return candidate


def archives(app: App, config: AppConfig) -> list[dict[str, str]]:
    sources = app.archive_sources(config)
    matches = []
    for kind, directory, prefix, suffix in sources:
        if not directory.is_dir():
            continue
        for path in directory.glob(f"{prefix}*{suffix}"):
            try:
                metadata = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(metadata.st_mode):
                matches.append((metadata, path, kind))
    # Sort before formatting local times, which can repeat when DST ends.
    matches.sort(key=lambda item: (-item[0].st_mtime_ns, item[1]))
    return [
        {"kind": kind, "path": str(path), "modified": datetime.fromtimestamp(metadata.st_mtime).isoformat()}
        for metadata, path, kind in matches
    ]


def replace_tree(target: Path, staged: Path, token: str, *, previous_path: Path | None = None) -> Path | None:
    """Publish a staged directory while keeping a recoverable previous copy."""
    return replace_trees(((target, staged, previous_path),), token)[0]


def replace_trees(
    trees: Iterable[tuple[Path, Path, Path | None]], token: str,
) -> list[Path | None]:
    """Publish staged trees and undo attempted moves if any replacement fails."""
    attempted: list[tuple[Path, Path, Path | None]] = []
    try:
        for target, staged, previous_path in trees:
            old = None
            if target.exists():
                old = previous_path or target.with_name(f"{target.name}.before-localbackup-{token}")
                if old.exists() or old.is_symlink():
                    raise BackupError(f"Previous restore copy already exists: {old}")
            attempted.append((target, staged, old))
            if old is not None:
                os.replace(target, old)
            os.replace(staged, target)
        return [old for _, _, old in attempted]
    except BaseException as error:
        failures = []
        for target, staged, old in reversed(attempted):
            try:
                # An interrupt can arrive after a rename has already taken effect.
                if old is not None and not old.exists():
                    continue
                if not staged.exists() and target.exists():
                    os.replace(target, staged)
                if old is not None:
                    os.replace(old, target)
            except OSError as rollback_error:
                previous = f" (previous copy: {old})" if old is not None else ""
                failures.append(f"{target}{previous}: {rollback_error}")
        if failures:
            cause = str(error) or type(error).__name__
            raise BackupError(f"Restore failed ({cause}). Rollback incomplete: {'; '.join(failures)}") from error
        raise

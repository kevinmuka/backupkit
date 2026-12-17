"""Validate a ZIP archive before extracting one rooted settings tree.

The validator is also available as a standalone command.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import stat
from zipfile import BadZipFile, ZipFile, ZipInfo


@dataclass(frozen=True)
class ZipEntry:
    info: ZipInfo
    path: PurePosixPath
    permissions: int
    link_target: str | None = None


def validated_entries(
    archive: ZipFile, root: str, *, allow_symlinks: bool = True,
    required_files: tuple[str, ...] = (),
) -> list[ZipEntry]:
    """Check ZIP integrity and return entries with paths relative to its root."""
    if archive.testzip() is not None:
        raise ValueError("ZIP integrity check failed")
    entries: dict[PurePosixPath, ZipEntry] = {}
    files = set()
    for info in archive.infolist():
        name = info.orig_filename
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or "\x00" in name:
            raise ValueError(f"Unsafe archive path: {name}")
        if path.parts == ("._" + root,):
            continue  # macOS metadata for the archive root
        if not path.parts or path.parts[0] != root:
            raise ValueError(f"Unexpected archive root: {name}")
        if len(path.parts) == 1:
            if not info.is_dir():
                raise ValueError("Archive root is not a folder")
            continue

        relative = PurePosixPath(*path.parts[1:])
        if relative in entries:
            raise ValueError(f"Duplicate archive entry: {name}")
        mode = info.external_attr >> 16
        kind = stat.S_IFMT(mode)
        link_target = None
        if info.is_dir() and kind in (0, stat.S_IFDIR):
            pass
        elif not info.is_dir() and kind == stat.S_IFLNK:
            if not allow_symlinks:
                raise ValueError(f"Archive contains a symbolic link: {name}")
            try:
                link_target = archive.read(info).decode("utf-8")
            except UnicodeDecodeError as error:
                raise ValueError(f"Invalid symbolic link target: {name}") from error
            if not link_target or "\x00" in link_target:
                raise ValueError(f"Invalid symbolic link target: {name}")
        elif not info.is_dir() and kind in (0, stat.S_IFREG):
            files.add(relative.as_posix())
        else:
            raise ValueError(f"Unsupported ZIP entry: {name}")
        entries[relative] = ZipEntry(info, relative, mode & 0o777, link_target)

    if not files:
        raise ValueError("ZIP contains no files")
    for entry in entries.values():
        for parent in entry.path.parents:
            ancestor = entries.get(parent)
            if ancestor is not None and not ancestor.info.is_dir():
                kind = "symbolic link" if ancestor.link_target is not None else "non-directory entry"
                raise ValueError(f"Archive writes through a {kind}: {ancestor.info.filename}")

    missing = [name for name in required_files if name not in files]
    if missing:
        raise ValueError(f"ZIP is missing required entries: {', '.join(missing)}")
    return list(entries.values())


def validate_zip(
    path: str | Path, root: str, *, allow_symlinks: bool = True,
    required_files: tuple[str, ...] = (),
) -> None:
    """Validate an archive without extracting it."""
    try:
        with ZipFile(path) as archive:
            validated_entries(archive, root, allow_symlinks=allow_symlinks, required_files=required_files)
    except BadZipFile as error:
        raise ValueError(str(error)) from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("root")
    args = parser.parse_args()
    try:
        validate_zip(args.archive, args.root)
    except Exception as error:
        parser.exit(1, "Invalid ZIP archive: {}\n".format(error))


if __name__ == "__main__":
    main()

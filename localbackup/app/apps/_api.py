"""Contract implemented by a single-file localbackup application module."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, TYPE_CHECKING
import argparse
import re

if TYPE_CHECKING:
    from ..config import AppConfig


CORE_COMMANDS = frozenset(("list", "init", "now", "run", "start", "stop", "status", "archives", "restore"))
_RESERVED_FLAGS = {"--help", "--version", "--config", "--json", "--keep", "--output-dir", "--apply"}
_NAME = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*"
_VALUE_TYPES = {"path": Path, "file": Path, "archive": Path, "int": int, "text": str}


@dataclass(frozen=True)
class Option:
    flag: str
    help: str
    kind: str = "path"
    archive_kind: str | None = None

    @property
    def destination(self) -> str:
        return self.flag.removeprefix("--").replace("-", "_")

    def __post_init__(self) -> None:
        if not re.fullmatch("--" + _NAME, self.flag):
            raise ValueError(f"Application options must use a long --name flag: {self.flag}")
        if self.flag in _RESERVED_FLAGS:
            raise ValueError(f"Application option is reserved by localbackup: {self.flag}")
        if self.kind not in (*_VALUE_TYPES, "bool"):
            raise ValueError(f"Unsupported option kind: {self.kind}")
        if self.archive_kind is not None and self.kind != "archive":
            raise ValueError(f"archive_kind requires an archive option: {self.flag}")

    def add_to(self, parser: argparse.ArgumentParser) -> None:
        if self.kind == "bool":
            parser.add_argument(self.flag, action="store_true", help=self.help)
            return
        parser.add_argument(self.flag, type=_VALUE_TYPES[self.kind], help=self.help)


@dataclass(frozen=True)
class Command:
    """An extra command registered for the app that declares it."""

    name: str
    help: str
    run: Callable[[AppConfig, argparse.Namespace], dict[str, object]]
    options: tuple[Option, ...] = ()

    def __post_init__(self) -> None:
        if not re.fullmatch(_NAME, self.name) or self.name in CORE_COMMANDS:
            raise ValueError(f"Invalid or reserved application command name: {self.name}")


@dataclass(frozen=True)
class App:
    name: str
    default_subdir: str
    default_time: str
    example_config: str
    backup: Callable[[AppConfig, argparse.Namespace], list[dict[str, str]]]
    restore: Callable[[AppConfig, argparse.Namespace], dict[str, object]]
    archive_sources: Callable[[AppConfig], tuple[tuple[str, Path, str, str], ...]]
    now_options: tuple[Option, ...] = ()
    restore_options: tuple[Option, ...] = ()
    config_keys: tuple[str, ...] = ()
    parse_config: Callable[[dict[str, object]], dict[str, object]] = field(
        default=lambda table: {}
    )
    conflicting_agents: dict[str, str] = field(default_factory=dict)
    commands: tuple[Command, ...] = ()
    output_dir_help: str = "Archive directory for this run"

    def __post_init__(self) -> None:
        names = [command.name for command in self.commands]
        if len(set(names)) != len(names):
            raise ValueError(f"Duplicate command in {self.name}")
        groups = [("now", self.now_options), ("restore", self.restore_options)]
        groups.extend((command.name, command.options) for command in self.commands)
        for verb, options in groups:
            flags = [option.flag for option in options]
            if len(set(flags)) != len(flags):
                raise ValueError(f"Duplicate option in {verb} {self.name}")

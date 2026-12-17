"""Exercise the localbackup completion with real Tab presses in Zsh."""

import os
from pathlib import Path
import pty
import re
import select
import shlex
import shutil
import signal
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
ZSH = shutil.which("zsh")


def read_until(fd, pattern):
    output = b""
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if match := re.search(pattern, output, re.DOTALL):
            return match.group(1).decode()
        if select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
            output += os.read(fd, 65536)
    raise AssertionError(f"Timed out reading Zsh output: {output[-2000:]!r}")


@unittest.skipUnless(ZSH, "Zsh is required to exercise Tab completion")
class ZshCompletionTests(unittest.TestCase):
    def test_application_flags_are_completed_only_where_the_parser_accepts_them(self):
        with tempfile.TemporaryDirectory(prefix="localbackup-zsh-test-") as temporary:
            root = Path(temporary)
            modules = root / "modules"
            modules.mkdir()
            (modules / "exampleapp.py").write_text('''from dataclasses import replace
from ._api import Command, Option
from .firefox import APP as FIREFOX

def archive_sources(settings):
    return (("seed", settings.output_dir / "seeds", "Seed ", ".snapshot"),)

APP = replace(
    FIREFOX, name="exampleapp", default_subdir="example", archive_sources=archive_sources,
    now_options=(Option("--seed", "Seed archive", "archive", archive_kind="seed"),),
    commands=(Command("inspect-archive", "Inspect a test archive", lambda settings, args: {},
                      options=(Option("--verbose", "Show details", "bool"),)),),
)
''')
            launcher_script = root / "launcher.py"
            launcher_script.write_text(f'''import sys
sys.path.insert(0, {str(ROOT)!r})
from app import apps, cli
apps.__path__.append({str(modules)!r})
raise SystemExit(cli.main())
''')
            launcher = root / "localbackup"
            launcher.write_text(
                f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B {shlex.quote(str(launcher_script))} "$@"\n'
            )
            launcher.chmod(0o700)
            config = root / "config.toml"
            config.write_text(
                f'[storage]\nroot_dir = "{root / "archives"}"\n[firefox]\nsubdir = "profiles"\n'
                '[exampleapp]\nsubdir = "inputs"\n'
            )
            catalog = root / "archives/profiles"
            catalog.mkdir(parents=True)
            (catalog / "Firefox Profile Fixture.zip").touch()
            seed_catalog = root / "archives/inputs/seeds"
            seed_catalog.mkdir(parents=True)
            (seed_catalog / "Seed Fixture.snapshot").touch()
            (seed_catalog / "Seed Ignored.zip").touch()
            setup = root / "setup.zsh"
            setup.write_text("source " + shlex.quote(str(ROOT / "completions/zsh/localbackup.zsh")) + '''
autoload -Uz compinit
compinit -D -i
PROMPT='test> '
RPROMPT=''
bindkey -e
unsetopt beep
zstyle ':completion:*:*:localbackup:*' menu no
_test_report() { print -r -- ''; print -r -- "__START__${BUFFER}__END__"; zle reset-prompt; }
_test_clear() { BUFFER=''; CURSOR=0; }
zle -N _test_report
zle -N _test_clear
bindkey '^X^B' _test_report
bindkey '^X^K' _test_clear
print -r -- '__READY__'
''')
            restore = f"--config {shlex.quote(str(config))} restore firefox"
            now = f"--config {shlex.quote(str(config))} now exampleapp"
            run = f"--config {shlex.quote(str(config))} run exampleapp"
            cases = (
                ("now --j", "now --j"),
                ("now --k", "now --k"),
                ("now --h", "now --help"),
                ("now alf", "now alfred"),
                ("now alfred --k", "now alfred --keep="),
                ("now alfred --out", "now alfred --output-dir="),
                ("run alfred --j", "run alfred --json"),
                ("now all --j", "now all --json"),
                ("now all --ou", "now all --ou"),
                ("start --j", "start --j"),
                ("start alfred --j", "start alfred --json"),
                ("stop --j", "stop --json"),
                ("status --j", "status --json"),
                ("archives --j", "archives --json"),
                ("restore --a", "restore --a"),
                ("restore alfred --a", "restore alfred --apply"),
                ("restore bartender --p", "restore bartender --p"),
                ("inspect-archive --j", "inspect-archive --j"),
                ("inspect-archive exampleapp --j", "inspect-archive exampleapp --json"),
                ("inspect-archive exampleapp --v", "inspect-archive exampleapp --verbose"),
                ("inspect-archive firefox --j", "inspect-archive firefox --j"),
                (f"{restore} --archive Fire", f"{restore} --archive Firefox Profile Fixture.zip"),
                (f"{restore} --archive=Fire", f"{restore} --archive=Firefox Profile Fixture.zip"),
                (f"{now} --seed See", f"{now} --seed Seed Fixture.snapshot"),
                (f"{run} --seed=See", f"{run} --seed=Seed Fixture.snapshot"),
            )
            pid, fd = pty.fork()
            if pid == 0:
                environment = dict(os.environ, HOME=temporary, TERM="xterm-256color",
                                   LOCALBACKUP_COMPLETION_LAUNCHER=str(launcher), PYTHONDONTWRITEBYTECODE="1")
                os.execve(ZSH, [ZSH, "-f"], environment)
            try:
                os.write(fd, (f"source {shlex.quote(str(setup))}\r").encode())
                read_until(fd, rb"(__READY__)\r?\n")
                for text, expected in cases:
                    with self.subTest(text=text):
                        os.write(fd, b"\x18\x0blocalbackup " + text.encode() + b"\t\x18\x02")
                        result = read_until(fd, rb"__START__(.*?)__END__").rstrip().replace("\\ ", " ")
                        self.assertEqual(result, f"localbackup {expected}")
            finally:
                # Close the terminal before waiting for Zsh to leave its completion widget.
                os.close(fd)
                try:
                    os.kill(pid, signal.SIGHUP)
                except ProcessLookupError:
                    pass
                deadline = time.monotonic() + 2
                while os.waitpid(pid, os.WNOHANG)[0] == 0:
                    if time.monotonic() >= deadline:
                        os.kill(pid, signal.SIGKILL)
                        os.waitpid(pid, 0)
                        break
                    time.sleep(0.01)

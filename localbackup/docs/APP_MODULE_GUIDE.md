# Writing an application module

**Documented localbackup version: `0.1.0`.**

This guide builds a complete `exampleapp` module. It covers discovery,
configuration, manual and scheduled backups, archive listing, restore,
completion, tests, and deployment. Replace the example paths and process name
with facts verified for the real application. A module cannot infer every
setting an application uses: first decide what “complete” means for that app.
Read the [contributor instructions](../AGENTS.md) for development conventions
and the [user manual](../README.md) for the current CLI. See the
[technical changelog](CHANGELOG.md) for the history of the contract.

## 1. Inventory the application

Locate its configuration, databases, exported settings, and any additional
state needed on a new Mac. Check whether the app offers a native export, whether
it must be quit before copying files, and whether SQLite databases may be open.
Identify data that cannot be restored from files alone, such as Keychain items,
licenses, macOS permissions, or server-side accounts. Record the app versions
for which the backup and restore were tested. Keep cache and temporary files
out of the archive unless they are actually needed for recovery.

The example below assumes all recoverable settings are regular files beneath
`~/Library/Application Support/ExampleApp/`, and requires the app to be closed
during backup. **That assumption is app-specific.** For live SQLite data,
use `sqlite_snapshot` from `app.common` to capture committed data,
including WAL transactions, instead of copying the database file directly.
For a native export, capture and validate that export instead. Do not use the
example unchanged for an app with either of those requirements.

## 2. Add one module

Create `app/apps/exampleapp.py` with the following content. The
filename and `APP.name` must match. Public `.py` files in `apps/` are discovered
automatically; helper modules should start with `_`.

```python
"""Back up ExampleApp's file-based settings."""

from datetime import datetime
import os
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from ..archive import validate_zip
from ..common import BackupError, archive_path, process_running, prune, restricted_directory
from ..restore import extract_zip_tree, replace_tree, validate_archive_path
from ._api import App, Option


ROOT = "ExampleApp Backup"
PREFIX = "ExampleApp Settings "
DEFAULT_SOURCE = Path("Library/Application Support/ExampleApp")


def _source(settings, override=None):
    source = override or settings.options.get("source") or Path.home() / DEFAULT_SOURCE
    return source.expanduser()


def backup(settings, args):
    source = _source(settings, args.source)
    if process_running("ExampleApp"):
        raise BackupError("Quit ExampleApp before backing up")
    if not source.is_dir() or source.is_symlink():
        raise BackupError(f"ExampleApp settings folder is unavailable: {source}")
    entries = list(source.rglob("*"))
    if not any(path.is_file() for path in entries):
        raise BackupError("ExampleApp settings folder contains no files")
    if any(path.is_symlink() or not (path.is_dir() or path.is_file()) for path in entries):
        raise BackupError("ExampleApp settings contain a link or special file")

    keep = settings.keep if args.keep is None else args.keep
    if keep < 1:
        raise BackupError("The retention count must be at least 1")
    destination = (args.output_dir or settings.output_dir).expanduser()
    if destination.is_symlink() or destination.resolve().is_relative_to(source.resolve()):
        raise BackupError("ExampleApp archives must be stored outside the settings folder")
    directory = restricted_directory(destination)
    output = archive_path(directory, PREFIX, ".zip", datetime.now())
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".exampleapp-", delete=False) as stream:
        pending = Path(stream.name)
    try:
        pending.chmod(0o600)
        with ZipFile(pending, "w", ZIP_DEFLATED) as archive:
            archive.writestr(ROOT + "/", b"")
            archive.writestr(
                ROOT + "/README.txt",
                "ExampleApp settings backup. Quit ExampleApp before restoring. "
                "The Settings folder belongs at ~/Library/Application Support/ExampleApp/.\n",
            )
            archive.write(source, ROOT + "/Settings/")
            for path in entries:
                archive.write(path, ROOT + "/Settings/" + path.relative_to(source).as_posix())
        validate_zip(pending, ROOT, allow_symlinks=False)
        if process_running("ExampleApp"):
            raise BackupError("ExampleApp was opened during backup")
        os.replace(pending, output)
    finally:
        pending.unlink(missing_ok=True)
    prune(directory, PREFIX, ".zip", keep)
    return [{"kind": "settings", "path": str(output)}]


def restore(settings, args):
    if args.archive is None:
        raise BackupError("Select --archive for ExampleApp")
    source = validate_archive_path(args.archive, ".zip")
    target = _source(settings)
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise BackupError(f"Unsafe ExampleApp destination: {target}")
    plan = {
        "app": "exampleapp", "apply": args.apply,
        "archive": str(source), "destination": str(target),
    }
    if args.apply:
        if process_running("ExampleApp"):
            raise BackupError("Quit ExampleApp before restoring")
        target.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix="localbackup-exampleapp-",
        dir=target.parent if args.apply else None,
    ) as temporary:
        extracted = Path(temporary) / "extract"
        extract_zip_tree(source, extracted, ROOT, allow_symlinks=False)
        staged = extracted / "Settings"
        if not staged.is_dir() or not any(path.is_file() for path in staged.rglob("*")):
            raise BackupError("ExampleApp archive is missing its settings")
        if not args.apply:
            return plan

        previous = replace_tree(target, staged, datetime.now().strftime("%Y%m%d-%H%M%S"))
        if previous is not None:
            plan["previous_copy"] = str(previous)
        return plan


def archive_sources(settings):
    return (("settings", settings.output_dir, PREFIX, ".zip"),)


def parse_config(table):
    from ..config import path_setting

    if "source" not in table:
        return {}
    return {"source": path_setting(table["source"], "exampleapp.source")}


APP = App(
    name="exampleapp",
    default_subdir="apps/customization/exampleapp",
    default_time="03:30",
    example_config='''[exampleapp]
subdir = "apps/customization/exampleapp"
keep = 12
# source = "~/Library/Application Support/ExampleApp"

[exampleapp.schedule]
frequency = "weekly"
weekday = "monday"
time = "03:30"''',
    backup=backup,
    restore=restore,
    archive_sources=archive_sources,
    now_options=(Option("--source", "ExampleApp settings folder", "path"),),
    restore_options=(Option("--archive", "ExampleApp settings ZIP", "archive"),),
    config_keys=("source",),
    parse_config=parse_config,
)
```

The CLI passes `args.output_dir` and `args.keep` to backup callbacks. Unset
value options are `None`, and unset boolean options are `False`, including
during `start`. Restore callbacks receive `args.apply` and the module's
`restore_options`. A `backup` callback returns archive
records; a `restore` callback returns a plan or result dictionary. The app
module owns source selection, archive validation, restore safety, and any
app-specific configuration. `archive_sources` gives `localbackup archives`
the kind, directory, filename prefix, and extension to list. It also lets the
configuration parser detect archive-directory collisions between apps.
Keep app-specific paths, process names, archive layout and restore policy in
the app module. Use shared primitives such as `process_running`,
`validate_archive_path`, `extract_zip_tree` and `replace_tree` where they fit.

`validate_zip` and `extract_zip_tree` check the same ZIP structure. Use the same
`allow_symlinks` setting at backup and restore, and check app-specific contents
separately. Extraction preserves Unix permission bits stored in the entries.
If the app needs other macOS metadata, verify it in an actual round trip.

### Custom flags and TOML settings

The example's `now_options` adds `--source PATH`. The CLI parses it as a
`Path`, exposes it as `args.source` to `backup(settings, args)`, and offers a
folder in Zsh completion. The module uses it for that one backup, falling back
to `settings.options["source"]` from TOML and then `DEFAULT_SOURCE`. The
example's `restore_options` adds `--archive PATH`; `restore(settings, args)`
reads `args.archive`. A hyphenated name such as `--include-logs` becomes
`args.include_logs`.

Set `output_dir_help` if the shared `--output-dir` option needs an
app-specific description. The CLI help and Zsh completion use the same text.

Add more value flags to the relevant descriptor tuple, for example:

```python
now_options=(
    Option("--source", "Settings folder", "path"),
    Option("--manifest", "File manifest", "file"),
    Option("--limit", "Maximum files", "int"),
    Option("--profile", "Profile name", "text"),
    Option("--include-logs", "Include diagnostic logs", "bool"),
)
```

`path` accepts a directory path, `file` any file path, `archive` a path with
archive completion, `int` an integer, and `text` a string. For an `archive`
option on `now`, `run`, `restore`, or an extra command, the CLI resolves
relative names inside the directory returned by `archive_sources`. That
directory comes from the active TOML, even with a one-run `--output-dir`
override. Zsh uses the configured archive source's extension and the
active TOML to suggest files, newest modification time first. The archive
listing also applies the filename prefix. For modules with one source, the CLI
uses it automatically. For modules with multiple sources, set `archive_kind`
on each archive option
to the corresponding kind returned by `archive_sources`, for example
`Option("--profile-archive", "Profile ZIP", "archive", archive_kind="profile")`.
The callback receives a `Path` and can validate it as usual. Absolute paths
and paths starting with a tilde are also accepted.

`bool` is a switch:
present means `True`, absent means `False`, and it takes no value. The parser
does **not** validate file existence, archive contents, numeric ranges, or
business rules; the module must do that before making changes. For example,
`--archive` still needs the explicit file and ZIP checks in the restore
callback. Use long flags beginning with `--`. Value options take one value;
boolean switches take none. The current interface does not provide required,
repeated, mutually exclusive, or
choice-constrained declarations. Validate such relationships in the callback,
or extend `Option` and its completion handling deliberately if a real app
needs them.

For persistent scheduled settings, declare the corresponding TOML key in
`config_keys`, validate it in `parse_config`, and read the returned value from
`settings.options`. The example implements this for `source`. A boolean
setting could be written like this:

```python
def parse_config(table):
    from ..config import path_setting

    options = {}
    if "source" in table:
        options["source"] = path_setting(table["source"], "exampleapp.source")
    include_logs = table.get("include_logs", False)
    if not isinstance(include_logs, bool):
        raise BackupError("exampleapp.include_logs must be true or false")
    options["include_logs"] = include_logs
    return options

# In APP:
config_keys=("source", "include_logs"),

# In backup(settings, args):
include_logs = args.include_logs or settings.options["include_logs"]
```

Add `# include_logs = false` to `APP.example_config` when you add the key.
Use a distinct name or an explicit precedence rule if the user must be able
to override a TOML `true` with `false` for a one-off run: a positive boolean
switch alone cannot express that. Update tests for both TOML and CLI values.

`now` and its `run` alias accept `now_options`. `restore` accepts
`restore_options`. `start` runs one immediate backup **using TOML settings**
and then enables the schedule; it does not accept app-specific one-off flags.
Scheduled runs call `now APP` without extra flags, so a setting needed for
unattended backups must have a default or live in TOML. `stop`, `status`, and
`archives` currently accept only their common flags. An app with an existing
automatic backup agent can set
`conflicting_agents={"old_agent_loaded": "its.launchd.label"}` on `APP`;
`start` then refuses to create a second schedule while that label is loaded,
and `status` includes the named flag. These behaviors work without editing
the CLI or completion for each new app.

Before removing or renaming an app module, run `localbackup stop APP` while
the old name is still discoverable. An installed LaunchAgent survives removal
of the Python module and would otherwise keep attempting a command that no
longer exists. Preserve or deliberately migrate its archives and TOML section;
the configuration parser rejects unknown app sections after removal.

### Extra commands

Put additional operations in `APP.commands`. Import `Command` from `._api`
and use the same `Option` descriptors as backup and restore.

```python
from ._api import Command


def inspect_archive(settings, args):
    if args.archive is None:
        raise BackupError("Select --archive")
    validate_zip(args.archive, ROOT, allow_symlinks=False)
    with ZipFile(args.archive) as archive:
        return {"archive": str(args.archive), "entries": len(archive.infolist())}


# In APP:
commands=(
    Command(
        "inspect-archive", "Inspect an ExampleApp archive", inspect_archive,
        options=(Option("--archive", "Settings ZIP", "archive"),),
    ),
),
```

Invoke it with `localbackup inspect-archive exampleapp --archive "ExampleApp Settings.zip"`.
The command, supported apps, and flags are discovered by the CLI and Zsh.
Choose lowercase words separated by hyphens. Core verb names and core flags
(`--help`, `--version`, `--config`, `--json`, `--keep`, `--output-dir`,
`--apply`) are reserved. Each app may declare a verb once. Several apps can
declare the same verb with their own callbacks and flags.

The CLI supplies the app's settings, resolves archive options as it does for
`restore`, and holds the app lock during dispatch. The callback returns a
JSON serializable dictionary with string keys. Convert values such as `Path`
objects to strings and use finite numbers. The CLI prints its fields in
the terminal and wraps them in `{"ok": true, "app": "exampleapp", "result": {...}}`
with `--json`. An unserializable result produces a JSON error and exit status 1.
Raise `BackupError` on an expected failure. A command that
changes user data should require an explicit opt-in flag and validate its
inputs before writing. Completion reads only the command declaration and
never runs its callback.

## 3. Configure and exercise it

The module is discovered as soon as it is in the `apps/` package used by the
launcher. `localbackup init` includes `APP.example_config` in a newly created
TOML file. An existing TOML need not gain an `[exampleapp]` section unless you
want to change its defaults; the shared `storage.root_dir` still applies.
Check that an existing config has no stale or misspelled app sections, because
unknown settings are rejected.

```sh
localbackup list
localbackup now exampleapp --help
localbackup restore exampleapp --help
localbackup --completion-spec
localbackup --config /absolute/path/test-config.toml now exampleapp --json
localbackup --config /absolute/path/test-config.toml archives exampleapp --json
localbackup --config /absolute/path/test-config.toml restore exampleapp \
  --archive "ExampleApp Settings YYYY.MM.DD at HH.MM.SS.zip" --json
```

Use the archive name returned by the preceding listing in the restore
example. Use a disposable home and app data for the first backup and restore.
Inspect the ZIP root, README, file list, CRC, and permissions. Compare restored files
with the source. Verify that the preview leaves the destination untouched,
that `--apply` keeps the previous settings, and that failures leave a usable
previous copy. Test missing, empty, unreadable, symlinked, and malformed input;
test while the app is running. The repository's `tests/` contains
an isolated additional-app registration test and examples of synthetic app data.
Run:

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py'
zsh -n completions/zsh/_localbackup
zsh -n completions/zsh/localbackup.zsh
git diff --check
```

For the example module, a focused test can exercise the actual archive and
restore callbacks without touching the user's app data. Put a test like this
under `tests/` and run it with the command above:

```python
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.apps import exampleapp
from app.config import AppConfig, Schedule


class ExampleAppTests(TestCase):
    def test_backup_preview_and_restore(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / exampleapp.DEFAULT_SOURCE
            source.mkdir(parents=True)
            (source / "settings.json").write_text('{"theme":"old"}')
            settings = AppConfig(
                root / "archives", 2, Schedule("weekly", "03:30", "monday")
            )
            with (
                patch.object(Path, "home", return_value=root),
                patch.object(exampleapp, "process_running", return_value=False),
            ):
                archive = Path(exampleapp.backup(
                    settings, Namespace(source=None, output_dir=None, keep=None)
                )[0]["path"])
                (source / "settings.json").write_text('{"theme":"new"}')
                args = Namespace(archive=archive, apply=False)
                preview = exampleapp.restore(settings, args)
                self.assertFalse(preview["apply"])
                self.assertEqual((source / "settings.json").read_text(), '{"theme":"new"}')
                args.apply = True
                result = exampleapp.restore(settings, args)
                self.assertEqual((source / "settings.json").read_text(), '{"theme":"old"}')
                self.assertEqual(
                    (Path(result["previous_copy"]) / "settings.json").read_text(),
                    '{"theme":"new"}',
                )
```

The process check is mocked only for synthetic data. For a real app, confirm
that the check detects a running process and fails safely if macOS cannot
report process state. Add cases for damaged ZIPs, missing sources, symlinks,
wrong app versions, interruption, retention, output paths inside the source
(including a quoted tilde), and any database or native-export logic specific
to the app. A process check before and after the copy reduces the risk of
inconsistent settings but does not establish a snapshot of a running app.

Once its archive and restore have been verified, `localbackup start exampleapp`
performs one backup and installs its weekly LaunchAgent from the TOML schedule.
`status exampleapp` reports the agent; `now exampleapp` makes an extra backup
without changing the schedule; `stop exampleapp` removes the agent but keeps
archives. `stop` requires an app name or explicit `all`. `now all` and
`start all` include the new module automatically. Review its source and
defaults before using those aggregate commands. `restore`
requires explicit `--apply` to replace files. Scheduled runs use the launcher
and Python interpreter recorded by the LaunchAgent; after moving the checkout
or interpreter, run `start exampleapp` again to update it.

Zsh completion discovers the module through the launcher's read-only
`--completion-spec` path. App and flag discovery does not read TOML. Completing
a restore archive reads the active TOML and lists matching files in the
directory for that flag, newest first. Verify both the default and a test
configuration passed with `--config`, especially for modules with multiple
archive sources. Install the launcher, package, and completion together.
The installed launcher discovers modules from the checkout it resolves into.

Finally, inspect macbackup's separate source-selection and plain/private
classification for the new archive path before transferring it to cloud
storage. Adding a localbackup module does not update macbackup policy, make a
cloud copy, or prove that the app can be restored on another Mac. Perform a
manual restore rehearsal before relying on the archive.

## 4. Review and maintenance contract

For a new app, review these properties before calling the module complete:

| Area | Required evidence |
| --- | --- |
| Coverage | The module and README identify every included source and significant excluded state; missing required sources fail rather than producing an empty archive. |
| Consistency | Live databases use a snapshot or supported export; a copied database is reopened and checked from the archive. |
| Publication | The archive is built in a temporary file, validated, then published in the destination; failed work removes temporary files and does not prune older good archives. |
| Paths | Sources and restore targets reject unexpected links, special files, traversal, and archive entries outside the intended root. |
| Recovery | Preview validates without replacing app data; apply checks the app state, preserves the previous settings, and has an interruption or rollback story. |
| Automation | Manual backup leaves the schedule alone; `start` uses persistent settings and the correct launcher, and `stop` keeps archives. |
| Verification | Synthetic tests cover contents, restore preview/apply, failures, and option isolation; a real restore rehearsal is recorded separately. |

The CLI holds a per-app lock around backup and restore callbacks, including the
backup performed by `start`. Calling a callback directly in tests bypasses
that lock. A module should not perform app I/O during import: discovery is used
by `list`, help, TOML parsing, and Tab completion. Keep archive names, output
paths, restore behavior, and `--json` fields stable for existing users, or
document a deliberate compatibility break and its migration. Update this guide
when the module contract changes; update the app's coverage and restore
instructions when its source layout changes. Treat a passing synthetic suite
as evidence for the code path tested, not as proof of a live app or cloud copy.

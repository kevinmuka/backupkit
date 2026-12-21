# localbackup

**Documented localbackup version: `0.1.0`.**
Check the installed version with `localbackup --version`.

`localbackup` creates local, app-specific archives, restores them, and manages
optional user LaunchAgents. It does not contact a cloud service. Run
`macbackup` separately after the archives are ready.

The launcher is [`bin/localbackup`](bin/localbackup). Application modules live
in `app/apps/`; shared archive validation, configuration, restore,
scheduling, and CLI modules stay at the package root. The built-in applications
are `alfred`, `bartender`, and `firefox`. The command discovers application modules by
filename instead of maintaining an app-name list in the shared code.

This is the current user manual. For development, see the
[contributor instructions](AGENTS.md), [application module guide](docs/APP_MODULE_GUIDE.md),
[technical changelog](docs/CHANGELOG.md), and [open work](docs/TODO.md).

## Requirements and installation

`localbackup` runs on macOS with Python 3.11 or later and uses only the Python
standard library. The built-in modules also use macOS `ditto`, `defaults`,
`pgrep`, `scutil`, and `launchctl`; Bartender backup requires Bartender 7 and
its local settings database.

From the `localbackup/` directory in a permanent BackupKit checkout:

```sh
python3 --version
./bin/localbackup list
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/bin/localbackup" "$HOME/.local/bin/localbackup"
"$HOME/.local/bin/localbackup" list
```

Add `~/.local/bin` to `PATH` to run `localbackup` by name. The launcher
resolves its symlink to load `app/` from the checkout. Keep that checkout in
place while using the symlink. You can also run the launcher by absolute path
from any directory. The configuration remains at
`~/.config/localbackup/config.toml`, or at the path passed with `--config`.

For Zsh completion, source `completions/zsh/localbackup.zsh` from its absolute
path in `~/.zshrc` before `compinit`. It can also be sourced in an existing
interactive shell.

For a [dotfiles](https://github.com/kevinmuka/dotfiles) installation that uses
BackupKit, the integration exposes the command at
`~/.config/scripts/localbackup` and loads completion from the pinned checkout.
Preserve this stable path for existing dotfiles LaunchAgents and Alfred
workflows. Initialize the `tools/backupkit` submodule recursively when migrating
that installation, and check where the installed launcher resolves before
using it. See the [suite changelog](../CHANGELOG.md) for the migration history.

A LaunchAgent records the absolute path of the launcher used to start the
schedule and the absolute Python interpreter path. Use a permanent path for
both. If either path moves, verify manual backup from the new launcher before
running `start APP` again to update the schedule.

Installing files or creating a TOML config does not start automatic backups.
Use `now APP` for a first manual backup and inspect its archive before using
`start APP` to enable a schedule.

```sh
localbackup list
localbackup now alfred
localbackup now bartender
localbackup now all
localbackup start all
localbackup status
localbackup stop all
localbackup archives alfred
```

All built-in commands and archive README files are in English. `run` remains
an alias for `now`. The terminal uses the macbackup palette for results,
warnings, errors, and paths. Slow operations show the current phase and its
elapsed time on stderr. ZIP extraction shows how many entries are complete
and estimates time remaining from the observed rate. Phases such as
compression use a moving activity bar with elapsed time. In an `all` command,
the progress label also shows the current app and the total number of apps.

Progress animation requires a terminal on stderr. Redirected reports have
plain text, and `NO_COLOR=1` disables colors in a terminal. Use `--json` for
scripts and Alfred. It prints just the JSON response on stdout and disables
the progress display, even in an interactive terminal.

Place global `--config` before the command. For commands requiring an app,
put `--json` and app-specific flags after the app name; `list` and `init`
accept `--json` directly, and `status` and `archives` allow omitting the app.
Run `localbackup now alfred --help` or the corresponding app help to
see only valid flags. A successful operation exits with status 0, an operation
failure with 1, an invalid command line with 2, and an interruption with 130.
For multi-app operations, JSON contains `ok`, `results`, and `errors`. `list`
and `init` have their own small JSON shapes. Invalid command lines are
reported as argument parser messages. Automation should check the exit status
and inspect `errors` even when `results` contains completed operations.

```sh
localbackup now alfred --json
localbackup now bartender --json
```

The customized Alfred Backup Preferences workflow can act as a UI for this
CLI. Run the versioned [installer](integrations/alfred/install_alfred_workflow.py)
against its installed workflow folder. The installer saves a complete copy in
a temporary folder. On the first conversion, it installs the
[bridge](integrations/alfred/alfred_workflow_bridge.py)
and replaces the workflow's backup, restore, schedule, stop, and status scripts
with CLI calls. The converted workflow uses its own keyword and restore
confirmation settings. Archive locations, retention, and schedules come from
`~/.config/localbackup/config.toml`. For a standalone installation, also expose
`bin/localbackup` through the bridge's stable path
`~/.config/scripts/localbackup`. If that path is absent, create a symlink:

```sh
mkdir -p "$HOME/.config/scripts"
ln -s "$PWD/bin/localbackup" "$HOME/.config/scripts/localbackup"
```

Run the installer from `localbackup/` in the BackupKit checkout.

```sh
python3 integrations/alfred/install_alfred_workflow.py \
  --workflow "$HOME/Library/Application Support/Alfred/Alfred.alfredpreferences/workflows/user.workflow.YOUR_ID"
```

On an already converted workflow, the installer keeps the workflow graph and
preferences and replaces the installed `localbackup_bridge.py` with the
versioned file. The saved workflow copy contains the previous bridge. If you
customized the bridge itself, for example to call Notificator, preserve or
reapply that customization before using the refreshed bridge.

The installed bridge calls `~/.config/scripts/localbackup`. If an upgrade
changes only the CLI behind that launcher, the existing bridge can keep
using it without an installer refresh. Alfred runs the bridge with the macOS
`/usr/bin/python3`; the bridge selects a Python 3.11 or later interpreter for
the CLI. The installer does not start a LaunchAgent.

## Alfred

`localbackup now alfred` creates two separate archives:

- `~/.backups/apps/customization/alfred/preferences/Alfred Backup ... .zip`
- `~/.backups/apps/customization/alfred/workflow-data/Alfred Workflow Data ... .zip`

The preferences ZIP keeps the `Alfred.alfredpreferences` root and executable
file permissions. Older TGZ files are left untouched on disk but are not
listed or accepted by `localbackup restore`. The integrated workflow's
restore list also shows only preferences ZIPs. The
Workflow Data ZIP contains its own English README with a manual restore
procedure. Active SQLite
databases within Workflow Data are copied through SQLite's backup API. The
archives are verified before they are published, and 12 ZIP versions of
each type are kept by default. The two files are published separately; if
the backup fails during publication, inspect both archive directories to see
what completed before retrying.

Alfred must use its local preferences folder for the default source to be
correct. If preferences live elsewhere, pass `--preferences-source PATH` or
set `alfred.preferences_source` in TOML. The Workflow Data source remains
`~/Library/Application Support/Alfred/Workflow Data/`; both source folders
must exist and cannot be symbolic links. There is no Workflow Data source
override at present. `localbackup restore alfred` can restore preferences,
Workflow Data, or both. The Alfred workflow presents preferences ZIPs only;
use the CLI to restore Workflow Data. When restoring preferences through Alfred,
the bridge validates the ZIP with `localbackup`, quits Alfred and Alfred
Preferences, and calls `localbackup restore alfred --preferences ... --apply`.
It preserves the currently installed custom workflow across that restore so
an older archive cannot bring back its independent backup scripts. The
previous full preferences folder is retained beside the restored folder by
`localbackup`. A direct CLI restore does not preserve this workflow.

## Bartender

`localbackup now bartender` creates a ZIP in
`~/.backups/apps/customization/bartender/`. It contains a `defaults export` of
the Bartender preferences domain, a consistent snapshot of its group-container
SQLite database, and an English README with restore instructions. The archive
is a file-level fallback for Bartender 7. Bartender 7.1.0 and later provide a
native configuration export in Advanced settings, which is preferable for a
supported transfer between Macs. Bartender documents the export in its
[7.1.0 release notes](https://www.macbartender.com/Bartender7/release_notes/).

The app bundle, license, macOS permissions, caches, and Keychain items are not
part of this archive. Restoring may require the same Bartender version and new
permission grants. The built-in module currently checks for the app bundle at
`/Applications/Bartender 7.app` and reads its group-container database; it has
no CLI override for a different app-bundle location.

## Firefox

On macOS, Firefox normally keeps profile data in
`~/Library/Application Support/Firefox/Profiles/`. Open `about:profiles` and
look at **Root Directory** to find a particular profile. See
[Mozilla's profile guide](https://support.mozilla.org/en-US/kb/profiles-where-firefox-stores-user-data).

Set the profiles you want in `~/.config/localbackup/config.toml`. Use the names
shown in `about:profiles`:

```toml
[firefox]
profiles = ["Personal", "Work"]
```

Set `profiles = "all"` explicitly to back up the whole Firefox data directory,
including profile registration and group data. With no selection, the backup
command asks you to configure one. Quit Firefox completely before running
`localbackup now firefox`. Cookies and site storage, extensions and their
settings, bookmarks, history, session data, and locally saved logins are stored
in the profiles. Disk cache under `~/Library/Caches/Firefox`, crash reports,
telemetry queues, and profile locks are excluded. The module refuses a backup
if Firefox registers a profile outside its standard data directory.

The default destination is `~/.backups/apps/customization/firefox/`. List saved
archives with `localbackup archives firefox`, or press Tab after `--archive`.
Use an existing filename from that list. Full backups begin with
`Firefox Profile All`. Selected-profile backups begin with
`Firefox Profile Selected` followed by a selection identifier.

```sh
localbackup restore firefox --archive "Firefox Profile All YYYY.MM.DD at HH.MM.SS.zip"
```

The preview validates the ZIP without replacing the profiles. To apply, quit
Firefox and repeat with `--apply`. A full archive replaces the Firefox data
directory and keeps the previous one beside it. A selected-profile archive
replaces only the existing profiles with matching names and saves their
previous contents next to the Firefox data directory. On a new Mac, create
profiles with those names first. Retention is counted separately for full
backups and each profile selection. Scheduled runs report an error if Firefox
is open. The default schedule is Monday at 03:30 and requires an explicit
`localbackup start firefox`.

The ZIP is readable locally by its owner and is not encrypted at rest. It can
contain active sessions and saved logins. Before transferring it with
`macbackup`, add the Firefox archive directory to that tool's
`private-paths.txt`. Verify classification again if you change the destination.

## Configuration and automatic backups

The configuration is `~/.config/localbackup/config.toml`. Run
`localbackup init` to create it when it does not exist. An alternate file can
be selected with `localbackup --config /absolute/path/config.toml COMMAND`.
`init` does not overwrite an existing file. If no config exists, commands use
the modules' defaults; use `init` when you want an editable starting point.

```toml
[storage]
root_dir = "~/.backups"

[alfred]
subdir = "apps/customization/alfred/preferences"
keep = 12

[alfred.schedule]
frequency = "weekly"
weekday = "monday"
time = "03:00"

[bartender]
subdir = "apps/customization/bartender"
keep = 12

[bartender.schedule]
frequency = "weekly"
weekday = "monday"
time = "03:15"
```

`storage.root_dir` is the single absolute base directory (or a path beginning
with `~`). Each app's `subdir` must be relative to that base; changing the
root moves all app destinations together. Alfred's Workflow Data ZIP goes
beside its preferences folder, under
`apps/customization/alfred/workflow-data`. The example retains the existing
archive locations. Changing this root does not update
macbackup's separate path policy; confirm that the new root is selected and
classified as intended before a cloud transfer. `--output-dir` overrides
one run for a single app. Alfred writes its preferences ZIP to the specified
directory and its Workflow Data ZIP to the `workflow-data` sibling directory.
The TOML and automatic schedule remain in effect for subsequent runs.

An app module may declare additional TOML keys. Put them in that app's table,
not in `[storage]`; the module validates them. Existing config files do not
need a new app table when its defaults are suitable. `localbackup init`
generates examples for all currently discovered modules, but it does not
merge new sections into an existing config.

`frequency` accepts `daily`, `weekly`, or `off`; the weekday applies only to
weekly schedules. The clock uses local time in 24-hour `HH:MM` form.
`alfred.preferences_source` is optional when Alfred uses its default local
preferences location. Unknown settings and invalid values fail before any
backup or schedule change.

`localbackup start APP` checks the schedule and any existing LaunchAgent plist
before it creates a backup, then installs or updates that app's user agent.
It refuses to start when `frequency = "off"` or a declared conflicting agent
is loaded. Use `all` to start every discovered app. A later configuration
change needs another `start` to update the loaded agent. To disable a loaded
agent, run `stop APP`. Setting `frequency` to `off` only changes the
configuration. `localbackup now APP` creates one backup without changing the
schedule. `localbackup stop APP` unloads and
removes the app's localbackup LaunchAgent and keeps its archives. `stop`
requires an app name or the explicit target `all`. A bare `status` or
`archives` shows results for all apps. `status` reports
whether the agent is loaded, whether its file is installed, and whether it
matches the current TOML settings. `matches_config` compares the installed
plist with the expected configuration, accepting equivalent launcher symlinks.
An invalid plist has no configuration match; `start` and `stop` refuse to
replace or remove invalid or foreign plists. A loaded calendar agent normally
waits between runs; this does not mean a backup process is active.

If a schedule update fails, `start` tries to restore the previous plist and
reload the agent if it was active. When rollback fails and a separate copy of
the previous plist is retained, the error gives its path. Backups, restores,
and schedule changes share a lock per app. If `stop` reports that an operation
is already in progress, retry after that operation finishes.

`now all`, `start all`, `stop all`, `status all`, and `archives all` process
apps individually. They are **not atomic**: one app may succeed while another
fails. Inspect every entry in `results` and `errors` in JSON output; any error
causes a nonzero exit. `start all` can leave earlier apps scheduled if a later
app fails. On `Ctrl-C`, the report keeps the results and errors already collected,
identifies the interrupted app, and skips the remaining apps. `run` is an alias
of `now`. `stop` can run with an invalid TOML file. Other app operations load
and validate the whole config first.

An unconverted Backup Preferences workflow can still have its old LaunchAgent.
`localbackup start alfred` refuses to enable a second schedule while that
agent is loaded. Stop and remove the old schedule before using the converted
workflow's `backup start`; the converted workflow does not create its own
agent. Its `backup now`, `backup stop`, and `backup status` commands delegate
to `localbackup` and use the same TOML as the terminal command.

Each scheduled agent uses the Python interpreter that installed it. If that
interpreter is removed or moved, run `localbackup start APP` again. Agent
output goes to `~/Library/Logs/localbackup/`. The agent runs in the user's
GUI launchd domain; it is not a system-wide daemon. No schedule is enabled by
installing the code or writing the TOML file. Stop an app's schedule **before
removing its module**: discovery controls which app names `stop` accepts, but
removing a module does not remove a LaunchAgent already installed for it.

## Restore

`localbackup archives APP` lists files matching the app's configured archive
directories, filename prefixes, and extensions. Each app's list is ordered by
file modification time, newest first. Listing and retention skip symbolic
links and use the same ordering. Alfred's Restore menu uses the same
order for preference ZIPs. To preview a restore, replace the example filenames
below with the names from your archive list or select them with Tab. The
preview validates the archives and shows the destination.

```sh
localbackup restore alfred \
  --preferences "Alfred Backup.zip" \
  --workflow-data "Alfred Workflow Data.zip"
localbackup restore bartender --archive "Bartender 7 Settings.zip"
```

After reviewing the preview, quit the app and repeat the command with
`--apply` to replace its settings. Alfred Preferences and Workflow Data can
be restored separately or together. Supply a name or path after each flag
you use. A relative path starts in the configured directory for that archive
type. With the default config,
Alfred preferences start in `~/.backups/apps/customization/alfred/preferences/`,
Workflow Data starts in its sibling `workflow-data/`, and Bartender starts in
`~/.backups/apps/customization/bartender/`. Use an absolute or tilde-prefixed
path for a ZIP elsewhere, such as an archive downloaded from another Mac.

Alfred restore validates archive paths and contents, stages the replacement,
and keeps the previous settings beside the restored folders with a
`.before-localbackup-<timestamp>` suffix. The configured
`alfred.preferences_source`, if set, is also the preferences restore target.
Bartender restore validates the preferences and SQLite database; before
applying them, it saves the current preferences and database in
`<output_dir>/pre-restore/`. It requires Bartender's destination directory to
exist even for a preview. Restore checks known process names before applying,
but you must also quit the app yourself; other processes or background helpers
may not have those names. Reopen the app afterward and check its settings;
permissions and Keychain items may need to be granted again. If a restore
fails or is interrupted, inspect the destination and its saved previous copy
before retrying; do not assume the two are identical or that every app-level
setting was restored atomically.

The Zsh completion uses the same conditional menu colors as macbackup. Reload
an existing shell after installation, or source
`completions/zsh/localbackup.zsh` from the checkout to register it. It asks the local
`localbackup --completion-spec` metadata path for app names and options. This
starts Python without reading TOML. For restore, press Tab after an archive flag or
`--flag=` to list matching files in its configured directory, newest first,
and insert a relative path. This lookup uses the active TOML, including an
alternate file specified with `--config`. It suggests matching extensions;
restore validates the chosen file. Completion runs no backup, restore,
launchctl, or cloud operation. After an app is selected, completion and
`--help` show only its options. A newly added module appears without editing
the completion file.

## Adding an application

For a start-to-finish example, including a complete module, configuration,
backup and restore checks, scheduling, completion, and deployment, see
[Writing an application module](docs/APP_MODULE_GUIDE.md).

Add one public Python module, `app/apps/NAME.py`, and export an
`APP` value built with `App` from `._api`. The module filename and `APP.name`
must match. Modules whose names begin with `_` are reserved for shared helpers.
The descriptor supplies a default archive subfolder, schedule time, TOML
example, backup and restore callables, and archive source definitions. Optional
`Option` entries describe app-specific `now` and `restore` flags for both the
parser and Zsh completion. `config_keys` and `parse_config` let the same module
validate its own extra TOML fields; common storage, retention, and schedule
fields are handled centrally. An app can declare conflicting LaunchAgent
labels for schedule preflight and status. An app can also declare extra
`Command` entries. The CLI exposes them as `localbackup COMMAND APP [FLAGS]`
and Zsh suggests only the apps and flags that registered that command.

The module's backup callable decides which app files and settings to include,
creates and validates its archive, and returns archive paths. Its restore
callable validates the selected archive and applies changes only when `--apply`
is set. The module must import without starting a backup or contacting the app,
because `list`, help, and completion discover modules. Adding an app needs no
edits to the CLI, configuration parser, scheduler, archive listing, or Zsh
completion. Test its backup contents and a restore preview with synthetic data
before using it on live settings.

## Local security and cloud transfer

The built-in modules restrict archive directories to the current user and
create archives with a restrictive local file mode. Their ZIPs are **not
encrypted**; the shared framework does not add encryption to future modules.
Alfred workflows and app settings may contain tokens, account
data, or other sensitive information. Local permissions do not encrypt cloud
copies. Review the archive and macbackup's path selection and `plain`/`private`
classification before transferring it; adding an app module does not update
that separate policy. A successful local `localbackup now` does not prove that
the cloud copy is current or restorable.

After changing sources or classification, inspect the local selection with
`macbackup check` and `macbackup preview --local`. Review the remote plan before
running a cloud transfer.

## Troubleshooting

If `localbackup list` fails to import the package, check that the installed
launcher resolves into the checkout containing `app/` and that its
`python3` is version 3.11 or later. A copied launcher by itself is not an
installation. If a newly added app is missing from `list` or completion, check
which checkout the installed launcher uses, whether the module's filename and
`APP.name` match, and the read-only `localbackup --completion-spec` output.
The module must import without requiring the app to be installed.

If `status APP` reports an installed or loaded agent but no recent archive,
inspect `~/Library/Logs/localbackup/APP.err.log` and run `now APP --json` with
the same config path. Check whether the source app, its data, the configured
archive directory, and the recorded Python interpreter still exist. If
`matches_config` is false after a config or checkout change, run `start APP`
again after a successful manual backup. If the configured frequency is `off`,
use `stop APP` instead. `stop APP` retains existing archives.

If restore fails, read its error and inspect the destination and saved previous
copy before retrying with `--apply`. A listed ZIP is not proof that it is valid,
and a valid ZIP is not proof that the app will accept every setting on another
Mac. Keep a known-good copy and rehearse the restore before depending on it.

## Maintainer map

`apps/_api.py` defines the module contract; `apps/__init__.py` discovers one
public module per app. `cli.py` builds app-specific parsers from those modules
and dispatches commands. `config.py` handles the shared TOML root, retention,
and schedule fields, while each module validates its own extra keys.
`scheduler.py` owns user LaunchAgent creation, status, and removal.
`terminal.py` formats human-readable reports and `progress.py` handles
interactive activity and progress display. A module can optionally use
`progress.phase("Description")` for an expensive stage. The CLI provides the
app name and an overall activity bar even when the module reports no phases.
`common.py` and `archive.py` provide shared locking, archive, process, SQLite,
and ZIP checks. `restore.py` provides archive lookup, extraction, and directory
replacement. Each app owns its backup and restore logic. The shared modules
use the declared app contract without importing individual app modules.
`integrations/alfred/alfred_workflow_bridge.py` converts CLI JSON to Alfred Script
Filter results and notifications, and preserves its own workflow folder across
an Alfred-initiated restore. The workflow installer keeps the installed Alfred
UI connected to the versioned bridge.

Keep the [application module guide](docs/APP_MODULE_GUIDE.md), CLI help, TOML
examples, and Zsh completion in sync when changing the module contract. Test
with disposable app data and a temporary home; the localbackup suite is:

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py'
zsh -n completions/zsh/_localbackup
zsh -n completions/zsh/localbackup.zsh
git diff --check
```

The tests do not prove behavior of a live Alfred or Bartender installation, a
loaded LaunchAgent, a restore across app versions, or a cloud transfer. Verify
those separately when changing their integration. The installed Alfred
workflow is outside this repository; code changes to the bridge require
running the installer again.

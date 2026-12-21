# localbackup contributor instructions

**Documented localbackup version: `0.1.0`.**

Follow the [BackupKit instructions](../AGENTS.md) for suite-wide conventions.
The [manual](README.md) describes the user contract, the
[application module guide](docs/APP_MODULE_GUIDE.md) specifies how to extend it,
the [changelog](docs/CHANGELOG.md) records technical history and tests, and
the [TODO](docs/TODO.md) records component-specific open work.

## Keep the app contract declarative

- Every public `app/apps/NAME.py` exports one `APP` matching its filename
  under the `App`, `Option` and `Command` contract in `app/apps/_api.py`.
  Reserve underscore-prefixed files for helpers. Modules own app sources,
  process and version checks, archive formats, backup, restore, extra TOML
  keys and commands. Discovery and imports must be safe for help, list, config
  and completion without accessing or changing the app.
- The core owns CLI dispatch, common configuration, archive enumeration,
  locking, scheduling and presentation. All modules support the general
  commands through the shared contract. Adding an app should require its
  module, tests and documentation only. Derive app flags, extra commands,
  help, TOML examples and completion from declarations; avoid app-name
  branches in the core. Choose shared primitives when multiple modules need
  identical semantics, and retain app-specific recovery rules in the modules.
- Preserve the reserved commands and flags and app-specific option scope.
  `--completion-spec` reads declarations only; `--completion-archive` may
  read the active config and identify an archive source. Neither runs an
  operation. Use stable JSON field names and serializable values for scripts
  and Alfred. Keep progress on stderr and terminal presentation separate from
  machine output.

## Preserve archive and schedule guarantees

- Use one TOML storage root with distinct app archive locations, per-app
  retention and schedule settings. Extra settings and persistent scheduled
  options are declared and validated by the module. Validate overrides,
  positive retention and source/destination separation before writing.
  An override for one run must not change the stored configuration.
- Use consistent snapshots or supported exports for active databases and
  document what the archive covers. Stage, validate and publish archives in
  their destination before pruning that series. Share ZIP validation and
  extraction rules, keep the same symlink policy at backup and restore, and
  check app-specific required entries separately. Retention and listing must
  agree on matching regular archives and newest-first ordering. Keep ZIPs
  owner-restricted and document sensitivity and restore instructions in English.
- Restore previews validate inputs without replacing settings. Apply changes
  only after explicit `--apply` and the relevant process and destination checks.
  Use the shared tree-replacement helpers where appropriate; preserve the
  previous copy and handle failure and interruption, including multi-tree
  restoration. Report incomplete rollback with the available recovery path.
- Keep the per-app lock around backup, restore, extra operations and schedule
  changes. `now`/`run` leave scheduling alone; `start` validates the existing
  agent and schedule before backup and applies the configuration afterward.
  Preserve rollback when updating a LaunchAgent, conflict detection and
  explicit `stop APP|all`, which retains archives and can work with broken
  TOML. `status` and archive listing are read-only inspections. `all` reports
  per-app results and errors including interruption. A disabled TOML schedule
  does not unload an agent; stop it before removing or renaming a module.

## Alfred and verification

- Treat Alfred's workflow as a UI for this CLI and its TOML. The bridge consumes
  structured output; keyword, restore confirmation and notification choices
  belong to the workflow. Preserve the stable launcher alias and the current
  workflow on an Alfred-initiated preferences restore. The installer saves the
  existing workflow and may replace the bridge even on a refresh; inspect
  user customizations and preserve them when updating an installed workflow.
  Alfred runs the bridge with `/usr/bin/python3`; the bridge selects a Python
  3.11+ interpreter for the CLI. Keep this separate interpreter requirement
  when changing either integration script.
- For a new app or contract change, update the manual and module guide as
  applicable, test discovery with an additional module, app-specific help,
  TOML validation, archive contents, safe preview/apply, retention and failure
  paths. Use a disposable home and app data. Exercise the normal launcher,
  including JSON and completion with an alternate config where relevant.
  For changes to the bridge, verify its CLI calls and installer with fixtures.

From `localbackup/`, run the suite and shell syntax checks:

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py'
zsh -n completions/zsh/_localbackup
zsh -n completions/zsh/localbackup.zsh
```

Run the interactive Zsh tests for completion changes and check Python 3.11
compatibility. Record the results of any actual app or scheduled recovery
rehearsal separately from the synthetic tests.

## Versioning and documentation

Apply the [shared versioning conventions](../AGENTS.md#versioning-and-releases).

- Maintain localbackup's independent source version in `app/__init__.py`;
  `localbackup --version` reads that value.
- Review and align the version labels in this file,
  `README.md`, `docs/APP_MODULE_GUIDE.md`, `docs/CHANGELOG.md` and `docs/TODO.md`.
  The localbackup tests check the source version, launcher, document labels
  and dated version entry in the changelog.
- Use `localbackup-vVERSION` for a published localbackup release.

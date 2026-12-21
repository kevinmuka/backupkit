# localbackup: technical changelog and test record

**Documented localbackup version: `0.1.0`.**

This record preserves significant implementation changes, their rationale,
compatibility and recovery implications, and verified results. The
[user manual](../README.md) describes the current CLI and recovery procedure;
the [application module guide](APP_MODULE_GUIDE.md) describes the extension
contract. Update those documents when their contracts change, then record
material changes and actual checks here. Keep open implementation work in
[TODO](TODO.md). Test counts below describe particular historical revisions.

## Release status and provenance

Localbackup has an independent `MAJOR.MINOR.PATCH` source version in
`app/__init__.py`, also reported by `localbackup --version`. The
[contributor instructions](../AGENTS.md#versioning-and-documentation) describe
how to keep it aligned with the documentation and future release tags.

The first imported commit (`4def730`) declared `0.1.0`, which remained the
source version through the initial version-tracking milestone below.
As checked on 2026-12-19, BackupKit's published `main` was `7c22f71` and its
GitHub repository had no tags or releases. The entries below are development
milestones, dated by Git author dates unless an integration or verification
date is specified. The first ten localbackup commits were extracted from the
dotfiles history into `localbackup/`, preserving their author and committer
dates. The imported source revisions have new commit IDs. Personal settings
were excluded from the extraction. The older layout remains relevant when
reading those commits, but the currently supported layout is in the manual.

## 2026-12-21 — Versioned documentation baseline (0.1.0)

Established an explicit version label in the manual, module guide,
contributor instructions, changelog and TODO. The CLI keeps its existing
`0.1.0` source version. A version-alignment test checks the documented version
against the package version and the launcher's `--version` output. Subsequent
version changes record the actual version, significant changes, and checks
in this history. Earlier milestones below retain their original dates and
commit references; no retrospective version numbers are assigned.

After the common suite versioning conventions were established, the
alignment test also checks that the changelog has a dated entry for the
component's source version. The suite-wide version rules live in the parent
`AGENTS.md`; localbackup keeps its own version and document list.

All 48 localbackup tests passed before and after the additional changelog
check with Python 3.11.13 and 3.14.0 in disposable homes. The source launcher
under both interpreters and the installed command reported `0.1.0`; the Zsh
syntax checks passed.

## 2026-12-18 — Suite composition (`7c22f71`)

BackupKit added the independently maintained macbackup repository as a
submodule pinned to `22671af` (macbackup `0.16.0`). This makes the tested tool
pair reproducible while keeping local app archives and remote path policy
independent. The change did not alter localbackup or its archive format.

Both components were tested in isolated homes on Python 3.11.13 and 3.14.0:
47 localbackup and 229 macbackup tests passed on each. A fresh submodule
initialization from GitHub retrieved the pinned revision; launcher symlinks
worked from outside the checkout, macbackup help worked in both languages,
and both components' Zsh definitions passed syntax checks. The dotfiles
deployment and live recovery remain separate checks.

## 2026-12-17 — Standalone component and first integration into BackupKit

`e2fe4d6` completed the standalone layout with `bin/localbackup`, `app/`,
`completions/zsh/`, `integrations/alfred/`, documentation and tests in one
component directory. The launcher resolves through a symlink to its package;
the completion registration and workflow installer use the relocated files.
LaunchAgents record the launcher and Python interpreter used at setup. The
stable dotfiles/Alfred launcher alias is retained as an integration contract;
the TOML and existing archive directories remain independent of the checkout.

The first import and merge into BackupKit `main` was finalized at `2053bc3`
with a `--no-ff` merge of the reviewed `1831204` tree. It was published as a
Git commit on 2026-12-17. This milestone represents source availability,
not an installed dotfiles upgrade or a packaged release.

### Restore and archive safety

- `f0fc611` introduced shared multi-tree replacement with rollback on
  `BaseException`, including `KeyboardInterrupt`. Alfred's two trees and
  Firefox's selected profiles use it so failure after a rename can recover
  the original trees. An incomplete rollback reports the available saved
  copy. `cc400ec` applied interruption recovery to Bartender's preference
  import and SQLite store/sidecar replacement, and isolated tests from the
  real home. The same change expanded Firefox output paths before checking
  for recursive backup, and rejected broken TOML symlinks rather than loading
  defaults.
- `96121a7` shared the ZIP entry validator between backup validation and
  restore extraction. Root, CRC, duplicate and conflicting members, special
  entries and writes through a non-directory or link use the same rules.
  Existing supported ZIP layouts, implicit directories and root macOS
  metadata handling remain covered. Module-specific required members and
  symlink acceptance remain separate checks; TGZ restore remains unsupported.
- `f2a5727` aligned archive listing and retention using regular files only,
  nanosecond modification times and deterministic tie-breaking, including
  repeated local times at daylight-saving transitions. It improved malformed
  ZIP diagnostics, moved Alfred's pending archives into private staging
  directories, captured `ditto` failures, and removed global umask changes.
  The Alfred output-directory help now identifies the adjacent Workflow Data
  directory. `1831204` preserves diagnostics from Bartender's `defaults import`
  in JSON and rollback, and applies extracted directory modes deepest first
  so restricting a parent cannot prevent setting its children's permissions.

### LaunchAgent recovery, CLI and Alfred integration

- `b506e3a` staged and atomically replaced LaunchAgent plists, restored the
  previous plist and loaded state after failure or interruption, and made
  `stop` share the per-app operation lock. `83e604e` checks the existing plist
  before the initial backup in `start`. `1187565` centralized plist reading
  and rejected invalid or foreign plists on stop; status reports invalid
  installed plists without claiming a configuration match.
- `706b3d0` treats different launcher symlinks resolving to the same file as
  equivalent when the remaining LaunchAgent configuration matches. This
  avoids unnecessary schedule replacement when switching between Alfred and
  the terminal. It also scopes Zsh flags to the parser position where they are
  accepted and adds interactive completion tests. `1187565` made PTY teardown
  bounded and reliable.
- `e362231` preserves completed app results and earlier errors when an
  aggregate operation is interrupted, reports the interrupted app and returns
  exit status 130. `6a417ca` resolves and completes declared archive options
  for backup as well as restore and extra commands, and reports unencodable
  JSON results as structured operation errors. `f2a5727` also handles terminal
  input failures in the progress worker and hardens Alfred's archive menu
  path display and installer backup of links.

### Verification at the integration milestone

- The 2026-12-14 check of the dotfiles source revision `872cf55`, before
  extraction, recorded 23 passing tests, Zsh syntax and diff checks. The
  installed launcher resolved to the inspected checkout and the Alfred
  bridge's read-only status and restore-list operations responded. Actual
  restore application and live notification behavior remained unverified.
- The migration candidate (`e2fe4d6`) had 23 passing tests on Python 3.11.13
  and 3.14.0, with isolated CLI, Zsh, mocked LaunchAgent and Alfred checks.
  The migration rehearsal exercised standalone and dotfiles launcher layouts
  in disposable copies. Historical Git trees and dates were audited during
  extraction.
- The reviewed `1831204` tree had 47 passing tests on both interpreters,
  including malformed and supported ZIP structures, interruption and rollback,
  invalid configuration, schedule aliases, archive order, app registration,
  Alfred bridge/installer fixtures and interactive Zsh completion.
  Zsh syntax and `git diff --check` passed; the merge tree at `2053bc3`
  matched the reviewed component. These checks are recorded in the dated
  project verification and the migration review.
- These exercises used synthetic app data and mocked schedules and Alfred
  operations. They do not establish live `launchctl` execution, Alfred GUI
  or notification behavior, recovery between app versions, or cloud recovery.

## 2026-12-11 — App-owned restore and declarative extension contract (`0ca4348`)

Moved app-specific restore behavior out of the core into Alfred and Bartender,
alongside the existing Firefox module. `App`, `Option` and the new `Command`
descriptor register per-app callbacks, flags and optional commands; the
shared CLI, config, scheduler and Zsh completion interpret the declarations.
Reserved names and duplicate options/commands are rejected. Adding an app
does not require changing a hard-coded app list or flags in the shared code.
The module guide and synthetic extra-app registration tests were extended
to cover this contract. The general CLI verbs and existing archive paths
remain available.

## 2026-12-09 — Explicit Firefox profile selection (`b267775`)

Added Firefox as a third app with TOML `profiles` containing explicit names
or the explicit string `all`. A full backup restores the complete data tree;
a selected-profile archive restores matching registered profiles only, and
retention separates the full archive series from each selection. Firefox
must be closed during backup and restore application. Profile registration
outside the standard data directory is rejected. ZIPs can contain sessions,
cookies and logins; the module documents the need to review remote privacy
policy separately. Synthetic tests cover full and selective backup and
restore; they do not prove live Firefox recovery.

## 2026-11-23 — Integration, automation and interface

- `6a28766`, `f90904a` and `6efd0f9` added the complete module guide, custom
  file and boolean options, and expanded the installation, configuration,
  coverage and recovery instructions. Descriptor-driven help and completion
  share the declared option types. Module-specific settings remain in that
  module's TOML table.
- `0462590` introduced the Alfred bridge and workflow installer. The
  customized workflow delegates backup, restore, start, stop and status to
  the localbackup CLI instead of maintaining its own implementation and
  schedule. TOML becomes the source of backup settings; the workflow retains
  keyword and confirmation choices. The bridge preserves the installed
  workflow during an Alfred-initiated preferences restore. The restore menu
  lists preferences ZIPs; Workflow Data restore is available via the CLI.
- `656a718` added colored terminal reports and progress phases inspired by
  macbackup, with machine-readable JSON kept separate. `5b2b23d` made
  relative archive flags resolve inside their configured source, listed
  versions newest first, and required the explicit `stop APP|all` target.
  It also made refresh of an already integrated Alfred workflow keep the
  graph and preferences. The installed bridge itself is replaced, so custom
  bridge notifications require review and preservation during refresh.

## 2026-11-22 — Discover app modules (`2cfce33`)

Replaced the original fixed app registration with discovery by filename and
the exported `APP` descriptor. App metadata supplies configuration defaults,
archive sources, schedule conflicts and command options. Shared dispatch,
TOML initialization and completion can use a new module without changes to
their app lists. Added tests for registration and option isolation.

## 2026-11-21 — First modular local backup CLI (`4def730`)

The localbackup work grew out of the custom Alfred Backup Preferences
workflow and the need to reuse local backup and restore for other apps. The
first imported commit included Alfred and Bartender, a common storage root
with per-app TOML settings, retention, manual backup, optional daily or weekly
LaunchAgents, and explicit restore application. Alfred preferences and
Workflow Data are separate ZIPs; Workflow Data uses SQLite snapshots and
includes recovery instructions. Older TGZ files remain on disk outside the ZIP
restore and listing contract. Bartender 7 uses a preferences export and a
consistent database snapshot as a file-level fallback. The original CLI
included an English interface, JSON, Zsh completion and synthetic tests.
It operated locally, leaving remote selection and transfer to macbackup.

The older custom Alfred workflow and its independent schedule predated the
CLI. The first commit documented that distinction and the schedule-conflict
check; the later bridge replaced that duplication. It also documented
app-version, permission, license and Keychain limits, which remain important
when evaluating recovery. Earlier individual test runs are not assigned
counts here without a retained result for the corresponding revision.

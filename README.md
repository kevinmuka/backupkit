# BackupKit

**Documented BackupKit version: `0.1.0`.**

BackupKit groups tools for backing up and restoring Mac data. Each command
has its own installation instructions, source and tests.

- [localbackup](localbackup/README.md) creates, schedules and restores local
  archives for individual apps, including Alfred, Bartender and Firefox.
- [macbackup](https://github.com/kevinmuka/macbackup) applies path policies and
  manages remote backups and recovery. Its standalone repository is included
  as a Git submodule at `macbackup/`, pinned to a specific revision by BackupKit.

## Checkout

Clone BackupKit with its submodules:

```sh
git clone --recurse-submodules https://github.com/kevinmuka/backupkit.git
```

From an existing BackupKit checkout, initialize or update the submodules to
their pinned revisions:

```sh
git submodule update --init --recursive
```

Follow each tool's own manual for installation, configuration and usage.

## Versions

[`VERSION`](VERSION) records the source version of BackupKit. Each component
has its own version and release lifecycle. From the suite root, inspect the
source versions and pinned submodules with:

```sh
cat VERSION
./localbackup/bin/localbackup --version
./macbackup/bin/macbackup --version
git submodule status --recursive
```

The Git commit identifies the exact suite contents and its gitlinks identify
the exact external component revisions. See the [suite changelog](CHANGELOG.md)
for composition changes, integration milestones and verification history.

## Integration

A completed local archive can be selected by macbackup under the configured
remote policy. The two commands can be installed and used independently.

A dotfiles checkout can pin BackupKit as a submodule and expose the component
launchers and Zsh integrations. Keep those stable command paths when changing
the underlying checkout. Further integrations are tracked in the
[suite TODO](TODO.md).

## Development

Read the [suite contributor instructions](AGENTS.md) and the component's own
instructions before working on it. For localbackup, see the
[module guide](localbackup/docs/APP_MODULE_GUIDE.md),
[technical changelog](localbackup/docs/CHANGELOG.md) and
[open work](localbackup/docs/TODO.md). Macbackup's development instructions,
manuals, policy guide, changelog and release process live in its
[standalone repository](https://github.com/kevinmuka/macbackup). BackupKit
records the tested submodule revision; component releases are independent.

Run the suite-level version check from the BackupKit root:

```sh
python3 -B -m unittest discover -s tests -p 'test_*.py'
```

The component test suites also check their own version contracts. Follow
their instructions for application, integration and packaging tests.

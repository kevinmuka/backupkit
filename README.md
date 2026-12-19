# BackupKit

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

## Integration

A completed local archive can be selected by macbackup under the configured
remote policy. The two commands can be installed and used independently.

A dotfiles checkout can pin BackupKit as a submodule and expose the component
launchers and Zsh integrations. Keep those stable command paths when changing
the underlying checkout. The migration and further integrations are tracked
in the [suite TODO](TODO.md).

## Development

Read the [suite contributor instructions](AGENTS.md) and the component's own
instructions before working on it. For localbackup, see the
[module guide](localbackup/docs/APP_MODULE_GUIDE.md),
[technical changelog](localbackup/docs/CHANGELOG.md) and
[open work](localbackup/docs/TODO.md). Macbackup's development instructions,
manuals, policy guide, changelog and release process live in its
[standalone repository](https://github.com/kevinmuka/macbackup). BackupKit
records the tested submodule revision; component releases are independent.

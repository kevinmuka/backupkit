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
remote policy. See [the suite TODO](TODO.md) for proposed integrations.

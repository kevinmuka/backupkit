# Suite TODO

- Integrate BackupKit into the dotfiles as a pinned, recursively initialized
  submodule. Replace the previous localbackup source and direct macbackup
  submodule with thin launcher and completion integrations. Preserve existing
  installed command paths, user configuration, schedules and customized Alfred
  workflow; check the actual installed revision and both commands.
- Prototype a command that links a recovered local tree into the home directory.
  Start with a Git checkout and then try an equivalent tree recovered from a
  backup. See [macbackup's TODO](https://github.com/kevinmuka/macbackup/blob/main/docs/TODO.md)
  for remote subtree restore.
- Try a workflow that runs localbackup and then sends completed archives with
  macbackup. Use the existing macbackup policy, report both outcomes and allow
  retrying a failed transfer. Define how partial local success and schedules
  affect the transfer before automating it.
- Document and run a recovery rehearsal with a small archive or file tree.
  Record what was actually recovered or checked before automating it.
- Evaluate a read-only inventory of archives, planned links and occupied
  destinations for setting up a new Mac.

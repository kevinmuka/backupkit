# Suite TODO

**Documented BackupKit version: `0.1.0`.**

See the [suite changelog](CHANGELOG.md) for completed milestones and the
component TODOs for their own open work.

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

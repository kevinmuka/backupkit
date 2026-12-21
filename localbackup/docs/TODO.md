# localbackup — open work

**Documented localbackup version: `0.1.0`.**

Recheck these items against the current code and installed components before
implementation. See the [manual](../README.md) for supported behavior and
the [technical history](CHANGELOG.md) for completed work and verification.
Cross-component work is tracked in the [suite TODO](../../TODO.md).

- **Recovery rehearsal.** Validate existing app archives on an isolated Mac
  or disposable app environment, including Alfred preferences and Workflow
  Data together, Bartender's settings, and selected Firefox profiles. Record
  app versions, preserved data, missing permissions or other state, and
  whether the recovered app actually works. Distinguish archive validation
  from application acceptance and cross-version compatibility.
- **Scheduled execution.** Verify the installed launcher's interpreter and
  actual user LaunchAgent lifecycle and periodic execution, including the
  legacy Alfred schedule conflict and error reporting. Synthetic launchctl
  tests cover the plist and recovery paths but cannot exercise macOS scheduling.
- **Bartender native export.** Evaluate the native configuration export
  introduced in Bartender 7.1.0 with a verified round trip before deciding
  whether to adopt it or retain the existing file-level archive format.
- **Alfred bridge refresh.** Decide how to retain user-customized bridge
  notifications across installer refreshes. The current installer saves the
  workflow but replaces its bridge. Verify the GUI and notification paths on
  an authorized installation before changing the integration contract.

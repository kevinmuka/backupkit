# BackupKit contributor instructions

**Documented BackupKit version: `0.1.0`.**

## Identify the checkout and scope

- Confirm the repository, branch, revision, working-tree changes and submodule
  pins before editing. Read the relevant component's `AGENTS.md` and manual.
  Preserve concurrent and unrelated changes. Verify the installed launcher
  separately when the task concerns an existing installation.
- BackupKit groups independently usable commands. `localbackup/` is maintained
  in this repository. `macbackup/` is a Git submodule of the standalone
  macbackup repository and has its own contributor instructions, history,
  documentation and release process. Make component changes in the owning
  repository.

## Preserve component boundaries

- localbackup owns app-specific archives, local retention, restore and optional
  scheduling. macbackup owns path selection, `plain`/`private` classification,
  remote transfer, remote history and recovery through rclone. The handoff is
  a completed local archive. Each command must remain usable independently.
- Keep application knowledge in the relevant component and reusable behavior
  in its own shared modules. Add suite-level code only for a demonstrated
  cross-component responsibility. For an integration, prefer documented CLI
  contracts and structured results. Keep dependencies explicit and avoid
  importing a sibling component's private Python modules or making one command
  require the other at runtime for its standalone operations.
- Treat the suite [TODO](TODO.md) as proposed work. For a future local-to-remote
  orchestration, preserve each operation's result, respect macbackup's policy
  and allow a completed local archive to be reused after a failed transfer.

## Safety and compatibility

- Keep previews and inspections safe to repeat. Validate sources, destinations
  and inputs before destructive steps. Preserve recoverable copies, scoped
  retention, explicit application of destructive operations, locks and the
  component's interruption and rollback guarantees. Report partial success
  and uncertain recovery accurately.
- Local file permissions and ZIP integrity do not establish encryption or
  successful remote recovery. Review changes to captured data and archive
  locations against the user's separate macbackup policy before a live transfer.
  Classification choices, configurations, archives, credentials, crypt keys,
  state and inventories belong outside the source and release artifacts. Use
  synthetic paths and data in examples and tests.
- Maintain macOS and Python 3.11+ standard-library compatibility for the current
  Python components. Respect each tool's documented external dependencies,
  file formats, CLI flags, JSON shapes, exit statuses and existing installations.
  Document deliberate compatibility changes and their migration or recovery
  procedure. Keep English as the source language and preserve each tool's
  supported interface languages.

## Git, distribution and integration

- `main` contains integrated components. Develop substantial changes in the
  owning repository on an appropriate branch, following the task's branch and
  merge instructions. Keep changes and commits scoped, with meaningful
  `feat(...)`, `fix(...)`, `refactor(...)` or `docs(...)` subjects. Review the
  staged diff and sign new BackupKit commits. Publish or merge within the
  authorized scope.
- Pin submodules to tested, fetchable commits. Make an upstream component
  revision available before publishing a parent commit that references it;
  apply the same order when the dotfiles pin BackupKit. Use recursive submodule
  initialization for a fresh checkout. Verify the recorded gitlink and the
  checked-out submodule revision. Component versions and release artifacts have
  independent lifecycles; a suite commit or submodule update is not a release.
- Component launchers, packages and completion definitions belong together.
  Keep dotfiles integration thin and preserve stable installed command paths
  used by existing workflows and schedules (including
  `~/.config/scripts/localbackup`). Check the actual target and interpreter,
  completion registration and install from outside the checkout. Keep user
  configuration and scheduling state separate from code installation. Inspect
  installed customizations before replacing any integration files.

## Versioning and releases

- Maintain an independent `MAJOR.MINOR.PATCH` source version for BackupKit
  in the root [VERSION](VERSION) file. It describes the suite's composition,
  shared contracts and integrations. Each component maintains its own version
  in its owning repository and exposes it through `--version` when it has a
  CLI. Git revisions and submodule pins identify the exact tested source.
- Use patch increments for compatible fixes, minor increments for compatible
  new functionality, and major increments for deliberate incompatibilities.
  Document migration requirements. Evaluate the suite version when changing
  its composition or shared behavior, including component updates that change
  the integrated contract. A new component version does not automatically
  imply a new suite version.
- On a version change, review and update the applicable documentation and its
  version labels together. All root Markdown documents declare the documented
  BackupKit version. Each component declares its documented version in its
  manuals, contributor instructions, technical guides, changelog and TODO,
  including translations where maintained. Keep the labels meaningful by
  checking the content against the version; editorial-only changes may retain
  the documented version.
- Record significant changes, reasons, compatibility implications and actual
  verification in dated changelog entries associated with their versions.
  Preserve historical revisions and dates. Distinguish source history from
  published releases. When publishing, use `backupkit-vVERSION` for the suite
  and `<component>-vVERSION` for a component. Derive artifact metadata from
  the owning version source, verify the release contents and record its
  revision. Component instructions specify their own packaging details.
- The suite-level test checks the root version, document labels and a dated
  changelog entry. Each component must have an equivalent test for its own
  version source, CLI, documents, changelog and release metadata as applicable.
  Cover new documents when adding them. Keep these tests in the owning scope
  so a component can be tested independently. Run the root check with
  `python3 -B -m unittest discover -s tests -p 'test_*.py'` from BackupKit.

## Documentation and verification

- The root [README](README.md) explains suite composition and installation;
  its [TODO](TODO.md) tracks shared work and [CHANGELOG](CHANGELOG.md) records
  suite-level history. Component manuals are the current
  user contract. Technical guides explain component design and extension;
  changelogs preserve material changes, reasons, compatibility implications,
  actual checks and their limits. Keep component-specific open work in the
  component documentation. Update these sources when their contracts change.
- Where available, consult the shared Notion Agent Operating Guide and project
  pages for intent, decisions, personal configuration and dated evidence. Keep
  technical instructions in Git so contributors can work from a checkout.
  Reconcile discrepancies using the inspected revision, code and tests, and
  distinguish personal choices and proposals from product requirements.
- Run focused tests for the affected contract, including errors and interruption
  where relevant. For suite composition or shared integration changes, also
  test the affected components together at the recorded revisions. Isolate
  home, config, state and storage; use temporary local and crypt remotes and
  mock app or launchd changes as needed. Verify CLI help, structured output,
  and interactive Tab for CLI/completion changes. Check Markdown links and
  `git diff --check` for documentation changes.
- Record the revision, environment, commands, results and meaningful limits.
  Synthetic tests, manifest inspection or a valid ZIP cover only their tested
  behavior. Live app recovery, scheduled execution, provider access and real
  cloud recovery require separate, authorized checks.

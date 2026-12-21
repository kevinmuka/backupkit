# BackupKit: technical changelog and test record

**Documented BackupKit version: `0.1.0`.**

This record covers suite composition, shared conventions, integration and
verification milestones. The [README](README.md) describes the current
checkout and installation, [AGENTS.md](AGENTS.md) defines contributor
conventions and [TODO](TODO.md) tracks common open work. Component history
belongs to [localbackup](localbackup/docs/CHANGELOG.md) and
[macbackup](https://github.com/kevinmuka/macbackup/blob/main/docs/CHANGELOG.md).

## Release status and provenance

[`VERSION`](VERSION) is the independent source version of BackupKit. Each
component maintains its own version; the suite commit and gitlinks identify
the exact integrated source. This record distinguishes development milestones
from published releases. On 2026-12-21 the published suite had no tags or
GitHub releases. Future suite releases use the `backupkit-vVERSION` tag.

## 2026-12-21 — Versioned suite baseline (0.1.0)

Established the suite version and shared rules for independent component
versions, document labels, dated changelogs, release tags and verification.
The root test checks the version file against the root Markdown documents
and a dated changelog entry. Component tests remain responsible for their
own versions, CLI output, documentation and any package metadata.

- Localbackup introduced its version labels and alignment test as part of
  this baseline while retaining source version `0.1.0`. Its test also checks
  for a dated version entry after adopting the shared suite conventions.
- Macbackup introduced equivalent checks, including release packaging,
  while retaining `0.16.0`. Its contributor instructions and both manuals
  now link to the shared conventions and suite integration history. The
  suite gitlink identifies the exact component revision.

The root version test, all 48 localbackup tests and all 230 macbackup tests
passed with Python 3.11.13 and 3.14.0 in isolated homes. Deliberately changing
the TODO version label or removing the matching changelog version entry in
a temporary copy caused the root version test to fail. The initial macbackup
revision (`cf5a33b`) was also initialized independently from GitHub. Both
component launchers reported their source versions, and both components'
Zsh syntax checks passed. Macbackup used synthetic local/crypt remotes.
After the documentation alignment, macbackup's six version and packaging
tests passed again on both interpreters.

The earlier milestones below preserve their actual commit IDs and dates.
They predate suite version tracking and have no retrospective suite versions.

## 2026-12-20 — Component guidance (`c7d7b6f`)

Updated the macbackup gitlink to `e3e9a85`, documenting nested submodule
integration and publication order in macbackup's own instructions. Its
standalone repository remains the owner of the component's implementation.

## 2026-12-19 — Documentation and dotfiles integration (`2b3ef77`)

Established suite and component contributor instructions, the localbackup
technical changelog, module development guidance and separate open-work
records. The suite source maps distinguish current manuals, implementation,
dated evidence and proposals.

The dotfiles migration was completed in dotfiles commit
[d5f4662](https://github.com/kevinmuka/dotfiles/commit/d5f46629906fe38f59ee2e7e5367f9f46b91d9cb),
pinning BackupKit at `2b3ef77` under `tools/backupkit`. It replaced the direct
macbackup gitlink and the embedded localbackup source with thin launcher and
completion integrations. Existing installed launcher paths, configuration
and the customized Alfred workflow were preserved. Previous history was
retained in verified Git bundles.

The recursive GitHub checkout passed 47 localbackup and 229 macbackup tests
on Python 3.11 and 3.14 with synthetic data (including local/crypt remotes
for macbackup). Installed launchers and Zsh registration were checked, and
the personal configurations were verified unchanged during the migration.
Live scheduled execution, application recovery and cloud recovery remain
separate verification work.

## 2026-12-18 — Nested macbackup submodule (`7c22f71`)

Added macbackup as a submodule pinned to its publicly fetchable `22671af`
commit. This lets the suite select a reproducible pair of independent
components, and allows dotfiles to pin a single suite commit. The extra
submodule level requires recursive initialization. The standalone macbackup
repository retains its own history, instructions and release process.

All 47 localbackup and 229 macbackup tests passed on Python 3.11.13 and
3.14.0. Independent initialization from GitHub, source launcher symlinks
outside the checkout, bilingual macbackup help and Zsh syntax checks passed.
The tests used synthetic data and disposable local/crypt remotes.

## 2026-12-17 — Initial suite and localbackup integration

`3c942a1` initialized BackupKit. The first merge `2053bc3` integrated the
extracted localbackup history and standalone component layout from the
reviewed `1831204` tree. Earlier localbackup commits retain their original
author dates and the component changelog records their technical details.

The standalone localbackup launcher resolved its package from the checkout;
existing launcher paths and configuration were retained as integration
contracts. The first integrated tree passed all 47 tests on Python 3.11.13
and 3.14.0 with isolated homes, including Alfred fixtures, restore and
LaunchAgent recovery, and interactive Zsh tests. Zsh syntax and diff checks
passed. The merge tree matched the reviewed component and the SSH-signed
merge was published on GitHub.

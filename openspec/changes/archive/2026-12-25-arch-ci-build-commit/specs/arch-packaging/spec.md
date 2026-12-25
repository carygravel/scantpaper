# Spec Delta

## MODIFIED Requirements

### Requirement: Package version tracks the project version

`pkgver` in `packaging/arch/scantpaper/PKGBUILD` SHALL equal `[project]
version` in `pyproject.toml`, and the committed package source SHALL default
to the tag `v$pkgver`. CI MAY override only the source reference to build the
checked-out commit, without changing `pkgver` or adding a snapshot suffix. A
test SHALL fail when the two versions differ.

#### Scenario: Version parity is enforced

- **WHEN** `pyproject.toml` is bumped without updating the PKGBUILD
- **THEN** the test suite fails and names both versions

#### Scenario: Source is pinned to the release tag

- **WHEN** the PKGBUILD is read at version `X.Y.Z`
- **THEN** its source refers to tag `vX.Y.Z`

#### Scenario: Builds from the pushed tag without edits

- **WHEN** tag `vX.Y.Z` is pushed at the release commit
- **THEN** the committed PKGBUILD builds that tag without a checksum update

#### Scenario: Default source ignores no CI-only setting

- **WHEN** the PKGBUILD is evaluated without a source-reference override
- **THEN** its source refers to `tag=v$pkgver` and no commit-derived version
  suffix is applied

### Requirement: Arch CI proves the packages install

`.github/workflows/arch.yml` SHALL run on `push`, `pull_request` and
`workflow_dispatch` with the existing `source_ref` input. It SHALL build the
selected checked-out commit, including untagged commits, by passing a commit
source override for the `scantpaper` recipe, build the AUR dependency packages
and both Arch recipes in an Arch container, install the built packages, run
`scantpaper --version`, import the runtime modules, and validate the desktop
entry and AppStream metainfo.

#### Scenario: Workflow triggers match package builds

- **WHEN** the workflow file is inspected
- **THEN** it triggers on push, pull request and dispatch with a
  `source_ref` input

#### Scenario: Clean container install succeeds

- **WHEN** the workflow runs for a ref
- **THEN** a container without preinstalled scantpaper packages installs the
  locally built packages and `scantpaper --version` reports the ref's version

#### Scenario: Runtime modules import

- **WHEN** the install check runs
- **THEN** importing `scantpaper`, `ocrmypdf`, `tesserocr`, `sane` and
  `pikepdf` succeeds

#### Scenario: Metadata validates

- **WHEN** the workflow finishes the install check
- **THEN** `desktop-file-validate` and `appstreamcli validate` accept the
  installed desktop entry and metainfo

#### Scenario: Failing build fails the job

- **WHEN** `makepkg` or the install check fails
- **THEN** the job fails

#### Scenario: Selected ref is honored

- **WHEN** a dispatch names an older `source_ref`
- **THEN** the built packages come from the commit checked out for that ref

#### Scenario: Untagged version-bump commit builds

- **WHEN** the workflow runs on a commit where `pkgver` has been bumped but
  the matching tag is not pushed yet
- **THEN** the build overrides the source reference to that commit and
  `scantpaper --version` reports the bumped version

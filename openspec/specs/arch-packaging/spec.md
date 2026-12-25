# arch-packaging Specification

## Purpose

Defines how scantpaper is packaged for Arch Linux, Manjaro and EndeavourOS
from committed recipes into a tag-built binary release archive, including the
companion patched `python-sane` package and the CI that proves the built
packages install and run.

## Requirements

### Requirement: Arch recipes are version-controlled

The Arch package recipes SHALL be tracked under `packaging/arch/` as
`scantpaper/PKGBUILD` and `python-sane-snap/PKGBUILD`. A workflow SHALL build
those committed files and MUST NOT author a PKGBUILD inline, with a heredoc,
`sed` or `printf`.

#### Scenario: Recipe change is reviewable

- **WHEN** a maintainer changes a dependency in
  `packaging/arch/scantpaper/PKGBUILD`
- **THEN** the change is an ordinary diff of that file with no workflow edit

#### Scenario: Workflow builds the committed recipe

- **WHEN** the Arch workflow builds a package for a ref
- **THEN** it builds the PKGBUILD committed at that ref

### Requirement: Dependencies follow the distribution Python

The `scantpaper` recipe SHALL declare `arch=('any')` and depend on
unversioned package names (`python`, `python-sane`, `python-tesserocr`,
`ocrmypdf`, `img2pdf`, `python-pikepdf`, `python-python-iso639`, and the
external tools it runs). It MUST NOT pin a Python flavour such as
`python3xx-*`, name a Python minor version, or add a version floor that
`pyproject.toml` does not itself require.

#### Scenario: Distribution Python bump needs no recipe edit

- **WHEN** Arch moves its default `python` package to a new minor version
- **THEN** the recipe still names `python` and needs no flavour rename

#### Scenario: No floor beyond the project requirement

- **WHEN** a dependency such as `python-pikepdf` advances ahead of Manjaro
  `stable`
- **THEN** the recipe carries no version floor for it that `pyproject.toml`
  does not require

#### Scenario: Manjaro stable dependency names resolve

- **WHEN** the package is built against a Manjaro `stable` snapshot
- **THEN** every dependency name is an Arch package name available from
  `extra`, `core` or the AUR

### Requirement: iso639 provider is explicit

The `scantpaper` recipe SHALL depend on `python-python-iso639`, the PyPI
`python-iso639` project, and MUST NOT depend on AUR `python-iso639`, the
unrelated unmaintained 0.4.5 library that installs the same `iso639` module.
`packaging/arch/README.md` SHALL instruct users to remove `python-iso639` if
it is installed.

#### Scenario: Correct provider is required

- **WHEN** the recipe's dependencies are inspected
- **THEN** it names `python-python-iso639` and not `python-iso639`

#### Scenario: Conflicting provider is documented

- **WHEN** a user with AUR `python-iso639` installed reads
  `packaging/arch/README.md`
- **THEN** the file names the conflict and the removal command

### Requirement: Patched python-sane companion package

`packaging/arch/python-sane-snap/PKGBUILD` SHALL rebuild `python-sane` with
the `snap()` patch for Epson `epsonscan2` scanners, declare
`provides=('python-sane')` and `conflicts=('python-sane')`, and carry the
same patch content as the Fedora and openSUSE trees. Installing it SHALL
satisfy the `scantpaper` dependency on `python-sane`.

#### Scenario: Patch copies agree

- **WHEN** the patch in `packaging/arch/python-sane-snap/` is compared with
  the Fedora and openSUSE copies
- **THEN** all three files are byte-identical

#### Scenario: Companion replaces the unpatched package

- **WHEN** `python-sane-snap` is installed alongside the `scantpaper` package
- **THEN** pacman accepts it as `python-sane` and no unpatched `python-sane`
  is installed with it

#### Scenario: Unpatched package still satisfies the dependency

- **WHEN** a user installs `scantpaper` without `python-sane-snap`
- **THEN** installation succeeds with the distribution `python-sane`

### Requirement: Package installs the release payload

The `scantpaper` package SHALL install the wheel payload, the approved
gettext catalogs compiled from `po/`, the desktop entry and AppStream
metainfo joined from those catalogs, the icon theme, and a `scantpaper(1)`
man page. It SHALL NOT install generated HTML documentation.

#### Scenario: Installed files match the Fedora payload

- **WHEN** the package is installed
- **THEN** the desktop entry, AppStream metainfo, icon files, man page and
  `scantpaper.mo` catalogs are present under `/usr/share/`

#### Scenario: Unapproved translations stay absent

- **WHEN** the catalogs are compiled during the build
- **THEN** the approval ledger in `po/approvals/` gates which translations
  are installed

#### Scenario: HTML documentation is not installed

- **WHEN** the installed file list is inspected
- **THEN** no `documentation.html` is present

#### Scenario: Installed application reports its version

- **WHEN** `scantpaper --version` runs after installation
- **THEN** it prints the version from `pyproject.toml`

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

### Requirement: Arch archive installation is documented

`README.md` SHALL document installing from the GitHub release archive on Arch,
Manjaro and EndeavourOS, name the `python-sane-snap` companion for affected
Epson scanners, and state the rolling-release caveat.
`packaging/arch/README.md` SHALL describe the archive build and release steps
instead of AUR publication.

#### Scenario: User finds the release archive route

- **WHEN** a user reads the installation section for Arch Linux
- **THEN** it gives the GitHub release archive and the `pacman -U` install
  command

#### Scenario: Companion package is explained

- **WHEN** a user with an affected Epson scanner reads the installation notes
- **THEN** the notes state that `python-sane-snap` provides the patched
  `python-sane`

#### Scenario: Rolling-release caveat is explained

- **WHEN** an Arch, Manjaro or EndeavourOS user reads the installation notes
- **THEN** the notes state that a later repository update can outpace a
  release archive until the next release is built

#### Scenario: Maintainer publishes a release

- **WHEN** a maintainer reads `packaging/arch/README.md`
- **THEN** it describes the tag-built archive, its `SHA256SUMS` and
  `INSTALL.txt`, and how to replace it on a tag rebuild

### Requirement: JBIG2 encoder is a runtime dependency

The `scantpaper` recipe SHALL declare `jbig2enc` in `depends` so the `jbig2`
encoder required for lossless JBIG2 PDF compression is installed with
ScantPaper. The recipe MUST NOT fetch or build jbig2enc sources or install
its own `/usr/bin/jbig2`; the release archive supplies the separately built
`jbig2enc` package.

#### Scenario: Encoder is installed with the package

- **WHEN** the archive's `scantpaper` and `jbig2enc` packages are installed
  together
- **THEN** `pacman -Q jbig2enc` succeeds and `jbig2 --version` reports the
  encoder

#### Scenario: No private encoder build

- **WHEN** the installed package file list is inspected
- **THEN** it does not contain `/usr/bin/jbig2`

#### Scenario: Encoder is declared as a dependency

- **WHEN** `packaging/arch/scantpaper/PKGBUILD` is inspected
- **THEN** it depends on `jbig2enc` and does not fetch or build jbig2enc
  sources

### Requirement: Arch CI builds and verifies the encoder

`.github/workflows/arch.yml` SHALL clone, build and install the AUR
`jbig2enc` package with the existing AUR dependency stack, and SHALL verify
the installed `jbig2` executable before checking ScantPaper.

#### Scenario: Clean container has the encoder

- **WHEN** the workflow finishes building the AUR dependency stack
- **THEN** `pacman -Q jbig2enc` succeeds and `jbig2 --version` reports the
  installed encoder version

#### Scenario: Encoder build failure fails the job

- **WHEN** building, installing or probing `jbig2enc` fails
- **THEN** the Arch workflow job fails

### Requirement: Arch JBIG2 support is documented

`README.md` and `packaging/arch/README.md` SHALL state that JBIG2 compression
uses the `jbig2enc` package, that the release archive includes it, and that
local `makepkg -si` users must install the AUR `jbig2enc` package beforehand.

#### Scenario: Release archive user finds the encoder provision

- **WHEN** a user reads the Arch installation section of `README.md`
- **THEN** the text says the archive includes `jbig2enc` so no separate build
  is needed

#### Scenario: Plain makepkg user is warned

- **WHEN** a user follows the local build instructions in
  `packaging/arch/README.md`
- **THEN** the AUR dependency list names `jbig2enc` among the packages that
  must already be installed

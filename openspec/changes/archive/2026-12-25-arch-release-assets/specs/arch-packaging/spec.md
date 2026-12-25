# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: AUR recipes are version-controlled`
- TO: `### Requirement: Arch recipes are version-controlled`
- FROM: `### Requirement: JBIG2 encoder is an AUR dependency`
- TO: `### Requirement: JBIG2 encoder is a runtime dependency`

## MODIFIED Requirements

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

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: Arch installation is documented

**Reason**: Replaced by installation from the GitHub release archive.

**Migration**: Use the `Arch archive installation is documented` requirement.

### Requirement: Arch JBIG2 dependency is documented

**Reason**: JBIG2 is supplied by the release archive rather than an AUR
helper.

**Migration**: Use the `Arch JBIG2 support is documented` requirement.

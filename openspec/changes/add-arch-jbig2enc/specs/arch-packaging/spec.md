# Spec Delta

## ADDED Requirements

### Requirement: JBIG2 encoder is an AUR dependency

The `scantpaper` recipe SHALL declare the AUR `jbig2enc` package in `depends`
so the `jbig2` encoder required for lossless JBIG2 PDF compression is
installed with ScantPaper. The recipe MUST NOT bundle a private `jbig2enc`
build in the package.

#### Scenario: Encoder is installed with the package

- **WHEN** an AUR helper installs `scantpaper` from the committed recipe
- **THEN** it resolves and installs the AUR `jbig2enc` package, and
  `jbig2 --version` reports the encoder version

#### Scenario: No private encoder build

- **WHEN** `packaging/arch/scantpaper/PKGBUILD` is inspected
- **THEN** it depends on `jbig2enc` and does not fetch or build jbig2enc
  sources or install its own `/usr/bin/jbig2`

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

### Requirement: Arch JBIG2 dependency is documented

`README.md` and `packaging/arch/README.md` SHALL state that JBIG2 compression
uses the AUR `jbig2enc` package, that AUR helpers install it with
`scantpaper`, and that plain `makepkg -si` users must install it beforehand.

#### Scenario: AUR helper user finds the encoder provision

- **WHEN** a user reads the Arch installation section of `README.md`
- **THEN** the text names the AUR `jbig2enc` package and says AUR helpers
  install it with `scantpaper`

#### Scenario: Plain makepkg user is warned

- **WHEN** a user follows the local build instructions in
  `packaging/arch/README.md`
- **THEN** the AUR dependency list names `jbig2enc` among the packages that
  must already be installed

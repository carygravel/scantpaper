# Spec Delta

## MODIFIED Requirements

### Requirement: Release page explains the archive menu

Every tagged release body SHALL carry a Downloads section that explains the
one-archive-per-target convention, gives install commands for Fedora, openSUSE
and Arch, routes Debian and Ubuntu users to apt and the PPA, and links to the
installation guide. The text MUST NOT depend on a specific ScantPaper version,
so it remains correct for every tag and every publishing workflow.

#### Scenario: Release body carries the section

- **WHEN** a tag release is published
- **THEN** its body contains the Downloads section

#### Scenario: Section covers every target

- **WHEN** the Downloads section is read
- **THEN** it names the Fedora, Leap, Tumbleweed and Arch archive patterns and
  the Debian and wheel alternatives

#### Scenario: openSUSE command is complete

- **WHEN** the Downloads section gives the openSUSE commands
- **THEN** they include `--allow-unsigned-rpm`

#### Scenario: Arch command is complete

- **WHEN** the Downloads section gives the Arch command
- **THEN** it extracts the Arch archive and installs its packages with
  `pacman -U`

#### Scenario: No version-specific archive name

- **WHEN** the same release body is used for a later tag
- **THEN** it still describes that release's archives without editing

## ADDED Requirements

### Requirement: Arch release archive

A tagged release SHALL publish exactly one Arch archive named
`scantpaper-<version>-arch-x86_64.tar.gz` containing all non-debug packages
built for the target - `scantpaper`, `python-sane-snap`,
`python-python-iso639`, `python-tesserocr`, `python-fpdf2`, `ocrmypdf` and
`jbig2enc` - plus `SHA256SUMS` and `INSTALL.txt`. The individual
`.pkg.tar.zst` packages MUST NOT be published as separate release assets.

#### Scenario: Arch release has one archive

- **WHEN** a tag builds the Arch packages
- **THEN** the release has one `scantpaper-<version>-arch-x86_64.tar.gz` and
  no individual `.pkg.tar.zst` assets

#### Scenario: Arch archive identifies its target and version

- **WHEN** a user lists the release assets
- **THEN** the Arch archive name contains the project name, release version
  and `arch-x86_64` target identifier

#### Scenario: Rebuilt Arch archive keeps its identity

- **WHEN** a tag release's Arch archive is rebuilt
- **THEN** the replacement archive has the same target and version identity
  as the original

#### Scenario: Checksums cover every package

- **WHEN** the Arch archive is extracted and `sha256sum -c SHA256SUMS` runs
- **THEN** every package passes

#### Scenario: Install note names the command

- **WHEN** a user opens the archive's `INSTALL.txt`
- **THEN** it gives the `pacman -U` command that installs the extracted package
  set in one transaction

#### Scenario: Debug packages are absent

- **WHEN** the Arch archive is inspected
- **THEN** it contains no `-debug-` package

#### Scenario: Runtime dependencies are present

- **WHEN** the Arch archive is extracted
- **THEN** it contains `scantpaper`, the patched `python-sane-snap` companion,
  `jbig2enc` and every locally rebuilt dependency that target needs

#### Scenario: Arch archive carries the JBIG2 encoder

- **WHEN** the Arch archive is extracted and installed
- **THEN** it contains a `jbig2enc` package built for Arch providing the
  `jbig2` executable

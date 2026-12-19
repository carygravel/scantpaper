# Spec Delta

## MODIFIED Requirements

### Requirement: Tumbleweed uses distribution Python packages

The Tumbleweed artifact SHALL depend on Tumbleweed's packaged Python
modules for every runtime dependency it provides, and SHALL locally build
only ScantPaper, the patched python-sane, and the missing `jbig2enc`
encoder. It MUST NOT install a locally built Python module at a version
lower than the Tumbleweed package.

#### Scenario: Dependency set is minimal

- **WHEN** the Tumbleweed artifact is collected
- **THEN** it contains ScantPaper, the patched python-sane and `jbig2enc`,
  and no other locally rebuilt Python module

#### Scenario: Distribution versions are not downgraded

- **WHEN** the Tumbleweed set is installed on a current Tumbleweed system
- **THEN** zypper installs it without `--allow-downgrade` and without
  replacing a newer distribution package with an older local build

### Requirement: Leap dependency set is unchanged

The Leap 16.0 artifact SHALL keep the locally rebuilt Python dependency
packages that Leap does not provide and SHALL additionally contain a
locally built `jbig2enc` encoder.

#### Scenario: Leap set keeps its dependencies

- **WHEN** the Leap 16.0 artifact is collected
- **THEN** it contains all the locally rebuilt Python dependency packages
  it previously carried plus a locally built `jbig2enc` RPM

### Requirement: Clean-room install verifies the published set

Each target's published artifact SHALL install in a clean container of
that release without resolution flags, and the installed application
SHALL report the source ref's version, import its runtime modules, and
provide a working `jbig2` encoder.

#### Scenario: Tumbleweed clean install succeeds

- **WHEN** the Tumbleweed set is installed in a container with only the
  default repositories
- **THEN** installation succeeds and `scantpaper --version` reports the
  version of the selected source ref

#### Scenario: Bundled encoder reports its version

- **WHEN** the Leap or Tumbleweed clean-room install completes
- **THEN** `rpm -q jbig2enc` succeeds and `jbig2 --version` reports the
  bundled encoder version

#### Scenario: Broken runtime import fails the check

- **WHEN** an installed runtime module cannot be imported
- **THEN** the check fails and names the module

#### Scenario: Stale artifact is rejected

- **WHEN** a tag build installs an artifact built from a different source
  ref
- **THEN** the version check fails

### Requirement: Tumbleweed installation is documented

The user documentation SHALL describe how to install the Tumbleweed RPMs,
note that they include the patched python-sane and the bundled `jbig2enc`
encoder, and state that PostScript export is unavailable because `tiff2ps`
is not packaged.

#### Scenario: User finds the Tumbleweed instructions

- **WHEN** a Tumbleweed user reads the RPM installation section
- **THEN** it names the Tumbleweed artifact and its install command

#### Scenario: Patch caveat is stated

- **WHEN** a user reads the Tumbleweed notes
- **THEN** the documentation explains that the artifact replaces
  Tumbleweed's python-sane with the patched build

#### Scenario: Encoder availability is stated

- **WHEN** a user reads the Tumbleweed notes
- **THEN** the documentation states that the artifact includes a
  locally built `jbig2enc` for JBIG2 PDF compression

#### Scenario: PostScript limitation is stated

- **WHEN** a Tumbleweed user looks for PostScript export support
- **THEN** the documentation says `tiff2ps` is not packaged

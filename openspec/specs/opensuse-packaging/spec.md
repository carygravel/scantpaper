# opensuse-packaging Specification

## Purpose

Defines how the openSUSE RPM artifacts are produced for each supported
openSUSE release, so a user on Leap or Tumbleweed can install the same
application from one published release.

## Requirements

### Requirement: Supported openSUSE targets

The openSUSE build SHALL produce an artifact set for Leap 16.0 and for
Tumbleweed, and SHALL reject a target it does not support before building
anything.

#### Scenario: Leap artifact is produced

- **WHEN** the build runs for Leap 16.0
- **THEN** it produces the Leap RPM set

#### Scenario: Tumbleweed artifact is produced

- **WHEN** the build runs for Tumbleweed
- **THEN** it produces the Tumbleweed RPM set

#### Scenario: Unknown target is rejected

- **WHEN** the build is asked for an unsupported target
- **THEN** it exits with an error naming the target and produces no RPM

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

### Requirement: Patched python-sane on every target

Every artifact set SHALL contain a python-sane build carrying the
`snap()` patch, built for that target's default Python flavor, and
sorting above a distribution package at the same upstream version but
below a later upstream release.

#### Scenario: Tumbleweed set carries the patch

- **WHEN** the Tumbleweed artifact is inspected
- **THEN** its python-sane package contains the `snap()` patch and is
  built for Tumbleweed's default Python flavor

#### Scenario: A later upstream release wins

- **WHEN** Tumbleweed publishes python-sane at a later upstream version
- **THEN** RPM orders that package above the patched build

### Requirement: Tumbleweed python-sane preserves distribution capabilities

The patched python-sane in the Tumbleweed set SHALL provide the
unversioned `python3-sane` and `python3dist(python-sane)` capabilities, so
replacing the distribution package leaves other packages' requirements
satisfiable.

#### Scenario: Replacement keeps requirements satisfied

- **WHEN** the patched python-sane replaces Tumbleweed's python-sane
- **THEN** a package that requires `python3-sane` still resolves

### Requirement: Release identity matches the target

The Leap artifact SHALL carry the Leap distribution suffix and the
Tumbleweed artifact MUST NOT carry it. Published assets for the two
targets SHALL have distinct file names.

#### Scenario: Leap package is labelled

- **WHEN** a Leap RPM is built
- **THEN** its release contains the Leap distribution suffix

#### Scenario: Tumbleweed package is not labelled as Leap

- **WHEN** a Tumbleweed RPM is built
- **THEN** its release does not contain the Leap suffix

#### Scenario: Release assets do not collide

- **WHEN** both targets are built for the same source ref and attached to
  one release
- **THEN** no asset overwrites an asset from the other target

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

### Requirement: Tumbleweed build uses the standard package triggers

The Tumbleweed build SHALL run on the same triggers as the other package
builds: `push`, `pull_request` and `workflow_dispatch`, with the same
optional `source_ref` input.

#### Scenario: Pull request builds the Tumbleweed set

- **WHEN** a pull request is opened
- **THEN** the Tumbleweed build runs and reports its result

#### Scenario: Tag build publishes the Tumbleweed set

- **WHEN** a `v*` tag is pushed
- **THEN** the Tumbleweed build runs and its assets are attached to the
  release

#### Scenario: Rebuild from a published tag

- **WHEN** a maintainer dispatches the workflow with `source_ref=v4.0.1`
- **THEN** the build uses that ref

### Requirement: Installed payload matches the Leap package

The Tumbleweed package SHALL install the same application files as the
Leap package, including the desktop entry, AppStream metadata, icons,
translations, man page and README. It MUST NOT add generated HTML
documentation.

#### Scenario: Payload parity

- **WHEN** the file lists of the Leap and Tumbleweed packages are compared
- **THEN** they contain the same application files

#### Scenario: HTML documentation is not added

- **WHEN** the Tumbleweed package is inspected
- **THEN** it contains no generated `documentation.html`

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

### Requirement: RPM file lists own the package's site-packages directories

The generated `%files` list for every package in the openSUSE set SHALL own the
package's directories under the Python install tree, including the
version-named `*.dist-info` directory. Shared system directories such as
`/usr`, `/usr/lib`, `/usr/bin` and `/usr/share` SHALL remain unowned. An
upgrade SHALL therefore remove the previous version's `*.dist-info` directory.

#### Scenario: Leap package owns its metadata directory

- **WHEN** a Leap `scantpaper` RPM is inspected
- **THEN** its file list contains the version-named
  `site-packages/scantpaper-*.dist-info/` directory

#### Scenario: Tumbleweed package owns its metadata directory

- **WHEN** a Tumbleweed `scantpaper` RPM is inspected
- **THEN** its file list contains the version-named
  `site-packages/scantpaper-*.dist-info/` directory

#### Scenario: Upgrade removes the previous metadata directory

- **WHEN** a package built this way replaces a previous release that owned its
  own metadata directory
- **THEN** the previous version's `*.dist-info` directory is removed

#### Scenario: Shared system directories stay unowned

- **WHEN** the generated file list is inspected
- **THEN** it does not own `/usr`, `/usr/lib`, `/usr/bin` or `/usr/share`

### Requirement: CI rejects an RPM that does not own its metadata directory

The openSUSE build SHALL reject any built RPM whose file list does not contain
the version-named `*.dist-info/` directory it installs. The check SHALL name
the offending RPM and SHALL run for both the Leap and Tumbleweed artifact
sets.

#### Scenario: Leap set is checked

- **WHEN** the Leap artifact set is built
- **THEN** every RPM that installs a `*.dist-info` directory lists that
  directory in its file list

#### Scenario: Tumbleweed set is checked

- **WHEN** the Tumbleweed artifact set is built
- **THEN** every RPM that installs a `*.dist-info` directory lists that
  directory in its file list

#### Scenario: Unowned metadata fails the check

- **WHEN** a built RPM installs a `*.dist-info` directory without owning it
- **THEN** the check fails and names that RPM

### Requirement: Clean-room checks cover stale distribution metadata

Each openSUSE target's clean-room check SHALL create an empty stale
`scantpaper-*.dist-info` directory in the installed site-packages before
running the application. The application SHALL still start and report the
source ref's version through `scantpaper --version`.

#### Scenario: Leap install survives stale metadata

- **WHEN** an empty stale `scantpaper-*.dist-info` directory exists in the
  Leap clean-room install
- **THEN** `scantpaper --version` reports the source ref's version and exits
  successfully

#### Scenario: Tumbleweed install survives stale metadata

- **WHEN** an empty stale `scantpaper-*.dist-info` directory exists in the
  Tumbleweed clean-room install
- **THEN** `scantpaper --version` reports the source ref's version and exits
  successfully

#### Scenario: A crash or unknown fallback fails the check

- **WHEN** the application crashes or reports the unknown-version fallback
  with stale metadata present
- **THEN** the clean-room check fails and names the target

### Requirement: openSUSE RPM recommends the Tesseract OSD data

Every openSUSE Scantpaper RPM target SHALL recommend the distribution package
that provides Tesseract's OSD language data, so a default install with weak
dependencies enabled makes Auto-rotate available without a manual install.
The OSD data SHALL remain a weak dependency rather than a hard requirement.

#### Scenario: Default install provides the OSD data

- **WHEN** a Leap 16.0 or Tumbleweed Scantpaper RPM set is installed with
  zypper's default weak dependency handling
- **THEN** `tesseract-ocr-traineddata-osd` is installed
- **AND** Tesseract OSD data is reported as available

#### Scenario: Weak dependencies are disabled

- **WHEN** the Scantpaper RPM set is installed with weak dependencies
  disabled
- **THEN** the install succeeds without `tesseract-ocr-traineddata-osd`
- **AND** Auto-rotate is disabled with the startup warning about the missing
  OSD data

#### Scenario: Packaging test guards the recommendation

- **WHEN** the packaging tests read the openSUSE spec template
- **THEN** they assert that the template recommends
  `tesseract-ocr-traineddata-osd`

# nix-packaging Specification

## Purpose

Defines how ScantPaper is built, tested and installed with Nix from this
repository, and how CI verifies that build without publishing binaries.

## Requirements

### Requirement: Flake exposes a locked package for Linux

The repository SHALL provide `flake.nix` with a committed `flake.lock`
pinning its `nixpkgs` input, exposing `packages.<system>.scantpaper` and its
`default` alias for `x86_64-linux` and `aarch64-linux`, built from the
repository tree.

#### Scenario: Default package is ScantPaper

- **WHEN** the default package is evaluated on a supported Linux system
- **THEN** it builds the ScantPaper package from the checked-out source tree

#### Scenario: Both Linux systems are exposed

- **WHEN** the flake outputs are evaluated for `x86_64-linux` and
  `aarch64-linux`
- **THEN** each system exposes both `scantpaper` and `default`

#### Scenario: Nixpkgs input is locked

- **WHEN** the flake is evaluated
- **THEN** its `nixpkgs` input resolves to the revision recorded in the
  committed `flake.lock`

### Requirement: Package version tracks pyproject.toml

The Nix package SHALL derive its version from `[project] version` in
`pyproject.toml` and MUST NOT hardcode a second copy in the recipe. The
installed application SHALL report that version through
`scantpaper --version`.

#### Scenario: Version source is pyproject.toml

- **WHEN** the version in `pyproject.toml` changes
- **THEN** the Nix package version follows without editing a Nix file

#### Scenario: Installed application reports the project version

- **WHEN** the built application runs `scantpaper --version`
- **THEN** the output contains the version from `pyproject.toml`

#### Scenario: Hard-coded version fails the packaging test

- **WHEN** the Nix recipe contains a literal package version
- **THEN** the packaging test fails and names the recipe

### Requirement: Runtime tools are wrapped for the application

The installed entry point SHALL expose the external tools declared in
`src/scantpaper/dependencies.py` on its wrapped `PATH`, and the package SHALL
wrap GTK4 and PyGObject typelibs so the application starts without the user
setting `GI_TYPELIB_PATH` or `XDG_DATA_DIRS`.

#### Scenario: Required tools resolve through the wrapper

- **WHEN** the installed application runs
- **THEN** `imagemagick`, `tiffcp`, `cjb2`, `xdg-email`, `unpaper`,
  `tesseract` with OSD data, `qpdf`, `jbig2`, `poppler-utils` and Ghostscript
  are all available

#### Scenario: GTK4 typelibs are wrapped

- **WHEN** the installed application starts under Xvfb
- **THEN** GTK4 and PyGObject resolve without an undocumented environment
  setup

### Requirement: Runtime carries the patched python-sane

The Nix package SHALL depend on a `python-sane` build carrying
`packaging/fedora/python3-sane-snap-params-cache.patch` instead of the
unpatched nixpkgs build, so the Epson `epsonscan2` `snap()` fix is present.

#### Scenario: Patch is applied to python-sane

- **WHEN** the Nix recipe is built
- **THEN** it applies the shared `snap()` patch to a `python-sane` release
  that accepts it

#### Scenario: Installed sane module comes from the patched build

- **WHEN** the installed application imports `sane`
- **THEN** the module comes from the patched package rather than the
  unpatched nixpkgs dependency

### Requirement: Nix package installs generated metadata and translations

The Nix package SHALL generate the template, compile the approval-gated
catalogs and join the desktop and AppStream metadata in that order, then
install the joined metadata, the compiled translations discoverable by the
installed package, the full icon set, the README and the man page.

#### Scenario: Metadata generation runs in order

- **WHEN** the Nix package is built
- **THEN** `dev/generate_pot.py` runs before `dev/compile_mo.py`
- **AND** `dev/compile_mo.py` runs with `--approvals po/approvals` before
  `dev/join_metadata.py` runs with `--mo` and `--out-dir`

#### Scenario: Joined metadata carries approved translations

- **WHEN** the Nix package is built
- **THEN** its desktop entry and AppStream metainfo contain approved
  translations and omit fuzzy or unapproved ones

#### Scenario: Translations are discoverable

- **WHEN** the installed application looks for translations
- **THEN** it finds the compiled catalogs inside the installed package

#### Scenario: Install payload is complete

- **WHEN** the package output is inspected
- **THEN** it contains the icons, README, man page, desktop entry and
  AppStream metainfo

### Requirement: Nix build runs the functionality test suite strictly

Building the flake package SHALL run the upstream pytest suite inside the Nix
sandbox with fail-on-skip active, Xvfb, the German locale, gsettings schemas
and the external tools. It SHALL exclude only tests that require
developer-only tooling or the OpenSpec CLI.

#### Scenario: A test failure fails the Nix build

- **WHEN** an executed upstream test fails
- **THEN** the Nix build fails

#### Scenario: An unexpected skip fails the Nix build

- **WHEN** fail-on-skip is active and an included test is skipped
- **THEN** the Nix build fails

#### Scenario: Exclusions are limited to developer tooling

- **WHEN** the Nix package's disabled test paths are inspected
- **THEN** only `dev/tests` and `src/scantpaper/tests/test_openspec_specs.py`
  are excluded
- **AND** `src/scantpaper/tests/test_fail_on_skip.py` runs

### Requirement: Fail-on-skip tests run under an injected PYTHONPATH

The helper used by `test_fail_on_skip.py` SHALL prepend the repository `src`
directory to any existing `PYTHONPATH` instead of replacing it, so the tests
work both in a virtual environment and with Nix's injected dependency path.

#### Scenario: Existing PYTHONPATH is preserved

- **WHEN** the helper builds a subprocess environment and `PYTHONPATH` is
  already set
- **THEN** the resulting value starts with the repository `src` directory
- **AND** the previous entries remain after it

### Requirement: CI builds the flake without publishing

A GitHub Actions workflow SHALL run on `push`, `pull_request` and
`workflow_dispatch` with an optional `source_ref` input, install Nix and build
the default package with its tests using the selected ref. It MUST NOT upload
build artifacts or attach release assets.

#### Scenario: Pull request builds the flake

- **WHEN** a pull request is opened
- **THEN** the workflow runs `nix build` for the default package and reports
  its result

#### Scenario: Dispatch rebuilds a selected ref

- **WHEN** a maintainer dispatches the workflow with `source_ref=v4.2.0`
- **THEN** checkout and build use that ref

#### Scenario: Build failure fails the job

- **WHEN** `nix build` fails
- **THEN** the workflow job fails

#### Scenario: Nothing is published

- **WHEN** the workflow runs from any ref, including a tag
- **THEN** it uploads no artifact and creates or updates no release

### Requirement: Nix installation is documented

`README.md` and `packaging/nix/README.md` SHALL document installing from the
flake, using it as a NixOS input with `environment.systemPackages`, and
enabling SANE (`hardware.sane.enable`) with scanner group access. They SHALL
state that CI publishes no Nix binary, so ScantPaper builds locally while its
dependencies come from `cache.nixos.org`.

#### Scenario: Install commands are documented

- **WHEN** a Nix user reads the README installation section
- **THEN** it gives the `nix profile install` command and a NixOS flake input
  example

#### Scenario: Local source build is explained

- **WHEN** a user looks for a prebuilt Nix binary
- **THEN** the documentation explains that CI publishes none and that only
  ScantPaper and the patched `python-sane` build locally

#### Scenario: NixOS scanner setup is documented

- **WHEN** a NixOS user configures a scanner
- **THEN** the documentation names `hardware.sane.enable` and the `scanner`
  group

#### Scenario: Packaging notes describe the nixpkgs relationship

- **WHEN** a maintainer reads `packaging/nix/README.md`
- **THEN** it describes the recipe layout and how it relates to the nixpkgs
  package

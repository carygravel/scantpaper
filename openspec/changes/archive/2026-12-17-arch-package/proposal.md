# Proposal

## Why

Arch Linux, Manjaro and EndeavourOS users have no packaged scantpaper. The
only documented route is to install the native build dependencies by hand and
pip-install the wheel from a GitHub release; scantpaper is not on PyPI, and
nothing records the distribution package names the application actually needs
at runtime. The repository already maintains committed recipes for Debian,
Fedora and openSUSE; an AUR package gives the Arch family the same
one-command install from a reviewed recipe and reuses the existing build
steps.

## What Changes

- Add `packaging/arch/scantpaper/PKGBUILD`, an Arch source package that
  builds the release tag `v$pkgver` with the distribution's Python and
  installs the same payload as the Fedora spec: the wheel, the approved
  gettext catalogs, the joined desktop entry and AppStream metainfo, the
  icons and the help2man man page. HTML documentation is not generated,
  matching the openSUSE Tumbleweed decision (no pandoc build dependency).
- Keep the recipe distribution-native: dependencies use the unversioned
  package names (`python`, `python-sane`, `python-tesserocr`, `ocrmypdf`,
  `img2pdf`, `python-pikepdf`, `python-gobject`, `python-cairo`,
  `python-pillow`, and the tools invoked through `subprocess`), so the
  package follows Arch's current Python and needs no branch-specific
  variant. It depends on `python-python-iso639`, not the unrelated,
  unmaintained AUR `python-iso639` 0.4.5 that installs the same `iso639`
  module, and `packaging/arch/README.md` tells users to remove it if present.
- Add `packaging/arch/python-sane-snap/PKGBUILD`, a companion AUR package
  that rebuilds `python-sane` with the existing `snap()` patch for Epson
  `epsonscan2` scanners and provides/conflicts with `python-sane`, so Arch
  keeps the scanner behaviour of the Debian, Fedora and openSUSE packages.
  Upstreaming the patch remains a separate follow-up.
- Source the application from the release tag with a `git+` VCS source, so
  the committed PKGBUILD is valid as soon as the tag is pushed and needs no
  post-tag checksum commit. Its version is the project version:
  `dev/release.py` updates `pkgver` (and resets `pkgrel` to 1) alongside the
  three existing version files, and a test fails on drift.
- Add `packaging/arch/README.md` with the AUR publication steps
  (`makepkg --printsrcinfo > .SRCINFO`, copy the package directory) and the
  Manjaro `stable` lag caveat where an AUR dependency can lag a version
  floor.
- Add `.github/workflows/arch.yml`, triggered like the other package builds
  (`push`, `pull_request`, `workflow_dispatch` with `source_ref`), that in an
  Arch container builds the AUR dependency packages, builds both packages
  with `makepkg`, installs them, runs `scantpaper --version`, imports the
  runtime modules, and validates the desktop file and AppStream metadata.
- Document the Arch and Manjaro install in `README.md`.

## Capabilities

### New Capabilities

- `arch-packaging`: Produces a source-build AUR package and its companion
  patched `python-sane` package for Arch Linux, Manjaro and EndeavourOS from
  committed recipes, with CI verifying installability and release-time
  version parity.

### Modified Capabilities

- `release-tooling`: Release preparation now also sets the Arch PKGBUILD
  `pkgver` and resets `pkgrel`, making the PKGBUILD the fourth release-version
  file.

## Impact

New files: `packaging/arch/scantpaper/PKGBUILD`,
`packaging/arch/python-sane-snap/PKGBUILD`,
`packaging/arch/python-sane-snap/python-sane-snap-params-cache.patch`,
`packaging/arch/README.md`, `.github/workflows/arch.yml` and
`src/scantpaper/tests/test_packaging_arch.py`.

Modified: `dev/release.py`, `dev/tests/test_release.py`,
`release_procedure.md` and `README.md`. No application runtime, UI or
dependency changes.

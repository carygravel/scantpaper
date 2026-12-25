# Proposal

## Why

Arch Linux, Manjaro and EndeavourOS users have no binary install set from the
project. The repository documents an AUR publication step, but the project has
never published its recipes there - the existing `scantpaper` AUR package is an
unrelated third-party package. Publishing a tag-built archive on GitHub gives
the Arch family the same one-download install as Fedora and openSUSE, whose
rolling-release caveats we already accept for Tumbleweed and Debian testing.

## What Changes

- On a tag push, `.github/workflows/arch.yml` SHALL assemble one
  `scantpaper-<version>-arch-x86_64.tar.gz` containing the complete runtime set
  CI already builds - `scantpaper`, `python-sane-snap`, `python-tesserocr`,
  `python-python-iso639`, `python-fpdf2`, `ocrmypdf` and `jbig2enc` - together
  with `SHA256SUMS` and an `INSTALL.txt` naming a single `pacman -U` command,
  and SHALL attach it to the GitHub release with the release-notes body. The
  workflow keeps its Actions artifact for CI and asserts the tagged version.
  Branch and pull-request builds MUST NOT publish.
- Keep `packaging/arch/` recipes as the CI build inputs; `dev/release.py`
  continues to update the PKGBUILD `pkgver`.
- Remove AUR publication instructions from `release_procedure.md`,
  `packaging/arch/README.md` and `README.md`. Replace the AUR installation
  docs with the GitHub archive route. Remove the AUR publication step from the
  release procedure and add Arch to the rebuild-dispatch list.
- Extend the release-bundle tooling (or add an Arch equivalent) to package the
  `.pkg.tar.zst` set with checksums and an install note.
- Update the `release-assets` and `arch-packaging` specs, the release body and
  the tests that assert the workflow and documentation text.

There are no AUR entries of this project to delete; the third-party
`scantpaper` package maintained by `ahp` is unaffected.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release-assets`: Adds the self-contained Arch release archive, its checksum
  and install note, its tag-only publication, and the Arch command in the
  release body's Downloads section.
- `arch-packaging`: Changes Arch distribution from planned AUR source
  publication to a tag-built GitHub binary archive, including its dependency
  bundling, install command and documentation.

## Impact

Modified: `.github/workflows/arch.yml`, `dev/make_release_bundle.py` (or a new
Arch bundler), `.github/release-notes.md`, `release_procedure.md`,
`packaging/arch/README.md`, `README.md`,
`src/scantpaper/tests/test_release_assets.py`,
`src/scantpaper/tests/test_packaging_arch.py`,
`dev/tests/test_make_release_bundle.py` and the two affected capabilities'
specs and deltas.

No application runtime, UI or Python dependency changes.

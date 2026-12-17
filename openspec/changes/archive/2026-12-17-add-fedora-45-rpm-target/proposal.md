# Proposal

## Why

Fedora 45 is the current Fedora release, but the release assets only cover
Fedora 43 and 44. A Fedora 45 user who installs the wheel gets the
distribution's unpatched `python-sane`, which fails on Epson `epsonscan2`
scanners with `Invalid argument` (issue #133), and the RPM archive that
carries the local `snap()` fix is not built for their release.

## What Changes

- Add Fedora 45 to the Fedora RPM build matrix so a tagged release
  publishes a `fedora-45` archive like the existing `fedora-43` and
  `fedora-44` ones.
- Add `fedora-45` to the release bundler's target list, the release body
  and the install documentation.
- Extend the packaging tests to cover the new target.
- Keep Fedora 43 and 44 in the matrix.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release-assets`: the supported RPM target list gains Fedora 45, so a
  tag publishes one Fedora 45 archive alongside the existing targets.

## Impact

- `.github/workflows/fedora.yml` build matrix.
- `dev/make_release_bundle.py` target map.
- `README.md`, `.github/release-notes.md`, `release_procedure.md`.
- `src/scantpaper/tests/test_release_assets.py` and
  `dev/tests/test_make_release_bundle.py`.
- The locally rebuilt Fedora dependency RPMs (`python3-sane`,
  `python3-cysignals`, `python3-tesserocr`, `python3-iso639`) must build
  against Fedora 45's Python 3.15 toolchain; the first CI run on
  `fedora:45` is the validation.

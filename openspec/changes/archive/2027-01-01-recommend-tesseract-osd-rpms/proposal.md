# Proposal

## Why

After installing the Scantpaper RPM on Fedora, Auto-rotate is disabled until
the user manually installs `tesseract-osd`, because Fedora splits the
Tesseract OSD data out of the engine and English language packages. openSUSE
makes the same split, so its RPM has the same gap.

## What Changes

- Recommend the distribution's Tesseract OSD data package from the Fedora
  and openSUSE Scantpaper RPM specs so a default install provides the
  Auto-rotate language data.
- Test the recommendations so a packaging refactor cannot drop them again.
- Verify the OSD package and `osd_available()` in the RPM build workflows.
- Document the weak dependency in `README.md` and add a `changelog.md`
  entry closing issue #151.
- Keep OSD optional: installing with weak dependencies disabled still leaves
  Auto-rotate disabled with the existing startup warning.

## Capabilities

### New Capabilities

- `fedora-packaging`: Declares the runtime dependencies the Fedora RPM
  recommends so default installs provide the optional Scantpaper features.

### Modified Capabilities

- `opensuse-packaging`: The openSUSE RPM recommends the Tesseract OSD data
  package so Auto-rotate works after a default install.

## Impact

Affected files: `packaging/fedora/scantpaper.spec`,
`packaging/opensuse/scantpaper.spec`,
`src/scantpaper/tests/test_packaging_versions.py`,
`.github/workflows/fedora.yml`,
`.github/workflows/opensuse.yml`,
`.github/workflows/opensuse-tumbleweed.yml`,
`README.md` and `changelog.md`. No application code or new dependency is
introduced.

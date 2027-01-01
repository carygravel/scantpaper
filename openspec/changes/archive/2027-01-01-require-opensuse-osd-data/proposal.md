# Proposal

## Why

Installing the openSUSE release archive with zypper does not pull in
`tesseract-ocr-traineddata-osd` from a `Recommends` dependency, because
zypper ignores recommendations on locally installed RPMs. The openSUSE CI
verification and archive users therefore still lack the Tesseract OSD data
needed by Auto-rotate.

## What Changes

- Make `tesseract-ocr-traineddata-osd` a hard `Requires` in the openSUSE
  Scantpaper spec template.
- Update the packaging test, README notes and changelog entry to match the
  required dependency.
- Keep the Fedora recommendation unchanged; dnf installs weak dependencies
  of local RPMs from enabled repositories.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `opensuse-packaging`: Replace the OSD-data recommendation requirement with
  a hard dependency so archive installs provide the data automatically.

## Impact

Affected files: `packaging/opensuse/scantpaper.spec`,
`src/scantpaper/tests/test_packaging_versions.py`, `README.md` and
`changelog.md`. The openSUSE workflow checks remain unchanged.

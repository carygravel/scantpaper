# Spec Delta

## ADDED Requirements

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

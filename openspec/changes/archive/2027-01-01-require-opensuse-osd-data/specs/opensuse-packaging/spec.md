# Spec Delta

## REMOVED Requirements

### Requirement: openSUSE RPM recommends the Tesseract OSD data

**Reason**: zypper ignores `Recommends` on locally installed RPMs, so the
release archive left `tesseract-ocr-traineddata-osd` absent.

**Migration**: Replaced by the hard requirement that openSUSE RPMs require
the Tesseract OSD data package.

## ADDED Requirements

### Requirement: openSUSE RPM requires the Tesseract OSD data

Every openSUSE Scantpaper RPM target SHALL require the distribution package
that provides Tesseract's OSD language data, so installing the release
archive makes Auto-rotate available without a manual install or an extra
zypper flag.

#### Scenario: Archive install provides the OSD data

- **WHEN** a Leap 16.0 or Tumbleweed Scantpaper RPM set is installed with
  zypper from local RPM files
- **THEN** `tesseract-ocr-traineddata-osd` is installed
- **AND** Tesseract OSD data is reported as available

#### Scenario: Packaging test guards the requirement

- **WHEN** the packaging tests read the openSUSE spec template
- **THEN** they assert that the template requires
  `tesseract-ocr-traineddata-osd`

# fedora-packaging Specification

## Purpose

Declares the runtime packages the Fedora Scantpaper RPM recommends so a
default install provides the optional features without manual package
installation.

## Requirements

### Requirement: Fedora RPM recommends the Tesseract OSD data

The Fedora Scantpaper RPM SHALL recommend the distribution package that
provides Tesseract's OSD language data, so a default install with weak
dependencies enabled makes Auto-rotate available without a manual install.
The OSD data SHALL remain a weak dependency rather than a hard requirement.

#### Scenario: Default install provides the OSD data

- **WHEN** the Fedora Scantpaper RPM is installed with dnf's default weak
  dependency handling
- **THEN** `tesseract-osd` is installed
- **AND** Tesseract OSD data is reported as available

#### Scenario: Weak dependencies are disabled

- **WHEN** the Fedora Scantpaper RPM is installed with weak dependencies
  disabled
- **THEN** the install succeeds without `tesseract-osd`
- **AND** Auto-rotate is disabled with the startup warning about the missing
  OSD data

#### Scenario: Packaging test guards the recommendation

- **WHEN** the packaging tests read the Fedora spec template
- **THEN** they assert that the template recommends `tesseract-osd`

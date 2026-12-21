# Spec Delta

## MODIFIED Requirements

### Requirement: Version reporting uses the resolved string

The application SHALL use the resolved version string for the command-line
`--version` output, the window title, the About dialog, saved PDF metadata and
saved hOCR `ocr-system` metadata. When the unknown-version string is resolved,
those surfaces SHALL present it without raising.

#### Scenario: Version option reports a valid version

- **WHEN** the application is run with `--version` and a valid installed
  version is resolved
- **THEN** it prints `scantpaper <version>` and exits successfully

#### Scenario: Version option reports the fallback

- **WHEN** the application is run with `--version` and the unknown-version
  string is resolved
- **THEN** it prints the unknown-version string instead of raising

#### Scenario: Startup succeeds with the fallback

- **WHEN** the application starts while the unknown-version string is resolved
- **THEN** the main window opens

#### Scenario: Canvas hOCR export reports the resolved version

- **WHEN** a page's text layer is exported as hOCR and the resolved version is
  `4.0.4`
- **THEN** the hOCR header's `ocr-system` metadata names `scantpaper 4.0.4`
- **AND** the header does not contain the literal placeholder
  `$Gscan2pdf::Canvas::VERSION`

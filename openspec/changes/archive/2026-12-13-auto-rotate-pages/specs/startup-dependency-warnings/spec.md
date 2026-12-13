# Spec Delta

## ADDED Requirements

### Requirement: Startup warning for missing OSD language data

On startup, when Tesseract is installed but its language list does not contain
the `osd` language, the warning SHALL state that Auto-rotate requires the
Tesseract OSD language data. The warning SHALL NOT mention OSD language data
when Tesseract itself is missing.

#### Scenario: OSD language data is missing

- **WHEN** the application starts, Tesseract is installed, and its language
  list does not contain `osd`
- **THEN** the startup warning SHALL mention that Auto-rotate requires the
  Tesseract OSD language data

#### Scenario: OSD language data is installed

- **WHEN** the application starts and Tesseract's language list contains `osd`
- **THEN** the startup warning SHALL NOT mention OSD language data

#### Scenario: Tesseract itself is missing

- **WHEN** the application starts and Tesseract is not installed
- **THEN** the startup warning SHALL say that OCR requires Tesseract
- **AND** it SHALL NOT additionally warn about OSD language data

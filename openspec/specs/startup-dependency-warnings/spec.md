# Startup Dependency Warnings

## Purpose

Describe how the application warns the user at startup about programs required
by its tools that are not installed.

## Requirements

### Requirement: Startup warning for missing dependencies

On startup the application SHALL warn the user about programs required by
its tools that are not installed, including the JBIG2 encoder (`jbig2`)
needed for JBIG2 PDF compression.

#### Scenario: JBIG2 encoder missing

- **WHEN** the application starts and the `jbig2` encoder is not installed
- **THEN** the startup warning SHALL mention that JBIG2 PDF compression
  requires jbig2

#### Scenario: JBIG2 encoder installed

- **WHEN** the application starts and the `jbig2` encoder is installed
- **THEN** the startup warning SHALL NOT mention the JBIG2 encoder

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

# Spec Delta

## MODIFIED Requirements

### Requirement: Estimate output size before conversion

Before writing any pages to disk, the save operation SHALL estimate the total
output PDF size from the encoded output stream for an indexed palette page, and
SHALL otherwise keep the existing rule: the encoded stream for a non-resampled
JPEG or JPEG 2000 page, and the source image's dimensions and pixel format for
every other page.

#### Scenario: Size estimated from the palette output

- **WHEN** the user initiates a PDF save and a page is written as an indexed
  palette PNG
- **THEN** the per-page estimate SHALL use that file's size

#### Scenario: Size estimated from image metadata

- **WHEN** the user initiates a PDF save and a page's temporary file holds
  uncompressed pixel data, such as the PNM input for Group 4 or JBIG2 encoding
- **THEN** the system SHALL compute a per-page size estimate using image
  width, height, and pixel format before converting any images

#### Scenario: Existing JPEG estimate is unchanged

- **WHEN** the user initiates a PDF save for a JPEG page
- **THEN** a non-resampled page SHALL use the encoded file's size
- **AND** a resampled page SHALL keep the pixel-based estimate

# Spec Delta

## ADDED Requirements

### Requirement: The test font can be configured with a file path

The test suite SHALL resolve the font it uses to draw text from
`SCANTPAPER_TEST_FONT` when it is set. The value SHALL be treated as a
path to a font file, and the suite SHALL load that file at the size each
test requests. The override SHALL apply to every Pillow-drawn test
image.

#### Scenario: The override selects the font

- **WHEN** `SCANTPAPER_TEST_FONT` names a loadable font file and a test
  draws text
- **THEN** the test uses that font at the requested size

#### Scenario: Every Pillow-drawn test image honors the override

- **WHEN** the override is set and both the qbfox image and the PDF
  canary draw text
- **THEN** both use the overridden font

### Requirement: An invalid override fails loudly

When `SCANTPAPER_TEST_FONT` is set, the suite SHALL validate it before
any test runs. If the path is missing, unreadable, or cannot be loaded
as a font, the run SHALL fail with an error that names the variable and
the path. The suite SHALL NOT fall back to another font or to Pillow's
default.

#### Scenario: A missing file fails the run

- **WHEN** the variable names a path that does not exist
- **THEN** the run fails before any test runs
- **AND** the error names the variable and the path

#### Scenario: A file that is not a font fails the run

- **WHEN** the variable names an existing file that cannot be loaded as
  a font
- **THEN** the run fails
- **AND** the error names the variable and the path

#### Scenario: An invalid override never falls back

- **WHEN** the override is invalid
- **THEN** no test runs with a fallback font

### Requirement: The fallback chain is preserved when the override is unset

When `SCANTPAPER_TEST_FONT` is unset, the suite SHALL use the existing
discovery order: the known system font paths, then `fc-match` for a
regular sans font, then Pillow's default font. It SHALL use the first
source that loads.

#### Scenario: A known system path wins

- **WHEN** a known system font path loads
- **THEN** the suite uses it
- **AND** fontconfig is not asked for a font

#### Scenario: Fontconfig supplies a font

- **WHEN** no known system font path loads
- **THEN** the suite uses the `fc-match` result

#### Scenario: Pillow's default is the last resort

- **WHEN** no system path or fontconfig result loads
- **THEN** the suite uses Pillow's default font

### Requirement: The override is documented

The testing documentation SHALL name `SCANTPAPER_TEST_FONT`, state that
it names a font file, and state that an invalid value fails the run
instead of falling back. It SHALL also state that an unset value keeps
the system-path, fontconfig and Pillow fallback order.

#### Scenario: A packager finds the override

- **WHEN** a packager reads the testing documentation
- **THEN** it names the variable and its file-path contract
- **AND** it states the loud failure and the unset fallback order

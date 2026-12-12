# scan-profile-editor Specification

## Purpose

Presents a saved scan profile as a readable summary: each backend and frontend
option with its current value, in aligned columns, so a user can see what the
profile will apply before using it.

## Requirements

### Requirement: Backend options show their value

The profile editor SHALL show every backend option in the profile with its
human-readable title and its current value, formatted according to the option
type.

#### Scenario: Boolean option

- **WHEN** the editor shows a boolean backend option whose stored value is
  true or false
- **THEN** its value cell shows **On** or **Off** respectively

#### Scenario: Numeric option

- **WHEN** the editor shows an integer or fixed-point backend option
- **THEN** its value cell shows the number using the locale's decimal
  separator, at the driver's full precision for fractional values, without a
  decimal part when the value is whole
- **AND** the option's unit is shown when the driver reports one

#### Scenario: String option

- **WHEN** the editor shows a string or enumerated backend option
- **THEN** its value cell shows the stored text, translated through the driver
  string catalog where a translation exists

#### Scenario: Multi-value option

- **WHEN** the editor shows a backend option whose stored value is a list of
  values
- **THEN** its value cell shows the values separated by a comma and a space

#### Scenario: Option without a value

- **WHEN** the editor shows a backend option that has no stored value, such as
  a button or action option
- **THEN** its value cell is empty and does not show placeholder text such as
  `None`

### Requirement: Frontend options show a human-readable label and value

The profile editor SHALL label every frontend option with a translated,
human-readable name instead of its internal key, and SHALL show its value.

#### Scenario: Paper size

- **WHEN** the editor shows the `paper` frontend option whose value is `A4`
- **THEN** the row is labelled **Paper size** and its value cell shows `A4`

#### Scenario: Number of pages

- **WHEN** the editor shows the `num_pages` frontend option whose value is `1`
- **THEN** the row is labelled **Number of pages** and its value cell shows `1`

#### Scenario: Unknown frontend option

- **WHEN** the editor shows a frontend option whose key has no known label
- **THEN** the row is labelled with a human-readable form of the key rather
  than the raw key, and its value cell shows the stored value

### Requirement: Named frontend values are shown by name

The profile editor SHALL show a frontend value that has a defined meaning by
its translated name rather than by its raw stored form.

#### Scenario: Manual paper

- **WHEN** the editor shows a `paper` frontend option whose value is `None`
- **THEN** its value cell shows **Manual**

#### Scenario: Unbounded page count

- **WHEN** the editor shows a `num_pages` frontend option whose value is `0`
- **THEN** its value cell shows **Scan all pages**

### Requirement: Profile rows form aligned columns

The profile editor SHALL arrange each option row in three aligned columns:
option title, value and remove control, with the remove control at the trailing
edge, consistent spacing between columns and rows, and natural row height.

#### Scenario: Columns align across rows

- **WHEN** the editor shows more than one option row
- **THEN** the option titles share one column, the values share the next
  column, and the remove controls share the trailing column

#### Scenario: Rows keep their natural height

- **WHEN** the editor dialog is taller than its option rows require
- **THEN** every row keeps the height its content requires
- **AND** the surplus appears below the last row

### Requirement: Values are read-only

The profile editor SHALL present each value as non-editable text; the only
control attached to an option row SHALL be its remove control.

#### Scenario: A value cannot be edited

- **WHEN** the editor shows an option row
- **THEN** its value is displayed as text with no entry, spin button, combo box
  or switch
- **AND** the row still offers the control that removes the option

### Requirement: Missing backend options do not break the editor

When the profile being edited references a backend option that the current
device does not provide, the profile editor SHALL still open and SHALL show the
stored name and value for that row.

#### Scenario: Profile references an unavailable option

- **WHEN** the user opens the editor for a profile that contains an option the
  current device no longer offers
- **THEN** the editor opens without an error
- **AND** the unavailable option appears with its stored name and value
- **AND** the other options render normally and every row can be removed

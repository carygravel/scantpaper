# scan-option-widgets Specification

## Purpose

Defines how the scan dialog presents SANE scan options: read-only rows for
vector-valued options the current scanner binding cannot edit, and scalar
controls that follow the device when it reloads its option list.

## Requirements

### Requirement: Vector options are identified from the descriptor

The scan dialog SHALL treat an option as vector-valued only when its SANE
type is integer or fixed-point and its descriptor size is greater than one
SANE word. A string option's size is its maximum length and a boolean's
size is one word, so neither SHALL be treated as vector-valued.

#### Scenario: Integer value spanning one word

- **WHEN** the device reports an integer option whose descriptor size is one
  SANE word
- **THEN** the dialog does not treat it as vector-valued and offers its
  normal editable control

#### Scenario: Integer value spanning several words

- **WHEN** the device reports an integer option whose descriptor size is six
  SANE words
- **THEN** the dialog treats it as vector-valued

#### Scenario: Fixed-point value spanning several words

- **WHEN** the device reports a fixed-point option whose descriptor size is
  more than one SANE word
- **THEN** the dialog treats it as vector-valued

#### Scenario: Long string value

- **WHEN** the device reports a string option whose descriptor size is 97
  bytes
- **THEN** the dialog does not treat it as vector-valued and offers its
  normal editable control

#### Scenario: Boolean value

- **WHEN** the device reports a boolean option whose descriptor size is one
  SANE word
- **THEN** the dialog does not treat it as vector-valued and offers its
  normal switch

### Requirement: Vector options are shown as a disabled row

A vector-valued option SHALL be presented as a disabled row showing its
title, the number of values declared by its descriptor, and the driver
description as a tooltip. The count SHALL be translated and use the plural
form appropriate to the number. The row SHALL contain no control that can
change the option.

#### Scenario: Gamma table row

- **WHEN** the device reports an integer option titled **Gamma table** whose
  descriptor declares 256 values
- **THEN** the scan dialog shows a disabled row labelled **Gamma table**
  whose value reads **256 values**
- **AND** the row offers no spin button, entry or other editable control

#### Scenario: Vector with a range constraint

- **WHEN** the device reports a six-value integer option constrained to a
  range
- **THEN** the scan dialog shows it as a disabled row with a count of six
- **AND** does not show a spin button for it

#### Scenario: Vector with a word-list constraint

- **WHEN** the device reports a six-value integer option constrained to a
  word list
- **THEN** the scan dialog shows it as a disabled row with a count of six
- **AND** does not show a combo box for it

#### Scenario: Inactive vector

- **WHEN** the device reports a vector-valued option that is currently
  inactive
- **THEN** the scan dialog still shows its disabled row and count

#### Scenario: Driver description is available

- **WHEN** the pointer rests over a disabled vector row
- **THEN** the driver's description of the option is shown as a tooltip

### Requirement: Vector options never receive a value

The scan dialog SHALL NOT send a value for a vector-valued option to the
backend, whether the value comes from a control, a saved default or an
imported profile. It SHALL log that the value was ignored and SHALL NOT
retain the value in the current scan options.

#### Scenario: Imported profile contains a vector value

- **WHEN** the user applies a profile that contains a value for a
  vector-valued option
- **THEN** no set request is sent for that option
- **AND** a log entry names the option and states that its value was ignored
- **AND** the other options in the profile are still applied

#### Scenario: Saved default contains a scalar for a vector option

- **WHEN** the saved defaults contain a single value for a vector-valued
  option
- **THEN** no set request is sent for that option
- **AND** the value is not written back to the saved defaults

### Requirement: Scalar controls follow a device reload

After the backend reloads its option list, the scan dialog SHALL refresh
each scalar option's control from the new descriptor and current value,
including spin-button bounds, enumerated choices, displayed value and row
sensitivity. Refreshing SHALL NOT send the value back to the backend. A
vector option SHALL remain a disabled row and its count SHALL follow the
new descriptor.

#### Scenario: Spin-button bounds change

- **WHEN** a reload changes a numeric option's allowed range
- **THEN** the existing spin button adopts the new minimum and maximum
- **AND** shows the option's current value within that range

#### Scenario: Enumerated choices change

- **WHEN** a reload changes the permitted values of an option shown as a
  combo box
- **THEN** the combo box lists exactly the new permitted values
- **AND** shows the option's current value

#### Scenario: Default value changes

- **WHEN** a reload changes the current value of a scalar option that the
  user has not set in the current scan options
- **THEN** the option's control shows the new value

#### Scenario: Sensitivity changes

- **WHEN** a reload makes an option inactive or active
- **THEN** its row becomes insensitive or sensitive to match

#### Scenario: Vector count changes

- **WHEN** a reload changes the number of values declared for a vector
  option
- **THEN** its disabled row shows the new count

#### Scenario: Refresh does not write back

- **WHEN** the scan dialog refreshes controls after a reload
- **THEN** no set request is sent to the backend for the refreshed values

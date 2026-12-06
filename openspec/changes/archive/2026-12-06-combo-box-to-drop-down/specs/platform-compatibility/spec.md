# Spec Delta

## ADDED Requirements

### Requirement: The deprecated combo widgets are not used

The application SHALL render its drop-downs with `Gtk.DropDown` and
`Gtk.StringList` and SHALL NOT call the deprecated `Gtk.ComboBox` or
`Gtk.ComboBoxText` APIs.

#### Scenario: A drop-down keeps its selection behaviour

- **WHEN** a dialog sets or reads a combo value
- **THEN** the value SHALL be selected by index or text as before
- **AND** the `changed` callback SHALL still fire

#### Scenario: No combo deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no combo deprecation warning
- **AND** the combo entries SHALL be absent from the warning allowlist

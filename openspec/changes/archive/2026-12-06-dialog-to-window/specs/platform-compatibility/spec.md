# Spec Delta

## ADDED Requirements

### Requirement: The deprecated dialog widget is not used

The application SHALL build its dialogs on `Gtk.Window` and SHALL NOT
call the deprecated `Gtk.Dialog` APIs.

#### Scenario: A dialog returns a response

- **WHEN** the user confirms or cancels a dialog
- **THEN** the waiting caller SHALL receive the same response code
- **AND** the dialog SHALL hide or destroy as before

#### Scenario: Escape and the default widget still work

- **WHEN** the user presses Escape or activates the default widget
- **THEN** the dialog SHALL close or confirm as before

#### Scenario: No dialog deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no dialog deprecation warning
- **AND** the dialog entries SHALL be absent from the warning allowlist

# Spec Delta

## MODIFIED Requirements

### Requirement: The deprecated entry completion is not used

The application SHALL provide metadata suggestions with a `Gtk.Popover`
and SHALL NOT call the deprecated `Gtk.EntryCompletion` APIs.

#### Scenario: Suggestions match and insert

- **WHEN** the user types into a metadata field
- **THEN** the popup SHALL list the matching suggestions
- **AND** activating one SHALL insert the same value as before

#### Scenario: Typing shows the popup

- **WHEN** the user types into a metadata field that has matching
  suggestions
- **THEN** the popup SHALL be presented while the field has keyboard
  focus
- **AND** it SHALL stay visible as typing continues

#### Scenario: The popup does not take keyboard focus

- **WHEN** the popup is shown while the user types
- **THEN** the field SHALL keep the keyboard focus
- **AND** the user SHALL be able to keep typing without dismissing it

#### Scenario: An empty saved suggestion is not listed

- **WHEN** a saved suggestion is an empty string
- **THEN** the popup SHALL NOT list it

#### Scenario: Keyboard navigation works

- **WHEN** the popup is open and the user presses Up, Down, Enter, or
  Escape
- **THEN** the selection SHALL move, accept, or dismiss as before

#### Scenario: No completion deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no entry-completion deprecation warning
- **AND** the completion entries SHALL be absent from the allowlist

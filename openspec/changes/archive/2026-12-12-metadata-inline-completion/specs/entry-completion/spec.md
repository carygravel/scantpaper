# Spec Delta

## ADDED Requirements

### Requirement: Inline preview of the best matching suggestion

A metadata completion entry SHALL preview the rest of the best suggestion
in the field itself, as well as listing the matches in the popup. The
preview SHALL be the unmatched remainder of the highest-ranked suggestion
that begins with the typed text, ignoring case, and it SHALL be selected
so that further typing replaces it.

#### Scenario: Preview shows the unmatched remainder

- **WHEN** the user has typed "Jo" into a metadata field
- **AND** the suggestions include "John Smith"
- **THEN** the field SHALL contain "John Smith"
- **AND** "hn Smith" SHALL be selected

#### Scenario: Typing replaces the preview

- **WHEN** a preview is selected and the user types a character
- **THEN** the typed character SHALL replace the preview
- **AND** a new preview SHALL be offered for the resulting text

#### Scenario: Enter commits the preview

- **WHEN** a preview is selected and the user presses Enter
- **THEN** the field SHALL keep the completed text
- **AND** the cursor SHALL move to the end of it

#### Scenario: Leaving the field commits the preview

- **WHEN** a preview is selected and the field loses focus
- **THEN** the field SHALL keep the completed text

#### Scenario: Escape discards the preview

- **WHEN** a preview is selected and the user presses Escape
- **THEN** the field SHALL contain only the text the user typed
- **AND** the popup SHALL be dismissed without closing the save dialog

#### Scenario: Backspace or Delete removes the preview

- **WHEN** a preview is selected and the user presses Backspace or Delete
- **THEN** the preview SHALL be removed
- **AND** the typed text SHALL remain

#### Scenario: No preview for a mid-text match

- **WHEN** the typed text matches a suggestion only in the middle of it
- **THEN** the field SHALL NOT gain a preview
- **AND** the popup SHALL still list the match

#### Scenario: Programmatically filled text is not previewed

- **WHEN** the save dialog fills a metadata field itself
- **THEN** the field SHALL NOT gain a preview

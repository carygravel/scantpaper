# entry-completion

## Purpose

Metadata completion entries in the save dialog surface previously used
values while the user types, matching the typed text anywhere in a
suggestion and ranking prefix matches above substring matches.

## Requirements

### Requirement: Substring matching

An `EntryCompletion` SHALL match a suggestion when the text entered in the
entry occurs anywhere within the suggestion, rather than only at the start.
Matching SHALL be case-insensitive.

#### Scenario: Text occurs in the middle of a suggestion
- **WHEN** the entry contains "vox"
- **AND** the suggestions include "La Voz de Galicia" and "voxel"
- **THEN** both suggestions SHALL match

#### Scenario: Case-insensitive match
- **WHEN** the entry contains "br"
- **AND** the suggestions include "Brian" and "Sabrina"
- **THEN** both suggestions SHALL match

#### Scenario: No match
- **WHEN** the entry contains "xyz"
- **AND** no suggestion contains "xyz"
- **THEN** no suggestion SHALL match

### Requirement: Prefix-first ranking

When more than one suggestion matches, suggestions whose start matches the
entered text SHALL be ordered before suggestions that match only in the
middle. Exact matches SHALL rank highest. Suggestions that do not match at
all SHALL NOT appear.

#### Scenario: Prefix matches before substring matches
- **WHEN** the entry contains "br"
- **AND** the suggestions include "Brian", "Sabrina", and "breeze"
- **THEN** "Brian" and "breeze" SHALL be ordered before "Sabrina"

#### Scenario: Exact match ranks first
- **WHEN** the entry contains "Brian"
- **AND** the suggestions include "Sabrina", "Brian", and "Brianna"
- **THEN** "Brian" SHALL be the first suggestion

#### Scenario: Inline completion uses the top-ranked match
- **WHEN** the entry contains "br"
- **AND** the suggestions include "Sabrina" and "Brian"
- **THEN** the inline completion SHALL complete to a prefix match ("Brian")

### Requirement: Ranking applies to all metadata suggestion fields

The substring matching and prefix-first ranking SHALL apply to the title,
author, subject, and keywords suggestion entries in the save dialog.

#### Scenario: Author suggestions ranked
- **WHEN** the author entry contains "jo"
- **AND** the author suggestions include "John Smith" and "Dejo"
- **THEN** "John Smith" SHALL be ordered before "Dejo"

#### Scenario: Keyword suggestions ranked
- **WHEN** the keywords entry contains "scan"
- **AND** the keyword suggestions include "scanned document" and "rescan"
- **THEN** "scanned document" SHALL be ordered before "rescan"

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

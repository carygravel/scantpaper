# Spec Delta

## ADDED Requirements

### Requirement: Discarding redo history reclaims unreferenced rows

When the redo branch of the undo history is discarded, the system SHALL remove
any `page` rows that no remaining action references, and then any `image` rows
that no remaining `page` references. A page or image referenced by a retained
action SHALL be kept, so undo can still restore it.

#### Scenario: A discarded page addition is removed

- **WHEN** a page is added, the addition is undone, and a new edit discards the
  redo branch
- **THEN** the page row and the image row only that discarded action
  referenced SHALL be removed

#### Scenario: A discarded page version is removed

- **WHEN** a page content edit is undone and a new edit discards the redo
  branch
- **THEN** the page row created by the discarded edit SHALL be removed

#### Scenario: A shared image survives a discarded page version

- **WHEN** a discarded page version shares its stored image with a page that a
  retained action still references
- **THEN** the discarded page row SHALL be removed
- **AND** the shared image row SHALL remain

#### Scenario: Pages retained by an older action survive

- **WHEN** a page has been deleted from the current action but an older
  retained action still references it
- **THEN** discarding a later redo branch SHALL NOT remove that page or its
  image

#### Scenario: Normal editing does not sweep the history

- **WHEN** a page operation records a new action without discarding redo
  history
- **THEN** no reclamation sweep SHALL run

### Requirement: Reopening a session repairs unreferenced rows

Opening a session SHALL remove page rows that no recorded action references,
and then image rows that no remaining page references, so sessions written
with unreferenced rows are repaired when next opened.

#### Scenario: A session with unreferenced rows is cleaned on open

- **WHEN** a session file contains a page and image row that no recorded
  action references
- **THEN** opening the session SHALL remove those rows

#### Scenario: A clean session is unchanged

- **WHEN** every page and image row in a session is referenced by a recorded
  action
- **THEN** opening the session SHALL leave those rows intact

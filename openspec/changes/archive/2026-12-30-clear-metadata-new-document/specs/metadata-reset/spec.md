# Spec Delta

## Purpose

Controls whether pre-filled document metadata from the previous save is cleared
when the current document ends, and how that preference is configured.

## ADDED Requirements

### Requirement: Preference enables automatic metadata reset

The General options page of Edit -> Preferences SHALL include a checkbox
labelled **Clear metadata when starting a new document**. It SHALL be off by
default, SHALL persist across sessions, and SHALL NOT clear metadata merely by
being enabled.

#### Scenario: Checkbox is shown in General options
- **WHEN** the user opens Edit -> Preferences
- **THEN** the General options page includes the **Clear metadata when starting
  a new document** checkbox
- **AND** the checkbox is off with a default configuration

#### Scenario: Preference persists across sessions
- **WHEN** the user enables the checkbox and closes the Preferences dialog
- **THEN** the setting is stored in the configuration
- **AND** the checkbox is still enabled after restarting the application

#### Scenario: Enabling the preference does not clear immediately
- **WHEN** stored metadata values are present and the user enables the checkbox
- **THEN** the stored title, author, subject, keywords, and date remain
  unchanged until a new-document trigger occurs

### Requirement: File New clears metadata when enabled

When the preference is enabled and the user activates File -> New, confirming
any unsaved-changes prompt, the stored title, author, subject, and keywords
SHALL be cleared and the document date/time SHALL reset to today/now. This
SHALL apply even when the page list is already empty.

#### Scenario: File New clears pre-filled metadata
- **WHEN** the preference is enabled and stored metadata values are present
- **AND** the user activates File -> New and confirms any unsaved-changes
  prompt
- **THEN** the stored title, author, subject, and keywords are cleared
- **AND** the document date/time is reset to today/now

#### Scenario: New on an empty document still clears metadata
- **WHEN** the preference is enabled, the page list is empty, and stored
  metadata values are present
- **AND** the user activates File -> New
- **THEN** the stored metadata is cleared
- **AND** no delete-pages request or new undo step is created

#### Scenario: Cancelled New leaves metadata unchanged
- **WHEN** the preference is enabled and there are unsaved pages
- **AND** the user activates File -> New but cancels the confirmation dialog
- **THEN** the stored metadata remains unchanged

#### Scenario: Disabled preference leaves metadata after New
- **WHEN** the preference is disabled and stored metadata values are present
- **AND** the user activates File -> New
- **THEN** the stored metadata remains unchanged

### Requirement: Emptying pages by deletion or cut clears metadata

When the preference is enabled, deleting the selected pages or cutting them
SHALL clear the stored title, author, subject, and keywords and reset the
document date/time to today/now once the page list becomes empty. Removing
pages while at least one page remains SHALL NOT clear metadata.

#### Scenario: Deleting the last page clears metadata
- **WHEN** the preference is enabled and stored metadata values are present
- **AND** the user deletes the only remaining page
- **THEN** the stored title, author, subject, and keywords are cleared
- **AND** the document date/time is reset to today/now

#### Scenario: Cutting the last page clears metadata
- **WHEN** the preference is enabled and stored metadata values are present
- **AND** the user cuts the only remaining page
- **THEN** the stored metadata is cleared

#### Scenario: Deleting a page while another remains does not clear
- **WHEN** the preference is enabled and more than one page is present
- **AND** the user deletes one page
- **THEN** the stored metadata remains unchanged

#### Scenario: Disabled preference leaves metadata after deletion
- **WHEN** the preference is disabled and stored metadata values are present
- **AND** the user deletes the last page
- **THEN** the stored metadata remains unchanged

### Requirement: Reset affects only pre-filled defaults

Clearing metadata SHALL change only the stored defaults used to pre-fill later
Save and Email dialogs. It SHALL NOT modify autocomplete suggestion lists,
metadata in saved documents, or the document undo history; a later Save dialog
SHALL show empty text fields and the current date.

#### Scenario: Suggestion lists are preserved
- **WHEN** the title, author, subject, and keywords suggestion lists contain
  old values and a metadata reset occurs
- **THEN** all four suggestion lists remain unchanged

#### Scenario: Next Save dialog starts with cleared metadata
- **WHEN** a metadata reset occurs and the user then opens the Save dialog
- **THEN** the title, author, subject, and keywords fields are empty
- **AND** the date uses today/now rather than a date from the previous document

#### Scenario: Saved document metadata is unchanged
- **WHEN** a document has been saved with metadata and a metadata reset occurs
  later
- **THEN** the metadata in the saved file remains unchanged

#### Scenario: Reset is not undone with page deletion
- **WHEN** a metadata reset occurs because the last page was deleted
- **AND** the user undoes the page deletion so the page returns
- **THEN** the stored metadata remains cleared
- **AND** no undo step was added for the metadata reset

### Requirement: Other document actions do not trigger reset

With the preference enabled, importing files, opening a session, restoring a
crashed session, scanning pages, and undoing or redoing page changes SHALL NOT
clear stored metadata.

#### Scenario: Importing or scanning does not clear metadata
- **WHEN** the preference is enabled and stored metadata values are present
- **AND** the user scans or imports a page
- **THEN** the stored metadata remains unchanged

#### Scenario: Undo or redo does not clear metadata
- **WHEN** the preference is enabled and stored metadata values are present
- **AND** an undo or redo leaves the page list empty
- **THEN** the stored metadata remains unchanged

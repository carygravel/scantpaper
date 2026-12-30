# Proposal

## Why

Scantpaper pre-fills the next Save or Email dialog with the metadata last used
for title, author, subject, keywords, and date. This is convenient when
scanning related documents, but when scanning a series of unrelated documents
the previous document's metadata keeps reappearing and has to be cleared by
hand. The autocomplete history is a separate feature and remains useful.

## What Changes

- Add a boolean preference, **Clear metadata when starting a new document**,
  in the General options page of Edit -> Preferences. It defaults to off so
  existing behaviour is unchanged.
- When the preference is enabled, starting a new document clears the
  pre-filled title, author, subject, and keywords and resets the document date
  and time to today/now.
- Starting a new document means either activating **File -> New** or deleting
  the last page from the page overview.
- Clearing changes only the metadata defaults used by later Save and Email
  dialogs. It does not clear the autocomplete suggestion lists, alter metadata
  already written into saved documents, or add an undo step.
- No manual clear command or per-field clearing UI is added.

## Capabilities

### New Capabilities

- `metadata-reset`: Controls whether pre-filled document metadata is cleared
  when the current document ends, and how the preference is configured.

### Modified Capabilities

None.

## Impact

- Configuration defaults and validation in `src/scantpaper/config.py` gain a
  new boolean setting.
- The Preferences dialog in `src/scantpaper/dialog/preferences.py` gains the
  checkbox and persists it through the existing `changed-preferences` flow.
- The File and Edit menu mixins clear the stored metadata defaults when
  `File -> New` or the last page deletion empties the document, while leaving
  the suggestion lists untouched.
- User-visible behaviour is documented in `README.md` and new strings are
  added to the translation catalogs.
- No new dependencies.

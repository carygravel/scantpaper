# Proposal

## Why

Metadata on the save dialog currently comes from imported document metadata,
values persisted from earlier saves, and manual typing. Pages that already
have an OCR text layer contain the text, layout, and font metrics needed to
suggest that metadata deterministically, but the user must currently retype
title, author, subject, keywords, and date for each document. An on-demand
button can fill all fields from that existing text layer without adding
automatic metadata changes to the save flow.

## What Changes

- Add a **Suggest from OCR** button to the Document Metadata frame of the save
  dialog, including the email flow that reuses the same dialog.
- On click, derive deterministic candidates for all metadata fields from the
  current page range's text layers: title from layout/font ranking, author
  from the stored author suggestions first and text patterns second, subject
  from an explicit subject line or document-type heading, keywords from local
  term ranking, and date from labelled or localized date candidates.
- For each field found, replace the current field value; leave fields with no
  candidate unchanged. Activate the date field's **Specify** control so a
  detected date is visible.
- Do not add unconfirmed OCR suggestions to completion suggestion lists.
- Report when the current page range has no OCR text and change no fields.
- Add `dateparser` as a runtime dependency for localized date parsing; keep
  the remaining extraction logic in the standard library. Update dependency
  documentation and the README.

## Capabilities

### New Capabilities

- `metadata-suggestions`: on-demand deterministic suggestions for the save
  dialog's metadata fields from the selected pages' OCR text layers.

### Modified Capabilities

None.

## Impact

- Affects `src/scantpaper/dialog/save.py`, the save/email callers in
  `src/scantpaper/file_menu_mixins.py` and
  `src/scantpaper/tools_menu_mixins.py`, a new pure metadata extraction
  module, tests, `pyproject.toml`, and `README.md`.
- Adds the `dateparser` runtime dependency (Debian package
  `python3-dateparser`); no existing dependency or saved PDF metadata format
  changes.
- Behavior is opt-in through the button; opening the save dialog does not
  alter metadata automatically.

# Proposal

## Why

When the redo branch of the undo history is discarded,
`_take_snapshot()` deletes the corresponding `page_order` and `selection` rows
but leaves the `page` rows
(and any images only they referenced) behind. Every undo followed by a new edit
can therefore leak a stored page version, and because the undo history has no
limit, nothing ever reclaims it. Session files written by earlier versions can
already contain such rows.

The adjacent TODO proposed an undo limit based on available disk space. That
feature is YAGNI; reclamation can be fixed on its own without bounding history.

## What Changes

- When `_take_snapshot()` discards redo `page_order` rows, delete `page` rows
  referenced by no remaining `page_order` row, then delete `image` rows
  referenced by no remaining `page` row.
- Keep pages that an older retained action still references, so undo continues
  to restore them.
- On opening a session, perform the same sweep once to repair files that
  already contain unreferenced rows.
- Remove the stale `number_undo_steps` and "delete those outside the undo limit"
  TODO lines.
- Do not add an undo limit, an automatic `VACUUM`, or a reference-count column.
  Repeated `DELETE` statements reuse free pages; session saves already write a
  compact copy with `VACUUM INTO`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `session-persistence`: add a requirement that discarding redo history
  reclaims page/image rows no retained action references, and that reopening a
  session repairs rows left unreferenced by earlier versions.

## Impact

- `src/scantpaper/docthread.py`: `_take_snapshot()`, `open()`, and a small
  reclamation helper.
- `src/scantpaper/tests/test_docthread.py`: regression tests for discarded page
  versions, shared images, pages retained by older actions, and legacy files
  reopened with unreferenced rows.
- No UI, CLI, or output-format change, and no schema version bump or new index.
  The only observable effect is that session storage no longer grows with
  discarded history.

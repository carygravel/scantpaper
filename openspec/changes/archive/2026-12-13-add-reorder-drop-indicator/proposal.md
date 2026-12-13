# Proposal

## Why

The thumbnail panel gives no visual feedback while a page is dragged, so the
user has to guess where the page will land. The earlier fix for the native
drag crash deliberately removed GTK's drop highlight and deferred a custom
indicator until field use showed it was missed. The dragged subject and the
drop destination are now correct, so a precise insertion indicator is both
safe and useful.

## What Changes

- While an internal page drag is over the thumbnail list, show a thin green
  insertion line at the gap where the drop will land.
- Mark the gap before or after the hovered row according to the pointer's half
  of that row, and mark the gap after the last row when the pointer is below
  it (the append case).
- Hide the line when the pointer leaves the list, the drop completes, or the
  drag is cancelled.
- Show the line only for internal row drags; external file drags keep their
  existing import behaviour and show no insertion line.
- Derive the line from the same drop-index calculation as the reorder, so the
  line always matches the actual result for single-page, multi-page and
  downward drops.
- Do not shift the row layout, intercept pointer events, or reintroduce GTK's
  deprecated drag-dest helpers that caused the earlier crash.
- Cover the indicator with unit and display-backed tests, and document it in
  the README and changelog.

## Capabilities

### New Capabilities

<!-- None: this extends the existing drag-and-drop reorder behaviour. -->

### Modified Capabilities

- `page-reordering`: add a requirement that a reorder drag shows the insertion
  gap and removes the indicator when the drag ends, leaves the list, or is
  cancelled.

## Impact

- **Code:** `src/scantpaper/simplelist.py` (overlay indicator and show/clear
  API), `src/scantpaper/basedocument.py` (clear on leave, drop and drag end),
  and `src/scantpaper/app_window.py` (draw from the row target's motion
  handler).
- **Tests:** `src/scantpaper/tests/test_simplelist.py` for the indicator
  geometry, `test_basedocument.py` for clearing, and
  `test_thumbnail_display.py` for a realized-tree render and motion/drop cycle.
- **Dependencies:** none added or removed. The implementation stays within the
  GTK 4.6 / PyGObject 3.42 floor (Ubuntu 22.04 jammy) and needs no storage,
  schema or session migration.
- **Behaviour:** reordering, Ctrl-drag copy and file import semantics are
  unchanged; only the visual drop-position feedback is added.

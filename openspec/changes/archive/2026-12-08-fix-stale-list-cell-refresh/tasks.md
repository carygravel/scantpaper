# Tasks

## 1. Row change notification

- [x] 1.1 Add a `changed` signal to `_Row` and emit it with the column index
  from `set()`; verify with a unit test that a connected handler receives the
  index after an in-place value change.
- [x] 1.2 Connect each bound cell in `_bind_widget` to the row's `changed`
  signal and re-apply only the matching column's value, guarded by `_binding`;
  verify a presented list repaints an entry after `data[0][0] = 7`.
- [x] 1.3 Disconnect the row handler when a cell is unbound or rebound, so a
  recycled widget is not updated for its previous row; verify with a test that
  rebinding a row does not leave a stale handler.
- [x] 1.4 Keep the `items_changed(position, 0, 0)` emission after `row.set()`
  and verify the existing page-move and paper-rename tests still pass.

## 2. Page-number and paper-list repaint

- [x] 2.1 Add a presented-list test that renumbers in place after a delete and
  after an insert, asserting the page-number entries read 1..n and the
  selection is unchanged.
- [x] 2.2 Add a document-level test using the thumbnail list that renumbers
  rows and asserts the page-number column repaints 1..n.
- [x] 2.3 Extend the paper-size editor test so a duplicate-name rename is
  visible in the presented name entry, not only in the row data.
- [x] 2.4 Add a `changelog.md` entry under 4.1.1 describing the page-number
  repaint fix.

## 3. Integration checks

- [x] 3.1 Run the full `pytest` suite and verify it passes.
- [x] 3.2 Run `ruff check .`, `ruff format --check .` and `ty check .` and
  verify no diagnostics.
- [x] 3.3 Verify the coverage gate still passes and that
  `python3 dev/check_test_coverage.py` reports no newly uncovered lines beyond
  the baseline.
- [x] 3.4 Run `openspec validate --changes --strict --no-interactive` and
  verify the change passes.

## Workflow follow-up

- Archive this change in the commit that ticks its last task, then verify the
  archived result with `openspec validate --archived --no-interactive`.

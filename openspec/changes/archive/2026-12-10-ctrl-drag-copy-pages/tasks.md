# Tasks

## 1. Route the drop to copy or move

- [x] 1.1 Add a `BaseDocument` copy-at-position path that clones the selected
  page ids at the drop destination and selects the inserted copies, sharing the
  existing clone send/completion machinery; verify with a unit test that it
  dispatches `clone_pages` with the expected page ids and dest and selects the
  new pages.
- [x] 1.2 Read the drop controller's current event modifier state in
  `_on_drop_rows` and dispatch the copy path when
  `Gdk.ModifierType.CONTROL_MASK` is set, otherwise keep `reorder_pages`; verify
  tests cover Ctrl-drop, plain drop and the no-selection case.
- [x] 1.3 Confirm the copy path leaves the clipboard untouched and does not set
  `_suppress_delete`; verify a test asserts the clipboard is unchanged and no
  `delete_pages` request follows a Ctrl-drop.
- [x] 1.4 Make `do_clone_pages` return inserted rows in a deterministic row
  order (e.g. `ORDER BY row_id`) so a multi-page copy keeps the dragged order;
  verify the multi-page clone test asserts the returned order.

## 2. Verify copy behaviour and undo

- [x] 2.1 Add a test that a single-page Ctrl-drop inserts a copy at the drop
  position, leaves the original in place and selects the copy; verify the test
  passes.
- [x] 2.2 Add a test that a multi-page Ctrl-drop inserts a block of independent
  copies in the dragged order (distinct image references) and leaves the
  originals in place; verify the test passes.
- [x] 2.3 Add a test that one undo after a Ctrl-drop restores the pre-copy page
  order and count; verify the test passes.

## 3. Document and validate

- [x] 3.1 Extend the README's drag-and-drop description with the Ctrl-drop copy
  gesture and the fact that the new copies are selected; verify the text matches
  the implemented behaviour.
- [x] 3.2 Run `ruff check .`, `ruff format --check .`, `ty check .` and `pytest`
  (including `pytest -m "not slow"` and the save-PDF canary as applicable);
  verify all pass with no new uncovered or partially covered lines.
- [x] 3.3 Run the project's OpenSpec gates (`openspec validate --specs --strict
  --no-interactive`, `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `python3 dev/check_generated_instructions.py` and
  `python3 dev/check_change_archive.py`); verify they pass.

## Workflow follow-up

- Archive the change once review and the last task are complete.

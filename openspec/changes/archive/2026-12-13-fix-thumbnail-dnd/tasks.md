# Tasks

## 1. Row-at-point lookup

- [x] 1.1 Add `get_row_at(x, y) -> int | None` to `SimpleList` and refactor
      `get_drop_index` to use it, preserving the empty-area `None` result.
      Verify with `pytest src/scantpaper/tests/test_simplelist.py -k
      "drop_index"` and a new test that picks a child of a row (ancestor walk)
      and one that picks nothing.
- [x] 1.2 Confirm the helper works on a realized headerless `Gtk.ListView`
      row (the thumbnail configuration). Verify with a realized-tree test in
      `src/scantpaper/tests/test_simplelist.py` that the picked page-number or
      picture child resolves to the row position.

## 2. Drag subject from the press point

- [x] 2.1 Add `_drag_rows: list[int] | None` to `BaseDocument`. Clear it and
      set it in `_on_drag_prepare` from `get_row_at(x, y)`: keep the whole
      selection when the grabbed row is selected, otherwise store just that
      row; return `None` when no row is under the pointer. Use `_drag_rows` in
      `_on_drag_begin` and `_on_drop_rows`, and clear it in `_on_drag_end`.
      Verify with updated `test_on_drag_prepare_*`, `test_on_drag_begin_*` and
      `test_on_drop_rows_*` tests plus new cases for a stale selection, a
      multi-page selection, and a press outside any row.
- [x] 2.2 Add a realized-tree regression in
      `src/scantpaper/tests/test_thumbnail_display.py`: select page 2, prepare
      a drag at page 1's row coordinates, drop below page 2, and wait for the
      worker; assert the order becomes page 2 then page 1 and the moved page is
      selected. Verify with
      `pytest src/scantpaper/tests/test_thumbnail_display.py -k drag`.
- [x] 2.3 Extend the **Reorder by drag** bullet in `README.md` to say the page
      under the pointer is the page that moves (or the whole selection when
      that page is already selected), even when another page is highlighted.
      Verify the wording matches the scenarios in the delta spec.

## 3. Opaque internal drag payload

- [x] 3.1 Add the module-private `_RowDrag(GObject.Object)` payload type and
      use it for both `Gdk.ContentProvider.new_for_value` and
      `rows_drop_target`. Update the drop handler's value annotation. Verify
      with a test that the provider's formats match `rows_drop_target` and do
      not match a `Gtk.DropTarget` created for `GObject.TYPE_STRING`; run the
      updated drop-handler tests.
- [x] 3.2 Add a realized-tree test that prepares a drag over the page-number
      cell, drops there, and asserts the row reordered while the entry still
      holds only its page number. The formats test in 3.1 covers the
      highlight: GTK only marks a drop-active target when a target accepts the
      payload.
- [x] 3.3 Extend the **Reorder by drag** bullet in `README.md` to say the
      internal payload is no longer text, so the page-number cell cannot
      receive it and a drop there reorders instead.

## 4. Downward drop destination

- [x] 4.1 In `_on_drop_rows`, convert only the move branch's current-list
      insertion index to the post-removal index:
      `dest -= sum(1 for i in rows if i < dest)`. Leave the Ctrl-copy branch
      unchanged. Update the existing `test_on_drop_rows_*` expectations and add
      downward single-page, downward block, upward and end-of-list cases.
      Verify with `pytest src/scantpaper/tests/test_basedocument.py -k
      "drag or drop or reorder"`.
- [x] 4.2 Add a realized-tree downward middle-row drop (for example, page 1
      dropped after page 3) and assert the new order is 2, 3, 1, 4, 5. Verify
      with `pytest src/scantpaper/tests/test_thumbnail_display.py -k drag`.
- [x] 4.3 Extend the **Reorder by drag** bullet in `README.md` to say a page
      dropped further down lands immediately after the row under the pointer.
      Verify the wording matches the delta spec's destination scenarios.

## 5. Quality gates

- [x] 5.1 Run `ruff format .`, `ruff check .` and `ty check .`; verify all
      report no findings.
- [x] 5.2 Run the full `pytest` suite and `python3 dev/check_test_coverage.py`;
      verify the coverage gate passes and neither shipped nor test code has
      unexecuted statements, and include any `[RATCHET]` baseline suggestion in
      the test-results summary.
- [x] 5.3 Run the project's OpenSpec gates:
      `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`; verify each passes.

## Workflow follow-up

- Archive the change in the commit that ticks the last task, once the
  project's review requirements are satisfied.
- Verify the archived change with
  `openspec validate --archived --no-interactive`.

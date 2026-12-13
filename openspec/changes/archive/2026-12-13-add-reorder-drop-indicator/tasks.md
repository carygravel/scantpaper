# Tasks

## 1. Indicator widget and overlay

- [x] 1.1 Add a private `_DropIndicator(Gtk.Widget)` to `simplelist.py` that
      draws a 2px green (`#2ec27e`) rectangle at a stored y in
      `do_snapshot()`, with `can_target=False` and `focusable=False`, and
      skips the redraw when the y is unchanged. Verify with a unit test for
      the default hidden state and with a realized-tree snapshot showing the
      coloured node.
- [x] 1.2 Wrap `self._view` in a `Gtk.Overlay`, add the indicator as its
      overlay child, and swap the view into the same overlay in
      `set_headers_visible()`. Add `SimpleList.show_drop_indicator(x, y)` and
      `clear_drop_indicator()`: derive the gap from `get_drop_index()`, place
      the line at the row's top or bottom edge, place it after the last visible
      row when the drop has no row (append), hide it when there are no rows or
      no bounds, and clamp it to the visible height. Verify with unit tests
      using mocked `get_drop_index` and row bounds for before, after, append,
      empty, off-screen and unchanged-y cases, and run the existing
      `test_simplelist.py` suite.

## 2. Motion wiring, clearing and documentation

- [x] 2.1 In `drag_motion_callback`, use the x coordinate and show the
      indicator only when the target is `rows_drop_target` and
      `_internal_drag` is set; otherwise clear it. Keep the existing
      auto-scroll. In `BaseDocument`, connect the row target's `leave` signal
      to clear, and clear it at the start of `_on_drop_rows` and in
      `_on_drag_end`. Verify with tests for a row motion showing the line, a
      files-target or external motion leaving it hidden, and drop, leave and
      drag-end clearing it.
- [x] 2.2 Add a realized-tree integration test: drive the row target's motion
      over the upper half of a row, the lower half of a row, and below the
      last row; assert the indicator's coloured node appears at the expected
      gap in each case, and that leave and drop remove it. Verify with
      `pytest src/scantpaper/tests/test_thumbnail_display.py -k
      "drop_indicator or drag"`.
- [x] 2.3 Extend the **Reorder by drag** bullet in `README.md` to mention the
      green insertion line that marks the gap before, after or below the row
      under the pointer, and add a bullet to the unreleased section of
      `changelog.md`. Verify the wording matches the delta spec's scenarios.

## 3. Quality gates

- [x] 3.1 Run `ruff format .`, `ruff check .` and `ty check .`; verify all
      report no findings.
- [x] 3.2 Run the full `pytest` suite and `python3 dev/check_test_coverage.py`;
      verify the coverage gate passes and neither shipped nor test code has
      unexecuted statements, and include any `[RATCHET]` baseline suggestion in
      the test-results summary.
- [x] 3.3 Run the project's OpenSpec gates:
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

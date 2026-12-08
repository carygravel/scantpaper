# Tasks

## 1. Reproduce and fix the list scrolling failure

- [x] 1.1 Add `test_scroll_to_row_headerless_list` to
      `src/scantpaper/tests/test_simplelist.py`: create a `SimpleList`, append
      a row, call `set_headers_visible(visible=False)`, present it, and call
      `scroll_to_row(0)`; verify the test fails before the fix on GTK 4.12 or
      newer with the reported `TypeError`.
- [x] 1.2 Update `SimpleList.scroll_to_row()` in
      `src/scantpaper/simplelist.py` to call the `Gtk.ListView` argument list
      for a `Gtk.ListView` and the `Gtk.ColumnView` argument list for a
      `Gtk.ColumnView`, keeping the `hasattr()` guard and falling back to
      `_scroll_to_row_fallback()` when `scroll_to()` is absent; verify the new
      test and the existing headed `test_selection_mode_and_scroll` pass.
- [x] 1.3 Correct the `_scroll_to_row_fallback()` docstring so it names
      toolkits without `scroll_to()` on either list widget, not only
      `Gtk.ColumnView`; verify no stale ColumnView-only wording remains in
      `simplelist.py`.
- [x] 1.4 Add a `changelog.md` entry under 4.1.1 describing the fixed page
      selection on GTK 4.12 and newer; verify the entry names the user-visible
      behaviour and is wrapped consistently with the surrounding entries.

## 2. Quality gates

- [x] 2.1 Run `pytest src/scantpaper/tests/test_simplelist.py` and verify every
      test passes, including the headerless and headed scroll cases.
- [x] 2.2 Run the full `pytest` suite with coverage and verify all tests pass
      without newly uncovered or partially covered lines beyond the baseline.
- [x] 2.3 Run `ruff format`, `ruff check .` and `ty check .` and verify they
      are clean with no new suppressions.
- [x] 2.4 Run
      `openspec validate --changes --strict --no-interactive` and verify the
      change passes strict validation.

## Workflow follow-up

- Archive the change in the commit that ticks its last task.
- Verify the archived result with
  `openspec validate --archived --no-interactive`.

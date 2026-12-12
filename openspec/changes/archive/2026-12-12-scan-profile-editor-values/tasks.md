# Tasks

## 1. Value formatting helpers

- [x] 1.1 Move the unit label mapping out of `Scan._unit_text()` into a
  module-level `_unit_label(unit)` and delegate from the method. Verify a unit
  test covers mm, ppi, pel, bit, percent, microsecond and an unknown unit.
- [x] 1.2 Add `_format_number_value()` and `_format_backend_value()` with
  branches for booleans, button options, integers, fixed-point values with a
  unit, lists, translated strings and `None`. Verify new unit tests exercise
  every branch, including a comma-locale number and a whole float such as
  174.0 rendered as 174.
- [x] 1.3 Add `_frontend_label()` and `_format_frontend_value()` with the known
  `paper` and `num_pages` labels, the **Manual** and **Scan all pages** named
  values, and a humanized fallback for an unknown key. Verify tests cover
  `paper` as `A4` and as `None`, `num_pages` as `0` and as `1`, and an unknown
  key such as `scan_mode`.
- [x] 1.4 Handle a missing option descriptor when `options.by_name()` returns
  `None`, showing the stored name and value instead of raising. Verify a
  regression test builds the editor for a profile containing an unknown
  backend option and that the row is present and removable.

## 2. Aligned editor layout

- [x] 2.1 Replace each frame's `Gtk.ListBox` with a `Gtk.Grid` row builder that
  places the option title, value and remove button in columns, expands the
  value column, uses `DIALOG_ROW_SPACING` for column and row spacing, and keeps
  rows at natural height. Verify a GUI test reads the title, value and button
  cells with `get_child_at()` on the grid.
- [x] 2.2 Keep the existing backend and frontend remove callbacks and the
  accessible remove-button tooltip in the new rows. Verify the removal and
  icon-button tests still pass.
- [x] 2.3 Update the tests that walk the current `Gtk.ListBox` rows in
  `test_dialog_scan.py`, `test_06099_dialog_scan.py` and
  `test_icon_buttons.py` to walk grid cells. Verify those three files pass.
- [x] 2.4 Give the value label end ellipsizing, a bounded width and a tooltip
  with the full value, and keep it non-editable. Verify a test uses a long
  string option and asserts the tooltip and that no entry, spin button, combo
  box or switch is present.

## 3. Documentation and catalogs

- [x] 3.1 Update the scan-profiles section of `README.md` to say the editor
  shows each option's value and can remove options. Verify the section no
  longer claims options can be changed there.
- [x] 3.2 Regenerate the translation template with
  `PYTHONPATH=src python3 dev/generate_pot.py`, record any newly seeded strings
  in the catalogs with a `#, fuzzy` marker, and run
  `PYTHONPATH=src python3 dev/check_po.py`. Verify the check reports no errors
  and that this change adds no new source advisories (the repository's
  pre-existing advisories remain).

## 4. Integration verification

- [x] 4.1 Run the full test suite with `pytest` and verify it passes,
  including the slow canary in the canonical environment.
- [x] 4.2 Run `ruff format --check .`, `ruff check .` and `ty check .` and
  verify all three are clean.
- [x] 4.3 Run `python3 dev/check_test_coverage.py` and verify there are zero
  unexecuted statements and no new partial branches.
- [x] 4.4 Run
  `openspec validate --changes --strict --no-interactive` and verify it
  passes.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, then run
  `openspec validate --archived --no-interactive` and
  `python3 dev/check_change_archive.py`.

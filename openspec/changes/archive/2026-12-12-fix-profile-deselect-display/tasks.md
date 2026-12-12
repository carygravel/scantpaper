# Tasks

## 1. Placeholder support in the combo wrapper

- [x] 1.1 Extend `ComboBoxText` with an optional placeholder text that is
  created as row 0, and keep it first when `prepend_text()` or
  `insert_text()` is called. Verify with new cases in
  `src/scantpaper/tests/test_5_comboboxtext.py` that the placeholder stays at
  row 0 after insertion.
- [x] 1.2 Make the wrapper treat the placeholder as "no selection":
  `set_active(-1)` selects it, `set_active_by_text(None)` delegates to
  `set_active(-1)`, and `get_active()`/`get_active_text()` report `-1`/`None`
  while it is selected. Verify with wrapper tests covering set, clear, read,
  and direct `set_selected()` of the placeholder row.
- [x] 1.3 Update the `ComboBoxText` docstrings to describe the placeholder
  contract and verify `ruff check` reports no documentation issues on the
  module.
- [x] 1.4 Run
  `pytest src/scantpaper/tests/test_5_comboboxtext.py --no-cov` and verify
  every wrapper test passes.

## 2. Profile selector displays the no-profile state

- [x] 2.1 Create the profile selector with `_("No profile")` as its
  placeholder and verify a dialog built with saved profiles starts with
  `profile is None` and `combobsp.get_active_text() is None`.
- [x] 2.2 Make clearing the profile select the placeholder through the
  existing `set_active_by_text(None)` path. Verify that after selecting a
  profile and changing a scan option, `profile is None`,
  `combobsp.get_active_text() is None`, and the selector does not show the
  old profile name.
- [x] 2.3 Make deleting the active profile select the placeholder, and make
  deleting while the placeholder is selected a no-op. Verify both cases in the
  profile edit/save suite.
- [x] 2.4 Add a regression test that selects a profile, changes an option,
  then selects the same profile again and verifies its saved options are
  applied and its name is shown.
- [x] 2.5 Update existing profile-selector row-count assertions to account
  for the placeholder row in `test_06099_dialog_scan.py`,
  `test_0610_dialog_scan_sane.py`, and `test_0621_dialog_scan_edit_save.py`.
  Verify those suites pass.
- [x] 2.6 Run `ruff format --check` and `ruff check` on the changed modules
  and verify no diagnostics.

## 3. Synchronise the selector on an option reload

- [x] 3.1 In `_initialise_options()`, select the placeholder after
  `_profile` is cleared, and verify with a reload test that the selector
  shows no profile while `profile is None`.
- [x] 3.2 Verify the reload path does not emit `changed-profile`: connect a
  signal spy, reload the scan options, and assert the saved default profile
  is not overwritten.
- [x] 3.3 Update lightweight `Scan` test doubles so the reload sync does not
  require a real selector, and verify the affected test modules still pass.
- [x] 3.4 Run the scan-dialog and scanner-option suites with
  `pytest ... --no-cov` and verify no failures.

## 4. Documentation and translations

- [x] 4.1 Update the scan-profiles paragraph in `README.md` to describe the
  **No profile** row and that changing an option returns the selector to it.
  Verify the wording matches the observed behaviour.
- [x] 4.2 Regenerate the translation template with
  `PYTHONPATH=src python3 dev/generate_pot.py` and verify `No profile`
  appears in `po/scantpaper.pot`.
- [x] 4.3 Seed any supplied translations for the new string as fuzzy, and
  run `PYTHONPATH=src python3 dev/check_po.py` to verify the catalogs.
- [x] 4.4 Run `pytest src/scantpaper/tests/test_po_files.py --no-cov` and
  verify the catalog checks pass.

## 5. Integration and quality gates

- [x] 5.1 Run the full test suite with `pytest` and verify all tests pass,
  including the slow canary.
- [x] 5.2 Run `python3 dev/check_test_coverage.py` and verify there are no
  newly unexecuted statements.
- [x] 5.3 Run `ruff format --check`, `ruff check .`, and `ty check .` and
  verify no diagnostics.
- [x] 5.4 Run
  `openspec validate --changes --strict --no-interactive` and
  `openspec validate --specs --strict --no-interactive` and verify both
  succeed.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, after review.
- Verify the archived result and the regenerated instruction files.

# Tasks

## 1. Descriptor predicate

- [x] 1.1 Add `num_values` and `is_vector` to `Option` in
  `src/scantpaper/scanner/options.py`, using `enums.SANE_WORD_SIZE`; verify
  with unit tests for a single-word integer, a six-word integer, a multi-word
  fixed-point option, a boolean and a 97-byte string.
- [x] 1.2 Add a test over the real `test:0` descriptors that asserts
  `num_values` is 4096 for `gamma-table`, 256 for `red-gamma-table`, 1 for
  `mode`, 1 for `string` and 1 for `int`; verify it passes with `pytest` and
  does not need `enable-test-options`.

## 2. Read-only vector row

- [x] 2.1 Check the vector predicate before fetching an option value in
  `_initialise_option()`, replacing the dead `isinstance(value, list)` branch,
  and build a title label plus a count label in a disabled row with no unit
  label; verify tests assert a `Gtk.Label` in `option_widgets` and no spin
  button, entry or combo box for six-word options with none, range and
  word-list constraints.
- [x] 2.2 Add the counted value helper using `ngettext` with the msgids
  `%(count)d value` and `%(count)d values`; verify singular and plural output
  and that the row for `gamma-table` shows `4096 values` (and
  `red-gamma-table` `256 values`) in the `sane_scan_dialog` test.
- [x] 2.3 Set the driver description as the row tooltip and make the row
  insensitive even when the option is active; verify with a test that the
  row is insensitive and its tooltip equals `d_sane(opt.desc)`.
- [x] 2.4 Update `_pack_widget()` so a vector row does not append a unit
  label or create a paper widget, and so the stored label carries
  `signal = None`; verify the vector tests still pass and an option with a
  unit such as the six-value DPI vector shows no unit text.
- [x] 2.5 Regenerate the translation template with
  `PYTHONPATH=src python3 dev/generate_pot.py` and add only the new counted
  msgid to `po/scantpaper/*.po`, untranslated (any proposed translation stays
  fuzzy per `po/README.md`); do not run a full catalog merge, which would
  resurrect an unrelated obsolete test-only entry. Verify
  `PYTHONPATH=src python3 dev/check_po.py` passes.
- [x] 2.6 Document the read-only vector row in `README.md` (the **Scan**
  feature bullet and the "Why isn't option xyz available?" FAQ); verify the
  Markdown line-length test passes and both places describe the count row.

## 3. Never send a value to a vector

- [x] 3.1 In `_set_option_profile()`, skip a vector before
  `_coerce_option_value()` with a warning that names the option, and continue
  with the rest of the profile; verify a profile containing a vector value
  and a healthy value applies only the healthy value, sends no set request
  for the vector, and logs the skip.
- [x] 3.2 Prune vector entries from `current_scan_options` when the apply
  completes (`_complete_profile_setting()`), so both the normal and the
  aborted completion paths drop them; verify a saved default with a vector
  value is absent from `current_scan_options` and from the next config save.
- [x] 3.3 Return early with a log entry for a vector in
  `SaneScanDialog.set_option()` so no future caller reaches the thread or
  `_clamp_option_value()`; verify a direct call issues no `thread.set_option`
  request and logs the refusal.

## 4. Refresh scalar controls on reload

- [x] 4.1 Replace the `opt.size < 2` check in `_update_option()` with the
  vector predicate, update a vector row's count instead of skipping it, and
  remove `MULTI_VALUE_OPTION_SIZE`; verify a vector descriptor whose size
  changes updates the label and a classification change is logged without
  replacing the widget.
- [x] 4.2 Verify scalar refresh in unit tests that call `_update_option()`
  with old and new descriptors: spin-button bounds and value, combo-box
  entries and selection, entry value, row sensitivity, and no `set_option`
  call during the refresh.
- [x] 4.3 Change the `raw_options` fixture sizes in
  `test_06098_dialog_scan.py` to the real SANE values (four bytes for bool,
  int and fixed; real string lengths; 24 for the six-value arrays) and
  replace `test_multiple_values_option` with descriptor-sized vector cases;
  verify the full dialog test module passes.
- [x] 4.4 Add an integration test on the `sane_scan_dialog` fixture that
  reloads the `test:0` options and asserts scalar widgets still match the
  device and the `gamma-table` row stays a disabled label; verify with
  `pytest`.

## 5. Integration verification

- [x] 5.1 Run the complete suite with `pytest`, then `ruff format --check .`,
  `ruff check .`, `ty check .`, `python3 dev/check_test_coverage.py`, and
  `openspec validate --changes --strict --no-interactive`; verify every
  command exits zero and the coverage audit reports no new unexecuted or
  partially covered lines. Lower the partial-branch baselines to the audited
  74/172 and update the developer-tooling test expectations.
- [x] 5.2 Verify with the `test` backend in the dialog integration test:
  enable test options, confirm the gamma-table row and the three six-value
  array rows are disabled and show their counts, and confirm a source change
  still leaves the scalar choices consistent.

## Workflow follow-up

- Archive this change in the commit that ticks the last task, then run
  `openspec validate --archived --no-interactive`.

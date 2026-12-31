# Tasks

## 1. Preference value and control

- [x] 1.1 Add the shared maximum delay constant, a `0` default for the new
  configuration key, and verify with `test_config.py` that a configuration
  missing the key loads `0` and that an integer value round-trips.
- [x] 1.2 Add the **Delay between flatbed scans** seconds spin button to the
  flatbed-batch settings in Preferences, bound to `0..60`, restored from the
  saved setting, disabled while **Allow batch scanning from flatbed** is off,
  and written as an integer by Apply; extend `test_preferences_dialog.py` to
  cover the default, range, sensitivity toggle, retained value and applied
  result.

## 2. Flatbed batch scheduling

- [x] 2.1 Add the delay argument to `SaneThread.scan_pages()`, snapshot it for
  the batch, and schedule the next automatic page through a batch-tagged GLib
  timer that bypasses the timer at `0` and ignores stale callbacks; extend
  `test_frontend_image_sane.py` with mocked-timer tests for immediate and
  delayed continuation, finite and unbounded batches, and a changed setting
  not affecting the running batch.
- [x] 2.2 Cancel and remove the pending timer on batch cancel, natural batch
  end, new batch, and worker quit; cancellation during the wait must complete
  the batch without an error or cancel watchdog, keep acquired pages and
  terminate the session; verify with `test_frontend_image_sane.py` cases for
  cancel during wait, a later batch, stale timer and quit cleanup.

## 3. Scan dialog wiring and progress

- [x] 3.1 Add the flatbed delay property to the scan dialog, pass its initial
  value from the saved settings, and update an open dialog when Preferences
  are applied; extend `test_scan_menu_item_mixins.py` and
  `test_edit_menu_mixins.py` to verify the initial value and live update.
- [x] 3.2 In `SaneScanDialog.scan()`, clamp the delay, pass it only for
  flatbed batches (never ADF), and supply the waiting callback that emits a
  translated `ngettext` waiting-progress message before the timer and restores
  scanning progress when the next page starts; add
  `test_dialog_scan_sane.py` coverage for flatbed All and finite batches, ADF
  exclusion, zero delay, clamped values, waiting text and restoration.
- [x] 3.3 Verify end-to-end through the scan dialog that Cancel during the
  waiting state promptly ends the batch, leaves no error dialog, keeps the
  acquired pages, restores the scan controls, and allows a subsequent batch;
  add the integration test to `test_dialog_scan_sane.py`.

## 4. Documentation and quality gates

- [x] 4.1 Document the new preference in the flatbed scanning section and
  flatbed FAQ of `README.md`, including its default, seconds range,
  flatbed-only scope, multi-page application and Cancel behaviour; verify the
  documented labels and behaviour match the implemented control.
- [x] 4.2 Run the focused preference, configuration, scan-thread and scan
  dialog tests, then the complete quality gates: `pytest`,
  `python3 dev/check_test_coverage.py`, `ruff format --check .`,
  `ruff check .`, `ty check .`, `PYTHONPATH=src python3 dev/check_po.py`, and
  `openspec validate --changes --strict --no-interactive`; verify all pass
  with no new uncovered lines or lint/type diagnostics.

## Workflow follow-up

- Archive the change after implementation and review are complete.

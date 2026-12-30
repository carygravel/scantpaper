# Tasks

## 1. Recalibrate the acceptance rule

- [x] 1.1 Replace `MIN_ORIENTATION_CONFIDENCE = 15.0` in
  `src/scantpaper/const.py` with `MIN_ORIENTATION_MARGIN = 7.0`, whose comment
  states that `orient_conf` is the top-two orientation margin and that 7.0 is
  Tesseract's `min_orientation_margin`. Verify no reference to the old name
  remains (`grep -R MIN_ORIENTATION_CONFIDENCE src` returns nothing).
- [x] 1.2 Update the import, comparison and docstring of
  `orientation_correction()` in `src/scantpaper/tesseract.py` to the margin
  wording and the renamed constant; verify
  `pytest -m "not integration" src/scantpaper/tests/test_tesseract.py -k
  orientation_correction` passes after the test update in 2.1.

## 2. Tests and documentation for the new calibration

- [x] 2.1 Recalibrate `test_orientation_correction_skips_uncertain_results()`
  in `src/scantpaper/tests/test_tesseract.py` to assert that 6.9 is rejected,
  7.0 and the observed real-scan margin 13.28 are applied, and `None`/zero
  angle keep their current behaviour; verify the targeted test passes and the
  `--strict` delta scenario "A real-scan margin above the minimum is applied"
  has a matching assertion.
- [x] 2.2 Recalibrate `test_do_auto_rotate_mixed_batch()` in
  `src/scantpaper/tests/test_docthread.py` so the rotated page uses a 13.28
  margin and the ignored low-confidence page uses a margin below 7.0, keeping
  the zero-angle and `None` cases; verify the test's rotated/unchanged summary
  stays 1/3 and that the cancellation and single-undo-step auto-rotate tests
  still pass.
- [x] 2.3 Update the Auto-rotate paragraph in `README.md` so the user-visible
  description matches the new acceptance rule (a clear winner at Tesseract's
  margin), keeping the wrapped Markdown at 80 characters; verify the edited
  paragraph reads consistently with the delta requirement.

## 3. Integration checks

- [x] 3.1 Run `pytest` (the default gate), `ruff check .`,
  `ruff format --check .` and `ty check .`; verify all are clean and the
  uncovered/partially covered line counts are no worse than before.
- [x] 3.2 Run `openspec validate --specs --strict --no-interactive` and
  `openspec validate --changes --strict --no-interactive`; verify both
  accept the delta and no requirement description exceeds 500 characters.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, per AGENTS.md,
  then run `openspec validate --archived --no-interactive`,
  `python3 dev/check_change_archive.py` and
  `python3 dev/check_generated_instructions.py`.

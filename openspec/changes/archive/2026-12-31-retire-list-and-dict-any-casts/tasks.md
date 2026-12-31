# Tasks

## 1. SANE constraint sites

- [x] 1.1 Retype `constraint: list[Any] | tuple[Any, ...] | None` to
      `list[object] | tuple[object, ...] | None` in
      `src/scantpaper/scanner/options.py:35`,
      `src/scantpaper/tests/scan_mocks.py:80,97` and
      `src/scantpaper/tests/test_dialog_scan_sane.py:1188`; retype the four
      `cast("list[Any]", ...)` targets in
      `src/scantpaper/dialog/sane.py:388,409` and
      `src/scantpaper/dialog/scan.py:971,1582` to `list[object]`; change
      `str(d_sane(constraint))` to `d_sane(str(constraint))` in
      `sane.py:392`; add the two `scan_mocks.py` casts through `object`
      that bridge `list` invariance at the `_src` and `_depth` Option
      constructors; remove the now-unused `Any` imports in four files
      (`scanner/options.py`, `dialog/sane.py`, `dialog/scan.py`,
      `tests/scan_mocks.py`) while keeping the import in
      `test_dialog_scan_sane.py` for its `cast("Any", ...)` targets; and
      run `ruff format` on `scan_mocks.py`. Verify `ruff check`,
      `ruff format --check` on them,
      `ty check .` and
      `pytest -m "not integration"
      src/scantpaper/tests/test_dialog_scan_sane.py` are clean.
- [x] 1.2 Retype the three `cast("list[Any]", clipboard)` targets in
      `src/scantpaper/tests/test_document.py:1603,1611,1647` to
      `cast("list[list[object]]", clipboard)`, keeping the `Any` import
      for that file's remaining `cast("Any", ...)` target. Verify
      `ruff check`, `ruff format --check` on that file,
      `ty check .` and `pytest -m "not integration"
      src/scantpaper/tests/test_document.py` are clean, and that
      `python3 dev/check_explicit_any.py` reports only `[RATCHET]`
      advisories for these six files.

## 2. Verified dict cast swaps

- [x] 2.1 Change `cast("dict[str, Any]", ...)` to
      `cast("dict[str, object]", ...)` at
      `src/scantpaper/canvas.py:1404`,
      `src/scantpaper/unpaper.py:506,522` and the
      `_request_options` cast in `src/scantpaper/docthread.py:90`,
      leaving that helper's `dict[str, Any]` return annotation intact.
      Verify `ruff check`, `ruff format --check` on the three files,
      `ty check .` and `pytest -m "not integration"` are clean, and
      `python3 dev/check_explicit_any.py` reports only `[RATCHET]`
      advisories.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 230 → 211 occurrences, 29 → 25 files, 110 → 99
      cast, 85 → 77 type-argument, 35 bare unchanged, four entries
      deleted and five reduced, with no added or raised entry. Verify a
      clean `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.
- [x] 3.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, zero unexecuted statements, and partial branches at the 73
      and 164 baselines.
- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 3.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.

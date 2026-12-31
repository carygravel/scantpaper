# Tasks

## 1. Verified type replacements

- [x] 1.1 Retype the three `cast("dict[str, dict[str, Any]]", ...)` targets
      in `src/scantpaper/unpaper.py:529,559,617` to
      `dict[str, dict[str, object]]`, and the four `list[Any]`
      annotations in `src/scantpaper/tests/test_bboxtree.py:1460,1471,1502,1537`
      to `list[object]` (keep that file's `Any` import for its
      `cast("Any", ...)` targets). Verify `ruff check`,
      `ruff format --check` on both files, `ty check .`,
      `pytest -m "not integration"
      src/scantpaper/tests/test_bboxtree.py` are clean, and
      `python3 dev/check_explicit_any.py` reports only `[RATCHET]`
      advisories for them.
- [x] 1.2 Set `_ocr_engine: list[list[str] | str]` and
      `_crashed_session_locks: list[object]` in
      `src/scantpaper/window_contract.py:44,63`; change
      `do_get_options` to `-> list[object]` and return
      `cast("list[object]", self.device_handle.get_options())` in
      `src/scantpaper/frontend/image_sane.py:183,185`, removing its unused
      `Any` import; and change `self._crashed_session_locks = locks` to
      `cast("list[object]", cast("object", locks))` in
      `src/scantpaper/session_mixins.py:156`. Verify `ruff check`,
      `ruff format --check` on the three files, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 1.3 Verify `python3 dev/check_explicit_any.py` reports 201
      occurrences in 24 files with only `[RATCHET]` advisories and no
      `[FAIL]`, and that `git diff --stat` shows only the five expected
      source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 211 → 201 occurrences, 25 → 24 files, 99 → 96 cast,
      77 → 70 type-argument, 35 bare unchanged, one entry deleted and
      three reduced, with no added or raised entry. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.
- [x] 2.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, zero unexecuted statements, and partial branches at the 73
      and 164 baselines.
- [x] 2.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 2.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.

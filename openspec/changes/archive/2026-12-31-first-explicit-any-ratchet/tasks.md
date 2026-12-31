# Tasks

## 1. Remove redundant test-only casts

- [x] 1.1 Delete 21 `cast("Any", ...)` sites: 9 in
      `src/scantpaper/tests/test_basedocument.py`, 6 in
      `test_app_window.py`, 4 in `test_frontend_image_sane.py` and 2 in
      `test_save_orchestration.py`, removing the now-unused `Any` imports
      in the first and last. Verify
      `pytest -m "not integration" src/scantpaper/tests/test_basedocument.py
      src/scantpaper/tests/test_app_window.py
      src/scantpaper/tests/test_frontend_image_sane.py
      src/scantpaper/tests/test_save_orchestration.py` passes, and that
      `ruff check`, `ruff format --check` on those files and `ty check .`
      are clean.
- [x] 1.2 Verify `python3 dev/check_explicit_any.py` reports `[RATCHET]`
      advisories naming the four files' cast counts and no `[FAIL]`, and
      that `git diff --stat` shows only test-code edits so far.

## 2. Replace the remaining seven sites with `object`

- [x] 2.1 Retype the three `metadata_cb(response: dict[str, Any])`
      annotations to `dict[str, object]` in `test_import_djvu.py` and
      `test_import_multipage_pdf.py`, the two
      `ClassVar[dict[str, tuple[Any, ...]]]` tables to
      `tuple[object, ...]` in `test_app_window.py`, and drop the
      `cast("dict[str, object]", response)` that becomes redundant at
      `test_import_multipage_pdf.py:348`. Remove the now-unused `Any` and
      `cast` imports in the three files. Verify the fast-lane pytest on
      those modules passes, `ruff check`/`ruff format --check` on them is
      clean, and `ty check .` reports no `redundant-cast` diagnostic.
- [x] 2.2 Change `cast("dict[str, Any]", self.settings["message"])` in
      `src/scantpaper/app_window.py:1267` and
      `cast("dict[str, Any]", pdf.docinfo)` in
      `src/scantpaper/savethread.py:1425` to `dict[str, object]` targets,
      and remove the unused `Any` import in `app_window.py`. Verify
      `ty check .`, `ruff check .` and
      `pytest -m "not integration"` are clean, and that
      `python3 dev/check_explicit_any.py` still reports only `[RATCHET]`
      advisories.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 275 → 247 occurrences, 35 → 29 files, 151 → 128 cast,
      89 → 84 type-argument, 35 bare unchanged, six file entries deleted
      and two reduced, with no new or raised entry. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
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

# Tasks

## 1. Verified annotation replacements

- [x] 1.1 Retype the four `dict[str, Any] | None` annotations to
      `dict[str, object] | None` in `src/scantpaper/unpaper.py:33`,
      `src/scantpaper/savethread.py:1191,1527` and
      `src/scantpaper/page.py:990`; remove the now-redundant
      `cast("bool", ...)` in `savethread.py`; and add the three
      `cast("dict[str, object] | None", cast("object", ...))` forms in
      `src/scantpaper/tests/test_page.py` (2) and
      `src/scantpaper/tests/test_save_orchestration.py` (1). Run
      `ruff format` where the new expressions wrap. Verify `ruff check`,
      `ruff format --check` on those files, `ty check .` and
      `pytest -m "not integration" src/scantpaper/tests/test_page.py
      src/scantpaper/tests/test_save_orchestration.py` are clean.
- [x] 1.2 Retype the four `list[dict[str, Any]]` annotations to
      `list[dict[str, object]]` in `src/scantpaper/document.py:30,36,79,136`
      and add the five `cast("list[dict[str, object]]", cast("object", info))`
      forms at the affected call sites in
      `src/scantpaper/tests/test_document.py`; run `ruff format` on them.
      Verify `ruff check`, `ruff format --check` on both files,
      `ty check .` and `pytest -m "not integration"
      src/scantpaper/tests/test_document.py` are clean.
- [x] 1.3 Change `cast("tuple[Profile, Any]", args)` to
      `cast("tuple[Profile, Iterator[int]]", args)` in
      `src/scantpaper/tests/test_dialog_scan.py:1859` and add the
      type-only `Iterator` import. Verify `ruff check`,
      `ruff format --check` on that file, `ty check .` and
      `pytest -m "not integration"
      src/scantpaper/tests/test_dialog_scan.py` are clean.
- [x] 1.4 Verify `python3 dev/check_explicit_any.py` reports 192
      occurrences in 24 files with only `[RATCHET]` advisories and no
      `[FAIL]`, and that `git diff --stat` shows only the eight expected
      source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 201 → 192 occurrences, 24 files unchanged, 96 → 95
      cast, 70 → 62 type-argument, 35 bare unchanged, five entries
      reduced, and no added, deleted or raised entry. Verify a clean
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

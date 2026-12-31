# Tasks

## 1. Payload types and response payloads

- [x] 1.1 Add `src/scantpaper/payload.py` with `total=False`
      `TypedDict`s `ResponseInfo`, `SaveOptions`, `ImportOptions` and
      `SubOptions` covering the keys enumerated in `design.md`, using
      functional `TypedDict` syntax for non-identifier keys and precise
      field types derived from consumers. Verify `ruff check`,
      `ruff format --check` on the module and `ty check .` are clean.
- [x] 1.2 Convert the three `cast("dict[str, Any]", response.info)`
      targets in `src/scantpaper/document.py` (185, 414, 445) and the
      one in `src/scantpaper/tests/test_user_defined.py` (219) to
      `cast("ResponseInfo", ...)`, adding narrow casts at use sites where
      the payload value is heterogeneous. Verify `ruff check`,
      `ruff format --check` on both files, `ty check .` and
      `pytest -m "not integration"` are clean.

## 2. Save and import payloads

- [x] 2.1 Convert the three targets in `src/scantpaper/file_menu_mixins.py`
      (749, 778, 945) and the three in `src/scantpaper/savethread.py`
      (695, 828, 991) to `cast("SaveOptions", ...)`, adding narrow casts
      at consumers with heterogeneous values. Verify `ruff check`,
      `ruff format --check` on both files, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 2.2 Convert the four targets in `src/scantpaper/importthread.py`
      (337, 420, 499, 600) to `cast("ImportOptions", ...)` and the one in
      `src/scantpaper/page.py` (1013) to `cast("SubOptions", ...)`, adding
      narrow casts where needed. Verify `ruff check`,
      `ruff format --check` on both files, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 2.3 Verify `python3 dev/check_explicit_any.py` reports 58
      occurrences in 19 files with only `[RATCHET]` advisories for the
      six affected files, no `[FAIL]`, and that `git diff --stat` shows
      only `payload.py` and the six converted files so far.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 73 → 58 occurrences, 20 → 19 files, 38 → 23 cast,
      35 type-argument and 0 bare unchanged, one entry deleted and five
      reduced, with no added or raised entry. Verify a clean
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

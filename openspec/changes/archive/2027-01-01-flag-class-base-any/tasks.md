# Tasks

## 1. Gate scanner and tests

- [x] 1.1 In `dev/tests/test_check_explicit_any.py`, add a focused
      `count_file()` test using `class C(dict[str, Any])` and
      `class D(Any)` and assert `{"bare": 1, "type-argument": 1}`. Run
      `pytest dev/tests/test_check_explicit_any.py --no-cov` and verify the
      new test fails against the current scanner while the existing tests
      still pass; make no other test fixture or expectation changes.

- [x] 1.2 In `dev/check_explicit_any.py`, extend `_annotations()` with an
      `ast.ClassDef` branch yielding `node.bases`, and update its docstring
      to mention class-base annotations. Verify
      `pytest dev/tests/test_check_explicit_any.py --no-cov` passes,
      `ruff check dev/check_explicit_any.py
      dev/tests/test_check_explicit_any.py`,
      `ruff format --check` on both files and `ty check .` are clean.

## 2. Sanction the existing occurrence

- [x] 2.1 Run `python3 dev/check_explicit_any.py` before updating the
      baseline and verify it fails with exactly
      `[FAIL] src/scantpaper/config.py: type-argument 1 exceeds baseline 0
      (new file)` and reports 1 occurrence in 1 file, with no other
      occurrences.

- [x] 2.2 Run `python3 dev/check_explicit_any.py --update` and inspect the
      baseline diff: verify it moves from 0 occurrences in 0 files to 1
      occurrence in 1 file and adds only
      `src/scantpaper/config.py: {"type-argument": 1}`. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no ratchet advisory.

## 3. Integration gates

- [x] 3.1 Run `ruff format --check .`, `ruff check .`, `ty check .`, the
      full `pytest` suite and `python3 dev/check_test_coverage.py`; confirm
      the 99% coverage gate passes, zero unexecuted statements and partial
      branches at the 73 and 164 baselines.

- [x] 3.2 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`; confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied,
  in the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.

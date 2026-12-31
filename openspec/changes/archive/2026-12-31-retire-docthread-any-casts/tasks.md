# Tasks

## 1. Typed accessor and substitutions

- [x] 1.1 Add `_request_options(request: Request) -> dict[str, Any]` to
      `src/scantpaper/docthread.py`, returning
      `cast("dict[str, Any]", request.args[0])`, and replace the 19
      `cast("dict[str, Any]", request.args[0])` expressions with
      `_request_options(request)`. Verify `ruff check`,
      `ruff format --check` on that file, `ty check .` and
      `pytest -m "not integration" src/scantpaper/tests/test_docthread.py`
      are clean, and that `python3 dev/check_explicit_any.py` reports
      exactly one regression for `docthread.py`'s new type-argument shape
      plus a `[RATCHET]` advisory for its cast count, to be resolved by
      2.1.

## 2. Baseline and test suite

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 247 → 230 occurrences, 29 files unchanged, 128 → 110
      cast, 84 → 85 type-argument, 35 bare unchanged, and only the
      `docthread.py` entry changing from `{"cast": 19}` to
      `{"cast": 1, "type-argument": 1}`, with no added or raised entry.
      Verify a clean `python3 dev/check_explicit_any.py` exits 0 with no
      `[RATCHET]` advisory.
- [x] 2.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, zero unexecuted statements, and partial branches at the 73
      and 164 baselines.

## 3. Integration and quality gates

- [x] 3.1 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 3.2 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.

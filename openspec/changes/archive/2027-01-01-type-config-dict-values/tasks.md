# Tasks

## 1. Config mapping typing

- [x] 1.1 In `src/scantpaper/config.py`, change `ConfigDict` to inherit
      from `dict[str, object]`, remove the `Any` import, and add the narrow
      casts described in `design.md` in `_deserialise_and_migrate()`,
      `_migrate_threshold_tool()` and `_migrate_pdf_compression()`. In
      `src/scantpaper/app_window.py`, cast the `Paper` settings value for
      `remove_invalid_paper()`. Verify
      `ruff check src/scantpaper/config.py src/scantpaper/app_window.py`,
      `ruff format --check` on both files, and `ty check .` reports no
      diagnostics in those two files (only the expected test-side
      diagnostics remain); make no other source changes.

- [x] 1.2 In `src/scantpaper/tests/test_config.py` and
      `src/scantpaper/tests/test_dialog_scan_sane.py`, add the narrow casts
      described in `design.md` without changing assertions or runtime
      behaviour. Verify `ty check .` reports 0 diagnostics,
      `ruff check` and `ruff format --check` are clean on both test files,
      and `pytest -m "not integration"` passes.

## 2. Baseline and advisory check

- [x] 2.1 Before touching the baseline, verify
      `python3 dev/check_explicit_any.py` reports 0 occurrences in 0 files
      with exactly one `[RATCHET]` advisory for
      `src/scantpaper/config.py` (type-argument 0 below baseline 1) and
      exits 0. Verify `git diff --stat` lists only the four source/test
      files.

- [x] 2.2 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify the baseline moves from 1 occurrence in 1 file to 0
      occurrences in 0 files (`{}`), removing only the
      `src/scantpaper/config.py` entry. Verify a clean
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

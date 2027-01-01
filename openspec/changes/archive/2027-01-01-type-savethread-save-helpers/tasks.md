# Tasks

## 1. Read-only save-helper annotations

- [x] 1.1 In `src/scantpaper/savethread.py`, retype the option-mapping
      parameter of `_embed_djvu_payload`, `_add_metadata_to_djvu`,
      `_do_user_defined_batch`, `_estimate_page_pdf_size` (`opts`),
      `_append_pdf`, `_set_timestamp` and `_encrypt_pdf` from
      `dict[str, Any]` to `Mapping[str, object]`. Add the narrow casts
      described in `design.md` to clear the 17 resulting `ty`
      diagnostics, keeping `_append_pdf`'s subscript `pidfile` lookup,
      `_encrypt_pdf`'s `.get("pidfile")` lookup and `_set_timestamp`'s
      falsy/`or {}` guard unchanged in behaviour. Verify
      `ruff check src/scantpaper/savethread.py`,
      `ruff format --check src/scantpaper/savethread.py`,
      `ty check .` and `pytest -m "not integration"` are clean; make
      no other source or test edits.

## 2. Advisory check

- [x] 2.1 Verify `python3 dev/check_explicit_any.py` reports 6
      occurrences in 3 files with exactly one `[RATCHET]` advisory for
      `src/scantpaper/savethread.py` (type-argument 4 below baseline
      11), no `[FAIL]`, and that `git diff --stat` shows only
      `src/scantpaper/savethread.py` before the baseline update.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect
      the diff: verify 13 -> 6 occurrences, 3 -> 3 files, 0 cast,
      6 type-argument, 0 bare, only the `savethread.py` entry changes
      from 11 to 4, and no entry is added, deleted or raised. Verify a
      clean `python3 dev/check_explicit_any.py` exits 0 with no
      `[RATCHET]` advisory.

- [x] 3.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage
      gate passes, zero unexecuted statements, and partial branches at
      the 73 and 164 baselines.

- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .`
      and confirm all are clean.

- [x] 3.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are
  satisfied, in the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check
  after the archive.

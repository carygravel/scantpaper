# Tasks

## 1. Request options annotation

- [x] 1.1 In `src/scantpaper/savethread.py`, retype
      `_options_from_request` to return `dict[str, object]` and
      annotate the existing `defaultdict(None)` copy as
      `defaultdict[str, object]`. Retype `_need_temp_pdf` to accept
      `Mapping[str, object] | None`. Add the narrow casts described in
      `design.md` in `do_save_pdf`, `do_save_image`, `do_save_text`
      and `do_save_hocr`, keeping lookup order, the `options` `None`
      assignment and `_post_save_hook` call shapes unchanged, and
      remove the now-unused `Any` import. Verify
      `ruff check src/scantpaper/savethread.py`,
      `ruff format --check src/scantpaper/savethread.py`,
      `ty check .` and `pytest -m "not integration"` are clean; make
      no other source or test edits.

## 2. Advisory check

- [x] 2.1 Verify `python3 dev/check_explicit_any.py` reports 2
      occurrences in 2 files with exactly one `[RATCHET]` advisory for
      `src/scantpaper/savethread.py` (type-argument 0 below baseline
      1), no `[FAIL]`, and that `git diff --stat` shows only
      `src/scantpaper/savethread.py` before the baseline update.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect
      the diff: verify 3 -> 2 occurrences, 3 -> 2 files, 0 cast,
      2 type-argument, 0 bare, that the `savethread.py` entry is
      removed, and that the `docthread.py` and `window_contract.py`
      entries are unchanged. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.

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

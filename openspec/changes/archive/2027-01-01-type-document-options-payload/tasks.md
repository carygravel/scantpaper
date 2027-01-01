# Tasks

## 1. Payload declaration

- [x] 1.1 In `src/scantpaper/payload.py`, add `Callable` to the
      `TYPE_CHECKING` `collections.abc` import and import `Response`
      from `scantpaper.basethread` and `Unpaper` from `scantpaper.unpaper`
      type-only; add the `DocumentOptions` `TypedDict` (`total=False`)
      with the 27 keys and consumer-derived field types from
      `design.md`. Verify `ruff check`, `ruff format --check` on the
      file, `ty check .` and `pytest -m "not integration"` are clean.

## 2. Document annotations

- [x] 2.1 Retype the three import callbacks
      (`_get_file_info_finished_callback1`,
      `_get_file_info_finished_callback2_multiple_files`,
      `_get_file_info_finished_callback2`) as `DocumentOptions`, import
      the type under `TYPE_CHECKING`, add the narrow casts at the
      callback1 call, the callback1 `defaultdict` and the
      `create_pidfile` call, and wrap the `passwords` truthiness test in
      `bool`. Annotate the matching three local `options` dicts in
      `tests/test_document.py` as `DocumentOptions` and add the
      `TYPE_CHECKING` import. Keep the `Any` import until 2.2. Verify
      `ruff check`, `ruff format --check` on the edited files,
      `ty check .` and `pytest -m "not integration"` are clean.
- [x] 2.2 Retype `_post_process_rotate`, `_post_process_unpaper`,
      `_post_process_udt` and `_post_process_ocr` as `DocumentOptions`,
      update `_post_process_scan` with the `defaultdict` cast, the two
      casts to `dict[str, object]` at the unchanged helper signatures,
      and the seven `bool` truthiness wrappers with explicit `.get`
      defaults; annotate the matching four local `options` dicts in
      `tests/test_document.py`; drop the now-unused `Any` import in
      `document.py`. Verify `ruff check`, `ruff format --check` on the
      edited files, `ty check .` and `pytest -m "not integration"` are
      clean.

## 3. Advisory check

- [x] 3.1 Verify `python3 dev/check_explicit_any.py` reports 30
      occurrences in 5 files with exactly one `[RATCHET]` advisory for
      `src/scantpaper/document.py` (type-argument 0 below baseline 7),
      no `[FAIL]`, and that `git diff --stat` shows only
      `src/scantpaper/payload.py`, `src/scantpaper/document.py` and
      `src/scantpaper/tests/test_document.py` before the baseline
      update.

## 4. Baseline and quality gates

- [x] 4.1 Run `python3 dev/check_explicit_any.py --update` and inspect
      the diff: verify 30 -> 23 occurrences, 5 -> 4 files, 0 cast,
      23 type-argument, 0 bare, the `document.py` entry deleted, and no
      entry reduced, added or raised. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.
- [x] 4.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage
      gate passes, zero unexecuted statements, and partial branches at
      the 73 and 164 baselines.
- [x] 4.3 Run `ruff format --check .`, `ruff check .` and `ty check .`
      and confirm all are clean.
- [x] 4.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are
  satisfied, in the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check
  after the archive.

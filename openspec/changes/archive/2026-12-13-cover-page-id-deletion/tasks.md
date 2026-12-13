# Tasks

## 1. Regression tests for page-ID deletion

- [x] 1.1 Add `test_delete_selection_sends_page_ids_not_row_indices` to
  `src/scantpaper/tests/test_basedocument.py`: build pages `101, 102, 103`,
  capture `thread.send` with the local `mock_send` pattern, select
  indices `[0, 2]`, call `delete_selection()`, and assert the captured
  args are `{"page_ids": [101, 103]}`. Verify with
  `pytest -k test_delete_selection_sends_page_ids_not_row_indices`.
- [x] 1.2 Add `test_repeated_delete_by_page_id_is_idempotent` to
  `src/scantpaper/tests/test_docthread.py`: on a `temp_db`, add pages A,
  B and C, delete A by its page ID twice, and assert
  `page_number_table()` still lists exactly B and C with consecutive
  row IDs. Verify with
  `pytest -k test_repeated_delete_by_page_id_is_idempotent`.
- [x] 1.3 Record the fail-before evidence in the pull request or commit
  message, using `git show a95296e^:scantpaper/basedocument.py`
  (`delete_selection()` sent `{"row_ids": ids}`) and
  `git show a95296e^:scantpaper/docthread.py` (the handler rejected
  `page_ids` with `ValueError`). Verify that both new tests pass on the
  working tree with the command from tasks 1.1 and 1.2.

## 2. Remove positional deletion from the worker

- [x] 2.1 Simplify `DocThread.do_delete_pages()` in
  `src/scantpaper/docthread.py` to read only `page_ids`, raise
  `ValueError("Specify page_ids")` when it is empty, keep the
  `initial_page_id IN (...)` delete and renumber logic, and answer with
  `{"type": "page", "remove": page_ids}`. Verify that
  `grep -n 'row_ids' src/scantpaper/docthread.py` shows no use inside
  `do_delete_pages()` and that `pytest -k test_do_delete_pages_ids`
  passes. The full `pytest -k 'do_delete_pages'` check lands in task 2.3,
  once the row-ID tests are converted or removed.
- [x] 2.2 Convert the remaining row-ID deletion callers in tests to page
  IDs: `test_101_document.py::test_db` and
  `test_docthread.py::test_version_page_noops_without_source_row`, using
  the page ID reported by `page_number_table()` or returned by
  `add_page()`. Verify both tests pass. The final
  `grep -rn '{"row_ids"' src/scantpaper/tests` check lands in task 2.3,
  once the row-ID handler test is removed.
- [x] 2.3 Delete `test_do_delete_pages_row_ids` and update
  `test_do_delete_pages_no_args` to expect `Specify page_ids`. Verify
  with `pytest -k 'do_delete_pages'`.
- [x] 2.4 Remove the stale TODO above `do_delete_pages()` (currently at
  `src/scantpaper/docthread.py:714`). Verify with
  `grep -rn 'Commit a95296e' src/scantpaper` returning no matches.

## 3. Integration checks

- [x] 3.1 Run the full suite with `pytest` and confirm every test passes
  and the coverage gate stays at or above 99%.
- [x] 3.2 Run `ruff format --check .`, `ruff check .` and `ty check .`
  and confirm no diagnostics.
- [x] 3.3 Run `python3 dev/check_test_coverage.py` and confirm zero
  unexecuted statements in both scopes; include any `[RATCHET]` advisory
  suggestion in the test-results summary instead of editing the baseline
  silently.
- [x] 3.4 Run `openspec validate --changes --strict --no-interactive` and
  confirm this change validates.
- [x] 3.5 Confirm `README.md` needs no edit by checking that the diff
  contains no user-visible behaviour change.

## Workflow follow-up

- Archive the change in the commit that ticks its last task.
- Before pushing, run all five validation commands from `AGENTS.md`:
  `openspec validate --specs --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `python3 dev/check_generated_instructions.py` and
  `python3 dev/check_change_archive.py`.

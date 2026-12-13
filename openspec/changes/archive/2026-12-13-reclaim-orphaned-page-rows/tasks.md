# Tasks

## 1. Reclaim rows when a redo branch is discarded

- [x] 1.1 Add failing regression tests in
  `src/scantpaper/tests/test_docthread.py` for: a discarded added page removes
  its page and image; a discarded page version is removed; a shared image
  survives; a page referenced by an older action survives; and a normal
  forward action triggers no sweep. Verify each new test fails against the
  current code for the expected reason.
- [x] 1.2 Add the reclamation helper using the ordered `NOT IN` deletes from
  `design.md`, and call it from `_take_snapshot()` only when the redo
  `page_order` delete reports a non-zero row count. Verify the tests from 1.1
  pass.
- [x] 1.3 Verify undo and redo still behave after cleanup by running
  `pytest src/scantpaper/tests/test_docthread.py -k "undo or redo or version"`
  and checking that page contents and numbering are unchanged.

## 2. Repair unreferenced rows when a session is opened

- [x] 2.1 Add failing tests that create a session with page and image rows no
  action references, reopen it, and assert those rows are gone; and that a
  clean session is left intact. Verify the tests fail against the current
  code.
- [x] 2.2 Run the same reclamation helper after `open()` has applied its
  migrations and commit the result. Verify the tests from 2.1 pass and that
  `test_reopen_after_deleting_all_pages_stays_empty` still passes.
- [x] 2.3 Verify an opened session still restores its latest action by running
  `pytest src/scantpaper/tests/test_docthread.py -k "open or reopen"`.

## 3. Remove stale comments and run the project gates

- [x] 3.1 Remove the `number_undo_steps` TODO and the "delete those outside the
  undo limit" line from `_take_snapshot()`, replacing the remaining cleanup
  comment with the implemented behavior. Verify `grep` finds no
  `number_undo_steps` or `outside the undo limit` text.
- [x] 3.2 Run the full test suite with `pytest` and verify every test passes.
- [x] 3.3 Run `ruff format .`, `ruff check .`, and `ty check .` and verify each
  reports no changes or diagnostics.
- [x] 3.4 Run `python3 dev/check_test_coverage.py` and verify shipped and test
  code have no unexecuted statements and no new partial-branch debt.

## Workflow follow-up

- Archive the change in the commit that ticks its last task.
- Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `openspec validate --archived --no-interactive`, and
  `python3 dev/check_change_archive.py` before pushing.

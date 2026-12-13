# Tasks

## 1. Remove the dead context guard

- [x] 1.1 Delete `test_delete_selection_with_context` from
      `src/scantpaper/tests/test_basedocument.py` and simplify the local
      `delete_selection` mocks in
      `test_delete_selection_extra_edge_cases` and
      `test_delete_selection_extra_reselect` so they no longer accept
      `_self` or `context`. Verify with
      `pytest src/scantpaper/tests/test_basedocument.py -k delete_selection`.
- [x] 1.2 In `src/scantpaper/basedocument.py`, remove the `_context`
      initialisation from `BaseDocument.__init__()`, remove `_self` and
      `context` from `BaseDocument.delete_selection()`, and delete the
      context guard and its `FIXME` comment. Verify that
      `grep -n "_context\|context is not None" src/scantpaper/basedocument.py`
      returns nothing and that
      `pytest src/scantpaper/tests/test_basedocument.py -k delete_selection`
      passes.
- [x] 1.3 Confirm the GTK 4 drag path is untouched: `_suppress_delete` is
      still set by `reorder_pages()` and cleared by `_on_drag_end()`, and
      the existing suppression tests still pass. Verify with
      `pytest src/scantpaper/tests/test_basedocument.py -k suppress`.

## 2. Full verification

- [x] 2.1 Run the complete suite with `pytest` and confirm it passes
      without skips changing in a canonical environment.
- [x] 2.2 Run `ruff check .`, `ruff format --check .`, and `ty check .`;
      confirm all three are clean.
- [x] 2.3 Run `python3 dev/check_test_coverage.py`; confirm there are no
      unexecuted statements. If it reports a `[RATCHET]` advisory for the
      removed partial branches, record the suggested baseline reduction in
      the test-results summary.
- [x] 2.4 Run `openspec validate --changes --strict --no-interactive` and
      confirm the change validates before it is archived.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, per
  `AGENTS.md`.

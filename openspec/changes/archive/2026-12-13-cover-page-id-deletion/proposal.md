# Proposal

## Why

Commit `a95296e` fixed page deletion by addressing pages with their stable
page IDs instead of their shifting row positions. The TODO left at
`src/scantpaper/docthread.py:714` asks for a regression test for that fix,
but no such test exists, and the fix's contract is currently upheld only by
convention. A second gap is that `do_delete_pages()` still accepts
positional `row_ids`, although no production caller has sent them since
the fix; the dead branch keeps alive the exact addressing mode that made
the bug possible.

## What Changes

- Add a regression test proving that `BaseDocument.delete_selection()`
  sends the selected rows' page IDs, not their row indices, so a request
  is immune to renumbering that happens before it is processed.
- Add a regression test proving that a repeated (or queued) deletion by
  page ID is idempotent: it removes only the named pages and never the
  page that a stale positional request would have hit.
- Remove the production-dead `row_ids` branch from
  `DocThread.do_delete_pages()`, leaving page IDs as the only supported
  deletion address.
- Delete the two handler tests that merely exercise the removed branch
  (`test_do_delete_pages_row_ids` and the `row_ids` case in
  `test_db`/`test_version_page_noops_without_source_row`) and move those
  remaining test scenarios to page IDs.
- Remove the stale TODO comment once the tests exist.

No user-visible behaviour, data model, storage format or dependency
changes are intended. Deletion remains addressable by page ID only, which
is what the application already sends.

## Capabilities

_This change adds regression tests and removes an unreachable handler
branch. It alters no user-visible behaviour, so `skip_specs: true` is set
in `.openspec.yaml` and no capability specs are created or modified. The
existing `page-numbering` and `test-coverage` requirements already cover
post-delete renumbering and the audit, and they are not changed._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- **Code:** `src/scantpaper/docthread.py` (`do_delete_pages()` and the
  TODO above it).
- **Tests:** `src/scantpaper/tests/test_basedocument.py` (new
  page-ID regression tests), `src/scantpaper/tests/test_docthread.py`
  (remove `test_do_delete_pages_row_ids`; convert remaining row-ID
  scenarios to page IDs), and `src/scantpaper/tests/test_101_document.py`
  (convert remaining row-ID requests to page IDs).
- **Docs:** `README.md` is unaffected because nothing user-visible
  changes.
- **Dependencies:** none.
- **Coverage:** removing the branch and its tests removes executed code
  from both scopes. `dev/check_test_coverage.py` may report a `[RATCHET]`
  advisory suggesting a lower test-code partial-branch baseline; the
  suggested value, if any, belongs in the test-results summary rather
  than in hidden configuration.

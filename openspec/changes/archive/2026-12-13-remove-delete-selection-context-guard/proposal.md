# Proposal

## Why

`BaseDocument.delete_selection()` still carries a GTK 3-era guard that
tracks a drag context in `self._context` to ignore the second
`drag-data-delete` signal emitted by the same drop. GTK 4 has no
`drag-data-delete` signal, and the migration rewired drops through
`_on_drop_rows()`, which calls `reorder_pages()` or `copy_pages_to()`
instead of deleting anything. No production caller passes a `context`;
only a unit test does, so the guard is dead production code kept alive by
the test that covers it. The misleading `FIXME` comment and the leftover
state make the delete path look more complex and fragile than it is.

## What Changes

- Remove the GTK 3-era duplicate-drop guard from
  `BaseDocument.delete_selection()`: the `context` parameter, the
  `_context` dictionary initialised in `BaseDocument.__init__()`, and the
  associated `FIXME` comment.
- Remove the now-unused `_self` positional parameter, which was the widget
  argument from the same GTK 3 signal connection. No current caller passes
  it.
- Delete the unit test that manufactures a `context` to exercise the dead
  guard, and simplify the two test-local `delete_selection()` mocks that
  accepted a `context` argument.
- Keep `_suppress_delete` and `_on_drag_end()` unchanged. They are the
  current GTK 4 drag-reorder protection: the flag is set when a reorder is
  dispatched and cleared when the drag ends, independently of the removed
  context guard.

No user-visible behaviour, data model, or dependency changes are intended.
This is a pure dead-code removal that leaves the delete path unchanged.

## Capabilities

_This change removes unreachable code and a test that only exercised it.
It alters no user-visible behaviour, so `skip_specs: true` is set in
`.openspec.yaml` and no capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- **Code:** `src/scantpaper/basedocument.py` (`BaseDocument.__init__()` and
  `BaseDocument.delete_selection()`).
- **Tests:** `src/scantpaper/tests/test_basedocument.py` (remove
  `test_delete_selection_with_context`; update the two local
  `delete_selection` mocks).
- **Docs:** `README.md` is unaffected because nothing user-visible changes.
- **Dependencies:** none.
- **Coverage:** removing the guard also removes two fully covered branches.
  `dev/check_test_coverage.py` may report a `[RATCHET]` advisory suggesting
  a lower partial-branch baseline; the suggested value, if any, belongs in
  the test-results summary rather than in hidden configuration.

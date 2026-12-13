# Design

## Context

See `proposal.md` - Why. The relevant current state:

- `BaseDocument.__init__()` initialises `self._context = {}` alongside
  `self._suppress_delete = False`.
- `BaseDocument.delete_selection()` takes `_self`, `context`, and
  `**kwargs`. It first honours `_suppress_delete`, then runs the
  `_context` guard, then dispatches `delete_pages`.
- The guard was introduced for GTK 3, where
  `self.connect("drag-data-delete", _weak_callback(self, "delete_selection"))`
  passed a `Gdk.DragContext` and could fire twice for one drop.
- GTK 4 has no `drag-data-delete` signal. The migration removed that
  connection; `_on_drop_rows()` now calls `reorder_pages()` (no Ctrl) or
  `copy_pages_to()` (Ctrl held), and those paths never call
  `delete_selection()`.
- `delete_selection_extra()` is the only production caller, at
  `basedocument.py:759`, and passes only `finished_callback=`.
- `test_basedocument.py:1349` is the only caller that passes `context`.

## Goals / Non-Goals

**Goals:**

- Leave `delete_selection()` with one clear protection mechanism for drag
  reorders: `_suppress_delete`, not a dead context dictionary.
- Remove the misleading `FIXME` comment and the state that only exists to
  serve it.
- Keep the existing delete, cut, and reorder behaviour unchanged.

**Non-Goals:**

- Re-evaluating whether `_suppress_delete` itself is still necessary under
  GTK 4. That needs real drag testing across the supported toolkit floor
  and current releases, and is outside this dead-code cleanup.
- Adding a general-purpose duplicate-request guard to `delete_selection()`.
  No current caller can produce a duplicate call.
- Changing page-reordering, clipboard, or `delete_selection_extra()`
  behaviour.

## Decisions

### 1. Delete the context guard instead of generalising it

The guard has no reachable production caller. Generalising it into an
in-flight deletion guard would invent a requirement that the application
does not have and would keep state that is hard to reason about.

Alternatives considered:

- **Replace `_context` with a boolean in-flight flag.** Rejected: there is
  no in-flight duplication to protect against. The only known duplicate
  source was the removed GTK 3 signal.
- **Keep the guard for defensive coverage.** Rejected: it is not defensive
  if no caller supplies a context, and a permanent test that fabricates one
  is false coverage rather than protection.

### 2. Remove `_self` in the same cleanup

`_self` was the widget argument supplied by the same GTK 3 signal
connection. Every current call is either `delete_selection()` or
`delete_selection(finished_callback=...)`, so the positional parameter is
unused. Removing it leaves the method as
`delete_selection(self, **kwargs: object)`.

Alternative considered: keep `_self` to avoid touching the signature.
Rejected: it preserves another GTK 3 artefact and leaves the same
question for a future reader.

### 3. Keep `_suppress_delete` and `_on_drag_end()` unchanged

`_suppress_delete` is set by `reorder_pages()` and cleared by
`_on_drag_end()`. It protects the reorder window independently of the
removed signal and is exercised by the existing
`test_reorder_then_stray_deletion_not_double_deleted`,
`test_drag_end_clears_suppress_flag`, and
`test_delete_selection_suppressed_after_reorder` tests. Removing it would
be a behavioural change, not a dead-code removal.

### 4. Test cleanup

- Delete `test_delete_selection_with_context`, which exists only to reach
  the guard.
- Simplify the two local `delete_selection` mocks in
  `test_delete_selection_extra_edge_cases` and
  `test_delete_selection_extra_reselect`; neither needs `_self` or
  `context`.
- Keep the suppression tests as the regression coverage for the actual
  drag-reorder protection.

## Risks / Trade-offs

- **A caller outside the repository passes `context`** -> This is a
  monolithic desktop application with no public plugin API. A repository
  search finds no such caller; the unit test is the only one.
- **A positional caller relies on `_self`** -> Every call site uses no
  positional argument or keyword arguments only. The two test-local mocks
  are updated in the same change.
- **Removing covered branches triggers a coverage-ratchet advisory** ->
  Run `python3 dev/check_test_coverage.py` after the change. The gate fails
  only if partial branches exceed the baseline, not if they fall below it;
  include any suggested baseline reduction in the test-results summary.
- **`_suppress_delete` looks equally suspicious to future readers** -> Its
  rationale is already documented at the flag's definition, the reorder
  dispatch and `_on_drag_end()`. Keep that explanation and do not bundle
  its removal into this change.

## Migration Plan

No migration or rollback steps are needed: this is a single, behaviour-
preserving code and test cleanup.

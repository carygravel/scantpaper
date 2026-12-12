# Design

See `proposal.md` for motivation and the delta spec for the requirement.

## Context

`EntryCompletion` (a `Gtk.Entry` subclass) shows a `Gtk.Popover` anchored to
itself. On every `changed` signal it rebuilds the popover rows from the
matching suggestions, then decides whether to present the popover:

```python
if self._matches and self.has_focus():
    self._popover.popup()
else:
    self._popover.popdown()
```

In GTK4 a `Gtk.Entry` does not take keyboard focus itself: it delegates the
focus to an internal `Gtk.Text` child. The window's focus widget is that
`Gtk.Text`, and `entry.has_focus()` is therefore always false while the user
types. Verified in a mapped, active window under Xvfb:

```
focus widget: Gtk.Text
entry.has_focus(): False
entry.get_focus_child(): Gtk.Text
```

The popover can be presented (calling `popup()` directly works), so only the
gate is wrong. The existing tests hide the defect by patching
`has_focus` to return true.

## Goals / Non-Goals

**Goals:** present the popover while the user types in a focused field; keep
the existing matching, ranking, keyboard and insertion behaviour; make the
focus decision testable without a mock.

**Non-Goals:** restoring the old inline (greyed remainder) completion, which
the popover migration deliberately dropped; changing how suggestions are
harvested or stored beyond dropping empty strings; changing the popup layout
or sizing.

## Decisions

- **Gate on the entry's delegated focus.** Present the popover when
  `self.has_focus()` is true or `self.get_focus_child()` is not `None`. The
  focus child is cleared when focus moves to another widget, so the second
  term is only true while the entry holds focus. Verified with two entries in
  one window: the unfocused entry's focus child is `None`.
  - Alternative rejected: walk from `root.get_focus()` and test
    `focus.is_ancestor(self)`. Correct, but it needs a `Gtk.Window` type check
    to reach `get_focus()` and reaches further than the widget needs.
  - Alternative rejected: drop the gate entirely and always `popup()` when
    matches exist. That would present the popover during construction, before
    the dialog is mapped, and while another field has focus if suggestion
    lists change.
- **Show the popover without a modal grab.** `Gtk.Popover` grabs input by
  default, and `set_autohide(True)` keeps that grab, which redirects the
  keyboard into the popover so the field stops receiving keystrokes. Set
  `autohide` to false, and dismiss the popover explicitly on Escape, row
  activation, an empty match list and focus-out. Make the list and its rows
  non-focusable as well, so a click on a row cannot move focus out of the
  field; the rows stay activatable.
  - Alternative rejected: keep the modal grab and rely on shortcuts inside the
    popover. The user must be able to keep typing.
  - Consequence: a click on a non-focusable part of the dialog no longer
    dismisses the popover. Escape, accepting a row, an empty match list and
    leaving the field all dismiss it.
- **Drop empty suggestions when they are added.** Filter falsy strings in
  `add_to_suggestions()`, which `set_suggestions()` and both constructor
  paths go through, rather than in the save dialog's config load.
  - Alternative rejected: filter in `dialog/save.py` when reading
    `*-suggestions`. That leaves the blank row clickable for suggestions added
    at runtime, and puts the rule in a caller instead of the widget that shows
    the list.
  - The persisted rc entries are cleaned up by the existing save path:
    `Save.update_config_dict()` writes back `get_suggestions()`, so the next
    save drops the stored empties.
- **Test with real focus.** Add a regression test that presents a window,
  calls `grab_focus()` on the entry, sets text and asserts
  `_popover.get_visible()`. Keep the existing keyboard and row tests, but stop
  patching `has_focus` for the presentation test; the patched helper may stay
  for tests that only exercise key handling if it does not mask the gate.
- **No README change.** README already documents that the metadata fields
  autocomplete; this change restores that documented behaviour. Add a
  changelog entry instead.

## Risks / Trade-offs

- **A future toolkit focuses the entry directly** → the `has_focus()` term
  still covers that case; both delegation styles are accepted.
- **`changed` fires while the window is inactive** (e.g. programmatic text
  set) → the focus child is `None` then, so no popover appears. Covered by the
  empty-window test helper.
- **A false guard passes the visible test on one toolkit only** → the test
  uses real focus rather than a mocked method, so a regression in the gate
  fails on the same toolkit the suite runs under.
- **Blank rows remain in the rc file until the next save** → accepted; they
  are invisible in the popup immediately.

## Migration Plan

1. Add the delegated-focus gate and empty-suggestion filter.
2. Add the real-focus regression tests.
3. Re-run the suite (no entry-completion coverage regression) and the strict
   OpenSpec validation.

Rollback is a revert of the single shipped module; no data migration.

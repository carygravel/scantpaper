# Design

## Context

`EntryCompletion` adds an inline completion popup to a `Gtk.Entry` and is
fed by a `Gtk.ListStore`. GTK 4 deprecated it in 4.10 without a
replacement and says not to use it in new code. The metadata fields use
it for author, subject, and keyword suggestions.

## Goals / Non-Goals

**Goals:** remove the deprecated completion calls; keep matching,
keyboard selection, and the value inserted on activation.

**Non-Goals:** changing the suggestion data or the dialog layout.

## Decisions

- Use a `Gtk.Popover` anchored to the entry, containing a `Gtk.ListBox`
  of filtered suggestions.
- Filter on the entry's `changed` signal with the existing match
  function.
- Handle Up/Down/Enter/Escape with a `Gtk.EventControllerKey` on the
  entry.
- Keep a small model surface (`append_text`, `get_model`) over a Python
  list so the existing tests and callers keep working.
- Alternative rejected: keep `Gtk.EntryCompletion` and filter the
  warnings.

## Risks / Trade-offs

- Focus and popover dismissal are easy to regress -> test keyboard
  navigation and focus-out.
- The inline completion preview differs from a popover -> the tests
  assert the inserted value, not the preview.

## Migration Plan

1. Reimplement `entry_completion.py`.
2. Update the save-dialog call sites.
3. Remove the allowlist entries.

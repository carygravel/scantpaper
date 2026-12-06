# Design

## Context

`ComboBoxText` subclasses `Gtk.ComboBoxText` and adds an index column.
Callers use `changed`, `append_text`, `prepend_text`, `insert_text`,
`remove`, `remove_all`, `set_active`, `get_active`, and
`get_active_text`. `Gtk.DropDown` has a different model and selection API.

## Goals / Non-Goals

**Goals:** remove the deprecated combo calls; keep the wrapper surface
and the `changed` signal.

**Non-Goals:** changing the visible list or the selection model.

## Decisions

- Subclass `Gtk.DropDown` with an internal `Gtk.StringList`.
- Implement the compatibility methods: `append_text`/`insert_text`/
  `prepend_text` via `splice`, `remove`/`remove_all` via `remove`/
  `splice`, and `set_active`/`get_active` over `set_selected`/
  `get_selected`.
- Define a `changed` GObject signal and emit it on
  `notify::selected` so existing connections keep working.
- Keep `data`, `index_column`, and `text_column`.
- Alternative rejected: keep `Gtk.ComboBoxText` and filter the warnings.

## Risks / Trade-offs

- Layout and keyboard behaviour differ -> cover each dialog with its
  existing tests.
- A signal named `changed` on a `Gtk.DropDown` subclass could collide
  with a future GTK signal -> keep the compatibility emission internal.

## Migration Plan

1. Reimplement `comboboxtext.py`.
2. Port the direct uses.
3. Remove the allowlist entries.

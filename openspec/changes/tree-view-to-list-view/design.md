# Design

## Context

`SimpleList` is a `Gtk.TreeView` subclass; `BaseDocument` extends it. It
exposes a `data` property returning `TiedList`, whose rows wrap a
`Gtk.TreeIter` and a `Gtk.TreeModel`. Selection, drag-reorder, and cell
editing are built on the tree model. The GTK 4.6 floor already provides
`Gtk.ListView`, `Gtk.ColumnView`, `Gio.ListStore`, and the selection
models.

## Goals / Non-Goals

**Goals:** remove the deprecated tree/list calls; keep the wrapper API,
selection, drag-reorder, and edit behaviour.

**Non-Goals:** changing the visible list layout or the persistence model.

## Decisions

- Store rows in a `Gio.ListStore` of a small `GObject.Object` row type
  with one property per column.
- Use `Gtk.SingleSelection`/`Gtk.MultiSelection` and
  `Gtk.SignalListItemFactory` for the view and its cells.
- Keep `TiedList`/`TiedRow` as adapters over the list store so callers do
  not change.
- Keep the existing `Gtk.DragSource`/`Gtk.DropTarget` controllers; they
  are widget-level and do not depend on the tree model.
- Alternative rejected: keeping `Gtk.TreeView` and filtering the
  warnings. That leaves the deprecation in place.

## Risks / Trade-offs

- Selection and drag semantics differ -> port one behaviour at a time and
  run the full suite.
- Column editing differs -> cover editable columns with regression tests.

## Migration Plan

1. Introduce the list store and wrapper in `simplelist.py`.
2. Port `basedocument.py` and the dialogs.
3. Remove the allowlist entries.

Rollback is per commit; no data migration.

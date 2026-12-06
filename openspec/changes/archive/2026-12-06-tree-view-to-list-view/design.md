# Design

## Context

`SimpleList` is a `Gtk.TreeView` subclass with a `Gtk.ListStore`; its
`data` property returns `TiedList`, whose rows wrap a `Gtk.TreeIter`.
`BaseDocument` extends it with the thumbnail list, selection, drag
reorder, typeahead, and page-number editing. `PaperList` and
`TesseractParams` use the tree columns and sort; the session list uses a
multiple tree selection. GTK 4.6 provides `Gtk.ListView`,
`Gtk.ColumnView`, `Gio.ListStore`, and the selection models.

## Goals / Non-Goals

**Goals:** remove the deprecated tree/list calls from the wrapper and
every consumer; keep the wrapper API, selection, drag-reorder, sorting,
column sizing, and editing behaviour.

**Non-Goals:** changing the visible list layout or the persistence model.

## Decisions

- Store rows in a `Gio.ListStore` of a small `GObject.Object` row type
  with one property per column.
- Use `Gtk.ColumnView` for lists with visible columns and
  `Gtk.ListView` for the headerless thumbnail list; build cells with
  `Gtk.SignalListItemFactory`.
- Keep `TiedList`/`TiedRow` as adapters over the list store and the row
  object.
- Use `Gtk.MultiSelection` for the thumbnail and session lists and keep
  the existing `Gtk.DragSource`/`Gtk.DropTarget` controllers.
- Replace the tree-model `row-changed` reorder hook with the list
  store's `items-changed` signal.
- Use a `Gtk.ColumnViewColumn` sorter for the paper list and set
  expand/resizable on the `ColumnViewColumn` for tesseract parameters.
- Alternative rejected: keep `Gtk.TreeView` and filter the warnings.

## Risks / Trade-offs

- Selection, drag, and typeahead semantics differ -> port one behaviour
  at a time and run the thumbnail tests.
- Inline page-number editing differs -> cover it with the document
  tests.
- Sorting and column sizing differ -> cover them with the paper-list and
  tesseract tests.

## Migration Plan

1. Rewrite the wrapper and its tests.
2. Port `BaseDocument` and the thumbnail tests.
3. Port the `app_window` thumbnail use.
4. Port the paper list, tesseract list, and session list.
5. Remove the allowlist entries.

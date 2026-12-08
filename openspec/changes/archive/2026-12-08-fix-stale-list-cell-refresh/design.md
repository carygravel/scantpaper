# Design

## Context

See proposal.md - Why.

`SimpleList` stores each row as a `_Row` (a `GObject.Object` holding a Python
list) in a `Gio.ListStore`. `Gtk.ListView`/`Gtk.ColumnView` bind cell widgets
with a `Gtk.SignalListItemFactory`, so a cell only re-reads its value on
`bind`. There are two in-place mutation paths, both funnelling through
`_Row.set()`:

- `TiedRow.__setitem__`, used by `BaseDocument.renumber()` and
  `PaperList.do_paper_sizes_row_changed()`;
- `SimpleList._set_row_value`, used when a cell edit commits.

Both then emit `store.items_changed(position, 0, 0)`. GTK's list item manager
treats that notification as `remove_items(0)` + `add_items(0)` +
`ensure_items(n, 0)`: nothing is removed or added, so no cell is rebound. The
`Gtk.ListStore` path used before the migration emitted `row-changed`, which a
`Gtk.TreeView` used to repaint the cell, so the regression came with the
`Gio.ListStore` migration.

`BaseDocument._on_row_changed` and `PaperList.do_paper_sizes_row_changed` still
need the `items-changed` emission as their edit hook, so it stays.

## Goals / Non-Goals

**Goals:**

- A value changed in place repaints the cells bound to that row without a model
  insertion or removal.
- The current selection, scroll position and focus are unaffected.
- The fix is toolkit-version independent (GTK 4.6 floor and newer).

**Non-Goals:**

- Changing the row data model, the `data`/`TiedList`/`TiedRow` surface, or how
  page numbers are derived.
- Replacing the list widgets or revisiting the `items-changed` edit hook.
- Specifying the paper-size rename beyond the repaint it gains from the fix.

## Decisions

### Decision: notify bound cells from the row object

Give `_Row` a `changed` signal carrying the column index, emitted by
`_Row.set()`. `SimpleList._bind_widget` connects the bound cell to the row;
the handler re-applies the row's value to that widget when the emitted index
matches the cell's column, guarded by `_binding` so it does not loop through
the edit signal. `_unbind_cell` disconnects the handler so a recycled widget
cannot be updated for a row it no longer shows.

Rationale: the row object is already the single choke point for in-place
changes, and the view only needs to re-read one cell. No model signal is
invented and no selection state is touched.

Alternatives considered:

- Replace the row with a new `_Row` via `store.splice(position, 1, [row])`.
  The view does rebind, but GTK drops the selection at that position because
  the item identity changed; restoring it would add selection churn to every
  renumber step.
- Splice the same `_Row` object. It does not rebind either, because the item
  identity is unchanged, so the cell keeps its stale text.
- Emit a synthetic `items_changed(position, 1, 1)`. It neither rebinds nor
  breaks the model, so it does not solve the problem.
- Reset the view's model after a renumber. It repaints, but loses scroll
  position and focus and rebuilds every row.
- Add GObject properties per column and use `bind_property`. The columns are
  dynamic, so this would need generated per-column row classes for no gain
  over a single signal.

### Decision: keep the zero-added/zero-removed emission

`items_changed(position, 0, 0)` is still emitted after a row value changes.
`BaseDocument._on_row_changed` uses it to move an edited page to its new
position, and the paper list uses it to de-duplicate a renamed entry. The
signal handler is the repaint path; the emission remains the edit hook.

## Risks / Trade-offs

- A row signal handler left connected to a recycled widget would repaint the
  wrong cell -> disconnect it in the same place edit handlers are disconnected
  on unbind, and key the stored handler by widget.
- Re-rendering a focused `Gtk.Entry` could reset the cursor -> row values only
  change when an edit commits or when code renumbers; both paths expect the
  widget text to be rewritten.
- A renumber of n pages now runs n cell repaints -> each repaint rewrites one
  small widget, the same work a rebind would do, and the existing code already
  emits one `items_changed` per row.
- GTK version drift could change how a zero-added change is handled -> the fix
  no longer depends on that notification reaching the view, so the floor and
  newer toolkits behave the same.

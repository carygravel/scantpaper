# Design

## Context

See `proposal.md` — Why. The current drag-and-drop state after
`fix-thumbnail-dnd`:

- `SimpleList` is a `Gtk.Box` whose `self._view` (`Gtk.ListView` when headers
  are hidden, `Gtk.ColumnView` otherwise) is appended directly. `_positions`
  maps each bound row widget to its list position; for the thumbnail list's
  headerless `ListView` that widget is the row box created by the row factory.
- `get_drop_index(x, y)` is the single source of truth for the reorder
  destination: it returns the hovered position and whether the pointer is in
  the lower half, and `_on_drop_rows` converts that to the post-removal index.
- `drag_motion_callback` in `app_window.py` is connected to both
  `rows_drop_target` and `files_drop_target` "motion" signals. It auto-scrolls
  the parent `Gtk.ScrolledWindow`; it does not draw a drop position.
- `BaseDocument` owns the targets, the `_internal_drag` flag, the drag subject
  (`_drag_rows`), `_on_drop_rows` and `_on_drag_end`.
- The earlier `fix-drag-reorder-crash` change removed GTK's
  `set_drag_dest_row()` highlight (a `GtkTreeView` native crash) and
  deliberately deferred a custom painted insertion line until it was missed.

## Goals / Non-Goals

**Goals:**

- Show an accurate insertion gap while an internal page drag is over the list.
- Match the reorder exactly: before/after the hovered row, and after the last
  row for an append.
- Draw without changing row layout and without intercepting pointer events.
- Keep the GTK 4.6 / PyGObject 3.42 floor and avoid the deprecated tree-view
  drag helpers.

**Non-Goals:**

- A textual "insert before/after page N" label or an animated/fading line.
- A user-configurable indicator colour or width.
- Correcting the line frame-by-frame during a stationary auto-scroll; the next
  motion event recomputes it.
- Showing a gap for external file drags (they append to the list and keep
  their existing import feedback).

## Decisions

### D1: Draw a custom overlay line, not a row style or GTK's native highlight

Wrap the view in a `Gtk.Overlay` and add a small non-interactive widget as an
overlay child. The widget draws one 2px rectangle in `do_snapshot()`:

```python
snapshot.append_color(self._color, Graphene.Rect().init(0, self._y, width, 2))
```

**Alternative — CSS class on the hovered row** (`box-shadow` or `border`).
Rejected: the 100px thumbnail and the page-number entry fill the row, so an
inset shadow can be hidden; a real border shifts the row by 2px during the
drag; and in the ColumnView path `_positions` maps cells, not the row, so the
class would colour only one cell.

**Alternative — GTK's native drop highlight.** Rejected: the deprecated
`GtkTreeView.set_drag_dest_row()` path crashed the previous implementation,
and the current list is not a `GtkTreeView` anyway.

### D2: Derive the gap from `get_drop_index()` and the row's bounds

`SimpleList.show_drop_indicator(x, y)` calls the same `get_drop_index(x, y)`
used by the drop handler, so the line and the reorder cannot disagree:

- `(position, after=False)` → line at the row's top edge;
- `(position, after=True)` → line at the row's bottom edge;
- `None` → line at the bottom edge of the last visible row (the append case);
  hidden when there are no rows.

The row bounds come from `widget.compute_bounds(self)`; the y is clamped to the
list's visible height so a partially scrolled row still shows the line at the
edge. The indicator stores only its y and skips a redraw when the y has not
changed.

### D3: Overlay plumbing stays inside `SimpleList`

`SimpleList.__init__` creates `self._overlay = Gtk.Overlay()` and sets the view
as its child, then adds the indicator as an overlay child and appends the
overlay instead of the view. `set_headers_visible()` rebuilds the view but
swaps it into the same overlay, so the indicator survives a view rebuild.

The indicator widget sets `can_target=False` and `focusable=False` and expands
in both directions, so it covers the view without stealing clicks or focus.
`SimpleList` exposes `show_drop_indicator(x, y)` and
`clear_drop_indicator()`; callers do not touch the widget directly.

### D4: Wire the row target only, and clear on every exit path

`drag_motion_callback` uses its previously ignored x coordinate. When the
target is `slist.rows_drop_target` and `slist._internal_drag` is set, it draws
the line; otherwise it clears it. This keeps external file drags (the files
target) and external text drags from showing a row gap.

`BaseDocument` connects the row target's `leave` signal to clear the line,
clears it at the start of `_on_drop_rows`, and clears it again in
`_on_drag_end` as a safety net for a cancelled or out-of-window drag. The
existing auto-scroll code stays in `drag_motion_callback` and runs alongside
the indicator update.

### D5: A 2px green line

The line is 2px tall and spans the list width, using a local
`#2ec27e` `Gdk.RGBA` constant. Green distinguishes it from the theme's blue
selection colour and matches the requested feedback; a CSS-driven colour can
replace the constant later without changing the API.

### D6: Auto-scroll updates on the next motion

`drag_motion_callback` scrolls the adjustment and recomputes the indicator in
the same event. GTK applies the new allocation after the handler returns, so
the line can be one frame behind while the pointer sits in the scroll zone.
The next motion event — which is what drives the auto-scroll — recomputes it.
Hooking the adjustment's `value-changed` signal would remove that one-frame
lag, but it needs the last pointer point stored and a handler disconnected at
drag end; it is deferred until the simple version is in use.

## Risks / Trade-offs

- **The overlay changes the widget tree other tests and code walk.** Keep
  `self._view` and `_positions` semantics unchanged, update
  `set_headers_visible` and run the full suite, especially the realized-tree
  snapshot tests.
- **A partially visible row has bounds outside the viewport.** Clamp the line
  to the list's visible height; the gap still reads correctly at the edge.
- **The hovered row is not realized or bound.** `_positions` has no entry;
  hide the line and wait for the next motion.
- **The indicator could intercept clicks or focus.** `can_target=False` and
  `focusable=False` on the overlay child.
- **GTK 4.6 compatibility.** Use only `Gtk.Overlay`, `Gtk.Snapshot.append_color`
  and `Graphene.Rect` (verified on the installed GTK); no newer APIs.
- **Auto-scroll lag.** The next motion corrects it; documented as a
  non-goal for this change.
- **File drags must not show a row gap.** Gate on the row target identity and
  `_internal_drag`, not on the presence of a `Gdk.FileList` alone.

## Migration Plan

No storage, schema, session or undo-format change. Rollback removes the
overlay, the indicator widget, the two public methods and the motion/clear
wiring; reordering itself is unaffected.

## Open Questions

None.

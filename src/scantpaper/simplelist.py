"""A simple interface to GTK's list widgets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, cast
from warnings import warn

import gi
from typing_extensions import override

from scantpaper.helpers import format_number, parse_number

gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GdkPixbuf,
    Gio,
    GObject,
    Graphene,
    Gtk,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator


def _coerce(typ: type, value: object) -> object:
    """Coerce *value* to a column type where it is safe to do so."""
    if value is None:
        return value
    if typ is bool:
        return bool(value)
    if typ is int:
        return int(cast("int", value))
    if typ is float:
        return float(cast("float", value))
    if typ is str:
        return str(value)
    return value


class _Row(GObject.Object):
    """One list row, storing the column values by index."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    def __init__(self, values: Iterable[object]) -> None:
        """Store a copy of *values*."""
        super().__init__()
        self.values = list(values)

    def get(self, index: int) -> object:
        """Return the value at *index*."""
        return self.values[index]

    def set(self, index: int, value: object) -> None:
        """Set the value at *index* and notify the bound cells."""
        self.values[index] = value
        self.emit("changed", index)


@dataclass(frozen=True)
class _Column:
    """One visible or hidden column in a SimpleList."""

    title: str
    type: type
    kind: str
    visible: bool


column_types: dict[str, dict[str, object]] = {
    "hstring": {"type": str, "kind": "hidden"},
    "hint": {"type": int, "kind": "hidden"},
    "text": {"type": str, "kind": "text"},
    "markup": {"type": str, "kind": "markup"},
    "int": {"type": int, "kind": "int"},
    "double": {"type": float, "kind": "double"},
    "mm": {"type": float, "kind": "mm"},
    "bool": {"type": bool, "kind": "bool"},
    "scalar": {"type": object, "kind": "scalar"},
    "pixbuf": {"type": GdkPixbuf.Pixbuf, "kind": "pixbuf"},
}


class _DropIndicator(Gtk.Widget):
    """A 2px insertion line drawn over the list while a row is dragged."""

    def __init__(self) -> None:
        """Create a hidden, non-interactive indicator."""
        super().__init__()
        self._y: float | None = None
        self._color = Gdk.RGBA()
        self._color.parse("#2ec27e")
        self.set_can_target(False)
        self.set_focusable(False)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_halign(Gtk.Align.FILL)
        self.set_valign(Gtk.Align.FILL)

    @property
    def y(self) -> float | None:
        """Return the line's y position, or None when hidden."""
        return cast("float | None", self._y)

    def set_y(self, y: float | None) -> None:
        """Move or hide the line, redrawing only when it changes."""
        if y == self._y:
            return
        self._y = y
        self.queue_draw()

    @override
    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        """Paint the line at the stored y."""
        if self._y is None:
            return
        width = self.get_width()
        if width <= 0:
            return
        snapshot.append_color(self._color, Graphene.Rect().init(0, self._y, width, 2))


class SimpleList(Gtk.Box):
    """A simple interface to a Gio.ListStore with a GTK list view."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "row-activated": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    def __init__(self, **columns: object) -> None:
        """Create a SimpleList from keyword arguments mapping names to types."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        if len(columns) < 1:
            msg = (
                f"Usage: {__class__.__name__}(title=type, ...)\n"
                " expecting a list of column title and type name pairs.\n"
                " can't create a SimpleList with no columns"
            )
            raise TypeError(msg)

        self._columns: list[_Column] = []
        for name, typekey in columns.items():
            typekey = cast("str", typekey)
            if typekey not in column_types:
                raise TypeError(
                    f"unknown column type '{typekey}', use one of "
                    + ", ".join(column_types.keys())
                )
            if "type" not in column_types[typekey]:
                column_types[typekey]["type"] = str
                warn(
                    f"column type '{typekey}' has no 'type' field; did you"
                    " create a custom column type incorrectly?\n"
                    f"limping along with '{column_types[typekey]['type']}'",
                    stacklevel=2,
                )
            self._columns.append(
                _Column(
                    title=name,
                    type=cast("type", column_types[typekey]["type"]),
                    kind=cast("str", column_types[typekey].get("kind", "text")),
                    visible=column_types[typekey].get("kind", "text") != "hidden",
                )
            )

        self._store: Gio.ListStore = Gio.ListStore(item_type=_Row)
        self._multi = False
        self._selection = Gtk.SingleSelection(
            model=self._store, autoselect=False, can_unselect=True
        )
        self._visible_indices = [
            i for i, column in enumerate(self._columns) if column.visible
        ]
        self._editable: list[bool] = [False for _ in self._columns]
        self._headers_visible = True
        self._binding = False
        self._handlers: dict[Gtk.Widget, int] = {}
        self._row_handlers: dict[Gtk.Widget, tuple[_Row, int]] = {}
        self._positions: dict[Gtk.Widget, int] = {}
        self._view = self._build_view()
        self._drop_indicator = _DropIndicator()
        self._overlay = Gtk.Overlay()
        self._overlay.set_child(self._view)
        self._overlay.add_overlay(self._drop_indicator)
        self.append(self._overlay)

    def _build_view(self) -> Gtk.Widget:
        """Build the ColumnView or the headerless ListView."""
        if self._headers_visible:
            view = Gtk.ColumnView()
            view.set_vexpand(True)
            view.set_hexpand(True)
            for index, column in enumerate(self._columns):
                if not column.visible:
                    continue
                column_view = Gtk.ColumnViewColumn(
                    title=column.title,
                    factory=self._make_factory(index, column),
                )
                column_view.set_expand(True)
                view.append_column(column_view)
            view.set_model(self._selection)
            view.connect("activate", self._on_view_activated)
            return view
        view = Gtk.ListView()
        view.set_vexpand(True)
        view.set_hexpand(True)
        view.set_factory(self._make_row_factory())
        view.set_model(self._selection)
        view.connect("activate", self._on_view_activated)
        return view

    def _make_factory(self, index: int, column: _Column) -> Gtk.SignalListItemFactory:
        """Create a factory for one ColumnView column."""
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup_cell, column)
        factory.connect("bind", self._bind_cell, index, column)
        factory.connect("unbind", self._unbind_cell)
        return factory

    def _make_row_factory(self) -> Gtk.SignalListItemFactory:
        """Create a row factory for the headerless ListView."""
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup_row)
        factory.connect("bind", self._bind_row)
        factory.connect("unbind", self._unbind_cell)
        return factory

    def _setup_cell(
        self,
        _factory: Gtk.SignalListItemFactory,
        item: Gtk.ListItem,
        column: _Column,
    ) -> None:
        """Create the widget for one ColumnView cell."""
        item.set_child(self._create_cell(column))

    def _setup_row(
        self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem
    ) -> None:
        """Create the widgets for one headerless row."""
        box = Gtk.Box(spacing=6)
        for column in self._columns:
            if column.visible:
                box.append(self._create_cell(column))
        item.set_child(box)

    def _create_cell(self, column: _Column) -> Gtk.Widget:
        """Create the widget for one column value."""
        if column.kind == "bool":
            return Gtk.CheckButton()
        if column.kind == "pixbuf":
            picture = Gtk.Picture()
            picture.set_can_shrink(False)
            return picture
        if column.kind in {"text", "int", "double", "mm"}:
            entry = Gtk.Entry()
            entry.set_activates_default(False)
            return entry
        return Gtk.Label(xalign=0)

    def _bind_cell(
        self,
        _factory: Gtk.SignalListItemFactory,
        item: Gtk.ListItem,
        index: int,
        column: _Column,
    ) -> None:
        """Fill one ColumnView cell from its row."""
        self._bind_widget(item.get_child(), item.get_item(), index, column, item)
        child = item.get_child()
        if child is not None:
            self._positions[child] = item.get_position()

    def _bind_row(
        self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem
    ) -> None:
        """Fill one headerless row from its row object."""
        box = item.get_child()
        child = box.get_first_child()
        for index, column in enumerate(self._columns):
            if not column.visible:
                continue
            if child is None:
                return
            self._bind_widget(child, item.get_item(), index, column, item)
            child = child.get_next_sibling()
        self._positions[box] = item.get_position()

    def _bind_widget(
        self,
        widget: Gtk.Widget | None,
        row: _Row | None,
        index: int,
        column: _Column,
        item: Gtk.ListItem,
    ) -> None:
        """Set one widget's value from *row* and wire its signals."""
        if widget is None or row is None:
            return
        self._disconnect_edit(widget)
        self._apply_value(widget, row, index, column)
        self._connect_edit(widget, item, index, column)
        self._row_handlers[widget] = (
            row,
            row.connect("changed", self._on_row_value_changed, widget, index, column),
        )

    def _apply_value(
        self, widget: Gtk.Widget, row: _Row, index: int, column: _Column
    ) -> None:
        """Render one cell's value from *row*."""
        self._binding = True
        try:
            value = row.get(index)
            if isinstance(widget, Gtk.CheckButton):
                widget.set_active(bool(value))
            elif isinstance(widget, Gtk.Picture):
                pixbuf = cast("GdkPixbuf.Pixbuf | None", value)
                widget.set_paintable(
                    None if pixbuf is None else Gdk.Texture.new_for_pixbuf(pixbuf)
                )
            elif isinstance(widget, Gtk.Entry):
                widget.set_text(self._display(value, column))
                widget.set_editable(self._editable[index])
                widget.set_has_frame(self._editable[index])
            elif isinstance(widget, Gtk.Label):
                if column.kind == "markup":
                    widget.set_markup(self._display(value, column))
                else:
                    widget.set_text(self._display(value, column))
        finally:
            self._binding = False

    def _on_row_value_changed(
        self,
        row: _Row,
        column_index: int,
        widget: Gtk.Widget,
        index: int,
        column: _Column,
    ) -> None:
        """Re-render a bound cell after its row value changes in place."""
        if self._binding or column_index != index:
            return
        self._apply_value(widget, row, index, column)

    def _connect_edit(
        self,
        widget: Gtk.Widget,
        item: Gtk.ListItem,
        index: int,
        column: _Column,
    ) -> None:
        """Connect the widget's edit signal for the current list item."""
        if isinstance(widget, Gtk.CheckButton):
            self._handlers[widget] = widget.connect(
                "toggled", self._toggle_cell, item, index
            )
        elif isinstance(widget, Gtk.Entry):
            self._handlers[widget] = widget.connect(
                "activate", self._edit_cell, item, index, column
            )

    def _disconnect_edit(self, widget: Gtk.Widget) -> None:
        """Disconnect a previously wired edit or row-change signal."""
        handler = self._handlers.pop(widget, None)
        if handler is not None:
            widget.disconnect(handler)
        row_handler = self._row_handlers.pop(widget, None)
        if row_handler is not None:
            row, row_handler_id = row_handler
            row.disconnect(row_handler_id)

    def _clear_edits(self, widget: Gtk.Widget) -> None:
        """Disconnect edit signals from a reused widget tree."""
        self._disconnect_edit(widget)
        child = widget.get_first_child()
        while child is not None:
            self._clear_edits(child)
            child = child.get_next_sibling()

    def _unbind_cell(
        self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem
    ) -> None:
        """Clear the binding guard and edit handlers (widgets are reused)."""
        self._binding = False
        child = item.get_child()
        if child is not None:
            self._positions.pop(child, None)
            self._clear_edits(child)

    def _display(self, value: object, column: _Column) -> str:
        """Render *value* as text for *column*."""
        if value is None:
            return ""
        if column.kind == "mm":
            return format_number(cast("float", value))
        return str(value)

    def _toggle_cell(
        self, button: Gtk.CheckButton, item: Gtk.ListItem, index: int
    ) -> None:
        """Store a boolean cell edit."""
        if self._binding:
            return
        self._set_row_value(item, index, button.get_active())

    def _edit_cell(
        self,
        entry: Gtk.Entry,
        item: Gtk.ListItem,
        index: int,
        column: _Column,
    ) -> None:
        """Store a text cell edit."""
        if self._binding:
            return
        text = entry.get_text()
        try:
            if column.kind == "int":
                value: object = int(text)
            elif column.kind in {"double", "mm"}:
                value = parse_number(text)
            else:
                value = text
        except ValueError:
            return
        self._set_row_value(item, index, value)

    def _set_row_value(self, item: Gtk.ListItem, index: int, value: object) -> None:
        """Update a row value in place and refresh the view."""
        position = item.get_position()
        if position == Gtk.INVALID_LIST_POSITION:
            return
        row = cast("_Row | None", self._store.get_item(position))
        if row is None:
            return
        row.set(index, value)
        self._store.items_changed(position, 0, 0)

    def scroll_to_row(self, index: int) -> None:
        """Scroll the row at *index* into view."""
        view = self._view
        if not hasattr(view, "scroll_to"):
            self._scroll_to_row_fallback(index)
            return
        if isinstance(view, Gtk.ColumnView):
            view.scroll_to(index, None, Gtk.ListScrollFlags.NONE, None)
        elif isinstance(view, Gtk.ListView):
            view.scroll_to(index, Gtk.ListScrollFlags.NONE, None)
        else:
            self._scroll_to_row_fallback(index)

    def _scroll_to_row_fallback(self, index: int) -> None:
        """Scroll the row into view when the list widget lacks scroll_to()."""
        scroll = self._scrolled_window()
        count = len(self._store)
        if scroll is None or count == 0:
            return
        _, natural, _, _ = self._view.measure(Gtk.Orientation.VERTICAL, -1)
        row_height = max(1, natural // count)
        adj = scroll.get_vadjustment()
        target = index * row_height - (adj.get_page_size() - row_height) / 2
        adj.set_value(
            max(
                adj.get_lower(),
                min(target, adj.get_upper() - adj.get_page_size()),
            )
        )

    def _scrolled_window(self) -> Gtk.ScrolledWindow | None:
        """Return the nearest scrolled window ancestor."""
        parent = self.get_parent()
        while parent is not None:
            if isinstance(parent, Gtk.ScrolledWindow):
                return parent
            parent = parent.get_parent()
        return None

    def _pick_row(self, x: float, y: float) -> Gtk.Widget | None:
        """Return the row widget under (x, y), or None outside a row."""
        widget = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        while widget is not None and widget not in self._positions:
            widget = widget.get_parent()
        return widget

    def get_row_at(self, x: float, y: float) -> int | None:
        """Return the position of the row under (x, y), if any."""
        widget = self._pick_row(x, y)
        if widget is None:
            return None
        return cast("int", self._positions[widget])

    def get_drop_index(self, x: float, y: float) -> tuple[int, bool] | None:
        """Return the row under (x, y) and whether to insert after it."""
        widget = self._pick_row(x, y)
        if widget is None:
            return None
        result = widget.compute_bounds(self)
        if result is None or not result[0]:
            return cast("int", self._positions[widget]), False
        bounds = result[1]
        after = y > bounds.get_y() + bounds.get_height() / 2
        return cast("int", self._positions[widget]), after

    def _row_widget(self, position: int) -> Gtk.Widget | None:
        """Return the bound widget for a row position, if it is visible."""
        for widget, pos in self._positions.items():
            if pos == position:
                return widget
        return None

    def show_drop_indicator(self, x: float, y: float) -> None:
        """Mark the gap where a row drop will insert the pages."""
        drop = self.get_drop_index(x, y)
        if drop is None:
            if not self._positions:
                self.clear_drop_indicator()
                return
            position = max(self._positions.values())
            after = True
        else:
            position, after = drop

        widget = self._row_widget(position)
        if widget is None:
            self.clear_drop_indicator()
            return
        result = widget.compute_bounds(self)
        if result is None or not result[0]:
            self.clear_drop_indicator()
            return
        bounds = result[1]
        line_y = bounds.get_y()
        if after:
            line_y += bounds.get_height()
        height = self.get_height()
        if height > 0:
            line_y = min(max(line_y, 0.0), height - 2.0)
        self._drop_indicator.set_y(line_y)

    def clear_drop_indicator(self) -> None:
        """Hide the insertion line."""
        self._drop_indicator.set_y(None)

    def _on_view_activated(self, _view: Gtk.Widget, position: int) -> None:
        """Forward a row activation to the SimpleList signal."""
        self.emit("row-activated", position)

    def set_headers_visible(self, *, visible: bool) -> None:
        """Show column headers or switch to a headerless list view."""
        if visible == self._headers_visible:
            return
        self._headers_visible = visible
        self._view = self._build_view()
        self._overlay.set_child(self._view)

    def get_model(self) -> Gio.ListStore:
        """Return the backing list store."""
        return self._store

    def get_selection(self) -> Gtk.SelectionModel:
        """Return the selection model."""
        return self._selection

    def set_selection_mode(self, *, multiple: bool) -> None:
        """Select one row or many rows."""
        if multiple == self._multi:
            return
        self._multi = multiple
        selected = self.get_selected_indices()
        self._selection = (
            Gtk.MultiSelection(model=self._store)
            if multiple
            else Gtk.SingleSelection(model=self._store, autoselect=False)
        )
        self._view.set_model(self._selection)
        self.select(selected)

    def get_selected_indices(self) -> list[int]:
        """Return the selected row indices."""
        bitset = self._selection.get_selection()
        return [bitset.get_nth(i) for i in range(bitset.get_size())]

    def select(self, indices: int | Iterable[int | None]) -> None:
        """Select row indices."""
        indices = [indices] if isinstance(indices, int) else list(indices)
        if not self._multi:
            indices = indices[:1]
        for index in indices:
            if index is None or index >= len(self._store):
                continue
            self._selection.select_item(index, unselect_rest=False)

    def unselect(self, indices: int | Iterable[int | None]) -> None:
        """Unselect row indices."""
        indices = [indices] if isinstance(indices, int) else list(indices)
        for index in indices:
            if index is None or index >= len(self._store):
                continue
            self._selection.unselect_item(index)

    def get_column(self, index: int) -> Gtk.ColumnViewColumn | None:
        """Return a ColumnView column by index."""
        if not isinstance(self._view, Gtk.ColumnView):
            return None
        columns = self._view.get_columns()
        if index >= columns.get_n_items():
            return None
        return cast("Gtk.ColumnViewColumn", columns.get_item(index))

    def get_columns(self) -> list[Gtk.ColumnViewColumn]:
        """Return the ColumnView columns."""
        if not isinstance(self._view, Gtk.ColumnView):
            return []
        columns = self._view.get_columns()
        return [
            cast("Gtk.ColumnViewColumn", columns.get_item(i))
            for i in range(columns.get_n_items())
        ]

    def set_column_editable(self, index: int, *, editable: bool) -> None:
        """Set whether a column's cells can be edited."""
        if index >= len(self._visible_indices):
            msg = f"invalid column index {index}"
            raise ValueError(msg)
        self._editable[self._visible_indices[index]] = editable
        self.set_headers_visible(visible=self._headers_visible)

    def get_column_editable(self, index: int) -> bool:
        """Return whether a column's cells can be edited."""
        if index >= len(self._visible_indices):
            msg = f"invalid column index {index}"
            raise ValueError(msg)
        return cast("bool", self._editable[self._visible_indices[index]])

    def get_row_data(self, index: int) -> list[object]:
        """Return the row values at *index*."""
        row = cast("_Row | None", self._store.get_item(index))
        if row is None:
            msg = "list index out of range"
            raise IndexError(msg)
        return list(row.values)

    def __iter__(self) -> Iterator[object]:
        """Iterate over the rows like the old TreeView did."""
        return iter(self.data)

    def get_enable_search(self) -> bool:
        """Return whether the supported list views have typeahead search."""
        return False

    @property
    def data(self) -> TiedList:
        """Return the list's rows as a TiedList."""
        return TiedList(self._store, [column.type for column in self._columns])

    @data.setter
    def data(self, new_data: object) -> None:
        """Replace all rows."""
        self._store.remove_all()
        self._store.splice(
            0,
            0,
            [
                _Row(
                    [
                        _coerce(column.type, value)
                        for column, value in zip(self._columns, row, strict=False)
                    ]
                )
                for row in cast("Iterable[Iterable[object]]", new_data)
            ],
        )

    @classmethod
    def add_column_type(cls: type[SimpleList], **kwargs: dict[str, object]) -> None:
        """Add a custom column type."""
        column_types.update(kwargs)

    @classmethod
    def get_column_types(cls: type[SimpleList]) -> dict[str, dict[str, object]]:
        """Return the column types."""
        return column_types


class TiedRow:
    """A row facade over the list store."""

    def __init__(self, store: Gio.ListStore, index: int, types: list[type]) -> None:
        """Store the list store, row index and column types."""
        super().__init__()
        self.store = store
        self.index = index
        self.types = types

    def _row(self) -> _Row:
        row = cast("_Row | None", self.store.get_item(self.index))
        if row is None:
            msg = "list index out of range"
            raise IndexError(msg)
        return row

    def __getitem__(self, index: object) -> object:
        """Return the column value at *index*."""
        return self._row().get(cast("int", index))

    def __setitem__(self, index: object, value: object) -> None:
        """Set the column value at *index*."""
        row = self._row()
        col = cast("int", index)
        row.set(col, _coerce(self.types[col], value))
        self.store.items_changed(self.index, 0, 0)

    def __len__(self) -> int:
        """Return the number of columns."""
        return len(self._row().values)

    def __contains__(self, index: object) -> bool:
        """Return whether the column index is in range."""
        return cast("int", index) < len(self)

    def __iter__(self) -> Iterator[object]:
        """Iterate over the row values."""
        return iter(self._row().values)

    @override
    def __eq__(self, other: object) -> bool:
        """Compare the row values to a list."""
        return cast("bool", self._row().values == other)

    __hash__ = None

    def __delitem__(self, _index: int) -> None:
        """Raise NotImplementedError — fixed-size row."""
        msg = "delete called on a TiedRow, but you can't change its size"
        raise NotImplementedError(msg)

    def extend(self, _items: object) -> None:
        """Raise NotImplementedError — fixed-size row."""
        msg = "extend called on a TiedRow, but you can't change its size"
        raise NotImplementedError(msg)

    def clear(self) -> None:
        """Raise NotImplementedError — fixed-size row."""
        msg = "clear called on a TiedRow, but you can't change its size"
        raise NotImplementedError(msg)

    def pop(self) -> None:
        """Raise NotImplementedError — fixed-size row."""
        msg = "pop called on a TiedRow, but you can't change its size"
        raise NotImplementedError(msg)

    def append(self, _item: object) -> None:
        """Raise NotImplementedError — fixed-size row."""
        msg = "append called on a TiedRow, but you can't change its size"
        raise NotImplementedError(msg)

    def insert(self, _index: int, _item: object) -> None:
        """Raise NotImplementedError — fixed-size row."""
        msg = "push called on a TiedRow, but you can't change its size"
        raise NotImplementedError(msg)


class TiedList:
    """The list rows, with a TiedRow facade."""

    def __init__(self, store: Gio.ListStore, types: list[type]) -> None:
        """Store the list store and column types."""
        super().__init__()
        self.store = store
        self.types = types

    def __getitem__(self, index: int) -> TiedRow:
        """Return the row at *index*."""
        if index < 0 or index >= len(self.store):
            msg = "list index out of range"
            raise IndexError(msg)
        return TiedRow(self.store, index, self.types)

    def __setitem__(self, index: int, value: object) -> None:
        """Replace the row at *index*."""
        if index < 0 or index >= len(self.store):
            msg = "list index out of range"
            raise IndexError(msg)
        self.store.splice(
            index,
            1,
            [
                _Row(
                    [
                        _coerce(typ, item)
                        for typ, item in zip(
                            self.types, cast("Iterable[object]", value), strict=False
                        )
                    ]
                )
            ],
        )

    def __len__(self) -> int:
        """Return the number of rows."""
        return len(self.store)

    @override
    def __str__(self) -> str:
        """Return a string representation."""
        return str([list(cast("_Row", row).values) for row in self.store])

    @override
    def __eq__(self, other: object) -> bool:
        """Compare equality with another instance."""
        return [list(cast("_Row", row).values) for row in self.store] == other

    __hash__ = None

    def append(self, values: object) -> None:
        """Append a row."""
        self.store.append(
            _Row(
                [
                    _coerce(typ, item)
                    for typ, item in zip(
                        self.types, cast("Iterable[object]", values), strict=False
                    )
                ]
            )
        )

    def __iter__(self) -> Iterator[TiedRow]:
        """Iterate over the row proxies."""
        for index in range(len(self.store)):
            yield TiedRow(self.store, index, self.types)

    def extend(self, values: Iterable[object]) -> None:
        """Extend with rows."""
        for row in values:
            self.append(row)

    def clear(self) -> None:
        """Remove every row."""
        self.store.remove_all()

    def insert(self, position: int, row: object) -> None:
        """Insert a row at *position*."""
        self.store.insert(
            position,
            _Row(
                [
                    _coerce(typ, item)
                    for typ, item in zip(
                        self.types, cast("Iterable[object]", row), strict=False
                    )
                ]
            ),
        )

    def pop(self) -> list[object]:
        """Remove and return the last row."""
        index = len(self.store) - 1
        if index < 0:
            msg = "pop from empty list"
            raise IndexError(msg)
        row = cast("_Row", self.store.get_item(index))
        values = cast("list[object]", list(row.values))
        self.store.remove(index)
        return values

    def __delitem__(self, index: int) -> None:
        """Remove the row at *index*."""
        if index < 0 or index >= len(self.store):
            msg = "list assignment index out of range"
            raise IndexError(msg)
        self.store.remove(index)

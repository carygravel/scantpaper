"""A Gtk.DropDown widget with an index column."""

from __future__ import annotations

from typing import ClassVar, cast

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    GObject,
    Gtk,
)


class ComboBoxText(Gtk.DropDown):
    """A Gtk.DropDown with an index column and a ``changed`` signal.

    ``Gtk.DropDown`` always keeps a selection when its model is non-empty,
    so this wrapper tracks ``-1`` (no active item) itself and reports it
    through the same methods ``Gtk.ComboBoxText`` provided.

    When *placeholder* is given, it is inserted as the first row and
    represents "no selection". Selecting that row makes ``get_active()``
    return ``-1`` and ``get_active_text()`` return ``None``.
    """

    __gsignals__: ClassVar[dict[str, tuple[object, ...]]] = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    data: list[list[object]]

    index_column = GObject.Property(
        type=int,
        minimum=0,
        maximum=2,
        default=0,
        nick="Index column",
        blurb="Column with which the data is indexed",
    )
    text_column = GObject.Property(
        type=int,
        minimum=0,
        maximum=2,
        default=1,
        nick="Text column",
        blurb="Column of text to be displayed",
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Create a ComboBoxText from keyword arguments."""
        data = kwargs.pop("data", None)
        placeholder = cast("str | None", kwargs.pop("placeholder", None))
        self._strings: Gtk.StringList = Gtk.StringList()
        self._active: int = -1
        self._updating: bool = False
        self._placeholder_index: int = -1
        self._data_offset: int = 0
        self.data = []
        super().__init__(*args, model=self._strings, **kwargs)
        self.set_enable_search(False)
        if placeholder is not None:
            self.append_text(placeholder)
            self._placeholder_index = 0
            self._data_offset = 1
        if data is not None:
            col = self.text_column
            rows = cast("list[list[object]]", data)
            for row in rows:
                self.append_text(cast("str", row[col]))
            self.data = rows
        self.connect("notify::selected", self._on_selected)

    def _on_selected(self, *_args: object) -> None:
        """Mirror a user selection into the active index."""
        if self._updating:
            return
        selected = cast("int", self.get_selected())
        if selected in (Gtk.INVALID_LIST_POSITION, self._placeholder_index):
            self._active = -1
        else:
            self._active = selected
        self.emit("changed")

    def append_text(self, text: str) -> None:
        """Append an item."""
        self._updating = True
        try:
            self._strings.append(text)
        finally:
            self._updating = False

    def prepend_text(self, text: str) -> None:
        """Prepend an item, keeping any placeholder as the first row."""
        self.insert_text(0, text)

    def insert_text(self, position: int, text: str) -> None:
        """Insert an item at *position*, keeping any placeholder first."""
        if self._placeholder_index == 0 and position <= 0:
            position = 1
        self._updating = True
        try:
            self._strings.splice(position, 0, [text])
        finally:
            self._updating = False
        if self._active >= position:
            self._active += 1

    def remove(self, position: int) -> None:
        """Remove the item at *position*."""
        self._updating = True
        try:
            self._strings.remove(position)
        finally:
            self._updating = False
        if position == self._placeholder_index:
            self._placeholder_index = -1
            self._data_offset = 0
        if position < self._active:
            self._active -= 1
        elif position == self._active:
            self._active = -1

    def remove_all(self) -> None:
        """Remove every item."""
        self._updating = True
        try:
            self._strings.splice(0, self._strings.get_n_items(), [])
        finally:
            self._updating = False
        self._active = -1
        self._placeholder_index = -1
        self._data_offset = 0

    def get_active(self) -> int:
        """Return the active index, or -1 when nothing is active."""
        if self._active == self._placeholder_index:
            return -1
        if self._active >= cast("int", self._strings.get_n_items()):
            return -1
        return cast("int", self._active)

    def set_active(self, index_: int) -> None:
        """Set the active item by index, with -1 meaning no selection."""
        previous = self.get_active()
        if index_ == self._placeholder_index:
            index_ = -1
        if 0 <= index_ < cast("int", self._strings.get_n_items()):
            self._active = index_
            self._updating = True
            try:
                self.set_selected(index_)
            finally:
                self._updating = False
        else:
            self._active = -1
            if self._placeholder_index >= 0:
                self._updating = True
                try:
                    self.set_selected(self._placeholder_index)
                finally:
                    self._updating = False
        if self.get_active() != previous:
            self.emit("changed")

    def get_active_text(self) -> str | None:
        """Return the active item's text, or None when nothing is active."""
        index = self.get_active()
        if index == -1:
            return None
        return cast("str", self._strings.get_string(index))

    def set_active_index(self, index: object) -> None:
        """Set the active item by index column."""
        if index is None:
            return
        col = self.index_column
        for i, row in enumerate(self.data):
            if row[col] is not None and row[col] == index:
                self.set_active(i + self._data_offset)

    def get_active_index(self) -> object | None:
        """Get the active item by index column."""
        i = self.get_active()
        if i == -1:
            return None
        data_index = i - self._data_offset
        if not 0 <= data_index < len(self.data):
            return None
        return self.data[data_index][self.index_column]

    def get_row_by_text(self, text: object) -> int:
        """Get the row number with *text*."""
        if text is None:
            return -1
        for i in range(self._strings.get_n_items()):
            if self._strings.get_string(i) == text:
                return i
        return -1

    def set_active_by_text(self, text: object) -> None:
        """Set the active row by the item text, or clear it for None."""
        if text is None:
            self.set_active(-1)
            return
        index = self.get_row_by_text(text)
        if index > -1:
            self.set_active(index)

    def get_num_rows(self) -> int:
        """Return the number of rows."""
        return cast("int", self._strings.get_n_items())

    def remove_item_by_text(self, text: object) -> None:
        """Remove the row with *text*."""
        if text is not None:
            i = self.get_row_by_text(text)
            if i > -1:
                if self.get_active() == i:
                    self.set_active(-1)
                self.remove(i)

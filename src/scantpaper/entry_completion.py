"""Subclass Gtk.Entry to add completion suggestions."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    Gtk,
)

if TYPE_CHECKING:
    from collections.abc import Iterable


class EntryCompletion(Gtk.Entry):
    """Subclass Gtk.Entry to add completion suggestions."""

    def __init__(
        self, text: str | None = None, suggestions: Iterable[str] | None = None
    ) -> None:
        """Initialise the entry and its suggestion popover."""
        super().__init__()
        self._suggestions: list[str] = []
        self._matches: list[str] = []
        self._selected = -1

        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._listbox.connect("row-activated", self._on_row_activated)
        self._popover = Gtk.Popover()
        self._popover.set_parent(self)
        self._popover.set_child(self._listbox)
        self._popover.set_autohide(True)

        self.set_activates_default(True)
        self.connect("changed", self._on_changed)
        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_controller)

        if text is not None:
            self.set_text(text)
        if suggestions is not None:
            self.add_to_suggestions(suggestions)

    def _ordered_suggestions(self, key: str) -> list[str]:
        """Return suggestions ordered by exact, prefix, substring, rest."""
        folded = key.casefold()
        if not folded:
            return list(self._suggestions)
        exact = []
        prefix = []
        substring = []
        for text in self._suggestions:
            text_folded = text.casefold()
            if text_folded == folded:
                exact.append(text)
            elif text_folded.startswith(folded):
                prefix.append(text)
            elif folded in text_folded:
                substring.append(text)
        return cast("list[str]", (exact + prefix + substring))

    def _refresh_matches(self) -> None:
        """Rebuild the popover rows from the current entry text."""
        self._matches = self._ordered_suggestions(self.get_text())
        self._selected = -1
        while (child := self._listbox.get_first_child()) is not None:
            self._listbox.remove(child)
        for text in self._matches:
            label = Gtk.Label(label=text, xalign=0)
            row = Gtk.ListBoxRow()
            row.set_child(label)
            self._listbox.append(row)
        if self._matches and self.has_focus():
            self._popover.popup()
        else:
            self._popover.popdown()

    def _on_changed(self, _entry: Gtk.Entry) -> None:
        """Refresh the suggestions when the text changes."""
        self._refresh_matches()

    def _on_row_activated(
        self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow
    ) -> None:
        """Insert the clicked suggestion."""
        label = row.get_child()
        if isinstance(label, Gtk.Label):
            self._accept(label.get_text())

    def _accept(self, text: str) -> None:
        """Insert *text* and close the popover."""
        self.set_text(text)
        self.set_position(-1)
        self._popover.popdown()

    def _on_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        """Move the suggestion selection or accept/dismiss it."""
        if not self._popover.get_visible():
            return False
        if keyval == Gdk.KEY_Down:
            self._move_selection(1)
            return True
        if keyval == Gdk.KEY_Up:
            self._move_selection(-1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if 0 <= self._selected < len(self._matches):
                self._accept(self._matches[self._selected])
            else:
                self._popover.popdown()
            return True
        if keyval == Gdk.KEY_Escape:
            self._popover.popdown()
            return True
        return False

    def _move_selection(self, delta: int) -> None:
        """Move the selected row by *delta*, wrapping around."""
        if not self._matches:
            return
        if self._selected == -1:
            self._selected = len(self._matches) - 1 if delta < 0 else 0
        else:
            self._selected = (self._selected + delta) % len(self._matches)
        row = self._listbox.get_row_at_index(self._selected)
        self._listbox.select_row(row)

    def get_matches(self) -> list[str]:
        """Return the suggestions matching the current text."""
        return list(self._matches)

    def get_suggestions(self) -> list[str]:
        """Return suggestions."""
        return list(self._suggestions)

    def add_to_suggestions(self, suggestions: Iterable[str]) -> None:
        """Add to suggestions."""
        for text in suggestions:
            if text not in self._suggestions:
                self._suggestions.append(text)
        self._refresh_matches()

    def set_suggestions(self, suggestions: Iterable[str]) -> None:
        """Clear and set suggestions."""
        self._suggestions = []
        self.add_to_suggestions(suggestions)

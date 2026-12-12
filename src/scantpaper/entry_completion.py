"""Subclass Gtk.Entry to add completion suggestions."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GLib,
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
        self._preview_suffix = ""
        self._updating_preview = False
        self._preview_idle_id = 0

        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._listbox.set_focusable(False)
        self._listbox.connect("row-activated", self._on_row_activated)
        self._popover = Gtk.Popover()
        self._popover.set_parent(self)
        self._popover.set_child(self._listbox)
        # A modal popover grabs the keyboard, so the entry would stop receiving
        # keystrokes while the list is open. Dismiss it explicitly instead.
        self._popover.set_autohide(False)

        self.set_activates_default(True)
        self.connect("changed", self._on_changed)
        self.get_buffer().connect("inserted-text", self._on_inserted_text)
        self.connect("activate", self._on_activate)
        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_controller)
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self._on_focus_leave)
        self.add_controller(focus_controller)
        self.connect("unmap", self._on_unmap)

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

    def _has_delegated_focus(self) -> bool:
        """Return whether the entry or the child holding its focus is focused.

        A Gtk.Entry delegates keyboard focus to an internal Gtk.Text, so
        ``has_focus()`` is false while the user types. The focus child is
        cleared when focus moves to another widget.
        """
        return bool(self.has_focus()) or self.get_focus_child() is not None

    def _typed_text(self) -> str:
        """Return the text the user typed, without any inline preview."""
        text = cast("str", self.get_text())
        if self._preview_suffix and text.endswith(self._preview_suffix):
            return text[: -len(self._preview_suffix)]
        return text

    def _append_preview(self, typed: str, match: str) -> None:
        """Show *match* selected after *typed* as an uncommitted preview."""
        self._preview_suffix = match[len(typed) :]
        self._updating_preview = True
        try:
            if match.startswith(typed):
                self.insert_text(self._preview_suffix, len(typed))
            else:
                self.set_text(match)
        finally:
            self._updating_preview = False
        self._refresh_matches()
        self.select_region(len(typed), len(match))

    def _on_inserted_text(
        self,
        _buffer: Gtk.EntryBuffer,
        _position: int,
        _chars: str,
        _length: int,
    ) -> None:
        """Schedule an inline preview for the text the user just inserted."""
        if self._updating_preview:
            return
        self._preview_suffix = ""
        self._refresh_matches()
        if not self._has_delegated_focus():
            return
        self._cancel_preview_idle()
        self._preview_idle_id = GLib.idle_add(
            self._offer_preview, priority=GLib.PRIORITY_HIGH
        )

    def _offer_preview(self) -> bool:
        """Offer the best preview after the keystroke has been processed."""
        self._preview_idle_id = 0
        typed = cast("str", self.get_text())
        match = next(
            (
                text
                for text in self._ordered_suggestions(typed)
                if text.casefold().startswith(typed.casefold())
                and len(text) > len(typed)
            ),
            None,
        )
        if match is not None:
            self._append_preview(typed, match)
        return False  # GLib.SOURCE_REMOVE

    def _cancel_preview_idle(self) -> None:
        """Cancel a preview that has not been applied yet."""
        if self._preview_idle_id:
            GLib.source_remove(self._preview_idle_id)
            self._preview_idle_id = 0

    def _on_unmap(self, _widget: Gtk.Widget) -> None:
        """Drop a pending preview when the entry is unmapped or destroyed."""
        self._cancel_preview_idle()

    def _commit_preview(self) -> bool:
        """Keep the preview text and move the cursor to its end."""
        self._cancel_preview_idle()
        if not self._preview_suffix:
            return False
        self._preview_suffix = ""
        self.set_position(-1)
        return True

    def _discard_preview(self) -> bool:
        """Remove the uncommitted preview, keeping the typed text."""
        self._cancel_preview_idle()
        if not self._preview_suffix:
            return False
        suffix = self._preview_suffix
        self._preview_suffix = ""
        start = max(len(self.get_text()) - len(suffix), 0)
        self._updating_preview = True
        try:
            self.delete_text(start, -1)
        finally:
            self._updating_preview = False
        self.select_region(start, start)
        self._refresh_matches()
        return True

    def _on_focus_leave(self, _controller: Gtk.EventControllerFocus) -> None:
        """Commit the preview and close the popover when focus leaves."""
        self._commit_preview()
        self._popover.popdown()

    def _on_activate(self, _entry: Gtk.Entry) -> None:
        """Commit the preview before the default action runs."""
        self._commit_preview()

    def _refresh_matches(self) -> None:
        """Rebuild the popover rows from the current typed text."""
        self._matches = self._ordered_suggestions(self._typed_text())
        self._selected = -1
        while (child := self._listbox.get_first_child()) is not None:
            self._listbox.remove(child)
        for text in self._matches:
            label = Gtk.Label(label=text, xalign=0)
            row = Gtk.ListBoxRow()
            row.set_child(label)
            row.set_focusable(False)
            self._listbox.append(row)
        if self._matches and self._has_delegated_focus():
            self._popover.popup()
        else:
            self._popover.popdown()

    def _on_changed(self, _entry: Gtk.Entry) -> None:
        """Refresh the suggestions when the text changes."""
        if self._updating_preview:
            return
        if self._preview_suffix and not self.get_text().endswith(self._preview_suffix):
            self._preview_suffix = ""
        self._refresh_matches()

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        """Insert the clicked suggestion."""
        label = row.get_child()
        if isinstance(label, Gtk.Label):
            self._accept(label.get_text())

    def _accept(self, text: str) -> None:
        """Insert *text* and close the popover."""
        self._cancel_preview_idle()
        self._preview_suffix = ""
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
        """Handle Escape, or the popup's navigation and insertion keys."""
        if keyval != Gdk.KEY_Escape:
            return self._handle_popup_key(keyval)
        discarded = self._discard_preview()
        if self._popover.get_visible() or discarded:
            self._popover.popdown()
            self.set_position(-1)
            return True
        return False

    def _handle_popup_key(self, keyval: int) -> bool:
        """Move the suggestion selection or accept the highlighted row."""
        if not self._popover.get_visible():
            return False
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
            self._move_selection(1 if keyval == Gdk.KEY_Down else -1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if 0 <= self._selected < len(self._matches):
                self._accept(self._matches[self._selected])
                return True
            if self._commit_preview():
                return False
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
        """Add to suggestions, ignoring empty values."""
        for text in suggestions:
            if text and text not in self._suggestions:
                self._suggestions.append(text)
        self._refresh_matches()

    def set_suggestions(self, suggestions: Iterable[str]) -> None:
        """Clear and set suggestions."""
        self._suggestions = []
        self.add_to_suggestions(suggestions)

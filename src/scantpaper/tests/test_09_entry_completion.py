"""test EntryCompletion."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import gi

from scantpaper.entry_completion import EntryCompletion

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    import pytest

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402


def matches(entry: EntryCompletion) -> list[str]:
    """Return the suggestions in display order."""
    return entry.get_matches()


def test_1() -> None:
    """Test EntryCompletion."""
    suggestions = ["one", "two", "three"]
    entry = EntryCompletion()
    entry.add_to_suggestions(suggestions)
    assert entry.get_suggestions() == suggestions, "get_suggestions"

    #########################

    entry.add_to_suggestions(["four"])
    example = ["one", "two", "three", "four"]
    assert entry.get_suggestions() == example, "updated suggestions"

    #########################

    entry.add_to_suggestions(["two"])
    assert entry.get_suggestions() == example, "ignored duplicates in suggestions"


def test_substring_match() -> None:
    """Text occurring in the middle of a suggestion matches."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["La Voz de Galicia", "voxel"])
    entry.set_text("vo")
    rows = matches(entry)
    assert "La Voz de Galicia" in rows
    assert "voxel" in rows


def test_case_insensitive_match() -> None:
    """Matching is case-insensitive."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["Brian", "Sabrina"])
    entry.set_text("br")
    rows = matches(entry)
    assert "Brian" in rows
    assert "Sabrina" in rows


def test_no_match() -> None:
    """No suggestion matches when the text appears nowhere."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["Brian", "Sabrina"])
    entry.set_text("xyz")
    assert matches(entry) == []


def test_prefix_matches_before_substring() -> None:
    """Prefix matches are ordered before substring-only matches."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["Brian", "Sabrina", "breeze"])
    entry.set_text("br")
    assert matches(entry) == ["Brian", "breeze", "Sabrina"]


def test_exact_match_ranks_first() -> None:
    """Exact match ranks first."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["Sabrina", "Brian", "Brianna"])
    entry.set_text("Brian")
    assert matches(entry) == ["Brian", "Brianna"]


def test_top_ranked_match_is_a_prefix() -> None:
    """The first suggestion is a prefix match."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["Sabrina", "Brian"])
    entry.set_text("br")
    rows = matches(entry)
    assert rows[0].casefold().startswith("br")


def test_empty_text_keeps_insertion_order() -> None:
    """Empty entry text renders suggestions in insertion order."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["one", "two", "three"])
    entry.set_text("")
    assert matches(entry) == ["one", "two", "three"]


def test_ranking_applies_on_every_keystroke() -> None:
    """The matches re-order as the text changes."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["Sabrina", "Brian"])
    entry.set_text("br")
    assert matches(entry) == ["Brian", "Sabrina"]
    entry.set_text("Sa")
    assert matches(entry) == ["Sabrina"]


def test_set_suggestions_replaces_the_list() -> None:
    """set_suggestions clears the old list before adding the new one."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["one", "two"])
    entry.set_suggestions(["three"])
    assert entry.get_suggestions() == ["three"]
    assert matches(entry) == ["three"]


def _prepared(
    mocker: pytest.MockerFixture,
) -> tuple[EntryCompletion, MagicMock, MagicMock]:
    """Return an entry with a mocked, visible popover and suggestions."""
    entry = EntryCompletion()
    mocker.patch.object(entry, "has_focus", return_value=True)
    mocker.patch.object(entry._popover, "popup")
    popdown = mocker.patch.object(entry._popover, "popdown")
    get_visible = mocker.patch.object(
        entry._popover, "get_visible", return_value=True
    )
    entry.add_to_suggestions(["one", "two", "three"])
    entry.set_text("o")
    return entry, cast("MagicMock", popdown), cast("MagicMock", get_visible)


def test_keyboard_navigation_accepts(mocker: pytest.MockerFixture) -> None:
    """Down/Up move the selection and Enter inserts it."""
    entry, popdown, _get_visible = _prepared(mocker)
    assert entry._on_key_pressed(None, Gdk.KEY_Down, 0, Gdk.ModifierType(0))
    assert entry._selected == 0
    assert entry._on_key_pressed(None, Gdk.KEY_Down, 0, Gdk.ModifierType(0))
    assert entry._selected == 1
    assert entry._on_key_pressed(None, Gdk.KEY_Up, 0, Gdk.ModifierType(0))
    assert entry._selected == 0
    assert entry._on_key_pressed(None, Gdk.KEY_Return, 0, Gdk.ModifierType(0))
    assert entry.get_text() == "one"
    popdown.assert_called()


def test_enter_without_selection_closes_the_popover(
    mocker: pytest.MockerFixture,
) -> None:
    """Enter with no highlighted row dismisses the popover."""
    entry, popdown, _get_visible = _prepared(mocker)
    entry._selected = -1
    assert entry._on_key_pressed(None, Gdk.KEY_Return, 0, Gdk.ModifierType(0))
    popdown.assert_called()


def test_escape_dismisses_the_popover(mocker: pytest.MockerFixture) -> None:
    """Escape closes the popover without changing the text."""
    entry, popdown, _get_visible = _prepared(mocker)
    assert entry._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
    popdown.assert_called()


def test_unhandled_keys_are_not_consumed(
    mocker: pytest.MockerFixture,
) -> None:
    """Other keys, and keys while hidden, pass through to the entry."""
    entry, _popdown, get_visible = _prepared(mocker)
    assert not entry._on_key_pressed(None, Gdk.KEY_a, 0, Gdk.ModifierType(0))
    get_visible.return_value = False
    assert not entry._on_key_pressed(None, Gdk.KEY_Down, 0, Gdk.ModifierType(0))


def test_row_activation_inserts_the_suggestion(
    mocker: pytest.MockerFixture,
) -> None:
    """Clicking a row inserts its text."""
    entry, _popdown, _get_visible = _prepared(mocker)
    row = entry._listbox.get_row_at_index(0)
    assert row is not None
    entry._on_row_activated(entry._listbox, row)
    assert entry.get_text() == "one"


def test_row_activation_ignores_a_non_label_child(
    mocker: pytest.MockerFixture,
) -> None:
    """A row whose child is not a label leaves the text unchanged."""
    entry, _popdown, _get_visible = _prepared(mocker)
    row = Gtk.ListBoxRow()
    row.set_child(Gtk.Box())
    entry._on_row_activated(entry._listbox, row)
    assert entry.get_text() == "o"


def test_move_selection_wraps_and_handles_an_empty_list(
    mocker: pytest.MockerFixture,
) -> None:
    """The selection wraps around and an empty list is a no-op."""
    entry, _popdown, _get_visible = _prepared(mocker)
    entry._move_selection(-1)
    assert entry._selected == len(matches(entry)) - 1
    entry._move_selection(1)
    assert entry._selected == 0
    entry._matches = []
    entry._move_selection(1)
    assert entry._selected == 0

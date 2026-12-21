"""test EntryCompletion."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, cast

import gi
import pytest

from scantpaper.entry_completion import EntryCompletion

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from unittest.mock import MagicMock


gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

pytestmark = pytest.mark.integration


def matches(entry: EntryCompletion) -> list[str]:
    """Return the suggestions in display order."""
    return entry.get_matches()


def _pump_until(predicate: Callable[[], bool], iterations: int = 2000) -> bool:
    """Iterate the main context until *predicate* holds or the cap is hit."""
    context = GLib.MainContext.default()
    for _ in range(iterations):
        context.iteration(may_block=False)
        if predicate():
            return True
    return False


def _settle(iterations: int = 50) -> None:
    """Run pending main-context work, including a deferred preview."""
    context = GLib.MainContext.default()
    for _ in range(iterations):
        context.iteration(may_block=False)


def _type(entry: EntryCompletion, text: str, position: int = 0) -> None:
    """Insert *text* as a keystroke would and wait for the deferred preview.

    Stop as soon as the preview idle has run rather than settling for a fixed
    number of iterations: unrelated main-context work (for example a focus
    change queued by another window) may otherwise arrive afterwards and
    commit or collapse the selection the test is about to inspect.
    """
    entry.insert_text(text, position)
    # A missing idle (no delegated focus) leaves the id at zero, and the test
    # that expects no preview then checks the text itself.
    assert _pump_until(lambda: entry._preview_idle_id == 0), "the deferred preview runs"


@contextlib.contextmanager
def _focused(suggestions: list[str]) -> Generator[EntryCompletion, None, None]:
    """Yield an entry in a presented window that holds the keyboard focus."""
    window = Gtk.Window()
    entry = EntryCompletion()
    entry.add_to_suggestions(suggestions)
    window.set_child(entry)
    window.present()
    try:
        assert _pump_until(window.is_active), "window is active"
        assert entry.grab_focus(), "the entry takes focus"
        assert _pump_until(lambda: entry.get_focus_child() is not None), (
            "the entry delegates focus to its internal text"
        )
        yield entry
    finally:
        window.destroy()
        _pump_until(lambda: False, iterations=10)


def test_typing_shows_the_popover_while_the_entry_is_focused() -> None:
    """A focused entry presents the popover although Gtk.Entry delegates focus.

    Gtk.Entry gives keyboard focus to its internal Gtk.Text, so the entry's own
    ``has_focus()`` is false while the user types. The popover must still open.
    """
    window = Gtk.Window()
    entry = EntryCompletion()
    entry.add_to_suggestions(["one", "two", "three"])
    window.set_child(entry)
    window.present()
    try:
        assert _pump_until(window.is_active), "window is active"
        assert entry.grab_focus(), "the entry takes focus"
        assert _pump_until(lambda: entry.get_focus_child() is not None), (
            "the entry delegates focus to its internal text"
        )
        assert not entry.has_focus(), "Gtk.Entry itself never has focus"
        entry.set_text("o")
        assert _pump_until(entry._popover.get_visible), "the popover is shown"
    finally:
        window.destroy()
        _pump_until(lambda: False, iterations=10)


def test_no_popover_while_the_entry_is_unfocused() -> None:
    """An unfocused entry computes matches but does not present them."""
    entry = EntryCompletion()
    entry.add_to_suggestions(["one", "two"])
    entry.set_text("o")
    assert entry.get_matches() == ["one", "two"]
    assert not entry._popover.get_visible()


def test_popup_does_not_take_focus_from_the_entry() -> None:
    """The popup leaves keyboard focus in the field so typing continues."""
    with _focused(["John Smith", "Johnny"]) as entry:
        _type(entry, "Jo", 0)
        assert entry._popover.get_visible()
        root = entry.get_root()
        assert isinstance(root, Gtk.Window), "the entry is in a window"
        assert root.get_focus() is entry.get_delegate(), "the field keeps focus"
        assert entry.get_focus_child() is not entry._popover
        row = entry._listbox.get_row_at_index(0)
        assert row is not None
        assert not row.get_focusable(), "a row click cannot move focus"
        entry.delete_selection()
        _type(entry, "h", 2)
        assert entry.get_text() == "John Smith"
        assert entry._preview_suffix == "n Smith"
        assert entry._popover.get_visible()


def test_inline_preview_appends_and_selects_the_remainder() -> None:
    """Typing previews the rest of the best prefix suggestion."""
    with _focused(["Dejo", "John Smith"]) as entry:
        _type(entry, "Jo", 0)
        assert entry.get_text() == "John Smith"
        assert entry.get_selection_bounds() == (2, 10)
        assert entry._preview_suffix == "hn Smith"


def test_preview_selection_survives_the_keystroke_cursor_placement() -> None:
    """GtkText collapses the cursor after a keystroke; the preview reapplies it."""
    with _focused(["John Smith"]) as entry:
        entry.insert_text("Jo", 0)
        # GtkText places the cursor after the typed text once the key is handled.
        entry.set_position(2)
        _settle()
        assert entry._preview_suffix == "hn Smith"
        assert entry.get_selection_bounds() == (2, 10)


def test_typing_twice_coalesces_the_preview() -> None:
    """A pending preview is replaced, not appended twice, by the next key."""
    with _focused(["John Smith"]) as entry:
        entry.insert_text("J", 0)
        entry.insert_text("o", 1)
        _settle()
        assert entry.get_text() == "John Smith"
        assert entry.get_selection_bounds() == (2, 10)


def test_inline_preview_uses_the_suggestion_case() -> None:
    """A lower-case prefix still previews the suggestion's own spelling."""
    with _focused(["John Smith"]) as entry:
        _type(entry, "jo", 0)
        assert entry.get_text() == "John Smith"
        assert entry.get_selection_bounds() == (2, 10)


def test_inline_preview_keeps_the_popup_on_the_typed_text() -> None:
    """The popup lists the matches for the typed text, not the completed one."""
    with _focused(["Dejo", "John Smith"]) as entry:
        _type(entry, "jo", 0)
        assert entry.get_matches() == ["John Smith", "Dejo"]


def test_typing_replaces_the_preview_and_offers_a_new_one() -> None:
    """Typing over the selected preview replaces it and previews again."""
    with _focused(["John Smith", "Johnny"]) as entry:
        _type(entry, "Jo", 0)
        entry.delete_selection()
        _type(entry, "h", 2)
        assert entry.get_text() == "John Smith"
        assert entry.get_selection_bounds() == (3, 10)


def test_no_inline_preview_for_a_mid_text_match() -> None:
    """A suggestion matching only in the middle has no suffix to preview."""
    with _focused(["Dejo"]) as entry:
        _type(entry, "jo", 0)
        assert entry.get_text() == "jo"
        assert entry.get_selection_bounds() == ()
        assert entry.get_matches() == ["Dejo"]


def test_no_inline_preview_without_a_match() -> None:
    """Nothing is previewed when no suggestion matches."""
    with _focused(["one"]) as entry:
        _type(entry, "xyz", 0)
        assert entry.get_text() == "xyz"
        assert entry._preview_suffix == ""
        assert entry.get_matches() == []


def test_enter_commits_the_preview() -> None:
    """Enter keeps the completed text and lets the default action run."""
    with _focused(["John Smith"]) as entry:
        _type(entry, "Jo", 0)
        handled = entry._on_key_pressed(None, Gdk.KEY_Return, 0, Gdk.ModifierType(0))
        assert not handled, "the default action is allowed to run"
        assert entry.get_activates_default(), "activation is delegated to the dialog"
        entry.emit("activate")
        assert entry.get_text() == "John Smith"
        assert entry.get_position() == len("John Smith")
        assert entry._preview_suffix == ""


def test_focus_out_commits_the_preview() -> None:
    """Leaving the field keeps the completed text and ends the preview."""
    window = Gtk.Window()
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    entry = EntryCompletion()
    other = Gtk.Entry()
    entry.add_to_suggestions(["John Smith"])
    box.append(entry)
    box.append(other)
    window.set_child(box)
    window.present()
    try:
        assert _pump_until(window.is_active), "window is active"
        assert entry.grab_focus(), "the entry takes focus"
        assert _pump_until(lambda: entry.get_focus_child() is not None), (
            "the entry delegates focus"
        )
        _type(entry, "Jo", 0)
        assert entry._preview_suffix == "hn Smith"
        assert other.grab_focus(), "the other entry takes focus"
        assert _pump_until(lambda: entry.get_focus_child() is None), (
            "the entry loses focus"
        )
        assert entry.get_text() == "John Smith"
        assert entry.get_position() == len("John Smith")
        assert entry._preview_suffix == ""
        assert not entry._popover.get_visible(), "focus-out closes the popover"
    finally:
        window.destroy()
        _pump_until(lambda: False, iterations=10)


def test_escape_discards_the_preview() -> None:
    """Escape removes the preview, keeps the typed text and closes the popup."""
    with _focused(["John Smith"]) as entry:
        _type(entry, "Jo", 0)
        assert entry._popover.get_visible()
        assert entry._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        assert entry.get_text() == "Jo"
        assert entry.get_selection_bounds() == ()
        assert not entry._popover.get_visible()
        assert entry._preview_suffix == ""


def test_escape_cancels_a_pending_preview() -> None:
    """Escape before the deferred preview runs leaves only the typed text."""
    with _focused(["John Smith"]) as entry:
        entry.insert_text("Jo", 0)
        assert entry._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        _settle()
        assert entry.get_text() == "Jo"
        assert entry._preview_suffix == ""


def test_destroy_cancels_a_pending_preview() -> None:
    """A pending preview is dropped when the entry is destroyed."""
    window = Gtk.Window()
    entry = EntryCompletion()
    entry.add_to_suggestions(["John Smith"])
    window.set_child(entry)
    window.present()
    assert _pump_until(window.is_active), "window is active"
    assert entry.grab_focus(), "the entry takes focus"
    assert _pump_until(lambda: entry.get_focus_child() is not None), (
        "the entry delegates focus"
    )
    entry.insert_text("Jo", 0)
    assert entry._preview_idle_id != 0, "the preview is pending"
    window.destroy()
    assert entry._preview_idle_id == 0, "destroy drops the pending preview"
    _settle()


def test_escape_discards_the_preview_with_a_hidden_popup() -> None:
    """A preview is discarded even when the popup has already been dismissed."""
    with _focused(["John Smith"]) as entry:
        _type(entry, "Jo", 0)
        entry._popover.popdown()
        assert entry._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        assert entry.get_text() == "Jo"
        assert entry._preview_suffix == ""


def test_escape_without_a_preview_is_not_consumed() -> None:
    """Escape passes through when there is neither a preview nor a popup."""
    entry = EntryCompletion()
    assert not entry._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))


def test_backspace_removes_the_preview() -> None:
    """Deleting the selected preview keeps the typed text and clears the state."""
    with _focused(["John Smith"]) as entry:
        _type(entry, "Jo", 0)
        entry.delete_selection()
        assert entry.get_text() == "Jo"
        assert entry._preview_suffix == ""


def test_unfocused_entry_does_not_preview() -> None:
    """A programmatically extended entry gains no inline preview."""
    entry = EntryCompletion(suggestions=["John Smith"])
    entry.insert_text("Jo", 0)
    _settle()
    assert entry.get_text() == "Jo"
    assert entry._preview_suffix == ""


def test_add_to_suggestions() -> None:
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


def test_constructor_seeds_the_text_and_suggestions() -> None:
    """The constructor sets the initial text without previewing it."""
    entry = EntryCompletion(text="Jo", suggestions=["John Smith"])
    assert entry.get_text() == "Jo"
    assert entry.get_suggestions() == ["John Smith"]
    assert entry._preview_suffix == ""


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


def test_empty_suggestions_are_ignored() -> None:
    """An empty saved suggestion is never offered."""
    entry = EntryCompletion(suggestions=["", "one", "two"])
    assert entry.get_suggestions() == ["one", "two"]
    entry.set_text("")
    assert matches(entry) == ["one", "two"]
    entry.add_to_suggestions(["", "two", ""])
    assert entry.get_suggestions() == ["one", "two"]


def _prepared(
    mocker: pytest.MockerFixture,
) -> tuple[EntryCompletion, MagicMock, MagicMock]:
    """Return an entry with a mocked, visible popover and suggestions.

    The entry is left unfocused, so no inline preview is offered; these tests
    exercise key handling only. Real focus is covered by
    ``test_typing_shows_the_popover_while_the_entry_is_focused`` and the
    inline-preview tests.
    """
    entry = EntryCompletion()
    mocker.patch.object(entry._popover, "popup")
    popdown = mocker.patch.object(entry._popover, "popdown")
    get_visible = mocker.patch.object(entry._popover, "get_visible", return_value=True)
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

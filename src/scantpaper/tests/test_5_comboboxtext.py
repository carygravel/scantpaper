"""test ComboBoxText widget."""

from __future__ import annotations

from scantpaper.comboboxtext import ComboBoxText


def test_1() -> None:
    """Test ComboBoxText widget."""
    cbt = ComboBoxText()
    assert isinstance(cbt, ComboBoxText), "Created ComboBoxText widget"

    data = [[1, "text 1"], [2, "text 2"]]
    cbt = ComboBoxText(data=data)
    assert cbt.get_num_rows() == 2, "get_num_rows"

    cbt.set_active_index(2)
    assert cbt.get_active_index() == 2, "get_active_index"
    cbt.set_active_index(None)
    assert cbt.get_active_index() == 2, "set_active_index, None"
    cbt.set_active_index(3)
    assert cbt.get_active_index() == 2, "set_active_index, nonexistent"

    cbt.set_active_by_text("text 3")
    assert cbt.get_active_index() == 2, "set_active_by_text, nonexistent"

    cbt.set_active_by_text("text 1")
    assert cbt.get_active_index() == 1, "set_active_by_text"

    assert cbt.get_row_by_text("text 2") == 1, "get_row_by_text"
    assert cbt.get_row_by_text(None) == -1, "get_row_by_text, None"

    cbt.remove_item_by_text("text 3")
    assert cbt.get_num_rows() == 2, "remove_item_by_text, nonexistent"

    cbt.remove_item_by_text(None)
    assert cbt.get_num_rows() == 2, "remove_item_by_text, None"

    cbt.remove_item_by_text("text 1")
    assert cbt.get_num_rows() == 1, "get_num_rows"

    cbt.remove_item_by_text("text 2")
    assert cbt.get_num_rows() == 0, "get_num_rows, to empty model"

    assert cbt.get_active_index() is None, "get_active_index, no active item"


def test_direct_selection_updates_the_active_item() -> None:
    """A selection made through the widget behaves like set_active."""
    cbt = ComboBoxText(data=[[1, "one"], [2, "two"]])
    changes = []
    cbt.connect("changed", lambda _widget: changes.append(True))

    cbt.set_selected(1)

    assert cbt.get_active() == 1
    assert cbt.get_active_index() == 2
    assert changes


def test_get_active_returns_minus_one_for_a_stale_index() -> None:
    """A stale index is reported as no active item."""
    cbt = ComboBoxText(data=[[1, "one"]])
    cbt._active = 5

    assert cbt.get_active() == -1

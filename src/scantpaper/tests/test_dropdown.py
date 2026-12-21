"""test DropDown widget."""

from __future__ import annotations

import pytest

from scantpaper.dropdown import DropDown

pytestmark = pytest.mark.integration


def test_dropdown_rows_and_selection() -> None:
    """Test DropDown widget."""
    cbt = DropDown()
    assert isinstance(cbt, DropDown), "Created DropDown widget"

    data = [[1, "text 1"], [2, "text 2"]]
    cbt = DropDown(data=data)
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
    cbt = DropDown(data=[[1, "one"], [2, "two"]])
    changes = []
    cbt.connect("changed", lambda _widget: changes.append(True))

    cbt.set_selected(1)

    assert cbt.get_active() == 1
    assert cbt.get_active_index() == 2
    assert changes


def test_get_active_returns_minus_one_for_a_stale_index() -> None:
    """A stale index is reported as no active item."""
    cbt = DropDown(data=[[1, "one"]])
    cbt._active = 5

    assert cbt.get_active() == -1


def test_placeholder_is_the_first_row_and_stays_first() -> None:
    """A placeholder stays at row 0 when items are added around it."""
    cbt = DropDown(placeholder="No profile")

    assert cbt.get_num_rows() == 1, "placeholder only"
    assert cbt.get_active() == -1, "placeholder is no selection"
    assert cbt.get_active_text() is None, "placeholder has no text selection"
    assert cbt.get_selected() == 0, "placeholder is visible"

    cbt.append_text("p1")
    cbt.prepend_text("p0")
    cbt.insert_text(0, "p-first")

    assert cbt.get_row_by_text("No profile") == 0, "placeholder stays first"
    assert cbt.get_num_rows() == 4, "all items present"


def test_placeholder_represents_no_selection() -> None:
    """Clearing selects the placeholder and reports no active item."""
    cbt = DropDown(placeholder="No profile")
    cbt.append_text("one")
    cbt.append_text("two")
    changes: list[str | None] = []
    cbt.connect("changed", lambda _widget: changes.append(cbt.get_active_text()))

    cbt.set_active(2)
    assert cbt.get_active_text() == "two"

    cbt.set_active_by_text(None)
    assert cbt.get_active() == -1, "no active item"
    assert cbt.get_active_text() is None, "no active text"
    assert cbt.get_selected() == 0, "placeholder is visible"
    assert changes[-1] is None, "changed fired with no selection"

    cbt.set_active_by_text("two")
    assert cbt.get_active_text() == "two", "the cleared item can be selected"
    assert changes[-1] == "two", "changed fired again"


def test_selecting_the_placeholder_directly_reports_no_selection() -> None:
    """A direct placeholder selection is treated as no active item."""
    cbt = DropDown(placeholder="No profile")
    cbt.append_text("one")
    cbt.set_active_by_text("one")

    cbt.set_selected(0)

    assert cbt.get_active() == -1
    assert cbt.get_active_text() is None


def test_placeholder_with_data_keeps_the_index_mapping() -> None:
    """Data indices account for the placeholder row."""
    cbt = DropDown(data=[[1, "one"], [2, "two"]], placeholder="No profile")

    cbt.set_active_index(2)

    assert cbt.get_active_index() == 2
    assert cbt.get_active_text() == "two"
    assert cbt.get_row_by_text("No profile") == 0


def test_removing_the_placeholder_falls_back_to_the_remaining_rows() -> None:
    """Removing the placeholder drops the no-selection row."""
    cbt = DropDown(placeholder="No profile")
    cbt.append_text("one")

    cbt.remove(0)

    assert cbt.get_row_by_text("No profile") == -1
    assert cbt.get_num_rows() == 1


def test_set_active_placeholder_index_means_no_selection() -> None:
    """Selecting the placeholder by index reports no active item."""
    cbt = DropDown(placeholder="No profile")
    cbt.append_text("one")
    cbt.set_active_by_text("one")

    cbt.set_active(0)

    assert cbt.get_active() == -1
    assert cbt.get_active_text() is None


def test_get_active_index_returns_none_without_a_data_row() -> None:
    """An appended row beyond the data has no index value."""
    cbt = DropDown(data=[[1, "one"]], placeholder="No profile")
    cbt.append_text("extra")

    cbt.set_active_by_text("extra")

    assert cbt.get_active_index() is None

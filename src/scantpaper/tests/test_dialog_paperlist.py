"""Test PaperList class."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import gi
import pytest

from scantpaper.const import A4_HEIGHT_MM, A4_WIDTH_MM
from scantpaper.dialog.paperlist import PaperList

if TYPE_CHECKING:
    from collections.abc import Callable

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

pytestmark = pytest.mark.integration


def _wait_for(condition: Callable[[], bool], timeout_ms: int = 2000) -> None:
    """Run the main loop until *condition* returns True or the timeout expires."""
    loop = GLib.MainLoop()
    GLib.timeout_add(timeout_ms, loop.quit)

    def check() -> bool:
        if condition():
            loop.quit()
            return False
        return True

    GLib.idle_add(check)
    loop.run()


def _entries(widget: Gtk.Widget) -> list[Gtk.Entry]:
    """Return every entry in the widget tree."""
    found: list[Gtk.Entry] = []

    def walk(current: Gtk.Widget) -> None:
        if isinstance(current, Gtk.Entry):
            found.append(current)
        child = current.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()

    walk(widget)
    return found


def test_paperlist() -> None:
    """Test PaperList class."""
    plist = PaperList({"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}})
    assert plist is not None

    plist.do_add_clicked(None)
    assert len(plist.data) == 2

    plist.select([0])
    plist.do_add_clicked(None)
    assert len(plist.data) == 3

    plist.select([1])
    plist.do_remove_clicked()
    assert len(plist.data) == 2

    plist.data[1][0] = "A4"
    model = plist.get_model()
    plist.do_paper_sizes_row_changed(model, 1, 0, 0)
    assert plist.data[1][0] == "A4 (2)", "failed to remove the version from the name"

    plist.data[0][0] = "A4 (2)"
    plist.do_paper_sizes_row_changed(model, 1, 0, 0)
    assert plist.data[1][0] == "A4 (3)", "failed to duplicate the version in the name"

    # to cover the branch when the name has no version
    plist.data[0][0] = "A4"
    plist.do_paper_sizes_row_changed(model, 0, 0, 0)
    assert plist.data[0][0] == "A4", "name unchanged"

    plist.select([1])
    plist.do_remove_paper(None, None)
    assert len(plist.data) == 1

    plist.select([0])
    with pytest.raises(IndexError):
        plist.do_remove_clicked()


def test_duplicate_name_rename_repaints_entry() -> None:
    """A duplicate-name rename updates the presented name entry."""
    plist = PaperList({"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}})
    plist.data.append(["A4", A4_WIDTH_MM, A4_HEIGHT_MM, 0, 0, "mm"])
    plist.get_model().connect("items-changed", plist.do_paper_sizes_row_changed)
    window = Gtk.Window()
    window.set_child(plist)
    window.set_default_size(600, 400)
    window.present()
    _wait_for(lambda: window.get_mapped() and plist.get_width() > 1)
    # let the frame clock run one paint cycle now that the widget is allocated
    _wait_for(lambda: False, timeout_ms=50)
    try:
        names = [entry for entry in _entries(plist) if entry.get_text() == "A4"]
        assert len(names) == 2, "both rows show the duplicate name"
        names[-1].emit("activate")
        _wait_for(lambda: names[-1].get_text() == "A4 (2)")
        assert names[-1].get_text() == "A4 (2)"
        assert plist.data[1][0] == "A4 (2)"
    finally:
        window.destroy()


def test_remove_paper_empty(mocker: pytest.MockerFixture) -> None:
    """Test do_remove_paper when no papers left."""
    plist = PaperList({})
    mock_window = mocker.Mock()
    mock_app = mocker.Mock()
    mock_app_window = mocker.Mock()
    mock_window.get_application.return_value = mock_app
    mock_app.get_windows.return_value = mock_app_window

    plist.data.clear()

    plist.do_remove_paper(None, mock_window)
    mock_app_window.show_message_dialog.assert_called_once()


def test_fractional_dimensions_preserved() -> None:
    """PaperList keeps sub-millimetre dimensions intact."""
    plist = PaperList({"RPB_quer": {"x": 115.2, "y": 174.5, "l": 0.5, "t": 0}})
    assert plist.data[0][1] == 115.2, "width preserved"
    assert isinstance(plist.data[0][1], float), "width stored as float"
    assert plist.data[0][2] == 174.5, "height preserved"
    assert isinstance(plist.data[0][2], float), "height stored as float"
    assert plist.data[0][3] == 0.5, "left preserved"
    assert plist.data[0][4] == 0.0, "top preserved"


def test_integer_whole_mm_roundtrip() -> None:
    """Integer-defined whole-millimetre sizes stay numerically equal."""
    plist = PaperList({"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}})
    assert plist.data[0][1] == A4_WIDTH_MM, "width numerically equal"
    assert plist.data[0][2] == A4_HEIGHT_MM, "height numerically equal"


def test_apply_roundtrip_json_identical() -> None:
    """Apply-style round-trip writes floats kept numerically identical in JSON."""
    plist = PaperList({"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}})
    formats = {}
    for row in plist.data:
        formats[row[0]] = {
            side: row[j] for j, side in enumerate(["x", "y", "l", "t"], start=1)
        }
    roundtrip = json.loads(json.dumps(formats))
    assert roundtrip["A4"]["x"] == A4_WIDTH_MM, "width preserved in JSON"
    assert isinstance(roundtrip["A4"]["x"], float), "stored as float"
    assert roundtrip["A4"]["y"] == A4_HEIGHT_MM, "height preserved in JSON"


def test_paperlist_sorter_compares_names() -> None:
    """The name column sorter orders rows by their name."""
    plist = PaperList({"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}})
    plist.data.append(["A3", A4_WIDTH_MM, A4_HEIGHT_MM, 0, 0, "mm"])
    first = plist.get_model().get_item(0)
    second = plist.get_model().get_item(1)
    assert first is not None
    assert second is not None
    assert PaperList._compare_names(first, second) == 1
    assert PaperList._compare_names(second, first) == -1
    assert PaperList._compare_names(first, first) == 0


def test_paperlist_without_a_name_column(mocker: pytest.MockerFixture) -> None:
    """A list without a name column skips the sorter installation."""
    mocker.patch.object(PaperList, "get_column", return_value=None)
    plist = PaperList({"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}})
    assert plist is not None

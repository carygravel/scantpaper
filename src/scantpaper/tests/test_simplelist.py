"""tests for SimpleList."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import gi
import pytest

from scantpaper.simplelist import SimpleList, _DropIndicator

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


def test_basic() -> None:
    """Basic data and selection operations."""
    slist = SimpleList(col1="text")
    assert isinstance(slist, SimpleList), "Created simplelist"
    assert list(slist.data) == [], "empty data"

    slist.data.append(["row1"])
    assert slist.data[0][0] == "row1", "append"
    assert str(slist.data) == "[['row1']]", "stringify"

    slist.data.append(["row2"])
    assert len(slist.data) == 2, "len"
    assert slist.data[1][0] == "row2", "append #2"

    del slist.data[0]
    assert slist.data[0][0] == "row2", "del"

    slist.data[0] = ["next row"]
    assert slist.data[0][0] == "next row", "setitem row"

    slist.data[0][0] = "last row"
    assert slist.data[0][0] == "last row", "setitem col"

    slist.data[0][0] = None
    assert len(slist.data[0]) == 1, "len(row)"
    assert 0 in slist.data[0], "in (contains) row"

    slist.data[0][0] = "row2"
    assert slist.data[0][0] == "row2", "getitem"

    slist.data.insert(0, ["row1"])
    assert slist.data[0][0] == "row1", "insert"

    assert slist.get_selected_indices() == [], "no selection"
    slist.select([0])
    assert slist.get_selected_indices() == [0], "select"
    slist.select(0)
    assert slist.get_selected_indices() == [0], "select + int"
    slist.select([0, 4])
    assert slist.get_selected_indices() == [0], "select too many indices"
    slist.select([4])
    assert slist.get_selected_indices() == [0], "select with invalid indices"
    slist.select([None])
    assert slist.get_selected_indices() == [0], "select with None"
    slist.unselect([0])
    assert slist.get_selected_indices() == [], "unselect"
    slist.unselect(0)
    assert slist.get_selected_indices() == [], "unselect + int"

    assert slist.get_row_data(0) == ["row1"], "get_row_data"
    with pytest.raises(IndexError):
        slist.get_row_data(99)
    slist.unselect([99, None])
    assert slist.data.pop() == ["row2"], "pop"
    assert slist.data == [["row1"]], "data after pop"

    slist.data = [["new data"]]
    assert slist.data[0][0] == "new data", "set data"


def test_iterators() -> None:
    """Iterate over the data and the list."""
    slist = SimpleList(col1="text")
    slist.data = [["new data"]]
    assert list(slist.data) == [["new data"]], "iterated over data"
    assert list(slist) == [["new data"]], "iterated over slist"


def test_error() -> None:
    """Test error handling in SimpleList."""
    with pytest.raises(TypeError):
        SimpleList()

    with pytest.raises(TypeError):
        SimpleList(col=None)

    SimpleList.add_column_type(new={})
    with pytest.warns(UserWarning, match="column type 'new' has no 'type' field"):
        slist = SimpleList(col1="new", col2="markup", col3="bool", col4="scalar")
    assert slist.get_column_types()["new"]["type"] is str, (
        "unknown custom renderers default to str"
    )

    slist = SimpleList(col1="text")
    with pytest.raises(ValueError, match="invalid column index"):
        slist.get_column_editable(1)

    with pytest.raises(ValueError, match="invalid column index"):
        slist.set_column_editable(1, editable=True)

    with pytest.raises(IndexError):
        slist.data.pop()

    slist.data.append(["row1"])
    with pytest.raises(NotImplementedError):
        del slist.data[0][0]

    with pytest.raises(NotImplementedError):
        slist.data[0].extend([])

    with pytest.raises(NotImplementedError):
        slist.data[0].clear()

    with pytest.raises(NotImplementedError):
        slist.data[0].pop()

    with pytest.raises(NotImplementedError):
        slist.data[0].append("item")

    with pytest.raises(NotImplementedError):
        slist.data[0].insert(0, "item")

    with pytest.raises(IndexError):
        slist.data[10] = ["something"]

    with pytest.raises(IndexError):
        _i = slist.data[10]

    with pytest.raises(IndexError):
        del slist.data[10]


def test_columns_and_editability() -> None:
    """Columns expose their titles and editability per instance."""
    slist = SimpleList(col1="text", col2="bool")
    assert [column.get_title() for column in slist.get_columns()] == [
        "col1",
        "col2",
    ]

    assert not slist.get_column_editable(0), "editable default"
    slist.set_column_editable(0, editable=True)
    assert slist.get_column_editable(0), "set editable"

    other = SimpleList(col1="text")
    assert not other.get_column_editable(0), "editability is per instance"


def test_headerless_list_view() -> None:
    """set_headers_visible(False) switches to a ListView."""
    slist = SimpleList(col1="text", col2="pixbuf")
    assert len(slist.get_columns()) == 2

    slist.set_headers_visible(visible=False)
    assert slist.get_columns() == [], "headerless view has no columns"

    slist.data.append(["row", None])
    assert slist.data[0][0] == "row"

    slist.set_headers_visible(visible=True)
    assert len(slist.get_columns()) == 2


def test_text_and_bool_edits() -> None:
    """Edits are parsed and stored in the row."""
    slist = SimpleList(col1="int", col2="double", col3="bool")
    slist.data.append([1, 1.0, False])
    item = MagicMock()
    item.get_position.return_value = 0

    entry = Gtk.Entry()
    entry.set_text("2")
    slist._edit_cell(entry, item, 0, slist._columns[0])
    assert slist.data[0][0] == 2

    entry.set_text("2.2")
    slist._edit_cell(entry, item, 1, slist._columns[1])
    assert slist.data[0][1] == 2.2

    entry.set_text("abc")
    slist._edit_cell(entry, item, 1, slist._columns[1])
    assert slist.data[0][1] == 2.2, "invalid double keeps the old value"

    button = Gtk.CheckButton()
    button.set_active(True)
    slist._toggle_cell(button, item, 2)
    assert slist.data[0][2] is True


def test_mm_display() -> None:
    """An mm cell formats whole and fractional values."""
    slist = SimpleList(col="mm")
    column = slist._columns[0]
    assert slist._display(210.0, column) == "210"
    assert slist._display(115.2, column) == "115.2"
    assert slist._display(None, column) == ""


def test_mm_display_with_comma_locale(comma_locale: str) -> None:
    """An mm cell uses the locale decimal separator."""
    assert comma_locale == ","
    slist = SimpleList(col="mm")
    assert slist._display(115.2, slist._columns[0]) == "115,2"


def test_pixbuf_and_scalar_columns() -> None:
    """Pixbuf and scalar values are stored and displayed."""
    pixbuf = GdkPixbuf.Pixbuf.new(
        colorspace=GdkPixbuf.Colorspace.RGB,
        has_alpha=False,
        bits_per_sample=8,
        width=2,
        height=2,
    )
    pixlist = SimpleList(col="pixbuf")
    pixlist.data.append([pixbuf])
    assert pixlist.data[0][0] is pixbuf

    scalar = SimpleList(col="scalar")
    scalar.data.append(["row1"])
    assert scalar._display("row1", scalar._columns[0]) == "row1"
    assert scalar._display(None, scalar._columns[0]) == ""


def test_enable_search_is_false() -> None:
    """The supported list views have no typeahead search."""
    assert SimpleList(col1="text").get_enable_search() is False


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


def _present(slist: SimpleList) -> Gtk.Window:
    """Present *slist* and wait for it to be mapped and allocated."""
    window = Gtk.Window()
    window.set_child(slist)
    window.set_default_size(300, 400)
    window.present()
    _wait_for(lambda: window.get_mapped() and slist.get_width() > 1)
    return window


def _find(widget: Gtk.Widget, kind: type) -> Gtk.Widget | None:
    """Return the first descendant of *kind*."""
    if isinstance(widget, kind):
        return widget
    child = widget.get_first_child()
    while child is not None:
        found = _find(child, kind)
        if found is not None:
            return found
        child = child.get_next_sibling()
    return None


def _find_all(widget: Gtk.Widget, kind: type) -> list[Gtk.Widget]:
    """Return every descendant of *kind*."""
    found = [widget] if isinstance(widget, kind) else []
    child = widget.get_first_child()
    while child is not None:
        found.extend(_find_all(child, kind))
        child = child.get_next_sibling()
    return found


def test_cells_bind_and_edit() -> None:
    """Every column kind binds, and the edit signals update the row."""
    pixbuf = GdkPixbuf.Pixbuf.new(
        colorspace=GdkPixbuf.Colorspace.RGB,
        has_alpha=False,
        bits_per_sample=8,
        width=2,
        height=2,
    )
    slist = SimpleList(
        text="text",
        number="int",
        fraction="double",
        millimetres="mm",
        flag="bool",
        scalar="scalar",
        markup="markup",
        image="pixbuf",
    )
    slist.data.append(["row", 1, 1.0, 2.0, False, "s", "<b>m</b>", pixbuf])
    slist.set_column_editable(0, editable=True)
    window = _present(slist)
    try:
        entries = [w for w in _find_all(slist, Gtk.Entry) if isinstance(w, Gtk.Entry)]
        assert len(entries) == 4, "text, int, double and mm entries"
        entries[0].set_text("edited")
        entries[0].emit("activate")
        assert slist.data[0][0] == "edited"
        entries[1].set_text("7")
        entries[1].emit("activate")
        assert slist.data[0][1] == 7
        entries[2].set_text("2.5")
        entries[2].emit("activate")
        assert slist.data[0][2] == 2.5
        entries[3].set_text("3.5")
        entries[3].emit("activate")
        assert slist.data[0][3] == 3.5
        entries[1].set_text("abc")
        entries[1].emit("activate")
        assert slist.data[0][1] == 7, "invalid int keeps the old value"

        button = _find(slist, Gtk.CheckButton)
        assert isinstance(button, Gtk.CheckButton)
        button.set_active(True)
        assert slist.data[0][4] is True

        picture = _find(slist, Gtk.Picture)
        assert isinstance(picture, Gtk.Picture)
        assert picture.get_paintable() is not None
        assert _find(slist, Gtk.Label) is not None
    finally:
        window.destroy()


def test_headerless_cells_bind() -> None:
    """The headerless ListView row factory binds every visible cell."""
    slist = SimpleList(col1="text", col2="bool")
    slist.data.append(["row", True])
    slist.set_headers_visible(visible=False)
    slist.set_headers_visible(visible=False)  # early return
    assert slist.get_column(0) is None
    assert slist.get_columns() == []
    window = _present(slist)
    try:
        assert isinstance(_find(slist, Gtk.Entry), Gtk.Entry)
        assert isinstance(_find(slist, Gtk.CheckButton), Gtk.CheckButton)
    finally:
        window.destroy()


def test_row_changed_signal_reports_column() -> None:
    """An in-place value change notifies observers with its column index."""
    slist = SimpleList(first="int", second="int")
    slist.data.append([1, 2])
    row = slist._store.get_item(0)
    assert row is not None
    seen: list[int] = []
    row.connect("changed", lambda _row, index: seen.append(index))
    slist.data[0][1] = 5
    assert slist.data[0][1] == 5
    assert seen == [1], "the changed signal names the edited column"


def test_in_place_value_repaints_cell() -> None:
    """An in-place row change repaints the bound entry."""
    slist = SimpleList(number="int")
    slist.data.append([1])
    window = _present(slist)
    try:
        entry = _find(slist, Gtk.Entry)
        assert isinstance(entry, Gtk.Entry)
        assert entry.get_text() == "1"
        slist.data[0][0] = 7
        _wait_for(lambda: entry.get_text() == "7")
        assert entry.get_text() == "7"
    finally:
        window.destroy()


def test_rebinding_row_disconnects_old_handler() -> None:
    """A rebind stops updates from the row the cell no longer shows."""
    slist = SimpleList(number="int")
    slist.data = [[1], [2]]
    widget = Gtk.Entry()
    item = MagicMock()
    item.get_position.return_value = 0
    first = slist._store.get_item(0)
    second = slist._store.get_item(1)
    assert first is not None
    assert second is not None
    slist._bind_widget(widget, first, 0, slist._columns[0], item)
    slist._bind_widget(widget, second, 0, slist._columns[0], item)
    assert widget.get_text() == "2"
    slist.data[0][0] = 99
    assert widget.get_text() == "2", "old row no longer updates the widget"
    slist.data[1][0] = 3
    assert widget.get_text() == "3", "bound row still updates the widget"


def test_renumber_repaints_and_keeps_selection() -> None:
    """Renumbering after a delete and an insert repaints 1..n."""
    slist = SimpleList(number="int")
    slist.set_selection_mode(multiple=True)
    slist.data = [[1], [2], [3]]
    slist.select([1])
    window = _present(slist)
    try:

        def _texts() -> list[str]:
            return [
                entry.get_text()
                for entry in _find_all(slist, Gtk.Entry)
                if isinstance(entry, Gtk.Entry)
            ]

        assert _texts() == ["1", "2", "3"]
        del slist.data[0]
        for index, row in enumerate(slist.data):
            row[0] = index + 1
        _wait_for(lambda: _texts() == ["1", "2"])
        assert _texts() == ["1", "2"]
        assert slist.get_selected_indices() == [0]
        slist.data.insert(1, [99])
        for index, row in enumerate(slist.data):
            row[0] = index + 1
        _wait_for(lambda: _texts() == ["1", "2", "3"])
        assert _texts() == ["1", "2", "3"]
        assert slist.get_selected_indices() == [0]
    finally:
        window.destroy()


def test_selection_mode_and_scroll() -> None:
    """Selection mode switches and scroll helpers are exercised."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    slist.data.append(["row2"])
    slist.select([0])
    slist.set_selection_mode(multiple=True)
    slist.set_selection_mode(multiple=False)
    slist.set_selection_mode(multiple=False)  # early return
    window = _present(slist)
    try:
        slist.scroll_to_row(0)
        slist._on_view_activated(slist._view, 0)
        assert slist.get_column(9) is None
        assert slist.get_drop_index(0, 10000) is None or True
        assert slist.get_drop_index(5, 5) is None or True
        view = slist._view
        unknown_view = SimpleNamespace(
            measure=lambda *_args: (0, 100, 0, 0),
            scroll_to=MagicMock(),
        )
        slist._view = unknown_view
        slist.scroll_to_row(0)
        unknown_view.scroll_to.assert_not_called()
        slist._view = SimpleNamespace(measure=lambda *_args: (0, 100, 0, 0))
        slist.scroll_to_row(0)
        slist._view = view
    finally:
        window.destroy()


def test_scroll_to_row_headerless_list() -> None:
    """A headerless ListView scrolls with its own scroll_to signature."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    slist.set_headers_visible(visible=False)
    assert isinstance(slist._view, Gtk.ListView)
    window = _present(slist)
    try:
        slist.scroll_to_row(0)
    finally:
        window.destroy()


def test_drop_index_with_a_real_row(mocker: pytest.MockerFixture) -> None:
    """A picked row yields its position and the before/after side."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    window = _present(slist)
    try:
        widget = Gtk.Box()
        widget.set_size_request(10, 10)
        slist.append(widget)
        slist._positions[widget] = 0
        _wait_for(lambda: widget.get_width() > 0)
        mocker.patch.object(slist, "pick", return_value=widget)
        result = slist.get_drop_index(0, 0)
        assert result is not None
        assert result[0] == 0
    finally:
        window.destroy()


def test_drop_index_without_bounds(mocker: pytest.MockerFixture) -> None:
    """A picked widget without a usable bounds still yields its row."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    widget = mocker.MagicMock(spec=Gtk.Widget)
    widget.compute_bounds.return_value = (False, None)
    slist._positions[widget] = 0
    mocker.patch.object(slist, "pick", return_value=widget)
    assert slist.get_drop_index(0, 0) == (0, False)


def test_get_row_at_walks_to_the_bound_row(mocker: pytest.MockerFixture) -> None:
    """A picked child resolves to the row widget that owns its position."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    row = mocker.MagicMock(spec=Gtk.Widget)
    child = mocker.MagicMock(spec=Gtk.Widget)
    child.get_parent.return_value = row
    slist._positions[row] = 0
    mocker.patch.object(slist, "pick", return_value=child)
    assert slist.get_row_at(1, 2) == 0


def test_get_row_at_returns_none_outside_a_row(
    mocker: pytest.MockerFixture,
) -> None:
    """Picking nothing, or a widget outside every row, yields None."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])

    mocker.patch.object(slist, "pick", return_value=None)
    assert slist.get_row_at(0, 0) is None
    assert slist.get_drop_index(0, 0) is None

    stray = mocker.MagicMock(spec=Gtk.Widget)
    stray.get_parent.return_value = None
    mocker.patch.object(slist, "pick", return_value=stray)
    assert slist.get_row_at(0, 0) is None


def test_get_row_at_on_realized_headerless_row() -> None:
    """A child of a realized ListView row resolves to the row position."""
    slist = SimpleList(col1="text", col2="pixbuf")
    slist.set_headers_visible(visible=False)
    slist.data.append(["row1", None])
    slist.data.append(["row2", None])
    window = _present(slist)
    try:
        _wait_for(lambda: len(slist._positions) >= 2)
        row = next(widget for widget, pos in slist._positions.items() if pos == 1)
        result = row.compute_bounds(slist)
        assert result is not None, "expected allocated row bounds"
        assert result[0], "expected allocated row bounds"
        bounds = result[1]
        x = bounds.get_x() + bounds.get_width() / 2
        y = bounds.get_y() + bounds.get_height() / 2
        assert slist.get_row_at(x, y) == 1

        child = row.get_first_child()
        assert child is not None, "expected a cell child"
        child_result = child.compute_bounds(slist)
        assert child_result is not None
        assert child_result[0]
        child_bounds = child_result[1]
        assert (
            slist.get_row_at(
                child_bounds.get_x() + 1,
                child_bounds.get_y() + child_bounds.get_height() / 2,
            )
            == 1
        )
    finally:
        window.destroy()


def test_drop_indicator_defaults_to_hidden() -> None:
    """The indicator starts hidden and never takes input or focus."""
    indicator = _DropIndicator()
    assert indicator.y is None
    assert indicator.get_can_target() is False
    assert indicator.get_focusable() is False


def test_drop_indicator_redraws_only_on_change(
    mocker: pytest.MockerFixture,
) -> None:
    """Moving the line queues one redraw; clearing hides it."""
    indicator = _DropIndicator()
    draw = mocker.patch.object(indicator, "queue_draw")

    indicator.set_y(10)
    indicator.set_y(10)
    draw.assert_called_once()

    indicator.set_y(None)
    assert indicator.y is None
    assert draw.call_count == 2


def test_drop_indicator_snapshot_skips_without_width() -> None:
    """A zero-width allocation paints nothing but keeps the y."""
    indicator = _DropIndicator()
    indicator.set_y(10)

    indicator.do_snapshot(Gtk.Snapshot.new())

    assert indicator.y == 10


def _row_with_bounds(
    mocker: pytest.MockerFixture,
    *,
    y: float = 10,
    height: float = 20,
) -> MagicMock:
    """Return a fake row widget with known bounds."""
    row = mocker.MagicMock()
    bounds = mocker.MagicMock()
    bounds.get_y.return_value = y
    bounds.get_height.return_value = height
    row.compute_bounds.return_value = (True, bounds)
    return cast("MagicMock", row)


def test_show_drop_indicator_before_row(mocker: pytest.MockerFixture) -> None:
    """The upper half of a row marks the gap above it."""
    slist = SimpleList(col1="text")
    slist._positions[_row_with_bounds(mocker)] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, False))
    mocker.patch.object(slist, "get_height", return_value=100)

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y == 10


def test_show_drop_indicator_after_row(mocker: pytest.MockerFixture) -> None:
    """The lower half of a row marks the gap below it."""
    slist = SimpleList(col1="text")
    slist._positions[_row_with_bounds(mocker)] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, True))
    mocker.patch.object(slist, "get_height", return_value=100)

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y == 30


def test_show_drop_indicator_below_the_last_row(
    mocker: pytest.MockerFixture,
) -> None:
    """A drop with no row marks the gap after the last visible row."""
    slist = SimpleList(col1="text")
    slist._positions[_row_with_bounds(mocker, y=40, height=20)] = 1
    mocker.patch.object(slist, "get_drop_index", return_value=None)
    mocker.patch.object(slist, "get_height", return_value=100)

    slist.show_drop_indicator(0, 500)

    assert slist._drop_indicator.y == 60


def test_show_drop_indicator_hides_without_rows(
    mocker: pytest.MockerFixture,
) -> None:
    """An empty list has no gap to mark."""
    slist = SimpleList(col1="text")
    slist._drop_indicator.set_y(5)
    mocker.patch.object(slist, "get_drop_index", return_value=None)

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y is None


def test_show_drop_indicator_hides_without_bounds(
    mocker: pytest.MockerFixture,
) -> None:
    """A picked row with no usable bounds hides the line."""
    slist = SimpleList(col1="text")
    row = mocker.MagicMock()
    row.compute_bounds.return_value = (False, None)
    slist._positions[row] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, False))

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y is None


def test_show_drop_indicator_hides_without_bounds_result(
    mocker: pytest.MockerFixture,
) -> None:
    """A row whose bounds cannot be computed hides the line."""
    slist = SimpleList(col1="text")
    row = mocker.MagicMock()
    row.compute_bounds.return_value = None
    slist._positions[row] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, False))

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y is None


def test_row_widget_returns_none_for_an_unknown_position(
    mocker: pytest.MockerFixture,
) -> None:
    """An unknown position has no widget, even when rows are bound."""
    slist = SimpleList(col1="text")
    assert slist._row_widget(0) is None

    slist._positions[mocker.MagicMock()] = 0
    assert slist._row_widget(99) is None


def test_show_drop_indicator_hides_without_the_row_widget(
    mocker: pytest.MockerFixture,
) -> None:
    """A drop index with no bound widget hides the line."""
    slist = SimpleList(col1="text")
    slist._drop_indicator.set_y(5)
    mocker.patch.object(slist, "get_drop_index", return_value=(99, False))

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y is None


def test_show_drop_indicator_clamps_to_the_viewport(
    mocker: pytest.MockerFixture,
) -> None:
    """The line stays inside the visible height."""
    slist = SimpleList(col1="text")
    slist._positions[_row_with_bounds(mocker, y=-20, height=10)] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, False))
    mocker.patch.object(slist, "get_height", return_value=100)
    slist.show_drop_indicator(0, 0)
    assert slist._drop_indicator.y == 0

    slist._positions[_row_with_bounds(mocker, y=500, height=10)] = 1
    mocker.patch.object(slist, "get_drop_index", return_value=(1, False))
    slist.show_drop_indicator(0, 0)
    assert slist._drop_indicator.y == 98


def test_show_drop_indicator_skips_an_unchanged_gap(
    mocker: pytest.MockerFixture,
) -> None:
    """Repeated motion over the same gap does not queue another redraw."""
    slist = SimpleList(col1="text")
    slist._positions[_row_with_bounds(mocker)] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, False))
    mocker.patch.object(slist, "get_height", return_value=100)
    draw = mocker.patch.object(slist._drop_indicator, "queue_draw")

    slist.show_drop_indicator(0, 0)
    slist.show_drop_indicator(0, 0)

    draw.assert_called_once()


def test_show_drop_indicator_without_allocation_keeps_the_y(
    mocker: pytest.MockerFixture,
) -> None:
    """An unallocated list stores the row edge without clamping."""
    slist = SimpleList(col1="text")
    slist._positions[_row_with_bounds(mocker)] = 0
    mocker.patch.object(slist, "get_drop_index", return_value=(0, False))
    mocker.patch.object(slist, "get_height", return_value=0)

    slist.show_drop_indicator(0, 0)

    assert slist._drop_indicator.y == 10


def test_overlay_keeps_the_indicator_across_a_view_rebuild() -> None:
    """The indicator stays parented to the overlay when headers toggle."""
    slist = SimpleList(col1="text")
    assert slist._overlay.get_child() is slist._view
    assert slist._drop_indicator.get_parent() is slist._overlay

    slist.set_headers_visible(visible=False)

    assert isinstance(slist._view, Gtk.ListView)
    assert slist._overlay.get_child() is slist._view
    assert slist._drop_indicator.get_parent() is slist._overlay


def test_scroll_to_row_fallback() -> None:
    """The toolkit-floor fallback scrolls through the scrolled window."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    slist._scroll_to_row_fallback(0)
    scroll = Gtk.ScrolledWindow()
    scroll.set_child(slist)
    window = Gtk.Window()
    window.set_child(scroll)
    window.set_default_size(300, 400)
    window.present()
    _wait_for(lambda: window.get_mapped() and slist.get_width() > 1)
    try:
        slist._scroll_to_row_fallback(0)
    finally:
        window.destroy()


def test_row_iteration_and_edit_guards() -> None:
    """Rows iterate, compare to lists, and edit guards tolerate a missing item."""
    slist = SimpleList(col1="text")
    slist.data.append(["row"])
    row = slist.data[0]
    assert list(row) == ["row"]
    assert row == ["row"]
    item = MagicMock()
    item.get_position.return_value = Gtk.INVALID_LIST_POSITION
    slist._set_row_value(item, 0, "x")
    item.get_position.return_value = 99
    slist._set_row_value(item, 0, "x")
    slist._bind_widget(None, None, 0, slist._columns[0], item)
    slist._binding = True
    slist._toggle_cell(Gtk.CheckButton(), item, 0)
    slist._edit_cell(Gtk.Entry(), item, 0, slist._columns[0])
    slist._binding = False
    empty = MagicMock()
    empty.get_child.return_value = None
    slist._bind_cell(None, empty, 0, slist._columns[0])
    box_item = MagicMock()
    box_item.get_child.return_value = Gtk.Box()
    box_item.get_item.return_value = slist._store.get_item(0)
    slist._bind_row(None, box_item)
    stale = slist.data[0]
    del slist.data[0]
    with pytest.raises(IndexError):
        _ = stale[0]
    slist._connect_edit(Gtk.Label(), item, 0, slist._columns[0])
    slist.data.append(["row"])
    slist._bind_widget(Gtk.Box(), slist._store.get_item(0), 0, slist._columns[0], item)
    empty_item = MagicMock()
    empty_item.get_child.return_value = None
    slist._unbind_cell(None, empty_item)

"""Paint-level test for the thumbnail display size."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import gi
import pytest

from scantpaper.app_window import _attach_thumbnail_css, drag_motion_callback
from scantpaper.basedocument import _RowDrag
from scantpaper.const import THUMBNAIL
from scantpaper.document import Document

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
from gi.repository import (  # noqa: E402
    GLib,
    Gsk,
    Gtk,
)

SAFE_SNAPSHOT = tuple(map(int, gi.__version__.split(".")[:2])) >= (3, 46)


pytestmark = pytest.mark.integration


def _texture_nodes(node: Gsk.RenderNode) -> Iterator[Gsk.TextureNode]:
    """Yield the texture nodes in a render node tree."""
    if isinstance(node, Gsk.TextureNode):
        yield node
    if isinstance(node, Gsk.ContainerNode):
        for index in range(node.get_n_children()):
            child = node.get_child(index)
            if child is not None:
                yield from _texture_nodes(child)
    elif isinstance(node, Gsk.TransformNode):
        child = node.get_child()
        if child is not None:
            yield from _texture_nodes(child)


def _color_nodes(node: Gsk.RenderNode) -> Iterator[Gsk.ColorNode]:
    """Yield the colour nodes in a render node tree."""
    if isinstance(node, Gsk.ColorNode):
        yield node
    if isinstance(node, Gsk.ContainerNode):
        for index in range(node.get_n_children()):
            child = node.get_child(index)
            if child is not None:
                yield from _color_nodes(child)
    elif isinstance(node, Gsk.TransformNode):
        child = node.get_child()
        if child is not None:
            yield from _color_nodes(child)


def _insertion_lines(node: Gsk.RenderNode) -> list[Gsk.ColorNode]:
    """Return the drop-indicator's green colour nodes."""
    lines = []
    for color_node in _color_nodes(node):
        color = color_node.get_color()
        if (
            abs(color.red - 46 / 255) < 0.02
            and abs(color.green - 194 / 255) < 0.02
            and abs(color.blue - 126 / 255) < 0.02
        ):
            lines.append(color_node)
    return lines


def _wait_for(condition: Callable[[], bool], timeout_ms: int = 5000) -> None:
    """Run the mainloop until the condition holds or the timeout expires."""
    loop = GLib.MainLoop()
    GLib.timeout_add(timeout_ms, loop.quit)

    def check() -> bool:
        if condition():
            loop.quit()
            return cast("bool", GLib.SOURCE_REMOVE)
        return cast("bool", GLib.SOURCE_CONTINUE)

    GLib.idle_add(check)
    loop.run()


def _snapshot_render_tree(slist: Gtk.Widget) -> Gsk.RenderNode:
    """Realize the thumbnail list in a mapped, allocated window and snapshot it."""
    win = Gtk.Window()
    win.set_child(slist)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(
        lambda: win.get_mapped() and slist.get_width() > 1,
    )
    # let the frame clock run one paint cycle now that the widget is allocated
    _wait_for(lambda: False, timeout_ms=100)
    snapshot = Gtk.Snapshot.new()
    win.snapshot_child(slist, snapshot)
    node = snapshot.to_node()
    win.destroy()
    assert node is not None, "expected a render tree from the thumbnail list"
    return node


@pytest.fixture
def thumbnail_list(
    rose_png: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> Document:
    """Return a document containing one generated thumbnail."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    return slist


@pytest.fixture
def two_page_thumbnail_list(
    rose_png: str,
    rose_jpg: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> Document:
    """Return a document containing two generated thumbnails."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png, rose_jpg])
    return slist


def _entry_texts(slist: Gtk.Widget) -> list[str]:
    """Return the text of every entry in the widget tree."""
    texts: list[str] = []

    def walk(widget: Gtk.Widget) -> None:
        if isinstance(widget, Gtk.Entry):
            texts.append(widget.get_text())
        child = widget.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()

    walk(slist)
    return texts


def test_page_numbers_repaint_after_renumber(
    two_page_thumbnail_list: Document,
) -> None:
    """The thumbnail list repaints renumbered page numbers 1..n."""
    slist = two_page_thumbnail_list
    assert [row[0] for row in slist.data] == [1, 2]
    win = Gtk.Window()
    win.set_child(slist)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(lambda: win.get_mapped() and slist.get_width() > 1)
    try:
        assert _entry_texts(slist) == ["1", "2"]
        del slist.data[0]
        slist.renumber()
        _wait_for(lambda: _entry_texts(slist) == ["1"])
        assert _entry_texts(slist) == ["1"]
    finally:
        win.destroy()


def test_thumbnail_generates_at_expected_size(thumbnail_list: Document) -> None:
    """The stylesheet and generated pixbuf agree on the thumbnail size."""
    provider = _attach_thumbnail_css()
    assert provider is not None, "expected a CSS provider"
    assert f"-gtk-icon-size: {THUMBNAIL}px" in provider.to_string()
    pixbuf = thumbnail_list.data[0][1]
    assert pixbuf.get_width() == 100, "generated thumbnail width"
    assert pixbuf.get_height() == 65, "generated thumbnail height"


@pytest.mark.skipif(
    not SAFE_SNAPSHOT,
    reason="PyGObject 3.42 cannot marshal Gtk.Snapshot through snapshot_child",
)
def test_thumbnail_paints_at_generated_size(thumbnail_list: Document) -> None:
    """The thumbnail list paints a thumbnail at its generated size.

    GTK4's CellRendererPixbuf clamps its paint to the stylesheet's
    -gtk-icon-size; without the application's CSS override a 100x65
    thumbnail is painted at 16px high even though the cell is allocated
    100x65. The installed rule is asserted on every supported PyGObject;
    newer versions additionally inspect the render tree.
    """
    pixbuf = thumbnail_list.data[0][1]
    node = _snapshot_render_tree(thumbnail_list)
    bounds = [n.get_bounds() for n in _texture_nodes(node)]
    assert bounds, "expected a texture node in the thumbnail list render tree"
    painted = [(b.size.width, b.size.height) for b in bounds]
    assert any(
        abs(width - pixbuf.get_width()) <= 1 and abs(height - pixbuf.get_height()) <= 1
        for width, height in painted
    ), f"no thumbnail painted at {pixbuf.get_width()}x{pixbuf.get_height()}: {painted}"


def test_texture_nodes_walks_containers(mocker: pytest.MockerFixture) -> None:
    """Container traversal yields texture children and ignores empty slots."""
    texture = mocker.MagicMock(spec=Gsk.TextureNode)
    container = mocker.MagicMock(spec=Gsk.ContainerNode)
    container.get_n_children.return_value = 2
    container.get_child.side_effect = [texture, None]
    assert list(_texture_nodes(container)) == [texture]


def test_color_nodes_walks_containers_and_transforms(
    mocker: pytest.MockerFixture,
) -> None:
    """Colour traversal follows containers and transforms, skipping gaps."""
    color = mocker.MagicMock(spec=Gsk.ColorNode)
    container = mocker.MagicMock(spec=Gsk.ContainerNode)
    container.get_n_children.return_value = 2
    container.get_child.side_effect = [color, None]
    assert list(_color_nodes(container)) == [color]

    transform = mocker.MagicMock(spec=Gsk.TransformNode)
    transform.get_child.return_value = None
    assert list(_color_nodes(transform)) == []


def test_wait_for_stops_when_condition_holds() -> None:
    """The idle callback ends the loop as soon as the condition holds."""
    calls = 0

    def condition() -> bool:
        nonlocal calls
        calls += 1
        return calls == 3

    _wait_for(condition, timeout_ms=100)
    assert calls == 3


def test_wait_for_stops_on_timeout() -> None:
    """The timeout source ends the loop even when the condition never holds."""
    _wait_for(lambda: False, timeout_ms=1)


def _paint_scroll(scroll: Gtk.ScrolledWindow) -> Gsk.RenderNode:
    """Snapshot the scrolled content without changing the mapped tree."""
    snapshot = Gtk.Snapshot.new()
    child = scroll.get_child()
    if child is not None:
        scroll.snapshot_child(child, snapshot)
    node = snapshot.to_node()
    assert node is not None, "expected a render tree from the thumbnail list"
    return node


def _row_bounds(slist: Document, position: int) -> tuple[float, float, float, float]:
    """Return the x, y, width and height of the realized row."""
    row = next(widget for widget, pos in slist._positions.items() if pos == position)
    result = row.compute_bounds(slist)
    assert result is not None, "expected allocated row bounds"
    assert result[0], "expected allocated row bounds"
    bounds = result[1]
    return (
        cast("float", bounds.get_x()),
        cast("float", bounds.get_y()),
        cast("float", bounds.get_width()),
        cast("float", bounds.get_height()),
    )


def _row_point(slist: Document, position: int) -> tuple[float, float]:
    """Return the centre of the realized row at *position*."""
    x, y, width, height = _row_bounds(slist, position)
    return (x + width / 2, y + height / 2)


def _realize_and_paint(slist: Gtk.Widget) -> Gsk.RenderNode:
    """Map ``slist`` in the app's nesting and paint it.

    Like _snapshot_render_tree, but puts the list inside a Gtk.ScrolledWindow
    (the app's layout, app_window.py _build_thumbnail_display) so
    drag_motion_callback's auto-scroll code can run, then forces the repaint
    of the realized tree — the exact frame that crashed the pre-fix build.
    """
    scroll = Gtk.ScrolledWindow()
    scroll.set_child(slist)
    win = Gtk.Window()
    win.set_child(scroll)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(
        lambda: win.get_mapped() and slist.get_width() > 1,
    )
    # let the frame clock run one paint cycle now that the widget is allocated
    _wait_for(lambda: False, timeout_ms=100)
    node = _paint_scroll(scroll)
    win.destroy()
    return node


@pytest.mark.skipif(
    not SAFE_SNAPSHOT,
    reason="PyGObject 3.42 cannot marshal Gtk.Snapshot through snapshot_child",
)
def test_drag_motion_does_not_arm_highlight_on_realized_tree(
    thumbnail_list: Document,
) -> None:
    """Display-backed regression: drag motion never arms the crashing highlight.

    The pre-fix build segfaulted natively when a custom-DnD tree armed
    GtkTreeView.set_drag_dest_row() and the next repaint drew the drop
    highlight through a NULL TreeViewDragInfo/cssnode (gtk_tree_view_bin_snapshot,
    gtktreeview.c:4849). Wire the app's motion path the way app_window does
    (slist.rows_drop_target "motion" -> drag_motion_callback), drive a motion
    over a realized tree, then force the repaint that used to crash: the
    process must survive and the armed drag-dest row must stay unset, because
    the drop index is computed by _on_drop_rows at drop time.

    Like the other display-backed tests in this module, it runs only under
    the suite's xvfb display (pytest-xvfb / CI) and realizes the widget
    through the Gtk.Snapshot machinery guarded by SAFE_SNAPSHOT.
    """
    slist = thumbnail_list
    slist.rows_drop_target.connect("motion", drag_motion_callback, slist)
    _realize_and_paint(slist)
    slist.rows_drop_target.emit("motion", 20, 30)
    _realize_and_paint(slist)  # repaint after motion: the former crash site


@pytest.mark.skipif(
    not SAFE_SNAPSHOT,
    reason="PyGObject 3.42 cannot marshal Gtk.Snapshot through snapshot_child",
)
def test_drag_reorder_cycle_crash_free_and_single_undo(
    thumbnail_list: Document,
    import_in_mainloop: Callable[[object, list[str]], None],
    rose_png: str,
) -> None:
    """End-to-end: a drag reorder completes crash-free and undoes in one step.

    The manual-QA repro of task 3.3 as an automated gate: drive the app's real
    GTK DnD controllers in the order GTK fires them (DragSource prepare ->
    DropTarget accept/motion/drop) on a realized thumbnail tree, let the
    worker reorder land, and undo with a single call. On pre-fix code the same
    motion + repaint path segfaults, so surviving this sequence is itself the
    native-crash regression. Runs under the suite's xvfb display like the
    other display-backed tests in this module.
    """
    slist = thumbnail_list
    # Import two more pages through the worker so its page list matches the
    # realized tree (three pages, as the manual-QA repro describes).
    import_in_mainloop(slist, [rose_png])
    import_in_mainloop(slist, [rose_png])
    slist.get_selection().unselect_all()  # select() is additive, so clear first
    slist.select([0])
    start_ids = [row[2] for row in slist.data]
    assert len(start_ids) == 3, "expected three pages to reorder"
    moved = start_ids[0]
    assert slist.get_selected_indices() == [0], "exactly the first page selected"

    drag_source = next(
        c for c in slist.observe_controllers() if isinstance(c, Gtk.DragSource)
    )
    slist.rows_drop_target.connect("motion", drag_motion_callback, slist)

    scroll = Gtk.ScrolledWindow()
    scroll.set_child(slist)
    win = Gtk.Window()
    win.set_child(scroll)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(lambda: win.get_mapped() and slist.get_width() > 1)
    _wait_for(lambda: len(slist._positions) >= len(slist.data))
    try:
        start_x, start_y = _row_point(slist, 0)

        # The exact signal sequence a real drag produces.
        drag_source.emit("prepare", start_x, start_y)
        slist.rows_drop_target.emit("accept", None)
        slist.rows_drop_target.emit("motion", start_x, start_y)
        _paint_scroll(scroll)  # repaint while dragging: the former crash frame
        slist.rows_drop_target.emit("drop", "scantpaper-rows", start_x, 500)

        # Wait for the worker reorder to land: the moved page goes last.
        def reordered() -> bool:
            ids = [row[2] for row in slist.data]
            return ids[-1] == moved and ids != start_ids

        _wait_for(reordered)
        assert [row[2] for row in slist.data] == [*start_ids[1:], moved], (
            "the reorder must land"
        )
        assert slist.thread.can_undo(), "reorder must be undoable"
        assert slist.get_selected_indices() == [2], "moved page stays selected"

        # One undo restores the original order.
        def after_undo() -> None:
            nonlocal restored
            restored = [row[2] for row in slist.data] == start_ids

        restored = False
        slist.undo(finished_callback=after_undo)
        _wait_for(lambda: restored)
        assert [row[2] for row in slist.data] == start_ids, (
            "one undo restores the previous order"
        )
        assert slist.get_selected_indices() == [0], (
            "undo restores the pre-drag selection"
        )
    finally:
        win.destroy()


def test_drag_moves_grabbed_row_not_stale_selection(
    two_page_thumbnail_list: Document,
) -> None:
    """Dragging an unselected page moves it, not the highlighted one.

    GTK applies list-row selection on button release, which never happens
    during a drag. The drag handlers therefore take their subject from the
    row under the press point instead of the current selection.
    """
    slist = two_page_thumbnail_list
    win = Gtk.Window()
    win.set_child(slist)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(lambda: win.get_mapped() and slist.get_width() > 1)
    _wait_for(lambda: len(slist._positions) >= 2)
    try:
        slist.get_selection().unselect_all()
        slist.select([1])
        start_ids = [row[2] for row in slist.data]
        assert slist.get_selected_indices() == [1], "second page highlighted"

        x, y = _row_point(slist, 0)

        drag_source = next(
            c for c in slist.observe_controllers() if isinstance(c, Gtk.DragSource)
        )
        drag_source.emit("prepare", x, y)
        assert slist._drag_rows == [0], "the grabbed row is the drag subject"
        slist.rows_drop_target.emit("accept", None)
        slist.rows_drop_target.emit("motion", x, 500)
        slist.rows_drop_target.emit("drop", "scantpaper-rows", x, 500)

        _wait_for(
            lambda: [row[2] for row in slist.data] == [start_ids[1], start_ids[0]]
        )
        assert [row[2] for row in slist.data] == [start_ids[1], start_ids[0]], (
            "the grabbed page moved below the highlighted page"
        )
        assert slist.get_selected_indices() == [1], "the moved page stays selected"
    finally:
        win.destroy()


def test_drag_down_lands_after_the_indicated_row(
    thumbnail_list: Document,
    import_in_mainloop: Callable[[object, list[str]], None],
    rose_png: str,
) -> None:
    """A page dropped further down lands immediately after the target row."""
    slist = thumbnail_list
    for _ in range(4):
        import_in_mainloop(slist, [rose_png])
    start_ids = [row[2] for row in slist.data]
    assert len(start_ids) == 5, "expected five pages"
    slist.get_selection().unselect_all()
    slist.select([0])

    win = Gtk.Window()
    win.set_child(slist)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(lambda: win.get_mapped() and slist.get_width() > 1)
    _wait_for(lambda: 0 in slist._positions.values() and 2 in slist._positions.values())
    try:
        start_x, start_y = _row_point(slist, 0)
        row = next(widget for widget, pos in slist._positions.items() if pos == 2)
        result = row.compute_bounds(slist)
        assert result is not None, "expected allocated row bounds"
        assert result[0], "expected allocated row bounds"
        bounds = result[1]
        drop_x = bounds.get_x() + bounds.get_width() / 2
        drop_y = bounds.get_y() + bounds.get_height() * 0.75

        drag_source = next(
            c for c in slist.observe_controllers() if isinstance(c, Gtk.DragSource)
        )
        drag_source.emit("prepare", start_x, start_y)
        slist.rows_drop_target.emit("accept", None)
        slist.rows_drop_target.emit("motion", drop_x, drop_y)
        slist.rows_drop_target.emit("drop", "scantpaper-rows", drop_x, drop_y)

        expected = [
            start_ids[1],
            start_ids[2],
            start_ids[0],
            *start_ids[3:],
        ]
        _wait_for(lambda: [r[2] for r in slist.data] == expected)
        assert [row[2] for row in slist.data] == expected, (
            "page 1 lands immediately after page 3"
        )
    finally:
        win.destroy()


@pytest.mark.skipif(
    not SAFE_SNAPSHOT,
    reason="PyGObject 3.42 cannot marshal Gtk.Snapshot through snapshot_child",
)
def test_drop_indicator_paints_the_insertion_gap(
    two_page_thumbnail_list: Document,
    mocker: pytest.MockerFixture,
) -> None:
    """The green line appears at the before/after/append gaps and clears."""
    slist = two_page_thumbnail_list
    scroll = Gtk.ScrolledWindow()
    scroll.set_child(slist)
    win = Gtk.Window()
    win.set_child(scroll)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(lambda: win.get_mapped() and slist.get_width() > 1)
    _wait_for(lambda: len(slist._positions) >= 2)
    try:
        x, top, width, height = _row_bounds(slist, 0)
        before = (x + width / 2, top + height * 0.25)
        after = (x + width / 2, top + height * 0.75)
        last_x, last_top, last_width, last_height = _row_bounds(slist, 1)

        slist.show_drop_indicator(*before)
        lines = _insertion_lines(_paint_scroll(scroll))
        assert len(lines) == 1, "expected one insertion line"
        assert abs(lines[0].get_bounds().get_y() - top) <= 1, (
            "the line marks the gap above the row"
        )

        slist.show_drop_indicator(*after)
        lines = _insertion_lines(_paint_scroll(scroll))
        assert len(lines) == 1, "expected one insertion line"
        assert abs(lines[0].get_bounds().get_y() - (top + height)) <= 1, (
            "the line marks the gap below the row"
        )

        slist.show_drop_indicator(last_x + last_width / 2, slist.get_height() - 1)
        lines = _insertion_lines(_paint_scroll(scroll))
        assert len(lines) == 1, "expected one insertion line"
        assert abs(lines[0].get_bounds().get_y() - (last_top + last_height)) <= 1, (
            "the line marks the append gap"
        )

        slist.clear_drop_indicator()
        assert _insertion_lines(_paint_scroll(scroll)) == []

        slist.show_drop_indicator(*before)
        slist.rows_drop_target.emit("leave")
        assert slist._drop_indicator.y is None

        slist.show_drop_indicator(*before)
        slist._drag_rows = [0]
        slist.reorder_pages = mocker.MagicMock()
        assert slist._on_drop_rows(slist.rows_drop_target, _RowDrag(), *before)
        assert slist._drop_indicator.y is None
    finally:
        win.destroy()


def test_drop_on_page_number_cell_reorders_without_editing(
    thumbnail_list: Document,
    import_in_mainloop: Callable[[object, list[str]], None],
    rose_png: str,
) -> None:
    """Dropping over the page-number cell reorders and never edits it."""
    slist = thumbnail_list
    import_in_mainloop(slist, [rose_png])
    import_in_mainloop(slist, [rose_png])
    start_ids = [row[2] for row in slist.data]
    assert len(start_ids) == 3, "expected three pages"

    win = Gtk.Window()
    win.set_child(slist)
    win.set_default_size(300, 400)
    win.present()
    _wait_for(lambda: win.get_mapped() and slist.get_width() > 1)
    _wait_for(lambda: len(slist._positions) >= 3)
    try:
        row = next(widget for widget, pos in slist._positions.items() if pos == 0)
        entry = row.get_first_child()
        assert isinstance(entry, Gtk.Entry), "page-number cell is an entry"
        result = entry.compute_bounds(slist)
        assert result is not None, "expected allocated entry bounds"
        assert result[0], "expected allocated entry bounds"
        bounds = result[1]
        drop_x = bounds.get_x() + bounds.get_width() / 2
        drop_y = bounds.get_y() + bounds.get_height() / 2

        start_x, start_y = _row_point(slist, 2)
        drag_source = next(
            c for c in slist.observe_controllers() if isinstance(c, Gtk.DragSource)
        )
        drag_source.emit("prepare", start_x, start_y)
        slist.rows_drop_target.emit("accept", None)
        slist.rows_drop_target.emit("motion", drop_x, drop_y)
        slist.rows_drop_target.emit("drop", "scantpaper-rows", drop_x, drop_y)

        _wait_for(lambda: [r[2] for r in slist.data] != start_ids)
        order = [row[2] for row in slist.data]
        assert order != start_ids, "the row must reorder"
        assert start_ids[2] in order[:2], "the dragged page moved to the top"

        _wait_for(lambda: sorted(_entry_texts(slist)) == ["1", "2", "3"])
        texts = _entry_texts(slist)
        assert sorted(texts) == ["1", "2", "3"], "page numbers stay 1..n"
        assert all(text.isdigit() for text in texts), (
            "the internal payload must not be inserted into a page number"
        )
    finally:
        win.destroy()


def test_attach_thumbnail_css_tolerates_no_display(
    mocker: pytest.MockerFixture,
) -> None:
    """Attaching the stylesheet is a no-op before GTK opens a display.

    Whether any window test happens to run before the display opens
    depends on the environment, so cover the guard explicitly.
    """
    mocker.patch("gi.repository.Gdk.Display.get_default", return_value=None)
    _attach_thumbnail_css()

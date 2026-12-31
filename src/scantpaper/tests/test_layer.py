"""Test the LayerControls widget and LayerEditor controller."""

from __future__ import annotations

import tempfile
from typing import TYPE_CHECKING, cast

import pytest

from scantpaper.basethread import Response, ResponseType
from scantpaper.bboxtree import Bboxtree
from scantpaper.canvas import Bbox, Canvas, Rectangle
from scantpaper.const import EMPTY, POINTS_PER_INCH
from scantpaper.layer import (
    LayerControls,
    LayerEditor,
    focus_text_height,
    guess_textangle,
)
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.page import Page

if TYPE_CHECKING:
    from collections.abc import Callable

    from scantpaper.basethread import Request
    from scantpaper.docthread import DocThread
    from scantpaper.imageview import ImageView

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402


def make_editor(
    mocker: pytest.MockerFixture,
    *,
    page_attr: str = "text_layer",
    features: tuple[str, ...] = (),
) -> tuple[LayerEditor, Page, DocThread, ImageView]:
    """Build a LayerEditor with mocked collaborators.

    Returns (editor, page, thread, view).
    """
    view = cast("ImageView", mocker.Mock())
    page = cast("Page", mocker.MagicMock())
    page.text_layer = "existing"
    page.annotations = "existing"
    page.get_size.return_value = (100, 100)
    thread = cast("DocThread", mocker.Mock())
    get_page = mocker.Mock(return_value=page)
    editor = LayerEditor(
        page_attr=page_attr,
        view=view,
        thread=thread,
        get_page=get_page,
        features=features,
    )
    return editor, page, thread, view


# ---------------------------------------------------------------------------
# LayerControls widget
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_layer_controls_text_features_present() -> None:
    """The text-layer bar has sort, navigation, and copy controls."""
    controls = LayerControls(sort=True, nav=True, copy=True)
    tooltips = {
        child.get_tooltip_text()
        for child in list(controls.observe_children())
        if child.get_tooltip_text() is not None
    }
    assert "Select sort method for OCR boxes" in tooltips
    assert "Go to least confident text" in tooltips
    assert "Go to most confident text" in tooltips
    assert "Duplicate text" in tooltips
    assert "Accept corrections" in tooltips
    assert "Add text" in tooltips
    assert "Delete text" in tooltips


@pytest.mark.integration
def test_layer_controls_text_view_releases_tab() -> None:
    """The text-layer editor lets Tab move focus out of the text view."""
    controls = LayerControls()
    assert not controls.textview.get_accepts_tab()


@pytest.mark.integration
def test_layer_controls_annotation_bar_has_no_sort_nav_copy() -> None:
    """The annotation bar must not expose sort, navigation, or copy controls."""
    controls = LayerControls()
    tooltips = {
        child.get_tooltip_text()
        for child in list(controls.observe_children())
        if child.get_tooltip_text() is not None
    }
    assert "Select sort method for OCR boxes" not in tooltips
    assert "Go to least confident text" not in tooltips
    assert "Duplicate text" not in tooltips
    assert "Accept corrections" in tooltips
    assert "Add text" in tooltips
    assert "Delete text" in tooltips


@pytest.mark.integration
def test_layer_controls_sort_signal() -> None:
    """Changing the sort combo emits sort-changed with the method name."""
    controls = LayerControls(sort=True)
    received: list[str] = []
    controls.connect("sort-changed", lambda _w, value: received.append(value))

    sort_combo = None
    for child in list(controls.observe_children()):
        if child.get_tooltip_text() == "Select sort method for OCR boxes":
            sort_combo = child
            break
    assert sort_combo is not None

    sort_combo.set_active(1)
    assert received[-1] == "position"
    sort_combo.set_active(0)
    assert received[-1] == "confidence"


@pytest.mark.integration
def test_layer_controls_get_sort_method() -> None:
    """get_sort_method() reports the currently selected sort method."""
    controls = LayerControls(sort=True)
    assert controls.get_sort_method() == "confidence"

    controls.sort_cmbx.set_active(1)
    assert controls.get_sort_method() == "position"

    controls.sort_cmbx.set_active(0)
    assert controls.get_sort_method() == "confidence"


@pytest.mark.integration
def test_layer_controls_get_sort_method_defaults_when_no_sort() -> None:
    """get_sort_method() on an annotation bar returns the confidence default."""
    controls = LayerControls()
    assert controls.get_sort_method() == "confidence"


@pytest.mark.integration
def test_layer_controls_cancel_button_hides() -> None:
    """The cancel button hides the control bar."""
    controls = LayerControls()
    controls.set_visible(True)
    cancel = None
    for child in list(controls.observe_children()):
        if child.get_tooltip_text() == "Cancel corrections":
            cancel = child
            break
    assert cancel is not None
    cancel.emit("clicked")
    assert not controls.get_visible()


@pytest.mark.integration
def test_layer_controls_set_add_enabled_switches_tooltip() -> None:
    """set_add_enabled() toggles sensitivity and explains the disabled state."""
    controls = LayerControls()
    controls.set_add_enabled(enabled=True)
    assert controls.add_button.get_sensitive()
    assert controls.add_button.get_tooltip_text() == "Add text"

    controls.set_add_enabled(enabled=False)
    assert not controls.add_button.get_sensitive()
    assert "rectangle" in controls.add_button.get_tooltip_text()


# ---------------------------------------------------------------------------
# LayerEditor - Add button gating
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_add_button_ghosted_without_selection(mocker: pytest.MockerFixture) -> None:
    """The Add control is disabled when there is no selection."""
    editor, _page, _thread, view = make_editor(mocker)
    view.get_selection.return_value = None
    editor._update_add_state()
    assert not editor.controls.add_button.get_sensitive()


@pytest.mark.integration
def test_add_button_enabled_with_selection(mocker: pytest.MockerFixture) -> None:
    """The Add control is enabled once a selection exists."""
    editor, _page, _thread, view = make_editor(mocker)
    view.get_selection.return_value = Gdk.Rectangle()
    editor._update_add_state()
    assert editor.controls.add_button.get_sensitive()


@pytest.mark.integration
def test_add_button_tooltip_explains_disabled(mocker: pytest.MockerFixture) -> None:
    """The disabled Add control tells the user a rectangle is required."""
    editor, _page, _thread, view = make_editor(mocker)
    view.get_selection.return_value = None
    editor._update_add_state()
    assert "rectangle" in editor.controls.add_button.get_tooltip_text()


@pytest.mark.integration
def test_selection_drawn_commits_to_view(mocker: pytest.MockerFixture) -> None:
    """A rectangle drawn in the layer pane becomes the shared selection."""
    editor, _page, _thread, view = make_editor(mocker)
    rect = Gdk.Rectangle()
    rect.x, rect.y, rect.width, rect.height = 1, 2, 3, 4
    editor._on_selection_drawn(editor.canvas, rect)
    view.set_selection.assert_called_once_with(rect)


# ---------------------------------------------------------------------------
# LayerEditor - edit
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_edit_sets_focus(mocker: pytest.MockerFixture) -> None:
    """edit() focuses the canvas and control bar on the given word bbox."""
    editor, _page, _thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=31)
    bbox = Bbox(
        text="word",
        bbox=_rect(10, 10, 40, 20),
        type="word",
        parent=line,
    )

    editor.edit(bbox)

    assert editor._current_bbox is bbox
    editor.controls.textbuffer.set_text.assert_called_with("word")
    assert editor.controls.set_visible.call_args.args == (True,)
    editor.controls.textview.grab_focus.assert_called_once_with()
    editor.controls.textbuffer.select_range.assert_called_once_with(
        editor.controls.textbuffer.get_start_iter.return_value,
        editor.controls.textbuffer.get_end_iter.return_value,
    )
    view.set_selection.assert_called_with(bbox.bbox)
    view.setzoom_is_fit.assert_called_with(zoom_to_fit=False)
    view.focus_on_box.assert_called_once_with(bbox.bbox, 31, 1.0)
    view.zoom_to_selection.assert_not_called()
    editor.canvas.set_index_by_bbox.assert_called_with(bbox)


@pytest.mark.integration
def test_edit_annotation_focuses_and_selects(mocker: pytest.MockerFixture) -> None:
    """The annotation editor focuses and selects its note text too."""
    editor, _page, _thread, _view = make_editor(mocker, page_attr="annotations")
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=31)
    bbox = Bbox(
        text="note",
        bbox=_rect(10, 10, 40, 20),
        type="word",
        parent=line,
    )

    editor.edit(bbox)

    editor.controls.textview.grab_focus.assert_called_once_with()
    editor.controls.textbuffer.select_range.assert_called_once_with(
        editor.controls.textbuffer.get_start_iter.return_value,
        editor.controls.textbuffer.get_end_iter.return_value,
    )


@pytest.mark.integration
def test_edit_selects_the_whole_text(mocker: pytest.MockerFixture) -> None:
    """Selecting the slice text lets typing replace it."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=31)
    bbox = Bbox(
        text="helo",
        bbox=_rect(10, 10, 40, 20),
        type="word",
        parent=line,
    )

    editor.edit(bbox)

    start, end = editor.controls.textbuffer.get_selection_bounds()
    assert start.get_offset() == 0
    assert end.get_offset() == len("helo")


@pytest.mark.integration
def test_navigation_uses_the_focus_zoom(mocker: pytest.MockerFixture) -> None:
    """Confidence navigation focuses the next slice with the focus zoom."""
    editor, _page, _thread, view = make_editor(mocker, features=("nav",))
    editor.canvas = mocker.Mock()
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=31)
    bbox = Bbox(
        text="word",
        bbox=_rect(10, 10, 40, 20),
        type="word",
        parent=line,
    )
    editor.canvas.get_next_bbox.return_value = bbox
    grab_focus = mocker.patch.object(editor.controls.textview, "grab_focus")

    editor.controls.emit("go-to-next")

    grab_focus.assert_called_once_with()
    start, end = editor.controls.textbuffer.get_selection_bounds()
    assert start.get_offset() == 0
    assert end.get_offset() == len(bbox.text)
    view.focus_on_box.assert_called_once_with(bbox.bbox, 31, 1.0)


def _rect(x: int, y: int, width: int, height: int) -> Rectangle:
    """Build a rectangle for text-height tests."""
    return Rectangle(x=x, y=y, width=width, height=height)


@pytest.mark.integration
def test_editors_expose_the_focus_zoom_control(
    mocker: pytest.MockerFixture,
) -> None:
    """Both the text and annotation editors offer the focus-level control."""
    for page_attr in ("text_layer", "annotations"):
        editor, _page, _thread, _view = make_editor(mocker, page_attr=page_attr)
        assert editor.controls.focus_zoom_button is not None


@pytest.mark.integration
def test_editor_honours_the_shared_focus_zoom(mocker: pytest.MockerFixture) -> None:
    """Wiring the shared accessors seeds the bar and forwards user changes."""
    editor, _page, _thread, _view = make_editor(mocker)
    received: list[float] = []

    editor.set_focus_zoom_handlers(lambda: 1.25, received.append)

    assert editor.controls.get_focus_zoom() == 1.25, "the bar shows the stored level"
    assert editor._get_focus_zoom() == 1.25, "the editor reads the stored level"

    editor.controls.focus_zoom_scale.set_value(60)

    assert received == [0.6], "a user change reaches the shared setter"


@pytest.mark.integration
def test_focus_zoom_change_reapplies_to_the_current_slice(
    mocker: pytest.MockerFixture,
) -> None:
    """Changing the level re-zooms without repeating the focus work."""
    editor, _page, _thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=31)
    bbox = Bbox(
        text="word",
        bbox=_rect(10, 10, 40, 20),
        type="word",
        parent=line,
    )
    editor.edit(bbox)
    view.focus_on_box.reset_mock()
    editor.canvas.set_index_by_bbox.reset_mock()

    editor.controls.focus_zoom_scale.set_value(50)

    view.focus_on_box.assert_called_once_with(bbox.bbox, 31, 0.5)
    editor.canvas.set_index_by_bbox.assert_not_called()


@pytest.mark.integration
def test_focus_zoom_change_without_a_slice_is_inert(
    mocker: pytest.MockerFixture,
) -> None:
    """With no focused slice a level change does not zoom the view."""
    editor, _page, _thread, view = make_editor(mocker)
    view.focus_on_box.reset_mock()

    editor.controls.focus_zoom_scale.set_value(50)

    view.focus_on_box.assert_not_called()


def test_focus_text_height_prefers_the_line_font_size() -> None:
    """The containing line's font size wins over its box height."""
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=31)
    word = Bbox(type="word", bbox=_rect(10, 10, 20, 20), parent=line)

    assert focus_text_height(word) == 31


def test_focus_text_height_uses_the_line_box_across_quarter_turns() -> None:
    """Quarter turns use the perpendicular extent of the line box."""
    for angle, expected in ((0, 40), (180, 40), (90, 200), (270, 200)):
        line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), textangle=angle)
        word = Bbox(type="word", bbox=_rect(10, 10, 20, 20), parent=line)

        assert focus_text_height(word) == expected


def test_focus_text_height_falls_back_to_the_slice_without_a_line() -> None:
    """A slice with no line ancestor uses its own font size, then height."""
    with_font = Bbox(type="word", bbox=_rect(0, 0, 40, 30), x_size=22)
    without_font = Bbox(type="word", bbox=_rect(0, 0, 40, 30))

    assert focus_text_height(with_font) == 22
    assert focus_text_height(without_font) == 30


def test_focus_text_height_ignores_a_non_positive_line_font_size() -> None:
    """A zero font size on the line falls back to the line box."""
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), x_size=0)
    word = Bbox(type="word", bbox=_rect(10, 10, 20, 20), parent=line)

    assert focus_text_height(word) == 40


@pytest.mark.integration
def test_focus_text_height_uses_the_canvas_accumulated_angle() -> None:
    """A box attached to a canvas uses the canvas's inherited angle."""
    canvas = Canvas()
    line = Bbox(
        type="line",
        bbox=_rect(0, 0, 200, 40),
        textangle=90,
        canvas=canvas,
    )
    word = Bbox(
        type="word",
        bbox=_rect(10, 10, 20, 20),
        parent=line,
        canvas=canvas,
    )

    assert focus_text_height(word) == 200


def test_focus_text_height_uses_the_smaller_extent_for_other_angles() -> None:
    """A non-quarter turn falls back to the smaller line dimension."""
    line = Bbox(type="line", bbox=_rect(0, 0, 200, 40), textangle=45)
    word = Bbox(type="word", bbox=_rect(10, 10, 20, 20), parent=line)

    assert focus_text_height(word) == 40


def test_focus_text_height_falls_back_past_a_degenerate_line() -> None:
    """A zero-sized line box falls through to the slice's own height."""
    line = Bbox(type="line", bbox=_rect(0, 0, 0, 0))
    word = Bbox(type="word", bbox=_rect(0, 0, 40, 30), parent=line)

    assert focus_text_height(word) == 30


@pytest.mark.integration
def test_ok_and_delete_with_nothing_focused_are_inert(
    mocker: pytest.MockerFixture,
) -> None:
    """Accepting or deleting with no focused slice changes nothing."""
    editor, page, thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor._current_bbox = None

    editor.ok(None)
    editor.delete(None)

    editor.canvas.update_word.assert_not_called()
    editor.canvas.delete_word.assert_not_called()
    page.import_hocr.assert_not_called()
    thread.set_text.assert_not_called()


@pytest.mark.integration
def test_edit_none_clears_control(mocker: pytest.MockerFixture) -> None:
    """edit(None) empties the control and focuses nothing."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.edit(None)
    assert editor._current_bbox is None
    editor.controls.textbuffer.set_text.assert_called_once_with(EMPTY)
    editor.controls.textview.grab_focus.assert_not_called()
    editor.controls.textbuffer.select_range.assert_not_called()
    editor.canvas.set_index_by_bbox.assert_not_called()


@pytest.mark.integration
def test_edit_ignores_non_slice(mocker: pytest.MockerFixture) -> None:
    """A container bbox neither takes focus nor touches the indexes."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    previous = Bbox(text="word", bbox="rect", type="word")
    editor._current_bbox = previous

    editor.edit(Bbox(text="", bbox="line-rect", type="line"))

    assert editor._current_bbox is previous
    editor.controls.textbuffer.set_text.assert_not_called()
    editor.controls.set_visible.assert_not_called()
    editor.canvas.set_index_by_bbox.assert_not_called()


# ---------------------------------------------------------------------------
# LayerEditor - rotate
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_rotate_clockwise_updates_textangle_and_commits(
    mocker: pytest.MockerFixture,
) -> None:
    """rotate_clockwise() turns the focused slice's text and persists."""
    editor, page, thread, _view = make_editor(mocker, features=("rotate",))
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    bbox = mocker.Mock()
    bbox.textangle = 0
    editor._current_bbox = bbox

    editor.rotate_clockwise(None)

    # Cairo rotates clockwise for positive angles, and the draw formula negates
    # the stored angle, so clockwise stores 270 (i.e. -90).
    assert bbox.textangle == 270
    editor.canvas.queue_draw.assert_called_once()
    page.import_hocr.assert_called_with(editor.canvas.hocr())
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


@pytest.mark.integration
def test_rotate_clockwise_draws_glyphs_clockwise(
    mocker: pytest.MockerFixture,
) -> None:
    """Clockwise makes the drawn angle increase; anticlockwise makes it decrease."""
    editor, _page, _thread, _view = make_editor(mocker, features=("rotate",))
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    bbox = mocker.Mock()
    bbox.textangle = 0
    bbox.transformation = [0, 0, 0]
    editor._current_bbox = bbox

    def drawn_angle() -> int:
        angle = cast("int", bbox.textangle)
        rotation = cast("int", bbox.transformation[0])
        return (-(angle + rotation)) % 360

    assert drawn_angle() == 0
    editor.rotate_clockwise(None)
    assert drawn_angle() == 90, "clockwise turns the drawn glyphs by +90"
    editor.rotate_anticlockwise(None)
    assert drawn_angle() == 0


@pytest.mark.integration
def test_rotate_anticlockwise_updates_textangle(mocker: pytest.MockerFixture) -> None:
    """rotate_anticlockwise() turns the focused slice's text to 90 degrees."""
    editor, page, thread, _view = make_editor(mocker, features=("rotate",))
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    bbox = mocker.Mock()
    bbox.textangle = 0
    editor._current_bbox = bbox

    editor.rotate_anticlockwise(None)

    # Anticlockwise is the negation of the clockwise sign above.
    assert bbox.textangle == 90
    page.import_hocr.assert_called_with(editor.canvas.hocr())
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


@pytest.mark.integration
def test_rotate_wraps_past_360(mocker: pytest.MockerFixture) -> None:
    """Repeated clockwise rotations wrap at 360 degrees."""
    editor, _page, _thread, _view = make_editor(mocker, features=("rotate",))
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    bbox = mocker.Mock()
    bbox.textangle = 90
    editor._current_bbox = bbox

    editor.rotate_clockwise(None)

    assert bbox.textangle == 0


@pytest.mark.integration
def test_rotate_with_no_focus_is_inert(mocker: pytest.MockerFixture) -> None:
    """Rotating with no focused slice changes nothing."""
    editor, page, thread, _view = make_editor(mocker, features=("rotate",))
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor._current_bbox = None

    editor.rotate_clockwise(None)
    editor.rotate_anticlockwise(None)

    editor.canvas.queue_draw.assert_not_called()
    page.import_hocr.assert_not_called()
    thread.set_text.assert_not_called()


@pytest.mark.integration
def test_rotate_controls_disabled_without_focus(mocker: pytest.MockerFixture) -> None:
    """The rotate controls are enabled only while a slice is focused."""
    editor, _page, _thread, _view = make_editor(mocker, features=("rotate",))
    editor.controls = mocker.Mock()
    editor._current_bbox = mocker.Mock()
    editor._update_rotate_state()
    editor.controls.set_rotate_enabled.assert_called_with(enabled=True)

    editor._current_bbox = None
    editor._update_rotate_state()
    editor.controls.set_rotate_enabled.assert_called_with(enabled=False)


@pytest.mark.integration
def test_add_inherits_focused_rotation(mocker: pytest.MockerFixture) -> None:
    """A slice added while a rotated slice is focused inherits that rotation."""
    editor, page, thread, view = make_editor(mocker, features=("rotate",))
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "new"
    view.get_selection.return_value = mocker.Mock(x=0, y=0, width=10, height=10)
    new_bbox = mocker.Mock()
    editor.canvas.add_box.return_value = new_bbox
    parent = mocker.Mock()
    editor.canvas.get_bbox_at.return_value = parent
    focused = mocker.Mock()
    focused.textangle = 90
    editor.canvas.accumulated_textangle.side_effect = lambda b: (
        90 if b is focused else 0
    )
    editor._current_bbox = focused

    editor.add(None)

    editor.canvas.add_box.assert_called_with(
        text="new",
        bbox=view.get_selection.return_value,
        textangle=90,
        parent=parent,
    )
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


# ---------------------------------------------------------------------------
# LayerEditor - ok / copy / delete
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_ok_commits_and_advances(mocker: pytest.MockerFixture) -> None:
    """ok() updates the box, persists, and advances focus to the next slice."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "corrected"
    view.get_selection.return_value = "sel"
    bbox = mocker.Mock()
    bbox.text = "old"
    successor = mocker.Mock()
    successor.text = "next"
    editor.canvas.get_next_bbox.return_value = successor
    editor._current_bbox = bbox

    editor.ok(None)

    editor.canvas.update_word.assert_called_once_with(bbox, "corrected", "sel")
    editor.canvas.get_next_bbox.assert_called_once_with()
    page.import_hocr.assert_called_with(editor.canvas.hocr())
    thread.set_text.assert_called_once_with(page.id, page.text_layer)
    assert editor._current_bbox is successor
    editor.controls.textbuffer.set_text.assert_called_with("next")
    editor.controls.textview.grab_focus.assert_called_once_with()
    view.focus_on_box.assert_called_once()


@pytest.mark.integration
def test_copy_duplicates_box(mocker: pytest.MockerFixture) -> None:
    """copy() adds a box and commits."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "dup"
    selection = mocker.Mock(x=0, y=0, width=10, height=10)
    view.get_selection.return_value = selection
    new_bbox = mocker.Mock()
    editor.canvas.add_box.return_value = new_bbox
    parent = editor.canvas.get_bbox_at.return_value
    editor.canvas.accumulated_textangle.return_value = 0
    editor.canvas.measure_text.return_value = (100, 20)

    editor.copy(None)

    editor.canvas.add_box.assert_called_with(
        text="dup", bbox=selection, textangle=0, parent=parent
    )
    page.import_hocr.assert_called_with(editor.canvas.hocr())
    thread.set_text.assert_called_once_with(page.id, page.text_layer)
    assert editor._current_bbox is new_bbox
    editor.controls.textview.grab_focus.assert_called_once_with()
    view.focus_on_box.assert_called_once()


@pytest.mark.integration
def test_delete_removes_box(mocker: pytest.MockerFixture) -> None:
    """delete() removes the current box and commits."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    current = mocker.Mock()
    editor.canvas.get_current_bbox.return_value = current
    bbox = mocker.Mock()
    editor._current_bbox = bbox

    editor.delete(None)

    editor.canvas.delete_word.assert_called_once_with(bbox)
    page.import_hocr.assert_called_with(editor.canvas.hocr())
    thread.set_text.assert_called_once_with(page.id, page.text_layer)
    editor.controls.textbuffer.set_text.assert_called()
    view.focus_on_box.assert_called_once()


# ---------------------------------------------------------------------------
# LayerEditor - add
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_add_existing_layer(mocker: pytest.MockerFixture) -> None:
    """add() with an existing layer adds a box, imports, and persists."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "newword"
    selection = mocker.Mock(x=0, y=0, width=10, height=10)
    view.get_selection.return_value = selection
    new_bbox = mocker.Mock()
    editor.canvas.add_box.return_value = new_bbox
    parent = mocker.Mock()
    editor.canvas.get_bbox_at.return_value = parent
    editor.canvas.accumulated_textangle.return_value = 0
    editor.canvas.measure_text.return_value = (100, 20)

    editor.add(None)

    editor.canvas.add_box.assert_called_with(
        text="newword", bbox=selection, textangle=0, parent=parent
    )
    page.import_hocr.assert_called_with(editor.canvas.hocr())
    thread.set_text.assert_called_once_with(page.id, page.text_layer)
    assert editor._current_bbox is new_bbox
    editor.controls.textview.grab_focus.assert_called_once_with()
    view.focus_on_box.assert_called_once()


@pytest.mark.integration
def test_add_default_text_when_empty(mocker: pytest.MockerFixture) -> None:
    """add() falls back to the default text when the buffer is empty."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = EMPTY
    selection = mocker.Mock(x=0, y=0, width=10, height=10)
    view.get_selection.return_value = selection
    parent = mocker.Mock()
    editor.canvas.get_bbox_at.return_value = parent
    editor.canvas.accumulated_textangle.return_value = 0
    editor.canvas.measure_text.return_value = (100, 20)

    editor.add(None)

    editor.canvas.add_box.assert_called_with(
        text="my-new-word", bbox=selection, textangle=0, parent=parent
    )
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


@pytest.mark.integration
def test_add_creates_new_layer(mocker: pytest.MockerFixture) -> None:
    """add() with no existing layer seeds the layer and creates the canvas."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "seed"
    view.get_selection.return_value = mocker.Mock(x=0, y=0, width=10, height=10)
    view.get_offset.return_value = mocker.Mock(x=1, y=2)
    editor.canvas.measure_text.return_value = (100, 20)

    del page.text_layer

    editor.add(None)

    assert page.text_layer is not None
    assert "seed" in stored_layer(page, editor)
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


@pytest.mark.integration
def test_new_layer_json_none_selection(mocker: pytest.MockerFixture) -> None:
    """_new_layer_json() bails out when the page or selection is missing."""
    editor, _page, _thread, _view = make_editor(mocker)
    assert editor._new_layer_json(None, "text") == ""


@pytest.mark.integration
def test_first_selection_drawn_in_layer_pane_without_layer(
    mocker: pytest.MockerFixture,
) -> None:
    """A page with no text layer can draw its first selection and add a slice.

    Regression: the canvas learned the page extent only from parsed layer
    content, so before any OCR its first drag was refused and the Add
    control stayed disabled. Page load now seeds the extent, even with no
    layer to parse it from.
    """
    mocker.patch("gi.repository.Gdk.Display.get_default")
    editor, page, thread, view = make_editor(mocker)
    page.text_layer = None

    shared: dict[str, Gdk.Rectangle] = {}

    def set_selection(rect: Gdk.Rectangle) -> None:
        # The rectangle is only valid while the signal is being emitted, so
        # keep a Python-owned copy rather than a reference to the boxed object.
        copy = Gdk.Rectangle()
        copy.x, copy.y = rect.x, rect.y
        copy.width, copy.height = rect.width, rect.height
        shared["selection"] = copy
        editor._update_add_state()

    view.get_selection.side_effect = lambda: shared.get("selection")
    view.set_selection.side_effect = set_selection
    view.get_offset.return_value = None

    editor.set_extent(100, 100, None)
    editor.canvas._zoom = 1.0
    editor.canvas._offset = Gdk.Rectangle()
    editor.canvas._offset.x = 0
    editor.canvas._offset.y = 0
    editor._update_add_state()
    assert not editor.controls.add_button.get_sensitive()

    gesture = mocker.Mock()
    gesture.get_current_button.return_value = 1
    editor.canvas._button_pressed(gesture, 1, 10, 10)
    editor.canvas._motion(None, 40, 30)
    editor.canvas._button_released(gesture, 1, 40, 30)

    selection = shared["selection"]
    assert (selection.x, selection.y, selection.width, selection.height) == (
        10,
        10,
        30,
        20,
    )
    assert editor.controls.add_button.get_sensitive()

    editor.add(None)

    assert page.text_layer is not None
    assert '"type":"page"' in page.text_layer
    assert "my-new-word" in page.text_layer
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


@pytest.mark.integration
def test_add_new_layer_runs_create_callback(mocker: pytest.MockerFixture) -> None:
    """add()'s new-layer path runs the create finished callback."""
    editor, page, thread, view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.canvas.get_first_bbox.return_value = "first"
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "seed"
    view.get_selection.return_value = mocker.Mock(x=0, y=0, width=10, height=10)
    view.get_offset.return_value = mocker.Mock(x=1, y=2)
    editor.canvas.measure_text.return_value = (100, 20)
    del page.text_layer
    edit = mocker.patch.object(editor, "edit")

    captured: dict[str, object] = {}

    def fake_parse(_json_string: str, finished_callback: object | None = None) -> None:
        captured["cb"] = finished_callback

    thread.parse_bboxtree.side_effect = fake_parse

    editor.add(None)

    # Populate the canvas through the async parse callback.
    on_parsed = captured["cb"]
    assert callable(on_parsed)
    on_parsed(mocker.Mock(info={"bboxes": [], "sorted_word_indices": []}))
    # The finished callback is wired through canvas.set_text.
    editor.canvas.set_text.call_args.kwargs["finished_callback"](None)
    edit.assert_called_with("first")
    thread.set_text.assert_called_once_with(page.id, page.text_layer)


# ---------------------------------------------------------------------------
# LayerEditor - annotation bug fixes
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_annotation_add_guards_on_annotations_attr(
    mocker: pytest.MockerFixture,
) -> None:
    """The annotation add path guards on 'annotations', not 'text_layer'."""
    editor, page, thread, view = make_editor(mocker, page_attr="annotations")
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "note"
    view.get_selection.return_value = mocker.Mock(x=0, y=0, width=10, height=10)

    del page.annotations  # page HAS text_layer but NOT annotations

    editor.canvas.measure_text.return_value = (100, 20)
    editor.add(None)

    # The new-layer branch was taken (it would not be if the old bug that
    # checked 'text_layer' were still present, since text_layer exists here).
    assert page.annotations is not None
    assert "note" in page.annotations
    thread.set_annotations.assert_called_once_with(page.id, page.annotations)


@pytest.mark.integration
def test_annotation_add_existing_layer_uses_import_annotations(
    mocker: pytest.MockerFixture,
) -> None:
    """add() on an existing annotation layer imports via import_annotations."""
    editor, page, thread, view = make_editor(mocker, page_attr="annotations")
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.controls.textbuffer.get_text.return_value = "note"
    view.get_selection.return_value = mocker.Mock(x=0, y=0, width=10, height=10)
    editor.canvas.add_box.return_value = mocker.Mock()
    editor.canvas.accumulated_textangle.return_value = 0
    editor.canvas.measure_text.return_value = (100, 20)

    editor.add(None)

    page.import_annotations.assert_called_with(editor.canvas.hocr())
    thread.set_annotations.assert_called_once_with(page.id, page.annotations)


@pytest.mark.integration
def test_annotation_delete_uses_own_canvas_and_importer(
    mocker: pytest.MockerFixture,
) -> None:
    """Annotation delete writes annotations via its own canvas and importer."""
    editor, page, thread, _view = make_editor(mocker, page_attr="annotations")
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor.canvas.get_current_bbox.return_value = mocker.Mock()
    bbox = mocker.Mock()
    editor._current_bbox = bbox

    editor.delete(None)

    editor.canvas.delete_word.assert_called_once_with(bbox)
    page.import_annotations.assert_called_with(editor.canvas.hocr())
    thread.set_annotations.assert_called_once_with(page.id, page.annotations)
    # The old bug used the *text* canvas/importer.
    assert not hasattr(editor, "t_canvas")


# ---------------------------------------------------------------------------
# LayerEditor - create / set_active / sort
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_create_with_layer(mocker: pytest.MockerFixture) -> None:
    """create() parses the layer and populates the canvas."""
    editor, page, thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    offset = mocker.Mock(x=10, y=20)
    page.text_layer = "some json"

    captured: dict[str, object] = {}

    def fake_parse(json_string: str, finished_callback: object | None = None) -> None:
        captured["json"] = json_string
        captured["cb"] = finished_callback

    thread.parse_bboxtree.side_effect = fake_parse

    editor.create(page, offset)

    assert captured["json"] == "some json"
    result = mocker.Mock()
    result.info = {"bboxes": [{"bbox": [0, 0, 1, 1]}], "sorted_word_indices": [0]}
    captured_cb = captured["cb"]
    assert callable(captured_cb)
    captured_cb(result)
    editor.canvas.set_text.assert_called()
    editor.canvas.set_offset.assert_called_with(10, 20)
    assert editor.canvas.set_visible.call_args.args == (True,)


@pytest.mark.integration
def test_create_without_layer(mocker: pytest.MockerFixture) -> None:
    """create() with an empty layer clears the canvas and runs the callback."""
    editor, page, thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    page.text_layer = None
    finished = mocker.Mock()

    editor.create(page, mocker.Mock(x=0, y=0), finished_callback=finished)

    thread.parse_bboxtree.assert_not_called()
    editor.canvas.clear_text.assert_called_once()
    finished.assert_called_once()


@pytest.mark.integration
def test_create_clears_stale_focus_before_rebuild(
    mocker: pytest.MockerFixture,
) -> None:
    """create() drops focus on the previous tree's slice before rebuilding."""
    editor, page, thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor._current_bbox = mocker.Mock()
    page.text_layer = "some json"
    thread.parse_bboxtree.side_effect = lambda _json_string, **_kwargs: None

    editor.create(page, mocker.Mock(x=0, y=0))

    assert editor._current_bbox is None, "rebuild clears the stale focused slice"
    editor.controls.textbuffer.set_text.assert_called_once_with(EMPTY)
    editor.controls.textview.grab_focus.assert_not_called()
    editor.controls.textbuffer.select_range.assert_not_called()


@pytest.mark.integration
def test_clear_resets_focus_and_empties(mocker: pytest.MockerFixture) -> None:
    """clear() forgets the focused slice and empties the control and canvas."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor._current_bbox = mocker.Mock()

    editor.clear()

    assert editor._current_bbox is None
    editor.controls.textbuffer.set_text.assert_called_once_with(EMPTY)
    editor.controls.textview.grab_focus.assert_not_called()
    editor.controls.textbuffer.select_range.assert_not_called()
    editor.canvas.clear_text.assert_called_once()


@pytest.mark.integration
def test_set_extent_sets_canvas_extent_and_offset(
    mocker: pytest.MockerFixture,
) -> None:
    """set_extent() gives the canvas the page size and the view offset."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    offset = mocker.Mock(x=10, y=20)

    editor.set_extent(100, 200, offset)

    editor.canvas.set_page_extent.assert_called_once_with(100, 200)
    editor.canvas.set_offset.assert_called_once_with(10, 20)


@pytest.mark.integration
def test_set_extent_without_offset_leaves_offset_alone(
    mocker: pytest.MockerFixture,
) -> None:
    """set_extent() with no offset only seeds the extent."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()

    editor.set_extent(100, 200)

    editor.canvas.set_page_extent.assert_called_once_with(100, 200)
    editor.canvas.set_offset.assert_not_called()


@pytest.mark.integration
def test_set_active_toggles_controls(mocker: pytest.MockerFixture) -> None:
    """set_active() shows or hides the control bar."""
    editor, _page, _thread, _view = make_editor(mocker)
    editor.controls = mocker.Mock()
    editor.set_active(active=True)
    editor.controls.set_visible.assert_called_once()
    assert editor.controls.set_visible.call_args.args == (True,)
    editor.controls.set_visible.reset_mock()
    editor.set_active(active=False)
    editor.controls.set_visible.assert_called_once()
    assert editor.controls.set_visible.call_args.args == (False,)


@pytest.mark.integration
def test_hiding_the_bar_closes_the_focus_zoom_popover(
    mocker: pytest.MockerFixture,
) -> None:
    """Hiding the control bar leaves no popover logically open."""
    editor, _page, _thread, _view = make_editor(mocker)
    window = Gtk.Window()
    window.set_child(editor.controls)
    # GTK 4.6 corrupts state if a popover is shown on an unmapped window,
    # segfaulting a later test's main loop.
    window.present()
    editor.controls.set_visible(True)
    button = editor.controls.focus_zoom_button
    assert button is not None
    popover = button.get_popover()
    assert popover is not None
    button.popup()
    assert popover.get_visible(), "the popover starts open"

    editor.set_active(active=False)

    assert not popover.get_visible(), "hiding the bar closes the popover"
    window.destroy()


@pytest.mark.integration
def test_focus_zoom_opens_on_first_activation_after_the_bar_returns(
    mocker: pytest.MockerFixture,
) -> None:
    """Showing the bar again needs only one activation to open the popover."""
    editor, _page, _thread, _view = make_editor(mocker)
    window = Gtk.Window()
    window.set_child(editor.controls)
    # GTK 4.6 corrupts state if a popover is shown on an unmapped window,
    # segfaulting a later test's main loop.
    window.present()
    editor.set_active(active=True)
    button = editor.controls.focus_zoom_button
    assert button is not None
    popover = button.get_popover()
    assert popover is not None
    button.popup()
    editor.set_active(active=False)
    assert not popover.get_visible()

    editor.set_active(active=True)
    button.popup()

    assert popover.get_visible(), "one activation opens the popover again"
    editor.set_active(active=False)
    window.destroy()


@pytest.mark.integration
def test_sort_method(mocker: pytest.MockerFixture) -> None:
    """_sort() sorts the canvas by the requested method."""
    editor, _page, _thread, _view = make_editor(mocker, features=("sort",))
    editor.canvas = mocker.Mock()
    editor._sort(None, "confidence")
    editor.canvas.sort_by_confidence.assert_called_once()
    editor._sort(None, "position")
    editor.canvas.sort_by_position.assert_called_once()


@pytest.mark.integration
def test_editor_applies_initial_sort_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """Constructing a sort-enabled editor applies the default confidence sort.

    The combo is initialised to confidence before the editor's handlers are
    wired, so the editor must replay that selection onto the canvas; otherwise
    navigation stays on the canvas's default position index.
    """
    canvas = Canvas()
    sort_spy = mocker.spy(canvas, "sort_by_confidence")
    mocker.patch("scantpaper.layer.Canvas", return_value=canvas)
    editor, _page, _thread, _view = make_editor(mocker, features=("sort",))
    sort_spy.assert_called_once()
    assert editor.canvas._current_index == "confidence"


@pytest.mark.integration
def test_commit_no_page_is_noop(mocker: pytest.MockerFixture) -> None:
    """_commit() does nothing when there is no current page."""
    editor, _page, thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor._get_page.return_value = None
    editor._commit()
    thread.set_text.assert_not_called()


@pytest.mark.integration
def test_add_no_page_is_noop(mocker: pytest.MockerFixture) -> None:
    """add() does nothing when there is no current page."""
    editor, _page, thread, _view = make_editor(mocker)
    editor.canvas = mocker.Mock()
    editor.controls = mocker.Mock()
    editor._get_page.return_value = None
    editor.add(None)
    thread.set_text.assert_not_called()
    editor.canvas.add_box.assert_not_called()


# ---------------------------------------------------------------------------
# Integration: a real LayerEditor driving a real Canvas
# ---------------------------------------------------------------------------

THREE_WORD_HOCR = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <title></title>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='tesseract 4.1.1' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocrx_word'/>
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 500 100'>
   <div class='ocr_carea' id='block_1_1' title="bbox 0 0 500 100">
    <p class='ocr_par'>
     <span class='ocr_line' id='line_1_1' title="bbox 0 0 500 100">
      <span class='ocr_word' id='word_1_1' title="bbox 0 0 100 100">
       <span class='xocr_word' id='xword_1_1' title="x_wconf 10">ALPHA</span>
      </span>
      <span class='ocr_word' id='word_1_2' title="bbox 100 0 200 100">
       <span class='xocr_word' id='xword_1_2' title="x_wconf 20">BRAVO</span>
      </span>
      <span class='ocr_word' id='word_1_3' title="bbox 200 0 300 100">
       <span class='xocr_word' id='xword_1_3' title="x_wconf 30">CHARLIE</span>
      </span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""

ROTATED_LINE_HOCR = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <title></title>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='tesseract 4.1.1' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocrx_word'/>
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 500 100'>
   <div class='ocr_carea' id='block_1_1' title="bbox 0 0 500 100">
    <span class='ocr_line' id='line_1_1' title="bbox 0 0 500 100; textangle 90">
     <span class='ocr_word' id='word_1_1' title="bbox 0 0 100 100">
      <span class='xocr_word' id='xword_1_1' title="x_wconf 10">ALPHA</span>
     </span>
     <span class='ocr_word' id='word_1_2' title="bbox 100 0 200 100">
      <span class='xocr_word' id='xword_1_2' title="x_wconf 20">BRAVO</span>
     </span>
    </span>
   </div>
  </div>
 </body>
</html>
"""


def _drawn_angle(bbox: Bbox) -> int:
    """Return the angle a slice's glyphs are drawn at, as the canvas computes it."""
    return (-(bbox.textangle + bbox.transformation[0])) % 360


def make_real_editor(
    mocker: pytest.MockerFixture,
    page: Page,
    *,
    page_attr: str = "text_layer",
    features: tuple[str, ...] = (),
) -> LayerEditor:
    """Build a LayerEditor with a real Canvas and a page-backed thread."""
    thread = cast("DocThread", mocker.Mock())

    def parse_bboxtree(json_string: str, finished_callback: object = None) -> None:
        """Parse synchronously and hand the real bboxes to the canvas."""
        tree = Bboxtree(json_string)
        bboxes = list(tree.each_bbox())
        indices = [
            i
            for i, box in enumerate(bboxes)
            if box.get("type") == "word" and box.get("text", "")
        ]
        cast("Callable[..., object]", finished_callback)(
            Response(
                type=ResponseType.FINISHED,
                request=cast("Request", cast("object", None)),
                info={"bboxes": bboxes, "sorted_word_indices": indices},
                status=None,
                num_completed_jobs=0,
                total_jobs=0,
                pending=None,
            )
        )

    cast("object", thread).parse_bboxtree = parse_bboxtree
    view = cast("ImageView", mocker.Mock())
    selection = Gdk.Rectangle()
    selection.x = 0
    selection.y = 0
    selection.width = 10
    selection.height = 10
    offset = Gdk.Rectangle()
    offset.x = 0
    offset.y = 0
    view.get_selection.return_value = selection
    view.get_offset.return_value = offset
    editor = LayerEditor(
        page_attr=page_attr,
        view=view,
        thread=thread,
        get_page=lambda: page,
        features=features,
    )
    editor.canvas._pixbuf_size = {"width": page.width, "height": page.height}
    return editor


def create_editor(editor: LayerEditor, page: Page) -> None:
    """Populate the editor's canvas, spinning the loop until parsing lands."""
    loop = safe_mainloop()
    editor.create(page, None, finished_callback=loop.quit)
    loop.run()


def stored_layer(page: Page, editor: LayerEditor) -> str:
    """Return the page's serialised layer for the editor's page attribute.

    The layer is Optional because a page starts with no text or annotation layer
    at all; these assertions are all about what the editor has written.
    """
    value = cast("str | None", getattr(page, editor.page_attr))
    assert value is not None
    return value


def settle() -> None:
    """Let an action that seeds a new layer finish parsing.

    add() seeds the layer through create(), which parses on an idle callback,
    so the editor is only populated once the main loop has had a turn.
    safe_mainloop supplies the safety net if that callback never arrives.
    """
    loop = safe_mainloop()
    GLib.idle_add(loop.quit)
    loop.run()


@pytest.mark.integration
def test_editor_delete_persists_hocr_without_word(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Deleting text through the editor persists hOCR without that word."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)

        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        assert editor._current_bbox.text == "ALPHA"

        editor.delete(None)

        assert "ALPHA" not in stored_layer(page, editor)
        assert "BRAVO" in stored_layer(page, editor)
        assert "CHARLIE" in stored_layer(page, editor)


@pytest.mark.integration
def test_container_press_leaves_editor_and_layer_intact(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A press in container whitespace neither focuses nor deletes a container."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_confidence()
        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"

        gesture = mocker.Mock()
        gesture.get_current_button.return_value = 1

        # Inside the line and page boxes, outside every word box.
        editor.canvas._button_pressed(gesture, 1, 400, 50)

        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"
        assert editor._controls_text() == "ALPHA"

        # With nothing focused, accepting the empty control must stay inert.
        editor.edit(None)
        editor.canvas._button_pressed(gesture, 1, 400, 50)
        assert editor._current_bbox is None

        editor.ok(None)

        layer = stored_layer(page, editor)
        for word in ("ALPHA", "BRAVO", "CHARLIE"):
            assert word in layer


@pytest.mark.integration
def test_editor_empty_text_deletes_word(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Clearing the text buffer and accepting removes the word."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)

        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        editor.controls.textbuffer.set_text(EMPTY)

        editor.ok(None)

        assert "ALPHA" not in stored_layer(page, editor)
        assert "BRAVO" in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_empty_ok_focuses_a_different_slice(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Emptying a slice shows another slice, never the deleted text again."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)

        editor.canvas.sort_by_position()
        editor.edit(editor.canvas.get_first_bbox())
        assert editor._current_bbox.text == "ALPHA"

        editor.controls.textbuffer.set_text(EMPTY)
        editor.ok(None)

        assert editor._current_bbox is not None
        assert editor._current_bbox.text != "ALPHA"
        assert editor._controls_text() == editor._current_bbox.text
        assert "ALPHA" not in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_deleting_every_slice_ends_inert(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Deleting the final slice leaves an empty control and no focused slice."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_confidence()

        for text in ["ALPHA", "BRAVO", "CHARLIE"]:
            word = next(
                w for w in editor.canvas._words_in_reading_order() if w.text == text
            )
            editor.edit(word)
            editor.delete(None)

        assert editor._current_bbox is None
        assert editor._controls_text() == EMPTY
        assert page.text_layer is None


@pytest.mark.integration
def test_editor_navigation_falls_back_to_previous_on_last_delete(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Deleting the last slice in an order focuses the one before it."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.edit(editor.canvas.get_last_bbox())
        assert cast("Bbox", editor._current_bbox).text == "CHARLIE"

        editor.delete(None)

        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "BRAVO"


@pytest.mark.integration
def test_editor_typing_after_delete_applies_to_survivor(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A correction typed right after a deletion lands on the survivor."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.edit(editor.canvas.get_first_bbox())
        editor.delete(None)
        survivor = editor._current_bbox
        assert survivor is not None
        assert survivor.text == "BRAVO"

        editor.controls.textbuffer.set_text("BRAVO-CORRECTED")
        editor.ok(None)

        assert "ALPHA" not in stored_layer(page, editor)
        assert '"text": "BRAVO"' not in stored_layer(page, editor)
        assert "BRAVO-CORRECTED" in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_ok_advances_to_next_least_confident(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Accepting a correction under confidence sort focuses the next survivor."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_confidence()

        editor.edit(editor.canvas.get_first_bbox())
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"

        editor.controls.textbuffer.set_text("ALPHA-CORRECTED")
        editor.ok(None)

        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "BRAVO"
        assert "ALPHA-CORRECTED" in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_ok_advances_in_reading_order(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Accepting a correction under position sort focuses the next in order."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.edit(editor.canvas.get_first_bbox())
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"

        editor.controls.textbuffer.set_text("ALPHA-CORRECTED")
        editor.ok(None)

        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "BRAVO"


@pytest.mark.integration
def test_editor_ok_on_final_slice_stays_focused(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Correcting the final slice in navigation order keeps it focused."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.edit(editor.canvas.get_last_bbox())
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "CHARLIE"
        charlie = editor._current_bbox

        editor.controls.textbuffer.set_text("CHARLIE-CORRECTED")
        editor.ok(None)

        assert editor._current_bbox is charlie
        assert editor._current_bbox.text == "CHARLIE-CORRECTED"


@pytest.mark.integration
def test_editor_sort_switch_keeps_focused_slice_and_text(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Switching sort order keeps the same slice focused and nothing lost."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("sort",))
        create_editor(editor, page)

        editor.canvas.sort_by_confidence()
        editor.edit(editor.canvas.get_first_bbox())
        focused = editor._current_bbox
        assert focused is not None
        assert focused.text == "ALPHA"

        editor._sort(None, "position")

        assert editor._current_bbox is focused
        assert editor._controls_text() == "ALPHA"
        for text in ["ALPHA", "BRAVO", "CHARLIE"]:
            assert stored_layer(page, editor).count(text) == 1


@pytest.mark.integration
def test_editor_rotate_persists_and_leaves_others_unchanged(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Rotating one slice persists it and leaves the other slices' angles alone."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("rotate",))
        create_editor(editor, page)
        editor.canvas.sort_by_position()
        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"

        editor.rotate_clockwise(None)

        words = editor.canvas._words_in_reading_order()
        assert [w.textangle for w in words] == [270, 0, 0]

        tree = Bboxtree(stored_layer(page, editor))
        word_boxes = [b for b in tree.each_bbox() if b.get("type") == "word"]
        assert [b.get("textangle") for b in word_boxes] == [270, None, None]


@pytest.mark.integration
def test_editor_rotate_round_trips_through_layer(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A rotated slice stays rotated after the canvas is rebuilt from the layer."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("rotate",))
        create_editor(editor, page)
        editor.canvas.sort_by_position()
        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"

        editor.rotate_clockwise(None)

        # Rebuild the canvas from the persisted layer (page switch / undo path).
        editor.create(page, None)
        settle()
        alpha = next(
            w for w in editor.canvas._words_in_reading_order() if w.text == "ALPHA"
        )
        assert alpha.textangle == 270


@pytest.mark.integration
def test_editor_add_when_focused_is_the_new_parent(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A slice added under the focused slice is drawn at its angle, once.

    The focused slice is the new slice's own parent, so the inherited angle is
    shared and must be subtracted rather than added twice.
    """
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(ROTATED_LINE_HOCR)
        editor = make_real_editor(mocker, page, features=("rotate",))
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        alpha = cast("Bbox", editor.canvas.get_first_bbox())
        line = alpha.parent
        assert isinstance(line, Bbox)
        assert line.textangle == 90
        # Focus the rotated line directly (lines are not focusable through edit()).
        editor._current_bbox = line

        # A selection over the line but outside every word makes the line the
        # new slice's parent -- i.e. the focused slice is its own parent.
        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 20, 20
        editor._view.get_selection.return_value = selection

        editor.add(None)

        added = editor._current_bbox
        assert added is not None
        assert _drawn_angle(added) == _drawn_angle(line), (
            "the added slice renders at the focused slice's angle, applied once"
        )


@pytest.mark.integration
def test_editor_add_sibling_inherits_focused_angle(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A slice added beside a rotated slice renders at the focused angle."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("rotate",))
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        alpha = cast("Bbox", editor.canvas.get_first_bbox())
        editor.edit(alpha)
        editor.rotate_clockwise(None)
        assert editor._current_bbox is alpha

        # A selection over the shared line but outside every word puts the new
        # slice beside the focused one, under the same parent.
        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 20, 20
        editor._view.get_selection.return_value = selection

        editor.add(None)

        added = editor._current_bbox
        assert added is not None
        assert _drawn_angle(added) == _drawn_angle(alpha)


def test_guess_textangle_prefers_larger_fit() -> None:
    """The guessed angle is the one the text fits into at the larger scale."""
    # A tall, narrow selection without inherited rotation guesses vertical.
    assert guess_textangle(20, 50, 59, 9) == 90
    # A wide, short selection guesses upright.
    assert guess_textangle(50, 20, 59, 9) == 0
    # An exact square favours upright.
    assert guess_textangle(59, 9, 59, 9) == 0
    # A slightly tall selection keeps short, near-square text upright.
    assert guess_textangle(21, 24, 10, 10) == 0
    # The same selection rotates a long word whose width cannot fit.
    assert guess_textangle(21, 24, 40, 8) == 90


def test_guess_textangle_skips_an_inherited_quarter_turn() -> None:
    """An inherited quarter turn suppresses the guess."""
    assert guess_textangle(20, 50, 59, 9, inherited=True) == 0


def test_guess_textangle_falls_back_to_shape() -> None:
    """Degenerate text metrics fall back to the selection's shape."""
    assert guess_textangle(20, 50, 0, 0) == 90
    assert guess_textangle(50, 20, 0, 0) == 0


@pytest.mark.integration
def test_editor_add_guesses_vertical_for_tall_selection(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A tall, narrow selection over horizontal text adds a vertical slice."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.controls.textbuffer.set_text("VERTICAL")
        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 20, 50
        editor._view.get_selection.return_value = selection

        editor.add(None)

        added = editor._current_bbox
        assert added is not None
        assert added.textangle == 90
        assert '"textangle": 90' in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_copy_guesses_vertical_and_keeps_focus(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Duplicating on a tall selection guesses vertical without moving focus."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("copy", "rotate"))
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        focused = cast("Bbox", editor.canvas.get_first_bbox())
        editor.edit(focused)
        assert focused.textangle == 0

        editor.controls.textbuffer.set_text("VERTICAL")
        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 20, 50
        editor._view.get_selection.return_value = selection

        editor.copy(None)

        added = editor._current_bbox
        assert added is not None
        assert added.textangle == 90
        assert focused.textangle == 0


@pytest.mark.integration
def test_editor_first_slice_guesses_vertical(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A page with no layer gains a first slice at the guessed angle."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        editor = make_real_editor(mocker, page)
        editor.create(page, None)

        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 20, 50
        editor._view.get_selection.return_value = selection
        editor.controls.textbuffer.set_text("VERTICAL")

        editor.add(None)
        settle()

        assert '"textangle":90' in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_guessed_rotation_is_correctable(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A guessed rotation changes with the rotate controls and persists."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("rotate",))
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.controls.textbuffer.set_text("VERTICAL")
        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 20, 50
        editor._view.get_selection.return_value = selection

        editor.add(None)

        added = editor._current_bbox
        assert added is not None
        assert added.textangle == 90

        editor.rotate_anticlockwise(None)

        assert added.textangle == 180
        assert '"textangle": 180' in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_add_guesses_upright_for_wide_selection(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """A wide, short selection over horizontal text stays upright."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.controls.textbuffer.set_text("VERTICAL")
        selection = Gdk.Rectangle()
        selection.x, selection.y = 440, 40
        selection.width, selection.height = 50, 20
        editor._view.get_selection.return_value = selection

        editor.add(None)

        added = editor._current_bbox
        assert added is not None
        assert added.textangle == 0


@pytest.mark.integration
def test_editor_rebuild_while_focused_drops_stale_focus(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Rebuilding the canvas drops the old tree's focus before ok/delete act.

    Loading a page again -- e.g. after an undo -- gives the editor a fresh
    tree; a correction then must not apply to a slice of the detached tree.
    """
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page)
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"

        # A rebuild (page switch / undo) gives the canvas a fresh tree.
        editor.create(page, None)

        assert editor._current_bbox is None, "rebuild drops the stale focus"
        assert editor._controls_text() == EMPTY, "rebuild empties the control"

        editor.ok(None)
        assert "ALPHA" in stored_layer(page, editor), "inert ok changes nothing"

        editor.delete(None)
        assert "ALPHA" in stored_layer(page, editor), "inert delete removes nothing"

        # Run the rebuild's idle pass, then a real slice in the rebuilt tree
        # still corrects and deletes normally.
        settle()
        editor.canvas.sort_by_position()
        editor.edit(cast("Bbox", editor.canvas.get_first_bbox()))
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "ALPHA"
        editor.controls.textbuffer.set_text("ALPHA-CORRECTED")
        editor.ok(None)
        assert "ALPHA-CORRECTED" in stored_layer(page, editor)
        # ok() advanced focus to the next surviving slice (BRAVO).
        assert editor._current_bbox is not None
        assert editor._current_bbox.text == "BRAVO"

        editor.delete(None)
        assert "BRAVO" not in stored_layer(page, editor)
        assert "ALPHA-CORRECTED" in stored_layer(page, editor)


@pytest.mark.integration
def test_editor_never_focuses_a_detached_slice(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """After every editor action the focused slice is still in the tree."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(THREE_WORD_HOCR)
        editor = make_real_editor(mocker, page, features=("sort", "copy"))
        create_editor(editor, page)
        editor.canvas.sort_by_position()

        def in_scene_graph() -> bool:
            bbox = editor._current_bbox
            return bbox is not None and bbox in editor.canvas._words_in_reading_order()

        editor.edit(editor.canvas.get_first_bbox())
        assert in_scene_graph()

        editor.add(None)
        assert in_scene_graph()

        editor.copy(None)
        assert in_scene_graph()

        editor.controls.textbuffer.set_text("REVISED")
        editor.ok(None)
        assert in_scene_graph()

        editor.controls.textbuffer.set_text(EMPTY)
        editor.ok(None)
        assert in_scene_graph()

        editor.delete(None)
        assert in_scene_graph()


@pytest.mark.integration
def test_annotation_layer_parity(rose_pnm: str, mocker: pytest.MockerFixture) -> None:
    """Add, correct and delete all work for the annotation layer."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        editor = make_real_editor(mocker, page, page_attr="annotations")

        # a page with no annotation layer gains one from the first note
        editor.create(page, None)
        editor.add(None)
        settle()
        assert editor._current_bbox is not None
        assert "my-new-annotation" in stored_layer(page, editor)
        create_editor(editor, page)

        editor.edit(editor.canvas.get_first_bbox())
        editor.controls.textbuffer.set_text("FIRST-NOTE")
        editor.ok(None)
        assert "FIRST-NOTE" in stored_layer(page, editor)

        editor.copy(None)
        assert stored_layer(page, editor).count("FIRST-NOTE") == 2

        editor.edit(editor.canvas.get_first_bbox())
        editor.delete(None)
        assert page.annotations is not None
        assert stored_layer(page, editor).count("FIRST-NOTE") == 1

        # the surviving note round-trips through the canvas hOCR
        tree = Bboxtree()
        tree.from_hocr(editor.canvas.hocr())
        notes = [box["text"] for box in tree.each_bbox() if box["type"] == "word"]
        assert notes == ["FIRST-NOTE"]

        editor.edit(editor.canvas.get_first_bbox())
        editor.delete(None)
        assert page.annotations is None


@pytest.mark.integration
def test_annotation_placeholder_is_used_for_an_empty_control(
    rose_pnm: str, mocker: pytest.MockerFixture
) -> None:
    """Adding a note to an empty control seeds the documented placeholder."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        editor = make_real_editor(mocker, page, page_attr="annotations")

        editor.create(page, None)
        editor.add(None)
        settle()

        assert editor._current_bbox is not None
        assert page.annotations is not None
        assert "my-new-annotation" in stored_layer(page, editor)

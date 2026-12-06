"""provide controls and editing logic for a page text or annotation layer."""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, cast

import gi

from scantpaper.canvas import Bbox, Canvas
from scantpaper.comboboxtext import ComboBoxText
from scantpaper.const import (
    DEFAULT_FOCUS_ZOOM,
    DIALOG_ROW_SPACING,
    EMPTY,
    FOCUS_ZOOM_STEP,
    MAX_FOCUS_ZOOM,
    MIN_FOCUS_ZOOM,
)
from scantpaper.i18n import _

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from typing import ClassVar

    from scantpaper.basethread import Response
    from scantpaper.bboxtree import BBox
    from scantpaper.docthread import DocThread
    from scantpaper.imageview import ImageView
    from scantpaper.page import Page

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GObject,
    Gtk,
)

logger = logging.getLogger(__name__)

INDEX = [
    [
        "confidence",
        _("Sort by confidence"),
        _("Sort OCR text boxes by confidence."),
    ],
    ["position", _("Sort by position"), _("Sort OCR text boxes by position.")],
]

_IMPORT_METHOD_BY_ATTR = {
    "text_layer": "import_hocr",
    "annotations": "import_annotations",
}

_SET_METHOD_BY_ATTR = {
    "text_layer": "set_text",
    "annotations": "set_annotations",
}

_DEFAULT_TEXT_BY_ATTR = {
    "text_layer": _("my-new-word"),
    "annotations": _("my-new-annotation"),
}


def _axis_fit(dimension: int, extent: int) -> float:
    """Return the scale at which dimension spans extent.

    A non-positive extent is treated as fitting at any scale.
    """
    return math.inf if extent <= 0 else dimension / extent


def _nearest_line(bbox: Bbox) -> Bbox | None:
    """Return the nearest line ancestor of bbox, or None."""
    item: Bbox | None = bbox
    while item is not None:
        if item.type == "line":
            return item
        parent = item.parent
        item = parent if isinstance(parent, Bbox) else None
    return None


def _accumulated_textangle(bbox: Bbox) -> int:
    """Return bbox's text angle including its ancestors."""
    canvas = bbox.canvas
    if isinstance(canvas, Canvas):
        return canvas.accumulated_textangle(bbox)
    total = 0
    item: Bbox | None = bbox
    while item is not None:
        total += item.textangle
        parent = item.parent
        item = parent if isinstance(parent, Bbox) else None
    return total % 360


def _extent_across_rotation(bbox: Bbox) -> float:
    """Return the box extent perpendicular to its text direction."""
    rect = bbox.bbox
    if not isinstance(rect, Gdk.Rectangle):
        return 0.0
    angle = _accumulated_textangle(bbox) % 360
    if angle in (90, 270):
        return float(rect.width)
    if angle in (0, 180):
        return float(rect.height)
    return float(min(rect.width, rect.height))


def focus_text_height(bbox: Bbox) -> float:
    """Return the text height, in image pixels, to use for focus zoom.

    The containing line is preferred, because its font size or box is shared
    by every word on the line. A slice with no line uses its own metrics.
    """
    line = _nearest_line(bbox)
    candidates = [line, bbox] if line is not None else [bbox]
    for candidate in candidates:
        x_size = candidate.x_size
        if isinstance(x_size, (int, float)) and x_size > 0:
            return float(x_size)
        extent = _extent_across_rotation(candidate)
        if extent > 0:
            return extent
    return 0.0


def guess_textangle(
    width: int,
    height: int,
    text_width: int,
    text_height: int,
    *,
    inherited: bool = False,
) -> int:
    """Guess whether text in a selection is upright (0) or rotated (90).

    The text is measured at the renderer's fixed font. The chosen angle is the
    orientation in which the text fits the selection at the largest uniform
    scale, with ties favouring upright. When ``inherited`` is true a quarter
    turn is already in effect, so no extra turn is guessed. Degenerate text
    metrics fall back to the selection's shape: taller than wide means rotated.
    """
    if inherited:
        return 0
    if text_width <= 0 and text_height <= 0:
        return 90 if height > width else 0
    upright = min(_axis_fit(width, text_width), _axis_fit(height, text_height))
    rotated = min(_axis_fit(height, text_width), _axis_fit(width, text_height))
    return 90 if rotated > upright else 0


class LayerControls(Gtk.Box):
    """Feature-flag configurable control bar for editing a layer."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "text-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "bbox-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "sort-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "go-to-first": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "go-to-previous": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "go-to-next": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "go-to-last": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "ok-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "copy-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "add-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "delete-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "rotate-clockwise-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "rotate-anticlockwise-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "focus-zoom-changed": (GObject.SignalFlags.RUN_FIRST, None, (float,)),
    }

    def __init__(
        self,
        *args: object,
        sort: bool = False,
        nav: bool = False,
        copy: bool = False,
        rotate: bool = False,
        focus_zoom: bool = False,
        **kwargs: object,
    ) -> None:
        """Initialise the control bar with optional sort, navigation, copy, rotation."""
        super().__init__(*args, **kwargs)
        self._sort_enabled = sort
        self._rotate_enabled = rotate
        self._setting_focus_zoom = False
        self.focus_zoom_button: Gtk.MenuButton | None = None
        self.focus_zoom_scale: Gtk.Scale | None = None
        self.focus_zoom_reset: Gtk.Button | None = None
        textview = Gtk.TextView()
        textview.set_tooltip_text(_("Text layer"))
        # Let Tab move focus out of the field instead of inserting a tab, so
        # the control bar's buttons stay reachable without a pointer.
        textview.set_accepts_tab(False)
        self.textview = textview
        self.textbuffer = textview.get_buffer()

        if nav:
            self.append(
                self._make_icon_button(
                    "go-first", _("Go to least confident text"), "go-to-first"
                ),
            )
            self.append(
                self._make_icon_button(
                    "go-previous", _("Go to previous text"), "go-to-previous"
                ),
            )
        if sort:
            self.sort_cmbx = ComboBoxText(data=INDEX)
            self.sort_cmbx.set_tooltip_text(_("Select sort method for OCR boxes"))
            self.sort_cmbx.connect(
                "changed",
                lambda _: self.emit(
                    "sort-changed", INDEX[self.sort_cmbx.get_active()][0]
                ),
            )
            self.sort_cmbx.set_active(0)
            self.append(self.sort_cmbx)
        if nav:
            self.append(
                self._make_icon_button("go-next", _("Go to next text"), "go-to-next"),
            )
            self.append(
                self._make_icon_button(
                    "go-last", _("Go to most confident text"), "go-to-last"
                ),
            )
        if focus_zoom:
            self._add_focus_zoom_control()
        self.add_button = self._make_icon_button(
            "list-add", _("Add text"), "add-clicked"
        )

        self.rotate_cw_button = None
        self.rotate_ccw_button = None
        if self._rotate_enabled:
            self.rotate_cw_button = self._make_icon_button(
                "object-rotate-right",
                _("Rotate text clockwise"),
                "rotate-clockwise-clicked",
            )
            self.rotate_ccw_button = self._make_icon_button(
                "object-rotate-left",
                _("Rotate text anticlockwise"),
                "rotate-anticlockwise-clicked",
            )

        obutton = self._make_mnemonic_button(
            _("_OK"), _("Accept corrections"), "ok-clicked"
        )
        cbutton = self._make_mnemonic_button(
            _("_Cancel"), _("Cancel corrections"), close=True
        )
        ubutton = None
        if copy:
            ubutton = self._make_mnemonic_button(
                _("_Copy"), _("Duplicate text"), "copy-clicked"
            )
        dbutton = self._make_mnemonic_button(
            _("_Delete"), _("Delete text"), "delete-clicked"
        )

        self.append(textview)
        textview.set_hexpand(True)
        self.append(self.add_button)
        if self._rotate_enabled:
            self.append(self.rotate_ccw_button)
            self.append(self.rotate_cw_button)
        if copy:
            self.append(ubutton)
        self.append(obutton)
        self.append(cbutton)
        self.append(dbutton)

    def _make_icon_button(self, icon: str, tooltip: str, signal: str) -> Gtk.Button:
        """Build an icon button that emits the given signal."""
        button = Gtk.Button()
        button.set_child(Gtk.Image.new_from_icon_name(icon))
        button.set_tooltip_text(tooltip)
        button.connect("clicked", lambda _: self.emit(signal))
        return button

    def _make_mnemonic_button(
        self,
        label: str,
        tooltip: str,
        signal: str | None = None,
        *,
        close: bool = False,
    ) -> Gtk.Button:
        """Build a mnemonic button that emits the given signal or closes."""
        button = Gtk.Button.new_with_mnemonic(label=label)
        button.set_tooltip_text(tooltip)
        if close:
            button.connect("clicked", lambda _: self.set_visible(False))
        else:
            button.connect("clicked", lambda _: self.emit(signal))
        return button

    def _add_focus_zoom_control(self) -> None:
        """Build the focus-level button and its slider popover."""
        button = Gtk.MenuButton()
        button.set_icon_name("zoom-fit-best")
        button.set_hexpand(False)

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=DIALOG_ROW_SPACING,
        )
        label = Gtk.Label(label=_("Focus zoom"))
        label.set_halign(Gtk.Align.START)
        box.append(label)

        scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL,
            MIN_FOCUS_ZOOM * 100,
            MAX_FOCUS_ZOOM * 100,
            FOCUS_ZOOM_STEP * 100,
        )
        scale.set_digits(0)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.RIGHT)
        scale.set_size_request(180, -1)
        scale.set_value(DEFAULT_FOCUS_ZOOM * 100)
        scale.connect("value-changed", self._on_focus_zoom_changed)
        box.append(scale)

        reset = Gtk.Button(label=_("Reset"))
        reset.connect("clicked", lambda _: scale.set_value(DEFAULT_FOCUS_ZOOM * 100))
        box.append(reset)

        popover = Gtk.Popover()
        popover.set_child(box)
        button.set_popover(popover)
        self.focus_zoom_button = button
        self.focus_zoom_scale = scale
        self.focus_zoom_reset = reset
        self._update_focus_zoom_tooltip(DEFAULT_FOCUS_ZOOM)
        self.append(button)

    def _on_focus_zoom_changed(self, scale: Gtk.Scale) -> None:
        """Emit a user change to the focus level, not a programmatic one."""
        if self._setting_focus_zoom:
            return
        level = scale.get_value() / 100
        self._update_focus_zoom_tooltip(level)
        self.emit("focus-zoom-changed", level)

    def _update_focus_zoom_tooltip(self, level: float) -> None:
        """Show the current level in the button's tooltip."""
        if self.focus_zoom_button is None:
            return
        percent = round(level * 100)
        self.focus_zoom_button.set_tooltip_text(
            _("Focus zoom: %(percent)d%%") % {"percent": percent}
        )

    def set_focus_zoom(self, level: float) -> None:
        """Set the focus level without emitting a user change."""
        if self.focus_zoom_scale is None:
            return
        level = max(MIN_FOCUS_ZOOM, min(MAX_FOCUS_ZOOM, level))
        self._setting_focus_zoom = True
        try:
            self.focus_zoom_scale.set_value(level * 100)
        finally:
            self._setting_focus_zoom = False
        self._update_focus_zoom_tooltip(level)

    def close_focus_zoom(self) -> None:
        """Close the focus-level popover before its control bar is hidden."""
        if self.focus_zoom_button is not None:
            self.focus_zoom_button.popdown()

    def get_focus_zoom(self) -> float:
        """Return the focus level currently shown by the control."""
        if self.focus_zoom_scale is None:
            return DEFAULT_FOCUS_ZOOM
        return cast("float", self.focus_zoom_scale.get_value() / 100)

    def set_add_enabled(self, *, enabled: bool) -> None:
        """Enable or disable the Add control and set its explanatory tooltip.

        A disabled Add control cannot place a slice without a selection, so it
        explains that a rectangle must be drawn or selected first.
        """
        self.add_button.set_sensitive(enabled)
        if enabled:
            self.add_button.set_tooltip_text(_("Add text"))
        else:
            self.add_button.set_tooltip_text(
                _("Draw or select a rectangle before adding")
            )

    def set_rotate_enabled(self, *, enabled: bool) -> None:
        """Enable or disable the rotate controls.

        The rotate controls act on the focused slice, so they are disabled
        while no slice is focused.
        """
        if not self._rotate_enabled:
            return
        for button in (self.rotate_cw_button, self.rotate_ccw_button):
            if button is not None:
                button.set_sensitive(enabled)

    def get_sort_method(self) -> str:
        """Return the sort method currently selected, defaulting to confidence.

        Used to replay the initial selection onto the canvas once the editor
        has wired its handlers, so the displayed selection and the navigation
        order agree on first entry.
        """
        if not self._sort_enabled:
            return "confidence"
        return cast(
            "str",
            self.sort_cmbx.get_active_index() or INDEX[0][0],
        )


class LayerEditor:
    """Edit one layer (text or annotations) over a page."""

    def __init__(
        self,
        *,
        page_attr: str,
        view: ImageView,
        thread: DocThread,
        get_page: Callable[[], Page | None],
        features: Collection[str] = (),
    ) -> None:
        """Initialise the editor with its canvas and controls."""
        self.page_attr = page_attr
        self.import_method = _IMPORT_METHOD_BY_ATTR[page_attr]
        self._view = view
        self._thread = thread
        self._get_page = get_page
        self._focus_zoom = DEFAULT_FOCUS_ZOOM
        self._get_focus_zoom: Callable[[], float] = self._own_focus_zoom
        self._set_focus_zoom: Callable[[float], object] = self._store_own_focus_zoom
        self._sort_enabled = "sort" in features
        self._nav_enabled = "nav" in features
        self._copy_enabled = "copy" in features
        self._rotate_enabled = "rotate" in features
        self._default_text = _DEFAULT_TEXT_BY_ATTR[page_attr]
        self._current_bbox: Bbox | None = None
        self.canvas = Canvas()
        self.controls = LayerControls(
            sort=self._sort_enabled,
            nav=self._nav_enabled,
            copy=self._copy_enabled,
            rotate=self._rotate_enabled,
            focus_zoom=True,
        )
        self._connect_controls()
        self.canvas.connect("selection-drawn", self._on_selection_drawn)
        self._view.connect("notify::selection", lambda *_: self._update_add_state())
        self._update_add_state()
        self._update_rotate_state()

    def _own_focus_zoom(self) -> float:
        """Return this editor's level when no window accessor is wired."""
        return self._focus_zoom

    def _store_own_focus_zoom(self, level: float) -> None:
        """Store a level locally and in this editor's own control."""
        self._focus_zoom = max(MIN_FOCUS_ZOOM, min(MAX_FOCUS_ZOOM, float(level)))
        self.controls.set_focus_zoom(self._focus_zoom)

    def set_focus_zoom_handlers(
        self,
        get_focus_zoom: Callable[[], float],
        set_focus_zoom: Callable[[float], object],
    ) -> None:
        """Share the window's focus-level accessors and seed the control."""
        self._get_focus_zoom = get_focus_zoom
        self._set_focus_zoom = set_focus_zoom
        self.controls.set_focus_zoom(get_focus_zoom())

    def _parse(
        self, json_string: str, finished_callback: Callable[..., object] | None = None
    ) -> None:
        """Parse a layer JSON string in the worker thread."""
        self._thread.parse_bboxtree(json_string, finished_callback=finished_callback)

    def _persist(self, page: Page) -> None:
        """Persist the page's layer through the worker thread."""
        setter = getattr(self._thread, _SET_METHOD_BY_ATTR[self.page_attr])
        setter(page.id, getattr(page, self.page_attr))

    def _connect_controls(self) -> None:
        """Wire the control bar signals to this editor's handlers."""
        controls = self.controls
        if self._nav_enabled:
            controls.connect(
                "go-to-first", lambda _: self.edit(self.canvas.get_first_bbox())
            )
            controls.connect(
                "go-to-previous", lambda _: self.edit(self.canvas.get_previous_bbox())
            )
            controls.connect(
                "go-to-next", lambda _: self.edit(self.canvas.get_next_bbox())
            )
            controls.connect(
                "go-to-last", lambda _: self.edit(self.canvas.get_last_bbox())
            )
        if self._sort_enabled:
            controls.connect("sort-changed", self._sort)
            self._sort(None, controls.get_sort_method())
        controls.connect("ok-clicked", self.ok)
        controls.connect("add-clicked", self.add)
        controls.connect("delete-clicked", self.delete)
        controls.connect("focus-zoom-changed", self._on_focus_zoom_changed)
        if self._copy_enabled:
            controls.connect("copy-clicked", self.copy)
        if self._rotate_enabled:
            controls.connect("rotate-clockwise-clicked", self.rotate_clockwise)
            controls.connect("rotate-anticlockwise-clicked", self.rotate_anticlockwise)

    def _on_selection_drawn(self, _canvas: object, rect: Gdk.Rectangle) -> None:
        """Commit a rectangle drawn in the layer pane to the shared selection."""
        self._view.set_selection(rect)

    def _update_add_state(self) -> None:
        """Enable the Add control only when a selection exists."""
        self.controls.set_add_enabled(enabled=self._view.get_selection() is not None)

    def _update_rotate_state(self) -> None:
        """Enable the rotate controls only when a slice is focused."""
        if not self._rotate_enabled:
            return
        self.controls.set_rotate_enabled(enabled=self._current_bbox is not None)

    def rotate_clockwise(self, _widget: object) -> None:
        """Rotate the focused slice's text 90 degrees clockwise."""
        self._apply_rotation(-90)

    def rotate_anticlockwise(self, _widget: object) -> None:
        """Rotate the focused slice's text 90 degrees anticlockwise."""
        self._apply_rotation(90)

    def _apply_rotation(self, delta: int) -> None:
        """Apply a 90-degree rotation delta to the focused slice.

        A no-op when no slice is focused. The box rectangle stays axis-aligned;
        only the text angle changes. The layer is committed through the same
        undoable path as the other edits.
        """
        bbox = self._current_bbox
        if bbox is None:
            return
        bbox.textangle = (bbox.textangle + delta) % 360
        self.canvas.queue_draw()
        self._commit()
        self._update_rotate_state()

    def _sort(self, _widget: object, sort_method: str) -> None:
        """Sort the canvas by the selected method."""
        if sort_method == "confidence":
            self.canvas.sort_by_confidence()
        else:
            self.canvas.sort_by_position()

    def _controls_text(self) -> str:
        """Return the current text in the control buffer."""
        return cast(
            "str",
            self.controls.textbuffer.get_text(
                self.controls.textbuffer.get_start_iter(),
                self.controls.textbuffer.get_end_iter(),
                include_hidden_chars=False,
            ),
        )

    def _page(self) -> Page | None:
        """Return the current page, if any."""
        return self._get_page()

    def _guess_textangle(
        self,
        selection: Gdk.Rectangle,
        text: str,
        *,
        parent_angle: int = 0,
        inherited: int = 0,
    ) -> int:
        """Return the text angle for a new slice, guessing its orientation.

        A quarter turn inherited from the focused slice or the parent is
        already legible and is kept as-is. Otherwise the selection's geometry
        and the text decide whether to add a quarter turn, so a tall, narrow
        selection becomes vertical text instead of tiny horizontal text.
        """
        skip = bool(inherited % 180 or parent_angle % 180)
        text_width = text_height = 0
        if not skip:
            text_width, text_height = self.canvas.measure_text(text)
        guess = guess_textangle(
            selection.width,
            selection.height,
            text_width,
            text_height,
            inherited=skip,
        )
        return (inherited + guess) % 360

    def _angle_and_parent(
        self, selection: Gdk.Rectangle, text: str
    ) -> tuple[int, Bbox]:
        """Return the angle and parent for a new slice at the selection."""
        parent = self.canvas.get_bbox_at(selection)
        parent_angle = self.canvas.accumulated_textangle(parent)
        focused = self._current_bbox
        inherited = 0
        if focused is not None:
            inherited = (
                self.canvas.accumulated_textangle(focused) - parent_angle
            ) % 360
        return (
            self._guess_textangle(
                selection, text, parent_angle=parent_angle, inherited=inherited
            ),
            parent,
        )

    def _commit(self) -> None:
        """Import the canvas hocr into the page and persist it."""
        page = self._page()
        if page is None:
            return
        getattr(page, self.import_method)(self.canvas.hocr())
        self._persist(page)

    def edit(self, bbox: Bbox | None, _target: object | None = None) -> None:
        """Focus the editor on the given bbox, or clear it when there is none.

        With nothing left to edit the control is emptied rather than left
        showing the text of a slice that no longer exists.
        """
        if bbox is not None and not bbox.is_slice:
            logger.debug("edit ignored non-slice %s box", bbox.type)
            return
        self._current_bbox = bbox
        if bbox is None:
            logger.debug("edit did not return a bbox")
            self.controls.textbuffer.set_text(EMPTY)
            self._update_rotate_state()
            return
        textbuffer = self.controls.textbuffer
        textbuffer.set_text(bbox.text)
        self.controls.set_visible(True)
        self.controls.textview.grab_focus()
        textbuffer.select_range(textbuffer.get_start_iter(), textbuffer.get_end_iter())
        self._view.set_selection(bbox.bbox)
        self._view.setzoom_is_fit(zoom_to_fit=False)
        self._apply_focus_zoom(bbox)
        self.canvas.set_index_by_bbox(bbox)
        self._update_rotate_state()

    def _apply_focus_zoom(self, bbox: Bbox) -> None:
        """Zoom the view so the focused slice's text is legible."""
        self._view.focus_on_box(
            bbox.bbox, focus_text_height(bbox), self._get_focus_zoom()
        )

    def _on_focus_zoom_changed(self, _controls: LayerControls, level: float) -> None:
        """Store a user level change and re-zoom the focused slice."""
        self._set_focus_zoom(level)
        bbox = self._current_bbox
        if bbox is not None:
            self._apply_focus_zoom(bbox)

    def clear(self) -> None:
        """Forget the focused slice and empty the control and canvas.

        Used when the page has no layer to edit, so the editor cannot keep
        showing, or acting on, a slice from an earlier tree.
        """
        self._current_bbox = None
        self.controls.textbuffer.set_text(EMPTY)
        self.canvas.clear_text()
        self._update_rotate_state()

    def set_extent(
        self, width: int, height: int, offset: Gdk.Rectangle | None = None
    ) -> None:
        """Give the canvas the extent of the displayed page.

        The extent is otherwise only learned from parsed layer content, so
        a page with no layer would refuse selection drags until its first
        OCR run.
        """
        self.canvas.set_page_extent(width, height)
        if offset is not None:
            self.canvas.set_offset(offset.x, offset.y)

    def create(
        self,
        page: Page,
        offset: Gdk.Rectangle | None,
        finished_callback: Callable[..., object] | None = None,
    ) -> None:
        """Create the canvas for the given page, parsing its layer.

        The rebuilt tree is a fresh set of slices, so focus and the control
        are cleared up front; flows that re-focus afterwards (e.g. `add()`
        on a freshly created layer) still run and set their own focus.
        """
        self._current_bbox = None
        self.controls.textbuffer.set_text(EMPTY)
        self._update_rotate_state()

        def on_parsed(result: Response) -> None:
            info = cast("dict[str, object]", result.info)
            self.canvas.set_text(
                bboxes=cast("list[BBox]", info["bboxes"]),
                sorted_word_indices=cast("list[int]", info["sorted_word_indices"]),
                edit_callback=self.edit,
                finished_callback=finished_callback,
            )
            if offset is not None:
                self.canvas.set_offset(offset.x, offset.y)
            self.canvas.set_visible(True)

        if getattr(page, self.page_attr):
            self._parse(getattr(page, self.page_attr), on_parsed)
        else:
            self.canvas.clear_text()
            if finished_callback:
                finished_callback()

    def ok(self, _widget: object) -> None:
        """Accept the corrections for the current bbox.

        An emptied control is a deletion, not a correction. It is routed
        through the same path as the Delete button rather than being left for
        the setter to interpret, so that the editor can move on to a surviving
        slice instead of re-focusing the one that was just removed.
        """
        bbox = self._current_bbox
        if bbox is None:
            return
        text = self._controls_text()
        if text == EMPTY:
            self.delete(_widget)
            return
        old_text = bbox.text
        # Capture the successor while the corrected slice still occupies its
        # original rank: update_word relocates it to the high-confidence end of
        # the confidence index, so the next slice is only reachable beforehand.
        try:
            successor = self.canvas.get_next_bbox()
        except StopIteration:
            successor = bbox
        self.canvas.update_word(bbox, text, self._view.get_selection())
        self._commit()
        self.edit(successor)
        logger.info("Corrected '%s'->'%s'", old_text, text)

    def copy(self, _widget: object) -> None:
        """Duplicate the current text into a new box at the selection."""
        selection = self._view.get_selection()
        text = self._controls_text()
        angle, parent = self._angle_and_parent(selection, text)
        self._current_bbox = self.canvas.add_box(
            text=text,
            bbox=selection,
            textangle=angle,
            parent=parent,
        )
        self._commit()
        self.edit(self._current_bbox)

    def add(self, _widget: object) -> None:
        """Add a new box at the current selection, or seed a fresh layer."""
        text = self._controls_text()
        if text == EMPTY:
            text = self._default_text
        page = self._page()
        if page is None:
            return
        selection = self._view.get_selection()
        if getattr(page, self.page_attr, None):
            logger.info("Added '%s'", text)
            angle, parent = self._angle_and_parent(selection, text)
            self._current_bbox = self.canvas.add_box(
                text=text,
                bbox=selection,
                textangle=angle,
                parent=parent,
            )
            getattr(page, self.import_method)(self.canvas.hocr())
            self.edit(self._current_bbox)
        else:
            logger.info("Creating new %s with '%s'", self.page_attr, text)
            angle = self._guess_textangle(selection, text)
            setattr(page, self.page_attr, self._new_layer_json(selection, text, angle))

            def on_new(*_args: object) -> None:
                self.edit(self.canvas.get_first_bbox())

            self.create(page, self._view.get_offset(), finished_callback=on_new)
        self._persist(page)

    def delete(self, _widget: object) -> None:
        """Delete the current box and persist the result."""
        bbox = self._current_bbox
        if bbox is None:
            return
        self.canvas.delete_word(bbox)
        self._commit()
        self.edit(self.canvas.get_current_bbox())

    def set_active(self, *, active: bool) -> None:
        """Show or hide the control bar."""
        if active:
            self.controls.set_visible(True)
        else:
            self.controls.close_focus_zoom()
            self.controls.set_visible(False)

    def _new_layer_json(
        self, selection: Gdk.Rectangle | None, text: str, textangle: int = 0
    ) -> str:
        """Build the bboxtree JSON for a freshly created layer."""
        page = self._page()
        if page is None or selection is None:
            return ""
        width, height = page.get_size()
        return (
            f'[{{"type":"page","bbox":[0,0,{width},{height}],"depth":0}},'
            f'{{"type":"word","bbox":[{selection.x},{selection.y},'
            f"{selection.x + selection.width},"
            f'{selection.y + selection.height}],"text":"{text}",'
            f'"textangle":{textangle},"depth":1}}]'
        )

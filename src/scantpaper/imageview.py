"""Image viewer widget that can zoom, pan, select."""

from __future__ import annotations

from typing import ClassVar, cast

import cairo
import gi
from typing_extensions import override

from scantpaper.const import (
    DRAGGER_TOOL,
    FOCUS_MARGIN,
    FOCUS_TEXT_HEIGHT,
    SELECTOR_TOOL,
    SELECTORDRAGGER_TOOL,
    STYLE_CLASS_BACKGROUND,
    STYLE_CLASS_RUBBERBAND,
    VIEWER_MIN_SIZE,
)
from scantpaper.gobject import property_
from scantpaper.helpers import widget_allocation

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GdkPixbuf,
    GLib,
    GObject,
    Gtk,
)


class Tool:
    """Base tool class for Dragger, Selector & DraggerSelector."""

    dragging = False
    mode: ClassVar[str] = ""

    def __init__(self, view: ImageView) -> None:
        """Initialise Tool."""
        self._view = view
        self.drag_start: dict[str, float | None] = {"x": None, "y": None}
        self.dnd_start: dict[str, float | None] = {"x": None, "y": None}

    def view(self) -> ImageView:
        """Provide the base view accessor."""
        return self._view

    def handles_button(self, button: int) -> bool:
        """Return whether this tool acts on the given mouse button."""
        del button
        return False

    def button_pressed(self, button: int, x: float, y: float) -> bool:
        """Provide the base button-pressed handler."""
        del button, x, y
        return False

    def button_released(self, button: int, x: float, y: float) -> None:
        """Provide the base button-released handler."""
        del button, x, y

    def motion(self, x: float, y: float) -> None:
        """Provide the base motion handler."""
        del x, y

    def cursor_at_point(self, ptx: float, pty: float) -> Gdk.Cursor | None:
        """Return the name of the cursor at the specified coords."""
        cursor_type: str | None = self.cursor_type_at_point(ptx, pty)
        if cursor_type is not None:
            return Gdk.Cursor.new_from_name(cursor_type, None)
        return None

    def cursor_type_at_point(self, x: float, y: float) -> str | None:
        """Provide the base cursor-type-at-point accessor."""
        del x, y
        return None

    def connect(self, *args: object) -> int:
        """Provide the base connection accessor."""
        return cast("int", (self.view().connect(*args)))

    def disconnect(self, *args: object) -> None:
        """Provide the base disconnection accessor."""
        self.view().disconnect(*args)


class Dragger(Tool):
    """Tool to drag (pan) the image."""

    dnd_eligible = False
    button = 1
    mode = DRAGGER_TOOL

    @override
    def handles_button(self, button: int) -> bool:
        """Only the primary button pans."""
        return button == Gdk.BUTTON_PRIMARY

    @override
    def button_pressed(self, button: int, x: float, y: float) -> bool:
        """React to button-press events from the view."""
        # Don't block context menu
        if button == Gdk.BUTTON_SECONDARY:
            return False

        self.drag_start = {"x": x, "y": y}
        self.dnd_start = {"x": x, "y": y}
        self.dnd_eligible = True
        self.dragging = True
        self.button = button
        self.view().set_interacting(interacting=True)
        self.view().update_cursor(x, y)
        return True

    @override
    def button_released(self, button: int, x: float, y: float) -> None:
        """React to button-release events from the view."""
        del button
        self.dragging = False
        self.view().set_interacting(interacting=False)
        self.view().update_cursor(x, y)

    @override
    def motion(self, x: float, y: float) -> None:
        """React to motion events from the view."""
        if not self.dragging:
            return
        offset = self.view().get_offset()
        if offset is None:
            # No image displayed
            return
        zoom = self.view().get_zoom()
        ratio = self.view().get_resolution_ratio()
        start_x = cast("float", self.drag_start["x"])
        start_y = cast("float", self.drag_start["y"])
        offset_x = offset.x + (x - start_x) / zoom * ratio
        offset_y = offset.y + (y - start_y) / zoom
        self.drag_start["x"], self.drag_start["y"] = x, y
        self.view().set_offset(offset_x, offset_y)
        new_offset = self.view().get_offset()
        if not self.dnd_eligible:
            return

        if _approximately(new_offset.x, offset_x) and _approximately(
            new_offset.y, offset_y
        ):
            # If there was a movement in the image, disable start of dnd until
            # mouse button is pressed again
            self.dnd_eligible = False
            return

        # movement was clamped because of the edge, but did mouse move far enough?
        if self.view().drag_check_threshold(
            self.dnd_start["x"], self.dnd_start["y"], x, y
        ) and self.view().emit("dnd-start", x, y, self.button):
            self.dragging = False

    @override
    def cursor_type_at_point(self, x: float, y: float) -> str | None:
        """Given the coordinates, return the cursor type."""
        x, y = cast("tuple[float, float]", self.view().to_image_coords(x, y))
        pixbuf_size = self.view().get_pixbuf_size()
        if 0 < x < pixbuf_size.width and 0 < y < pixbuf_size.height:
            if self.dragging:
                return "grabbing"
            return "grab"
        return None


def _approximately(v_a: float, v_b: float) -> bool:
    return abs(v_a - v_b) < EPSILON


CURSOR_PIXELS = 5
EPSILON = 0.01


cursorhash = {
    "lower": {
        "lower": "nw-resize",
        "mid": "w-resize",
        "upper": "sw-resize",
    },
    "mid": {
        "lower": "n-resize",
        "mid": "crosshair",
        "upper": "s-resize",
    },
    "upper": {
        "lower": "ne-resize",
        "mid": "e-resize",
        "upper": "se-resize",
    },
}


def _drag_edge(
    edge: str,
    v1: float | None,
    v2: float | None,
    vevent: float,
    vdrag: float | None,
) -> tuple[float | None, float | None]:
    if edge == "lower":
        v1 = vevent
        v2 = vdrag
    elif edge == "upper":
        v1 = vdrag
        v2 = vevent
    return v1, v2


class Selector(Tool):
    """Tool to draw rubber band boxes."""

    h_edge = None
    v_edge = None
    mode = SELECTOR_TOOL

    def __init__(self, view: ImageView) -> None:
        """Initialise Selector."""
        super().__init__(view)
        self.drag_start = {}

    @override
    def handles_button(self, button: int) -> bool:
        """Only the primary button selects."""
        return button == Gdk.BUTTON_PRIMARY

    @override
    def button_pressed(self, button: int, x: float, y: float) -> bool:
        """React to button-press events from the view."""
        # Only the primary button selects; leave other buttons alone.
        if button != Gdk.BUTTON_PRIMARY:
            return False
        if self.view().get_pixbuf_size() is None:
            # Nothing to select: leave no gesture behind for the next press.
            self.dragging = False
            self.drag_start = {}
            self.h_edge = None
            self.v_edge = None
            return False

        self.drag_start = {}
        self.dragging = True
        self.view().update_cursor(x, y)
        self._update_selection(x, y)
        return True

    @override
    def button_released(self, button: int, x: float, y: float) -> None:
        """React to button_release events from the view."""
        del button
        self.dragging = False
        self.view().update_cursor(x, y)

    @override
    def motion(self, x: float, y: float) -> None:
        """React to motion events from the view."""
        if not self.dragging:
            return
        self._update_selection(x, y)

    def _update_selection(self, ex: float, ey: float) -> None:
        """Update the selection from the drag origin and the event point."""
        if self.view().get_pixbuf_size() is None:
            # No image: end any gesture so a later motion cannot resume it.
            self.dragging = False
            self.drag_start = {}
            return
        if self.h_edge is None:
            self.h_edge = "mid"
        if self.v_edge is None:
            self.v_edge = "mid"
        x, x2 = _drag_edge(self.h_edge, None, None, ex, self.drag_start.get("x"))
        y, y2 = _drag_edge(self.v_edge, None, None, ey, self.drag_start.get("y"))

        if self.h_edge == "mid" and self.v_edge == "mid":
            x = self.drag_start.get("x")
            y = self.drag_start.get("y")
            x2 = ex
            y2 = ey

        selection = self.view().get_selection()
        if selection is not None:
            if x is None or y is None:
                x_old, y_old = self.view().to_widget_coords(selection.x, selection.y)
                x = x_old if x is None else x
                y = y_old if y is None else y
            if x2 is None or y2 is None:
                x2_old, y2_old = self.view().to_widget_coords(
                    selection.x + selection.width,
                    selection.y + selection.height,
                )
                x2 = x2_old if x2 is None else x2
                y2 = y2_old if y2 is None else y2

        x = ex if x is None else x
        y = ey if y is None else y
        x2 = ex if x2 is None else x2
        y2 = ey if y2 is None else y2

        w, h = self.view().to_image_distance(abs(x2 - x), abs(y2 - y))
        x, y = cast(
            "tuple[float, float]",
            self.view().to_image_coords(min(x, x2), min(y, y2)),
        )
        sel = Gdk.Rectangle()
        sel.x, sel.y, sel.width, sel.height = (
            int(x + 0.5),
            int(y + 0.5),
            int(w + 0.5),
            int(h + 0.5),
        )
        self.view().set_selection(sel)

    @override
    def cursor_type_at_point(self, x: float, y: float) -> str:
        """Given the coordinates, return the cursor type."""
        selection = self.view().get_selection()
        if selection is not None:
            sx1, sy1 = self.view().to_widget_coords(selection.x, selection.y)
            sx2, sy2 = self.view().to_widget_coords(
                selection.x + selection.width,
                selection.y + selection.height,
            )

            # If we are dragging, a corner cursor must stay as a corner cursor,
            # a left/right cursor must stay as left/right,
            # and a top/bottom cursor must stay as top/bottom
            if self.dragging:
                self._update_dragged_edge("x", x, sx1, sx2)
                self._update_dragged_edge("y", y, sy1, sy2)
                if self.h_edge == "mid":
                    if self.v_edge == "mid":
                        self.h_edge = "upper"
                        self.v_edge = "upper"
                        self.drag_start = {"x": x, "y": y}

                    elif self.drag_start.get("x") is None:
                        self.drag_start["x"] = sx2 if self.v_edge == "lower" else sx1

                elif self.v_edge == "mid" and self.drag_start.get("y") is None:
                    self.drag_start["y"] = sy2 if self.h_edge == "lower" else sy1

            else:
                self._update_undragged_edge("h_edge", (x, y, sx1, sy1, sx2, sy2))
                self._update_undragged_edge("v_edge", (y, x, sy1, sx1, sy2, sx2))

        elif self.dragging:
            self.drag_start = {"x": x, "y": y}
            self.h_edge, self.v_edge = ("upper", "upper")

        else:
            self.h_edge, self.v_edge = ("mid", "mid")

        return cursorhash[cast("str", self.h_edge)][cast("str", self.v_edge)]

    def _update_dragged_edge(
        self, direction: str, s: float, s1: float, s2: float
    ) -> None:
        edge = ("h" if direction == "x" else "v") + "_edge"
        if getattr(self, edge) == "lower":
            if direction in self.drag_start and self.drag_start[direction] is not None:
                if s > cast("float", self.drag_start[direction]):
                    setattr(self, edge, "upper")
                else:
                    setattr(self, edge, "lower")
            else:
                self.drag_start[direction] = s2
                setattr(self, edge, "lower")
        elif getattr(self, edge) == "upper":
            if direction in self.drag_start and self.drag_start[direction] is not None:
                if s < cast("float", self.drag_start[direction]):
                    setattr(self, edge, "lower")
                else:
                    setattr(self, edge, "upper")
            else:
                self.drag_start[direction] = s1
                setattr(self, edge, "upper")

    def _update_undragged_edge(
        self, edge: str, coords: tuple[float, float, float, float, float, float]
    ) -> None:
        x, y, sx1, sy1, sx2, sy2 = coords
        setattr(self, edge, "mid")
        if sy1 < y < sy2:
            if sx1 - CURSOR_PIXELS < x < sx1 + CURSOR_PIXELS:
                setattr(self, edge, "lower")

            elif sx2 - CURSOR_PIXELS < x < sx2 + CURSOR_PIXELS:
                setattr(self, edge, "upper")

    def get_selection(self) -> Gdk.Rectangle | None:
        """Get the selection from the view."""
        return self.view().get_selection()

    def set_selection(self, *args: object) -> None:
        """Set the selection in the view."""
        self.view().set_selection(*args)


class SelectorDragger(Tool):
    """Select with LMB, drag with MMB."""

    mode = SELECTORDRAGGER_TOOL

    def __init__(self, view: ImageView) -> None:
        """Initialise SelectorDragger."""
        super().__init__(view)
        self._selector = Selector(view)
        self._dragger = Dragger(view)
        self._tool = self._selector

    @override
    def handles_button(self, button: int) -> bool:
        """Return whether the combined tool acts on the given button."""
        return button in (Gdk.BUTTON_PRIMARY, Gdk.BUTTON_MIDDLE)

    @override
    def button_pressed(self, button: int, x: float, y: float) -> bool:
        """React to button-press events from the view."""
        # left mouse button
        if button == 1:
            self._tool = self._selector
        elif button == Gdk.BUTTON_MIDDLE:
            self._tool = self._dragger
        else:
            return False
        return self._tool.button_pressed(button, x, y)

    @override
    def button_released(self, button: int, x: float, y: float) -> None:
        """React to button-release events from the view."""
        self._tool.button_released(button, x, y)
        self._tool = self._selector

    @override
    def motion(self, x: float, y: float) -> None:
        """React to motion events from the view."""
        self._tool.motion(x, y)

    @override
    def cursor_type_at_point(self, x: float, y: float) -> str | None:
        """Given the coordinates, return the cursor type."""
        return self._tool.cursor_type_at_point(x, y)


MIN_ZOOM = 0.001
MAX_ZOOM = 100
SCROLL_IDLE_TIMEOUT = 150


class ImageView(Gtk.DrawingArea):
    """ImageView widget."""

    __gtype_name__ = "GtkImageView"
    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "zoom-changed": (GObject.SignalFlags.RUN_FIRST, None, (float,)),
        "offset-changed": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                int,
                int,
            ),
        ),
        "selection-changed": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (Gdk.Rectangle,),
        ),
        # "tool-changed": (GObject.SignalFlags.RUN_FIRST, None, (Tool,)),
        "tool-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "dnd-start": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                float,
                float,
                int,  # button
            ),
        ),
    }
    pixbuf = GObject.Property(
        type=GdkPixbuf.Pixbuf, nick="pixbuf", blurb="Pixbuf to be shown"
    )

    @property_(type=Gdk.Rectangle, nick="Image offset", blurb="Gdk.Rectangle of x, y")
    def offset(self) -> Gdk.Rectangle | None:
        """Getter for offset attribute."""
        return self._offset

    @offset.setter
    def offset(self, newval: Gdk.Rectangle | None) -> None:
        """Setter for offset attribute."""
        if newval is None:
            self._offset = None
            return
        self._set_offset(newval, widget_allocation(self))

    def _set_offset(self, newval: Gdk.Rectangle, allocation: Gdk.Rectangle) -> None:
        """Store the offset, clamped against the given allocation."""
        if self.get_pixbuf() is None:
            return

        if allocation.width <= 0 or allocation.height <= 0:
            # Unmapped (e.g. a hidden notebook page): a clamp here would run
            # against a dead allocation and destroy the pushed offset. Store
            # it unclamped; do_size_allocate() re-clamps it on allocation.
            self._offset = newval
            return

        # Convert the widget size to image scale to make the comparisons easier
        allocation.width, allocation.height = self.to_image_distance(
            allocation.width, allocation.height
        )
        pixbuf_size = self.get_pixbuf_size()
        newval.x = _clamp_direction(newval.x, allocation.width, pixbuf_size.width)
        newval.y = _clamp_direction(newval.y, allocation.height, pixbuf_size.height)

        if (
            self._offset is None
            or newval.x != self._offset.x
            or newval.y != self._offset.y
        ):
            self._offset = newval
            self.emit("offset-changed", newval.x, newval.y)
            self.queue_draw()

    _zoom = 1.0

    @property_(
        type=float,
        default=1,
        nick="zoom",
        blurb="zoom level",
    )
    def zoom(self) -> float:
        """Getter for zoom attribute."""
        return self._zoom

    @zoom.setter
    def zoom(self, value: float) -> None:
        """Setter for zoom attribute."""
        value = min(value, MAX_ZOOM)
        value = max(value, MIN_ZOOM)
        if value != self._zoom:
            self._zoom = value
            self.emit("zoom-changed", value)
            self.queue_draw()

    zoom_step = GObject.Property(
        type=float,
        minimum=1,
        maximum=10,
        default=2,
        nick="Zoom step",
        blurb="Zoom coefficient for every scrolling step",
    )
    resolution_ratio = GObject.Property(
        type=float,
        minimum=0.0001,
        maximum=1000,
        default=1,
        nick="resolution-ratio",
        blurb="Ratio of x-resolution/y-resolution",
    )
    tool = GObject.Property(type=object, nick="tool", blurb="Active Tool")

    _tool_mode = SELECTORDRAGGER_TOOL

    @property_(
        type=str,
        default=SELECTORDRAGGER_TOOL,
        nick="tool-mode",
        blurb="Identifier of the active tool",
    )
    def tool_mode(self) -> str:
        """Getter for the active tool identifier."""
        return self._tool_mode

    @tool_mode.setter
    def tool_mode(self, value: str) -> None:
        """Setter for the active tool identifier."""
        if value != self._tool_mode:
            self._tool_mode = value

    selection = GObject.Property(
        type=Gdk.Rectangle, nick="Selection", blurb="Gdk.Rectangle of selected region"
    )
    zoom_is_fit = GObject.Property(
        type=bool,
        default=True,
        nick="Zoom is fit",
        blurb="Whether the zoom factor is automatically calculated to fit the window",
    )
    zoom_to_fit_limit = GObject.Property(
        type=float,
        minimum=0.0001,
        maximum=MAX_ZOOM,
        default=MAX_ZOOM,
        nick="Zoom to fit limit",
        blurb="When zooming automatically, don't zoom more than this",
    )
    interpolation = GObject.Property(
        type=int,
        default=cairo.FILTER_GOOD,
        nick="interpolation",
        blurb="Interpolation method to use, from cairo.Filter. See https://www.cairographics.org"
        "/documentation/pycairo/3/reference/constants.html#cairo-filter",
    )

    def _draw_func(
        self, _area: Gtk.DrawingArea, context: object, _width: int, _height: int
    ) -> None:
        """GTK4 draw function."""
        allocation = widget_allocation(self)
        pixbuf = self.get_pixbuf()
        ratio = self.get_resolution_ratio()
        self.add_css_class("imageview")
        self.add_css_class(STYLE_CLASS_BACKGROUND)
        style = self.get_style_context()
        Gtk.render_background(
            style,
            context,
            allocation.x,
            allocation.y,
            allocation.width,
            allocation.height,
        )
        self.remove_css_class(STYLE_CLASS_BACKGROUND)
        offset = self.get_offset()
        if pixbuf is None or offset is None:
            # Without an offset the image position is undefined; render the
            # background only rather than crash (see to_widget_coords).
            return

        # Clip to viewport to avoid rendering off-screen pixels
        context.save()
        context.rectangle(0, 0, allocation.width, allocation.height)
        context.clip()

        if pixbuf.get_has_alpha():
            # '.imageview' affects also area outside of the image. But only
            # when background-image is specified. background-color seems to
            # have no effect there. Probably a bug in Gtk? Either way, this is
            # why need a special class 'transparent' to match the correct area
            # inside the image where both image and color work.
            self.add_css_class("transparent")
            style = self.get_style_context()
            x1, y1 = self.to_widget_coords(0, 0)
            x2, y2 = self.to_widget_coords(pixbuf.get_width(), pixbuf.get_height())
            Gtk.render_background(style, context, x1, y1, x2 - x1, y2 - y1)
            self.remove_css_class("transparent")

        zoom = self.get_zoom() / self.get_scale_factor()
        context.scale(zoom / ratio, zoom)
        context.translate(offset.x, offset.y)
        surface = self._get_or_create_surface(pixbuf)
        context.set_source_surface(surface, 0, 0)
        context.get_source().set_filter(self._get_adaptive_filter())
        context.paint()
        context.restore()

        selection = self.get_selection()
        if selection is not None:
            x, y = self.to_widget_coords(selection.x, selection.y)
            x2, y2 = self.to_widget_coords(
                selection.x + selection.width, selection.y + selection.height
            )
            w = x2 - x
            h = y2 - y
            if w <= 0 or h <= 0:
                return
            self.add_css_class(STYLE_CLASS_RUBBERBAND)
            style = self.get_style_context()
            Gtk.render_background(style, context, x, y, w, h)
            Gtk.render_frame(style, context, x, y, w, h)
            self.remove_css_class(STYLE_CLASS_RUBBERBAND)

    def _button_pressed(
        self, gesture: Gtk.GestureClick, _n_press: int, x: float, y: float
    ) -> None:
        """Respond to the button_press gesture."""
        tool = self.get_tool()
        button = gesture.get_current_button()
        if tool.handles_button(button):
            tool.button_pressed(button, x, y)

    def _button_released(
        self, gesture: Gtk.GestureClick, _n_press: int, x: float, y: float
    ) -> None:
        """Respond to the button_release gesture."""
        tool = self.get_tool()
        button = gesture.get_current_button()
        if tool.handles_button(button):
            tool.button_released(button, x, y)

    def _motion(
        self, _controller: Gtk.EventControllerMotion, x: float, y: float
    ) -> None:
        """Respond to the motion controller."""
        self._pointer = (x, y)
        self.update_cursor(x, y)
        self.get_tool().motion(x, y)

    def _arm_scroll_timeout(self) -> None:
        """Reset the idle timer that ends scroll-zoom fast rendering."""
        if self._scroll_timeout is not None:
            GLib.source_remove(self._scroll_timeout)
        self._scroll_timeout = GLib.timeout_add(SCROLL_IDLE_TIMEOUT, self._scroll_idle)

    def _scroll_idle(self) -> bool:
        """Return to high-quality rendering when the scroll burst stops."""
        self._scroll_timeout = None
        if self.get_root() is None:
            return cast("bool", (GLib.SOURCE_REMOVE))
        self.set_interacting(interacting=False)
        return cast("bool", (GLib.SOURCE_REMOVE))

    def _scroll(
        self, _controller: Gtk.EventControllerScroll, _dx: float, dy: float
    ) -> bool:
        """Respond to the scroll controller."""
        x, y = self._pointer
        image_x, image_y = self.to_image_coords(x, y)
        if image_x is None:
            return False
        self.set_interacting(interacting=True)
        self._arm_scroll_timeout()
        self.setzoom_is_fit(zoom_to_fit=False)
        if dy < 0:
            zoom = self.get_zoom() * self.zoom_step
        else:
            zoom = self.get_zoom() / self.zoom_step

        # set the offset so that the point under the mouse stays under the mouse
        # after the zoom
        self._set_zoom(zoom)
        ratio = self.get_resolution_ratio()
        factor = self.get_scale_factor()
        offset_x = x / zoom * factor * ratio - image_x
        offset_y = y / zoom * factor - image_y
        self.set_offset(offset_x, offset_y)
        return True

    @override
    def do_size_allocate(self, width: int, height: int, baseline: int) -> None:
        """Respond to a new allocation (replaces the GTK3 configure event).

        GTK4 widgets have no width/height properties, so the
        notify::width/height approach cannot work; the vfunc is the
        canonical replacement. Chain up first, then re-apply the fit and
        re-clamp any offset that was stored while the allocation was
        unusable. The width/height arguments are authoritative: a direct
        vfunc call does not update get_allocation().
        """
        Gtk.DrawingArea.do_size_allocate(self, width, height, baseline)
        if self.zoom_is_fit:
            self.zoom_to_box(self.get_pixbuf_size())
        if self._offset is not None and self.get_pixbuf() is not None:
            allocation = Gdk.Rectangle()
            allocation.width, allocation.height = width, height
            rect = Gdk.Rectangle()
            rect.x, rect.y = self._offset.x, self._offset.y
            self._set_offset(rect, allocation)

    @override
    def do_unrealize(self) -> None:
        """Cancel the scroll-idle timer when the widget is unrealized."""
        if getattr(self, "_scroll_timeout", None) is not None:
            GLib.source_remove(self._scroll_timeout)
            self._scroll_timeout = None
        Gtk.Widget.do_unrealize(self)

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise ."""
        super().__init__(*args, **kwargs)

        # GTK4: draw via a draw function and handle input with controllers
        # (the GTK3 draw/button/motion/scroll/configure signals are gone).
        self.set_draw_func(self._draw_func)

        # button=0 listens to any button; the default (primary only) silently
        # dropped middle-click presses and stopped the combined tool from
        # panning after the GTK3->4 migration.
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self._button_pressed)
        click.connect("released", self._button_released)
        self.add_controller(click)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._motion)
        self.add_controller(motion)

        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)

        # Last known pointer position in widget coordinates (the scroll
        # controller provides deltas but no coordinates).
        self._pointer: tuple[float, float] = (0.0, 0.0)
        if self.tool is None:
            self.tool = SelectorDragger(self)
        self.tool_mode = self.get_tool().mode
        self._cached_surface = None
        self._cached_pixbuf_id = None
        self._offset = None
        self._interacting = False
        self._scroll_timeout = None
        # A real minimum size: without one a GtkPaned divider position can
        # allocate this widget to invisibility.
        self.set_content_width(VIEWER_MIN_SIZE)
        self.set_content_height(VIEWER_MIN_SIZE)

    def set_pixbuf(
        self, pixbuf: GdkPixbuf.Pixbuf | None, *, zoom_to_fit: bool = False
    ) -> None:
        """Set pixbuf, optionally zooming to fit."""
        self.pixbuf = pixbuf
        self._cached_surface = None
        self._cached_pixbuf_id = id(pixbuf) if pixbuf else None
        self.setzoom_is_fit(zoom_to_fit=zoom_to_fit)
        if not zoom_to_fit:
            self.set_offset(0, 0)
        self.queue_draw()

    def get_pixbuf(self) -> GdkPixbuf.Pixbuf | None:
        """Return current pixbuf."""
        return self.pixbuf

    def get_pixbuf_size(self) -> Gdk.Rectangle | None:
        """Return size of current pixbuf."""
        pixbuf = self.get_pixbuf()
        if pixbuf is None:
            return None
        size = Gdk.Rectangle()
        size.width, size.height = pixbuf.get_width(), pixbuf.get_height()
        return size

    def _get_or_create_surface(self, pixbuf: GdkPixbuf.Pixbuf) -> cairo.ImageSurface:
        """Cache the Cairo surface to avoid repeated pixbuf conversions."""
        if self._cached_surface is None or id(pixbuf) != self._cached_pixbuf_id:
            width, height = pixbuf.get_width(), pixbuf.get_height()
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
            ctx = cairo.Context(surface)
            Gdk.cairo_set_source_pixbuf(ctx, pixbuf, 0, 0)
            ctx.paint()
            self._cached_surface = surface
            self._cached_pixbuf_id = id(pixbuf)
        return cast("cairo.ImageSurface", (self._cached_surface))

    def _get_adaptive_filter(self) -> cairo.Filter:
        """Use faster filtering while interacting, better quality when static."""
        if self.get_interacting():
            return cairo.FILTER_FAST
        return self.get_interpolation()

    def set_zoom(self, zoom: float) -> None:
        """Set the zoom via the public API, disabling zoom-to-fit."""
        self.setzoom_is_fit(zoom_to_fit=False)
        self._set_zoom_no_center(zoom)

    def _set_zoom(self, zoom: float) -> None:
        self.zoom = zoom

    def get_zoom(self) -> float:
        """Return current zoom."""
        return self.zoom

    def to_widget_coords(self, x: float, y: float) -> tuple[float, float]:
        """Convert x, y in image coords to widget coords."""
        zoom = self.get_zoom()
        ratio = self.get_resolution_ratio()
        offset = self.get_offset()
        if offset is None:
            # No offset yet (e.g. a pixbuf set before the first allocation):
            # treat the origin as unshifted so callers never crash.
            offset = Gdk.Rectangle()
        factor = self.get_scale_factor()
        return cast(
            "tuple[float, float]",
            ((x + offset.x) * zoom / factor / ratio, (y + offset.y) * zoom / factor),
        )

    def to_image_coords(
        self, x: float, y: float
    ) -> tuple[float, float] | tuple[None, None]:
        """Convert x, y in widget coords to image coords."""
        zoom = self.get_zoom()
        ratio = self.get_resolution_ratio()
        offset = self.get_offset()
        if offset is None:
            return None, None
        factor = self.get_scale_factor()
        return cast(
            "tuple[float, float] | tuple[None, None]",
            (x * factor / zoom * ratio - offset.x, y * factor / zoom - offset.y),
        )

    def to_image_distance(self, x: float, y: float) -> tuple[float, float]:
        """Convert x, y in widget distance to image distance."""
        zoom = self.get_zoom()
        ratio = self.get_resolution_ratio()
        factor = self.get_scale_factor()
        return cast(
            "tuple[float, float]", (x * factor / zoom * ratio, y * factor / zoom)
        )

    def _set_zoom_with_center(
        self, zoom: float, center_x: float, center_y: float
    ) -> None:
        allocation = widget_allocation(self)
        ratio = self.get_resolution_ratio()
        factor = self.get_scale_factor()
        offset_x = allocation.width * factor / 2 / zoom * ratio - center_x
        offset_y = allocation.height * factor / 2 / zoom - center_y
        self._set_zoom(zoom)
        self.set_offset(offset_x, offset_y)

    def _set_zoom_no_center(self, zoom: float) -> None:
        allocation = widget_allocation(self)
        center_x, center_y = self.to_image_coords(
            allocation.width / 2, allocation.height / 2
        )
        self._set_zoom_with_center(
            zoom, cast("float", center_x), cast("float", center_y)
        )

    def setzoom_is_fit(self, *, zoom_to_fit: bool, limit: float | None = None) -> None:
        """Zoom to fit current pixbuf."""
        self.zoom_is_fit = zoom_to_fit
        if limit is not None:
            self.zoom_to_fit_limit = limit

        if zoom_to_fit:
            self.zoom_to_box(self.get_pixbuf_size())

    def zoom_to_box(
        self, box: Gdk.Rectangle | None, additional_factor: float | None = None
    ) -> None:
        """Zoom to fit given box, with an optional factor for a border."""
        if box is None:
            return
        if additional_factor is None:
            additional_factor = 1
        fit_zoom = self._fit_zoom(box)
        if fit_zoom is None:
            return
        ratio = self.get_resolution_ratio()
        self._set_zoom_with_center(
            fit_zoom * additional_factor,
            (box.x + box.width / 2) / ratio,
            box.y + box.height / 2,
        )

    def _fit_zoom(self, box: Gdk.Rectangle) -> float | None:
        """Return the zoom at which box fills the allocation, or None.

        None means the view cannot fit the box right now: the widget has no
        usable allocation yet, or the box is degenerate. The result includes
        the scale factor, so it can be used directly as a zoom value.
        """
        allocation = widget_allocation(self)
        if allocation.width <= 0 or allocation.height <= 0:
            # GTK4 gives an unallocated widget a 0x0 allocation (GTK3 used
            # 1x1). Zooming to fit now would divide by zero; the
            # do_size_allocate override re-applies it on the first
            # allocation.
            return None
        if box.width <= 0 or box.height <= 0:
            # A degenerate slice (some hOCR words carry a 0x0 box) cannot be
            # fitted; leave the view as it is.
            return None
        ratio = self.get_resolution_ratio()
        limit = self.zoom_to_fit_limit
        sc_factor_w = min(limit, allocation.width / box.width) * ratio
        sc_factor_h = min(limit, allocation.height / box.height)
        return cast("float", min(sc_factor_w, sc_factor_h) * self.get_scale_factor())

    def zoom_to_selection(self, context_factor: float) -> None:
        """Zoom to fit current selection, with an optional factor for a border."""
        self.zoom_to_box(self.get_selection(), context_factor)

    def focus_on_box(
        self, box: Gdk.Rectangle | None, text_height: float, level: float
    ) -> None:
        """Zoom so box's text is legible, but keep the whole box visible."""
        if box is None or text_height <= 0:
            return
        fit_zoom = self._fit_zoom(box)
        if fit_zoom is None:
            return
        target_zoom = FOCUS_TEXT_HEIGHT * level * self.get_scale_factor() / text_height
        zoom = min(target_zoom, fit_zoom * (1 - FOCUS_MARGIN), self.zoom_to_fit_limit)
        ratio = self.get_resolution_ratio()
        self._set_zoom_with_center(
            max(MIN_ZOOM, min(MAX_ZOOM, zoom)),
            (box.x + box.width / 2) / ratio,
            box.y + box.height / 2,
        )
        self.setzoom_is_fit(zoom_to_fit=False)

    def getzoom_is_fit(self) -> bool:
        """Return value of zoom_to_fit property."""
        return cast("bool", (self.zoom_is_fit))

    def zoom_in(self) -> None:
        """Zoom in one step."""
        self.setzoom_is_fit(zoom_to_fit=False)
        self._set_zoom_no_center(self.get_zoom() * self.zoom_step)

    def zoom_out(self) -> None:
        """Zoom out one step."""
        self.setzoom_is_fit(zoom_to_fit=False)
        self._set_zoom_no_center(self.get_zoom() / self.zoom_step)

    def zoom_to_fit(self) -> None:
        """Set zoom-to-fit property True."""
        self.setzoom_is_fit(zoom_to_fit=True)

    def set_fitting(self, *, value: bool) -> None:
        """Set zoom-to-fit property."""
        self.setzoom_is_fit(zoom_to_fit=value)

    def set_offset(self, offset_x: float, offset_y: float) -> None:
        """Set offset (pan)."""
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(offset_x), int(offset_y), 0, 0
        self.offset = rect

    def get_offset(self) -> Gdk.Rectangle | None:
        """Get current offset (pan)."""
        return self.offset

    def get_viewport(self) -> Gdk.Rectangle:
        """Get current viewport."""
        allocation = widget_allocation(self)
        pixbuf = self.get_pixbuf()
        viewport = Gdk.Rectangle()
        if pixbuf is not None:
            viewport.x, viewport.y = self.to_image_coords(0, 0)
            viewport.width, viewport.height = self.to_image_distance(
                allocation.width, allocation.height
            )
        else:
            viewport.width, viewport.height = allocation.width, allocation.height
        return viewport

    def set_tool(self, tool: Tool) -> None:
        """Set tool."""
        if not isinstance(tool, Tool):
            msg = "invalid set_tool call"
            raise TypeError(msg)
        self.tool = tool
        self.tool_mode = tool.mode
        if self.get_selection() is not None:
            self.queue_draw()
        self.emit("tool-changed", tool)

    def get_tool(self) -> Tool:
        """Get current tool."""
        return cast("Tool", (self.tool))

    def set_selection(self, selection: Gdk.Rectangle | None) -> None:
        """Set selection."""
        if (self.selection is not None) or (selection is not None):
            if selection is not None:
                pixbuf_size = self.get_pixbuf_size()
                if pixbuf_size is None:
                    return
                if selection.x < 0:
                    selection.width += selection.x
                    selection.x = 0

                if selection.y < 0:
                    selection.height += selection.y
                    selection.y = 0

                if selection.x + selection.width > pixbuf_size.width:
                    selection.width = pixbuf_size.width - selection.x

                if selection.y + selection.height > pixbuf_size.height:
                    selection.height = pixbuf_size.height - selection.y

                # Clamping must never yield a negative width/height: a fully
                # out-of-bounds selection clamps to zero area, never negative.
                selection.width = max(selection.width, 0)
                selection.height = max(selection.height, 0)

            self.selection = selection
            self.queue_draw()
            self.emit("selection-changed", selection)

    def get_selection(self) -> Gdk.Rectangle | None:
        """Get current selection."""
        return self.selection

    def set_resolution_ratio(self, ratio: float) -> None:
        """Set ratio between x and y resolutions."""
        self.resolution_ratio = ratio
        if self.zoom_is_fit:
            self.zoom_to_box(self.get_pixbuf_size())
        self.queue_draw()

    def get_resolution_ratio(self) -> float:
        """Get ratio between x and y resolutions."""
        return cast("float", (self.resolution_ratio))

    def update_cursor(self, x: float, y: float) -> None:
        """Update cursor based on given coords."""
        pixbuf_size = self.get_pixbuf_size()
        if pixbuf_size is None:
            return
        cursor = self.get_tool().cursor_at_point(x, y)
        if cursor is not None:
            self.set_cursor(cursor)

    def set_interacting(self, *, interacting: bool) -> None:
        """Set whether the user is actively manipulating the view."""
        if interacting != self._interacting:
            self._interacting = interacting
            self.queue_draw()

    def get_interacting(self) -> bool:
        """Return whether the user is actively manipulating the view."""
        return cast("bool", (self._interacting))

    def set_interpolation(self, interpolation: cairo.Filter) -> None:
        """Set interpolation method."""
        self.interpolation = interpolation
        self.queue_draw()

    def get_interpolation(self) -> cairo.Filter:
        """Get current interpolation method."""
        return cast("cairo.Filter", (self.interpolation))


def _clamp_direction(offset: float, allocation: float, pixbuf_size: float) -> float:
    # Centre the image if it is smaller than the widget
    if allocation > pixbuf_size:
        offset = (allocation - pixbuf_size) / 2

    # Otherwise don't allow the LH/top edge of the image to be visible
    elif offset > 0:
        offset = 0

    # Otherwise don't allow the RH/bottom edge of the image to be visible
    elif offset < allocation - pixbuf_size:
        offset = allocation - pixbuf_size

    return offset

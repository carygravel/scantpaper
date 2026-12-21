"""Plain geometry, hit-testing, and reading-order helpers for the canvas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypeVar

if TYPE_CHECKING:
    from collections.abc import Sequence


class _RectangleLike(Protocol):
    x: float
    y: float
    width: float
    height: float


class _BboxLike(Protocol):
    @property
    def bbox(self) -> _RectangleLike | None:
        """Return the box rectangle."""

    def get_children(self) -> Sequence[_BboxLike]:
        """Return child boxes."""


class _NodeLike(Protocol):
    def get_children(self) -> Sequence[_BboxLike]:
        """Return child boxes."""


class _CentroidLike(Protocol):
    def get_centroid(self) -> tuple[float, float]:
        """Return the box centroid."""


_T = TypeVar("_T")


@dataclass(frozen=True)
class ViewTransform:
    """Image-to-widget scale and offset used for pointer conversions."""

    scale_x: float
    scale_y: float
    offset_x: float
    offset_y: float


def rect_to_bbox_array(x: float, y: float, width: float, height: float) -> list[int]:
    """Return hOCR bounding-box corners from a rectangle's geometry."""
    return [int(x), int(y), int(x + width), int(y + height)]


def clamp_direction(offset: float, allocation: float, pixbuf_size: float) -> float:
    """Centre the image if it is smaller than the widget, else clamp its offset."""
    if allocation > pixbuf_size:
        offset = (allocation - pixbuf_size) / 2
    elif offset > 0:
        offset = 0
    elif offset < allocation - pixbuf_size:
        offset = allocation - pixbuf_size
    return offset


def clamp_zoom(zoom: float, minimum: float, maximum: float) -> float:
    """Clamp a zoom factor to the supported range."""
    return max(min(zoom, maximum), minimum)


def scroll_zoom(
    current_zoom: float, delta: float, minimum: float, maximum: float
) -> float:
    """Return the zoom after a scroll delta (negative scrolls in)."""
    zoom = current_zoom * 2 if delta < 0 else current_zoom / 2
    return clamp_zoom(zoom, minimum, maximum)


def reading_order_neighbours(
    bbox: _T, words: Sequence[_T]
) -> tuple[_T | None, _T | None]:
    """Return the following and preceding entries around bbox by identity."""
    for i, word in enumerate(words):
        if word is bbox:
            following = words[i + 1] if i + 1 < len(words) else None
            preceding = words[i - 1] if i > 0 else None
            return following, preceding
    return None, None


def find_bbox_at(
    item: _NodeLike | _BboxLike | None, x: float, y: float
) -> _BboxLike | None:
    """Return the deepest box containing point (x, y)."""
    if item is None:
        return None
    found: _BboxLike | None = None
    for child in item.get_children():
        if child.bbox is None:
            continue
        bx = child.bbox.x
        by = child.bbox.y
        if bx <= x <= bx + child.bbox.width and by <= y <= by + child.bbox.height:
            found = child
            deeper = find_bbox_at(child, x, y)
            if deeper is not None:
                found = deeper
    return found


def stack_insertion_index(
    children: Sequence[_CentroidLike],
    *,
    horizontal: bool,
    x: float,
    y: float,
) -> int:
    """Return the binary-search insertion index for a new box centroid."""
    lo = 0
    r = len(children) - 1
    axis = 0 if horizontal else 1
    target = x if axis == 0 else y
    while lo <= r:
        middle = (lo + r) // 2
        boxpos = children[middle].get_centroid()[axis]
        if boxpos > target:
            r = middle - 1
        else:
            lo = middle + 1
    return lo


def image_point_from_widget(
    widget_x: float, widget_y: float, transform: ViewTransform
) -> tuple[float, float]:
    """Invert the image-to-widget transform for a pointer position."""
    return (
        widget_x / transform.scale_x - transform.offset_x,
        widget_y / transform.scale_y - transform.offset_y,
    )


def widget_to_image_bounds(
    x1: float, y1: float, x2: float, y2: float, transform: ViewTransform
) -> tuple[int, int, int, int]:
    """Return a rounded image-coordinate rectangle spanning two widget points."""
    image_x1 = min(x1, x2) / transform.scale_x - transform.offset_x
    image_y1 = min(y1, y2) / transform.scale_y - transform.offset_y
    image_x2 = max(x1, x2) / transform.scale_x - transform.offset_x
    image_y2 = max(y1, y2) / transform.scale_y - transform.offset_y
    return (
        int(image_x1 + 0.5),
        int(image_y1 + 0.5),
        int(image_x2 - image_x1 + 0.5),
        int(image_y2 - image_y1 + 0.5),
    )

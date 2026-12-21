"""Unit tests for plain canvas geometry and hit-testing helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from scantpaper.canvas_geometry import (
    ViewTransform,
    clamp_direction,
    clamp_zoom,
    find_bbox_at,
    image_point_from_widget,
    reading_order_neighbours,
    rect_to_bbox_array,
    scroll_zoom,
    stack_insertion_index,
    widget_to_image_bounds,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass
class FakeRect:
    """Minimal rectangle used by the hit-testing fake tree."""

    x: float
    y: float
    width: float
    height: float


@dataclass
class FakeBox:
    """Minimal hierarchical box with an optional rectangle."""

    bbox: FakeRect | None
    children: list[FakeBox] = field(default_factory=list)

    def get_children(self) -> Sequence[FakeBox]:
        """Return child boxes."""
        return self.children

    def get_centroid(self) -> tuple[float, float]:
        """Return the centroid of the rectangle."""
        assert self.bbox is not None
        return (
            self.bbox.x + self.bbox.width / 2,
            self.bbox.y + self.bbox.height / 2,
        )


def test_rect_to_bbox_array_truncates_coordinates() -> None:
    """Rectangle geometry becomes integer hOCR corners."""
    assert rect_to_bbox_array(1.9, 2.1, 10.8, 20.2) == [1, 2, 12, 22]


def test_clamp_direction_centres_clamps_and_keeps_inside() -> None:
    """Offsets centre a smaller image, clamp at edges, or stay unchanged."""
    assert clamp_direction(10, 200, 50) == 75
    assert clamp_direction(20, 100, 150) == 0
    assert clamp_direction(-200, 100, 150) == -50
    assert clamp_direction(-10, 100, 150) == -10


def test_clamp_and_scroll_zoom() -> None:
    """Zoom clamps to the bounds and scroll halves or doubles before clamping."""
    assert clamp_zoom(0.0001, 0.001, 15) == 0.001
    assert clamp_zoom(99, 0.001, 15) == 15
    assert clamp_zoom(2, 0.001, 15) == 2
    assert scroll_zoom(2, -1, 0.001, 15) == 4
    assert scroll_zoom(2, 1, 0.001, 15) == 1
    assert scroll_zoom(10, -1, 0.001, 15) == 15


def test_reading_order_neighbours_uses_identity() -> None:
    """Neighbours are read from identity matches, preferring the next word."""
    first = FakeBox(FakeRect(0, 0, 1, 1))
    middle = FakeBox(FakeRect(1, 0, 1, 1))
    last = FakeBox(FakeRect(2, 0, 1, 1))
    equal_but_distinct = FakeBox(FakeRect(1, 0, 1, 1))

    assert reading_order_neighbours(middle, [first, middle, last]) == (last, first)
    assert reading_order_neighbours(last, [first, middle, last]) == (None, middle)
    assert reading_order_neighbours(first, [first, middle, last]) == (middle, None)
    assert reading_order_neighbours(equal_but_distinct, [first, middle, last]) == (
        None,
        None,
    )


def test_find_bbox_at_returns_deepest_containing_box() -> None:
    """Hit testing skips empty boxes and returns the deepest match."""
    leaf = FakeBox(FakeRect(10, 10, 20, 20))
    parent = FakeBox(FakeRect(0, 0, 100, 100), [leaf, FakeBox(None)])
    root = FakeBox(FakeRect(0, 0, 500, 500), [parent])

    assert find_bbox_at(root, 15, 15) is leaf
    assert find_bbox_at(root, 90, 90) is parent
    assert find_bbox_at(root, 600, 600) is None
    assert find_bbox_at(None, 0, 0) is None


def test_find_bbox_at_keeps_deeper_match_when_present() -> None:
    """A nested hit replaces the outer hit; the deepest container wins."""
    leaf = FakeBox(FakeRect(10, 10, 5, 5))
    parent = FakeBox(FakeRect(0, 0, 50, 50), [leaf])
    root = FakeBox(FakeRect(0, 0, 100, 100), [parent])

    assert find_bbox_at(root, 12, 12) is leaf


def test_stack_insertion_index_binary_search() -> None:
    """Insertion indices follow the x axis for lines and y otherwise."""
    children = [
        FakeBox(FakeRect(0, 0, 10, 10)),
        FakeBox(FakeRect(20, 20, 10, 10)),
        FakeBox(FakeRect(40, 40, 10, 10)),
    ]
    assert stack_insertion_index(children, horizontal=True, x=0, y=0) == 0
    assert stack_insertion_index(children, horizontal=True, x=5, y=0) == 1
    assert stack_insertion_index(children, horizontal=True, x=25, y=0) == 2
    assert stack_insertion_index(children, horizontal=True, x=50, y=0) == 3
    assert stack_insertion_index(children, horizontal=False, x=0, y=25) == 2
    assert stack_insertion_index([], horizontal=True, x=0, y=0) == 0


def test_view_transform_conversions() -> None:
    """Pointer positions invert scale and offset into image coordinates."""
    transform = ViewTransform(scale_x=2, scale_y=4, offset_x=0, offset_y=0)
    assert image_point_from_widget(14, 8, transform) == (7, 2)
    assert widget_to_image_bounds(14, 8, 4, 2, transform) == (2, 1, 5, 2)
    assert widget_to_image_bounds(4, 2, 14, 8, transform) == (2, 1, 5, 2)
    offset = ViewTransform(scale_x=2, scale_y=4, offset_x=5, offset_y=-3)
    assert image_point_from_widget(14, 8, offset) == (2, 5)

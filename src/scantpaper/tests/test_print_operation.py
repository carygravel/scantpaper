"""Tests for the PrintOperation class."""

from __future__ import annotations

from unittest.mock import MagicMock

import gi
import pytest

from scantpaper.const import POINTS_PER_INCH
from scantpaper.print_operation import PrintOperation

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.fixture
def mock_slist() -> MagicMock:
    """Fixture for mock listview."""
    slist = MagicMock()
    # Mock data structure: [page_number, ?, page_object]
    page1 = MagicMock()
    page1.get_pixbuf.return_value.get_width.return_value = 100
    page1.get_pixbuf.return_value.get_height.return_value = 100
    page1.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "pixels")

    page2 = MagicMock()
    page2.get_pixbuf.return_value.get_width.return_value = 100
    page2.get_pixbuf.return_value.get_height.return_value = 100
    page2.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "pixels")

    page3 = MagicMock()
    page3.get_pixbuf.return_value.get_width.return_value = 100
    page3.get_pixbuf.return_value.get_height.return_value = 100
    page3.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "pixels")

    # store numeric ids in data, and mock slist.thread.get_page to return
    # the corresponding page object when called with that id
    slist.data = [[1, "thumb1", 1], [2, "thumb2", 2], [3, "thumb3", 3]]
    pages = {1: page1, 2: page2, 3: page3}
    slist.thread = MagicMock()
    slist.thread.get_page.side_effect = lambda **kw: pages[kw["id"]]
    return slist


def test_init(mock_slist: MagicMock) -> None:
    """Test initialization."""
    settings = Gtk.PrintSettings()
    op = PrintOperation(slist=mock_slist, settings=settings)
    assert op.slist == mock_slist


def test_begin_print_all(mock_slist: MagicMock) -> None:
    """Test begin_print_callback with ALL pages."""
    settings = MagicMock()
    settings.get_print_pages.return_value = Gtk.PrintPages.ALL

    op = PrintOperation(slist=mock_slist, settings=None)
    op.get_print_settings = MagicMock(return_value=settings)
    op.set_n_pages = MagicMock()

    op.begin_print_callback(op, None)

    op.set_n_pages.assert_called_once_with(3)


def test_begin_print_ranges(mock_slist: MagicMock) -> None:
    """Test begin_print_callback with RANGES."""
    settings = MagicMock()
    settings.get_print_pages.return_value = Gtk.PrintPages.RANGES

    # Gtk PageRange is inclusive. 0-0 means page 1.
    page_range = MagicMock()
    page_range.start = 0
    page_range.end = 0
    settings.get_page_ranges.return_value = [page_range]

    op = PrintOperation(slist=mock_slist, settings=None)
    op.get_print_settings = MagicMock(return_value=settings)
    op.set_n_pages = MagicMock()

    op.begin_print_callback(op, None)

    # With current code, range(1, 1) is empty, so 0 pages.
    # This expects the BUG behavior to confirm it.
    # If the bug exists, this will pass with 0.
    # If I want to fix it, I will assert 1 and it will fail.
    # Let's assert 1 to see it fail, validating the bug.
    op.set_n_pages.assert_called_once_with(1)


def test_draw_page(mock_slist: MagicMock, mocker: pytest.MockerFixture) -> None:
    """Test draw_page_callback."""
    op = PrintOperation(slist=mock_slist, settings=None)

    context = MagicMock()
    cr = MagicMock()
    context.get_cairo_context.return_value = cr
    context.get_width.return_value = 200
    context.get_height.return_value = 200

    mock_cairo_set = mocker.patch(
        "scantpaper.print_operation.Gdk.cairo_set_source_pixbuf"
    )

    op.draw_page_callback(op, context, 0)

    cr.scale.assert_called_with(2.0, 2.0)
    mock_cairo_set.assert_called_with(
        cr,
        mock_slist.thread.get_page(id=mock_slist.data[0][2]).get_pixbuf(),
        0,
        0,
    )
    cr.paint.assert_called_once()


def test_draw_page_mapped(mock_slist: MagicMock, mocker: pytest.MockerFixture) -> None:
    """Test draw_page_callback with mapping."""
    op = PrintOperation(slist=mock_slist, settings=None)

    # Simulate mapped pages: print only index 2 (Page 3)
    op.page_list = [2]

    context = MagicMock()
    cr = MagicMock()
    context.get_cairo_context.return_value = cr
    context.get_width.return_value = 100
    context.get_height.return_value = 100

    mock_cairo_set = mocker.patch(
        "scantpaper.print_operation.Gdk.cairo_set_source_pixbuf"
    )

    op.draw_page_callback(op, context, 0)

    # Verify it used page index 2
    page3_pixbuf = mock_slist.thread.get_page(id=mock_slist.data[2][2]).get_pixbuf()
    mock_cairo_set.assert_called_with(cr, page3_pixbuf, 0, 0)


@pytest.mark.parametrize(
    ("iwidth", "iheight", "xres", "yres", "expected_scale"),
    [
        (100, 200, 300, 150, (0.5, 1.0)),  # ratio > 1
        (100, 200, 150, 300, (2.0, 1.0)),  # ratio < 1
        (100, 200, 300, 300, (1.0, 1.0)),  # ratio == 1
    ],
)
def test_draw_page_ratio(
    mocker: pytest.MockerFixture,
    iwidth: int,
    iheight: int,
    xres: int,
    yres: int,
    expected_scale: tuple[float, float],
) -> None:
    """Test draw_page_callback scales correctly for non-1:1 pixel aspect ratios."""
    page = MagicMock()
    page.get_pixbuf.return_value.get_width.return_value = iwidth
    page.get_pixbuf.return_value.get_height.return_value = iheight
    page.resolution = (xres, yres, "pixels")

    slist = MagicMock()
    slist.data = [[1, "thumb1", 1]]
    slist.thread = MagicMock()
    slist.thread.get_page.return_value = page

    op = PrintOperation(slist=slist, settings=None)

    context = MagicMock()
    cr = MagicMock()
    context.get_cairo_context.return_value = cr
    context.get_width.return_value = 200
    context.get_height.return_value = 200

    mocker.patch("scantpaper.print_operation.Gdk.cairo_set_source_pixbuf")

    op.draw_page_callback(op, context, 0)

    cr.scale.assert_called_with(*expected_scale)

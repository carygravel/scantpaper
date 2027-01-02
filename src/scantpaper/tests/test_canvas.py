"""Test Canvas class."""

from __future__ import annotations

import json
import logging
import tempfile
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import cairo
import gi
import pytest

from scantpaper.bboxtree import BBox, Bboxtree
from scantpaper.canvas import (
    EMPTY_LIST,
    HOCR_HEADER,
    LAYOUT_FONT_DESCRIPTION,
    MAX_ZOOM,
    NOT_FOUND,
    Bbox,
    Canvas,
    ListIter,
    Rectangle,
    TreeIter,
    _CanvasRoot,
    button_press_callback,
    hsv2rgb,
    rgb2hsv,
    rgba,
    string2rgb,
)
from scantpaper.const import (
    DRAGGER_TOOL,
    IN_PROCESS_WAIT_MS,
    POINTS_PER_INCH,
    SELECTOR_TOOL,
    SELECTORDRAGGER_TOOL,
    STYLE_CLASS_RUBBERBAND,
    VERSION,
)
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.page import Page
from scantpaper.tests.pixel_helpers import argb32_rgb
from scantpaper.tests.widget_helpers import css_provider

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GLib,
    Gtk,
    Pango,
    PangoCairo,
)

_RUBBERBAND_STYLE_CSS = b"""
.rubberband { color: rgb(50, 60, 220); }
"""

_requires_widget_color = pytest.mark.skipif(
    not hasattr(Gtk.Widget, "get_color"),
    reason="Gtk.Widget.get_color requires GTK 4.10",
)


def assert_rgba_equal(c1: Gdk.RGBA, c2: Gdk.RGBA) -> None:
    """Assert two Gdk.RGBA colors are equal, including opacity."""
    assert c1.red == pytest.approx(c2.red)
    assert c1.green == pytest.approx(c2.green)
    assert c1.blue == pytest.approx(c2.blue)
    assert c1.alpha == pytest.approx(c2.alpha)


def test_rgba_helper_preserves_components() -> None:
    """The RGBA helper keeps every requested component and the alpha value."""
    color = rgba(1.0, 0.25, 0.5, 0.75)
    assert color.red == pytest.approx(1.0)
    assert color.green == pytest.approx(0.25)
    assert color.blue == pytest.approx(0.5)
    assert color.alpha == pytest.approx(0.75)


def test_hsv2rgb_results_are_opaque() -> None:
    """Colour conversion returns opaque colours for both HSV branches."""
    saturated = hsv2rgb({"h": 0, "s": 1.0, "v": 1.0})
    assert (saturated.red, saturated.green, saturated.blue) == pytest.approx(
        (1.0, 0.0, 0.0)
    )
    assert saturated.alpha == pytest.approx(1.0)

    grey = hsv2rgb({"h": 0, "s": 0.0, "v": 0.5})
    assert (grey.red, grey.green, grey.blue) == pytest.approx((0.5, 0.5, 0.5))
    assert grey.alpha == pytest.approx(1.0)


def _gesture(button: int) -> MagicMock:
    """Fake Gtk.GestureClick carrying the button being pressed/released."""
    gesture = MagicMock()
    gesture.get_current_button.return_value = button
    return gesture


def test_color_functions_more() -> None:
    """Test more branches in color conversion."""
    # rgb2hsv gray case (delta < tolerance)
    assert rgb2hsv(rgba(0.5, 0.5, 0.5)) == {"h": 0, "s": 0, "v": 0.5}

    # rgb2hsv green sector
    res = rgb2hsv(rgba(0.1, 0.8, 0.1))
    assert res["h"] == pytest.approx(120)

    # rgb2hsv blue sector
    res = rgb2hsv(rgba(0.1, 0.1, 0.8))
    assert res["h"] == pytest.approx(240)

    # rgb2hsv negative hue wrap
    # if red is max, green < blue
    res = rgb2hsv(rgba(0.8, 0.1, 0.2))
    # delta = 0.7. (0.1-0.2)/0.7 * 60 = -8.57. wrap to 351.43
    assert res["h"] == pytest.approx(360 - 60 * 0.1 / 0.7)

    # hsv2rgb sectors
    # already has some but let's be sure
    # Sector 2: red=p, green=v, blue=t
    c = hsv2rgb({"h": 120, "s": 1.0, "v": 1.0})
    assert_rgba_equal(c, rgba(0, 1, 0))

    # Sector 3: red=p, green=q, blue=v
    c = hsv2rgb({"h": 180, "s": 1.0, "v": 1.0})
    assert_rgba_equal(c, rgba(0, 1, 1))

    # Sector 4: red=t, green=p, blue=v
    c = hsv2rgb({"h": 240, "s": 1.0, "v": 1.0})
    assert_rgba_equal(c, rgba(0, 0, 1))

    # Else sector: red=v, green=p, blue=q
    c = hsv2rgb({"h": 300, "s": 1.0, "v": 1.0})
    assert_rgba_equal(c, rgba(1, 0, 1))


def test_string2rgb() -> None:
    """Test string2rgb color parsing."""
    # named color
    c = string2rgb("red")
    assert c.red == 1.0
    assert c.green == 0.0
    assert c.blue == 0.0
    assert c.alpha == 1.0

    # hex color
    c = string2rgb("#00ff00")
    assert c.red == 0.0
    assert c.green == 1.0
    assert c.blue == 0.0
    assert c.alpha == 1.0

    # rgba with alpha
    c = string2rgb("rgba(0, 0, 255, 0.5)")
    assert c.red == 0.0
    assert c.green == 0.0
    assert c.blue == 1.0
    assert c.alpha == 0.5

    # rgb() syntax
    c = string2rgb("rgb(255, 128, 0)")
    assert c.red == 1.0
    assert c.green == pytest.approx(128.0 / 255.0)
    assert c.blue == 0.0
    assert c.alpha == 1.0


def get_bboxes_and_indices(
    json_string: str,
) -> tuple[list[BBox], list[int]]:
    """Simulate docthread parsing."""
    tree = Bboxtree(json_string)
    bboxes = list(tree.each_bbox())
    words = []
    for i, box in enumerate(bboxes):
        if box.get("type") == "word" and len(box.get("text", "")) > 0:
            words.append((i, box.get("confidence", 100)))
    words.sort(key=lambda x: x[1])
    return bboxes, [x[0] for x in words]


@pytest.mark.integration
def test_canvas_offset_setter_no_change() -> None:
    """Test offset setter when values don't change."""
    canvas_obj = Canvas()
    canvas_obj.emit = MagicMock()

    rect = Gdk.Rectangle()
    rect.x = 0
    rect.y = 0
    canvas_obj.offset = rect

    canvas_obj.emit.reset_mock()
    canvas_obj.offset = rect
    canvas_obj.emit.assert_not_called()


def test_hsv2rgb_coverage() -> None:
    """Test hsv2rgb all branches."""
    assert hsv2rgb({"h": 0, "s": 0, "v": 1.0}).red == 1.0

    # sectors
    def check_sector(h: float, r: float, g: float, b: float) -> None:
        c = hsv2rgb({"h": h, "s": 1.0, "v": 1.0})
        assert c.red == pytest.approx(r)
        assert c.green == pytest.approx(g)
        assert c.blue == pytest.approx(b)

    check_sector(0, 1, 0, 0)  # i=0
    check_sector(60, 1, 1, 0)  # i=1 (yellow)
    check_sector(120, 0, 1, 0)  # i=2 (green)
    check_sector(180, 0, 1, 1)  # i=3 (cyan)
    check_sector(240, 0, 0, 1)  # i=4 (blue)
    check_sector(300, 1, 0, 1)  # i=5 (magenta)


@pytest.mark.integration
def test_canvas_basics(rose_pnm: str) -> None:
    """Basic tests."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='image "test.tif"; bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title="bbox 1 14 420 59">
    <p class='ocr_par'>
     <span class='ocr_line' id='line_1_1' title="bbox 1 14 420 59">
      <span class='ocr_word' id='word_1_1' title="bbox 1 14 77 48">
       <span class='xocr_word' id='xword_1_1' title="x_wconf 3">The—</span>
      </span>
      <span class='ocr_word' id='word_1_2' title="bbox 92 14 202 48">
       <span class='xocr_word' id='xword_1_2' title="x_wconf 74">quick</span>
      </span>
      <span class='ocr_word' id='word_1_3' title="bbox 214 14 341 48">
       <span class='xocr_word' id='xword_1_3' title="x_wconf 75">brown</span>
      </span>
      <span class='ocr_word' id='word_1_4' title="bbox 250 14 420 48">
       <span class='xocr_word' id='xword_1_4' title="x_wconf 71">fox</span>
      </span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
        )

        canvas = Canvas()
        canvas.sort_by_confidence()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(cast("str", page.text_layer))
        canvas.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()

        bbox = canvas.get_first_bbox()
        assert bbox.text == "The—", "get_first_bbox"
        canvas.set_index_by_bbox(cast("Bbox", bbox))
        bbox = canvas.get_next_bbox()
        assert bbox.text == "fox", "get_next_bbox"
        assert canvas.get_previous_bbox().text == "The—", "get_previous_text"
        bbox = canvas.get_last_bbox()
        assert bbox.text == "brown", "get_last_text"

        bbox.delete_box()
        assert canvas.get_last_bbox().text == "quick", "get_last_bbox after deletion"


@pytest.mark.integration
def test_canvas_basics2(rose_pnm: str) -> None:
    """Basic tests."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='image "test.tif"; bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title="bbox 1 14 420 59">
    <p class='ocr_par'>
     <span class='ocr_line' id='line_1_1' title="bbox 1 14 420 59">
      <span class='ocr_word' id='word_1_1' title="bbox 1 14 77 48">
       <span class='xocr_word' id='xword_1_1' title="x_wconf 3">The—</span>
      </span>
      <span class='ocr_word' id='word_1_2' title="bbox 92 14 202 48">
       <span class='xocr_word' id='xword_1_2' title="x_wconf 74">quick</span>
      </span>
      <span class='ocr_word' id='word_1_3' title="bbox 214 14 341 48">
       <span class='xocr_word' id='xword_1_3' title="x_wconf 75">brown</span>
      </span>
      <span class='ocr_word' id='word_1_4' title="bbox 250 14 420 48">
       <span class='xocr_word' id='xword_1_4' title="x_wconf 71">fox</span>
      </span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
        )

        canvas = Canvas()
        canvas.sort_by_confidence()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(cast("str", page.text_layer))
        canvas.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()

        group = canvas.get_first_bbox()

        group.update_box("No", Rectangle(x=2, y=15, width=74, height=32))

        canvas.add_box(text="foo", bbox=Rectangle(x=355, y=15, width=74, height=32))

        expected = (
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 420 59'>
    <span class='ocr_line' id='line_1_1' title='bbox 1 14 420 59'>
     <span class='ocr_word' id='word_1_1' title='bbox 2 15 76 47; x_wconf 100'>No</span>
     <span class='ocr_word' id='word_1_2' title='bbox 92 14 202 48; x_wconf 74'>quick</span>
     <span class='ocr_word' id='word_1_3' title='bbox 214 14 341 48; x_wconf 75'>brown</span>
     <span class='ocr_word' id='word_1_4' title='bbox 250 14 420 48; x_wconf 71'>fox</span>
     <span class='ocr_word'  title='bbox 355 15 429 47; x_wconf 100'>foo</span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
        )

        assert canvas.hocr() == expected, "updated hocr"

        canvas.sort_by_position()
        bbox = canvas.get_first_bbox()
        assert bbox.text == "No", "get_first_bbox position"
        with pytest.raises(StopIteration):
            canvas.get_previous_bbox()
        bbox = canvas.get_next_bbox()
        assert bbox.text == "quick", "get_next_bbox position"
        bbox = canvas.get_previous_bbox()
        assert bbox.text == "No", "get_previous_bbox position"
        bbox = canvas.get_last_bbox()
        assert bbox.text == "foo", "get_last_bbox position"
        with pytest.raises(StopIteration):
            canvas.get_next_bbox()

        #########################

        # v2.10.0 had a bug where adding a word box manually where there was an overlap
        # with another word box picked up the existing word box as the parent.
        # A another bug prevented adding the text '0'
        canvas.add_box(text="0", bbox=Rectangle(x=356, y=15, width=74, height=32))

        expected = (
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 420 59'>
    <span class='ocr_line' id='line_1_1' title='bbox 1 14 420 59'>
     <span class='ocr_word' id='word_1_1' title='bbox 2 15 76 47; x_wconf 100'>No</span>
     <span class='ocr_word' id='word_1_2' title='bbox 92 14 202 48; x_wconf 74'>quick</span>
     <span class='ocr_word' id='word_1_3' title='bbox 214 14 341 48; x_wconf 75'>brown</span>
     <span class='ocr_word' id='word_1_4' title='bbox 250 14 420 48; x_wconf 71'>fox</span>
     <span class='ocr_word'  title='bbox 355 15 429 47; x_wconf 100'>foo</span>
     <span class='ocr_word'  title='bbox 356 15 430 47; x_wconf 100'>0</span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
        )

        assert canvas.hocr() == expected, (
            "the parent of a box should not be of the same class"
        )

        #########################

        canvas.sort_by_confidence()
        canvas.get_last_bbox().update_box(
            "No", Rectangle(x=2, y=15, width=75, height=32)
        )
        assert canvas.get_last_bbox().text == "No", (
            "don't sort if confidence hasn't changed"
        )

        #########################

        cast("Bbox", group).confidence = 100
        canvas.max_confidence = 90
        canvas.min_confidence = 50
        assert group.confidence2color() == "black", "> max"
        cast("Bbox", group).confidence = 70
        # Lookup table quantizes colors into bands
        # Check it's a hex color (not min/max extremes)
        mid_color = group.confidence2color()
        assert mid_color.startswith("#"), "mid way should be hex color"
        assert mid_color not in ["black", "red"], "mid way should not be extreme"
        cast("Bbox", group).confidence = 40
        assert group.confidence2color() == "red", "< min"

        #########################

        group.update_box("<em>No</em>", Rectangle(x=2, y=15, width=74, height=32))

        expected = (
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 420 59'>
    <span class='ocr_line' id='line_1_1' title='bbox 1 14 420 59'>
     <span class='ocr_word' id='word_1_1' title='bbox 2 15 76 47; x_wconf 100'>&lt;em&gt;No&lt;/em&gt;</span>
     <span class='ocr_word' id='word_1_2' title='bbox 92 14 202 48; x_wconf 74'>quick</span>
     <span class='ocr_word' id='word_1_3' title='bbox 214 14 341 48; x_wconf 75'>brown</span>
     <span class='ocr_word' id='word_1_4' title='bbox 250 14 420 48; x_wconf 71'>fox</span>
     <span class='ocr_word'  title='bbox 355 15 429 47; x_wconf 100'>foo</span>
     <span class='ocr_word'  title='bbox 356 15 430 47; x_wconf 100'>0</span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
        )

        assert canvas.hocr() == expected, "updated hocr with HTML-escape characters"


@pytest.mark.integration
def test_canvas_clear_text(mocker: pytest.MockerFixture) -> None:
    """Test clearing text from canvas."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj._pixbuf_size = {
        "width": 100,
        "height": 100,
    }
    mock_queue_draw = mocker.patch.object(canvas_obj, "queue_draw")

    canvas_obj.clear_text()
    assert canvas_obj.get_pixbuf_size() is None
    assert mock_queue_draw.called


@pytest.mark.integration
def test_hocr(rose_pnm: str) -> None:
    """Tests hocr export."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )

        page.import_hocr(
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='image "test.tif"; bbox 0 0 204 288'>
   <div class='ocr_carea' id='block_1_1' title="bbox 1 14 202 286">
    <p class='ocr_par'>
     <span class='ocr_line' id='line_1_1' title="bbox 1 14 202 59; baseline 0.008 -9 ">
      <span class='ocr_word' id='word_1_1' title="bbox 1 14 77 48">
       <span class='xocr_word' id='xword_1_1' title="x_wconf 3">The</span>
      </span>
      <span class='ocr_word' id='word_1_2' title="bbox 92 14 202 59">
       <span class='xocr_word' id='xword_1_2' title="x_wconf 3">quick</span>
      </span>
     </span>
    </p>
    <p class='ocr_par'>
     <span class='ocr_line' id='line_1_2' title="bbox 1 80 35 286; textangle 90">
      <span class='ocr_word' id='word_1_4' title="bbox 1 80 35 195">
       <span class='xocr_word' id='xword_1_4' title="x_wconf 4">fox</span>
      </span>
      <span class='ocr_word' id='word_1_3' title="bbox 1 159 35 286">
       <span class='xocr_word' id='xword_1_3' title="x_wconf 3">brown</span>
      </span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
        )

        canvas = Canvas()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(cast("str", page.text_layer))
        canvas.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()
        canvas.sort_by_confidence()

        expected = (
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 204 288'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 202 286'>
    <span class='ocr_line' id='line_1_1' title='bbox 1 14 202 59; baseline 0.008 -9'>
     <span class='ocr_word' id='word_1_1' title='bbox 1 14 77 48; x_wconf 3'>The</span>
     <span class='ocr_word' id='word_1_2' title='bbox 92 14 202 59; x_wconf 3'>quick</span>
    </span>
    <span class='ocr_line' id='line_1_2' title='bbox 1 80 35 286; textangle 90'>
     <span class='ocr_word' id='word_1_4' title='bbox 1 80 35 195; x_wconf 4'>fox</span>
     <span class='ocr_word' id='word_1_3' title='bbox 1 159 35 286; x_wconf 3'>brown</span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
        )

        assert (
            canvas.hocr() == expected
        )  #  'updated hocr with extended hOCR properties'

        #########################

        root = canvas.get_root_item()
        page = root.get_child(0)
        carea = page.get_children()[0]
        # carea children: either [line_1_1, line_1_2] (no para level) or [para1, para2]
        kids = carea.get_children()
        line_1_2 = kids[1]
        bbox = line_1_2.get_children()[1]  # word_1_3

        assert isinstance(bbox, Bbox)
        assert bbox.textangle == 0, "word_1_3's textangle is 0"
        assert bbox.transformation[0] == 90, "word_1_3's (inherited) rotation is 90"

        #########################

        bbox = canvas.get_first_bbox()
        bbox.delete_box()
        bbox = canvas.get_next_bbox()
        bbox.delete_box()
        bbox = canvas.get_next_bbox()
        bbox.delete_box()
        bbox = canvas.get_next_bbox()
        bbox.delete_box()
        # Every word is gone, so navigation reports that nothing is current.
        assert canvas.get_current_bbox() is None
        assert canvas.get_last_bbox() is None


@pytest.mark.integration
def test_bbox_text_placement(rose_pnm: str) -> None:
    """Test that hOCR text is placed correctly within its bounding box."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(
            HOCR_HEADER
            + """<body>
<div class='ocr_page' id='page_1' title='image "test.tif"; bbox 0 0 204 288'>
<div class='ocr_carea' id='block_1_1' title="bbox 1 14 202 286">
<p class='ocr_par'>
<span class='ocr_line' id='line_1_1' title="bbox 1 80 35 286">
<span class='ocr_word' id='word_1_1' title="bbox 1 80 35 195">
<span class='xocr_word' id='xword_1_1' title="x_wconf 4">fox</span>
      </span>
     </span>
    </p>
   </div>
  </div>
 </body>
 </html>
 """
        )
        canvas = Canvas()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(cast("str", page.text_layer))
        canvas.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()

        # Get the bbox for the word 'fox'
        bbox = canvas.get_first_bbox()
        assert bbox.text == "fox"


@pytest.mark.integration
def test_initialisation(mocker: pytest.MockerFixture) -> None:
    """Test initialisation."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    assert isinstance(canvas, Canvas)
    assert canvas.max_color == "black", "max-color"
    assert canvas.min_color == "red", "min-color"
    assert canvas.max_confidence == 95, "max-confidence"
    assert canvas.min_confidence == 50, "min-confidence"


@pytest.mark.integration
def test_canvas_tool_mode_defaults_and_updates(
    mocker: pytest.MockerFixture,
) -> None:
    """A canvas follows the combined tool until given another mode."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    assert canvas.tool_mode == SELECTORDRAGGER_TOOL

    canvas.tool_mode = DRAGGER_TOOL
    assert canvas.tool_mode == DRAGGER_TOOL


@pytest.mark.integration
def test_drag_text_layer(mocker: pytest.MockerFixture) -> None:
    """Test dragging a text layer."""
    mock_display = mocker.patch("gi.repository.Gdk.Display.get_default")
    mock_display.return_value.get_default_seat.return_value.get_pointer.return_value.get_position.side_effect = [
        (None, 20, 20),
        (None, 10, 10),
    ]
    mocker.patch("gi.repository.Gdk.Cursor.new_from_name")
    canvas = Canvas()
    canvas.set_cursor = MagicMock()
    canvas.set_size_request(600, 800)
    # A zoomed-in view: the page (100x100) overflows the widget (50x50 in
    # image coordinates), so panning is free to move the offset.
    allocation = Rectangle(x=0, y=0, width=100, height=100)
    canvas.get_allocation = MagicMock(return_value=allocation)
    canvas.get_width = MagicMock(return_value=allocation.width)
    canvas.get_height = MagicMock(return_value=allocation.height)
    canvas._to_image_distance = MagicMock(return_value=(50, 50))
    canvas.get_scale_factor = MagicMock(return_value=1)
    page = Bbox(
        canvas=canvas,
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        transformation=[0, 0, 0],
    )
    canvas.set_root_item(cast("_CanvasRoot", page))
    canvas._pixbuf_size = {
        "width": 100,
        "height": 100,
    }

    canvas._button_pressed(_gesture(2), 1, 20, 20)
    canvas._motion(canvas, 10, 10)
    assert canvas.get_offset().x == -10, "canvas has moved"


@pytest.mark.integration
def test_canvas_drag_cursor(mocker: pytest.MockerFixture) -> None:
    """Test that the cursor changes when dragging the canvas."""
    mock_display = mocker.patch("gi.repository.Gdk.Display.get_default")
    mock_display.return_value.get_default_seat.return_value.get_pointer.return_value.get_position.return_value = (
        None,
        10,
        10,
    )
    mock_cursor_new = mocker.patch("gi.repository.Gdk.Cursor.new_from_name")

    canvas = Canvas()
    set_cursor = mocker.patch.object(canvas, "set_cursor")

    # 1. Test button press: cursor should change to "grabbing"
    canvas._button_pressed(_gesture(2), 1, 0.0, 0.0)

    mock_cursor_new.assert_called_once_with("grabbing", None)
    set_cursor.assert_called_once_with(mock_cursor_new.return_value)

    # 2. Test button release: cursor should change back to default
    set_cursor.reset_mock()
    canvas._button_released(_gesture(2), 1, 0.0, 0.0)

    set_cursor.assert_called_once_with(None)


def _routing_canvas(mocker: pytest.MockerFixture) -> Canvas:
    """Return a canvas that can pan and select at a known scale."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    mocker.patch("gi.repository.Gdk.Cursor.new_from_name")
    canvas = Canvas()
    canvas.set_cursor = MagicMock()
    canvas.set_page_extent(1000, 1000)
    allocation = Gdk.Rectangle()
    allocation.width, allocation.height = 100, 100
    canvas.get_allocation = MagicMock(return_value=allocation)
    canvas.get_width = MagicMock(return_value=allocation.width)
    canvas.get_height = MagicMock(return_value=allocation.height)
    canvas.get_scale_factor = MagicMock(return_value=1)
    return canvas


@pytest.mark.parametrize(
    ("mode", "button", "pans", "selects"),
    [
        (DRAGGER_TOOL, Gdk.BUTTON_PRIMARY, True, False),
        (DRAGGER_TOOL, Gdk.BUTTON_MIDDLE, False, False),
        (SELECTOR_TOOL, Gdk.BUTTON_PRIMARY, False, True),
        (SELECTOR_TOOL, Gdk.BUTTON_MIDDLE, False, False),
        (SELECTORDRAGGER_TOOL, Gdk.BUTTON_PRIMARY, False, True),
        (SELECTORDRAGGER_TOOL, Gdk.BUTTON_MIDDLE, True, False),
        (SELECTORDRAGGER_TOOL, Gdk.BUTTON_SECONDARY, False, False),
    ],
)
@pytest.mark.integration
def test_canvas_button_routing_follows_tool(
    mocker: pytest.MockerFixture,
    mode: str,
    button: int,
    *,
    pans: bool,
    selects: bool,
) -> None:
    """The active tool decides whether a press pans or selects."""
    canvas = _routing_canvas(mocker)
    canvas.tool_mode = mode
    received = []
    canvas.connect(
        "selection-drawn",
        lambda _c, rect: received.append((rect.x, rect.y, rect.width, rect.height)),
    )

    canvas._button_pressed(_gesture(button), 1, 20, 20)
    canvas._motion(None, 10, 10)
    canvas._button_released(_gesture(button), 1, 10, 10)

    offset = canvas.get_offset()
    assert (offset.x, offset.y) == ((-10, -10) if pans else (0, 0))
    assert received == ([(10, 10, 10, 10)] if selects else [])


@pytest.mark.integration
def test_canvas_gesture_is_committed_at_press(
    mocker: pytest.MockerFixture,
) -> None:
    """Changing the tool mid-drag does not switch the gesture already begun."""
    canvas = _routing_canvas(mocker)
    received = []
    canvas.connect(
        "selection-drawn",
        lambda _c, rect: received.append((rect.x, rect.y, rect.width, rect.height)),
    )

    # A pan begun under Pan stays a pan under Select.
    canvas.tool_mode = DRAGGER_TOOL
    canvas._button_pressed(_gesture(Gdk.BUTTON_PRIMARY), 1, 20, 20)
    canvas.tool_mode = SELECTOR_TOOL
    canvas._motion(None, 10, 10)
    canvas._button_released(_gesture(Gdk.BUTTON_PRIMARY), 1, 10, 10)

    offset = canvas.get_offset()
    assert (offset.x, offset.y) == (-10, -10)
    assert received == []
    assert canvas.dragging is False

    # A selection begun under Select stays a selection under Pan.
    canvas.set_offset(0, 0)
    canvas.tool_mode = SELECTOR_TOOL
    canvas._button_pressed(_gesture(Gdk.BUTTON_PRIMARY), 1, 20, 20)
    canvas.tool_mode = DRAGGER_TOOL
    canvas._motion(None, 10, 10)
    assert canvas._drawing is True
    canvas._button_released(_gesture(Gdk.BUTTON_PRIMARY), 1, 10, 10)

    offset = canvas.get_offset()
    assert (offset.x, offset.y) == (0, 0)
    assert received == [(10, 10, 10, 10)]


@pytest.mark.integration
def test_canvas_cursor_follows_tool(mocker: pytest.MockerFixture) -> None:
    """The cursor shows the active tool and clears off the page."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    cursor_new = mocker.patch("gi.repository.Gdk.Cursor.new_from_name")
    canvas = Canvas()
    set_cursor = mocker.patch.object(canvas, "set_cursor")
    canvas.set_page_extent(1000, 1000)
    allocation = Gdk.Rectangle()
    allocation.width, allocation.height = 100, 100
    canvas.get_allocation = MagicMock(return_value=allocation)
    canvas.get_width = MagicMock(return_value=allocation.width)
    canvas.get_height = MagicMock(return_value=allocation.height)
    canvas.get_scale_factor = MagicMock(return_value=1)

    # Pan over the page shows a grab cursor, and repeats are cached.
    canvas.tool_mode = DRAGGER_TOOL
    canvas._motion(None, 50, 50)
    cursor_new.assert_called_once_with("grab", None)
    set_cursor.assert_called_once_with(cursor_new.return_value)

    set_cursor.reset_mock()
    cursor_new.reset_mock()
    canvas._motion(None, 60, 60)
    set_cursor.assert_not_called()
    cursor_new.assert_not_called()

    # A press starts a pan and shows the grabbing cursor.
    canvas._button_pressed(_gesture(Gdk.BUTTON_PRIMARY), 1, 60, 60)
    cursor_new.assert_called_once_with("grabbing", None)
    set_cursor.assert_called_once_with(cursor_new.return_value)
    canvas._button_released(_gesture(Gdk.BUTTON_PRIMARY), 1, 60, 60)

    # Selecting tools show a crosshair.
    for mode in (SELECTOR_TOOL, SELECTORDRAGGER_TOOL):
        canvas._motion(None, -5000, -5000)
        canvas.tool_mode = mode
        set_cursor.reset_mock()
        cursor_new.reset_mock()
        canvas._motion(None, 50, 50)
        cursor_new.assert_called_once_with("crosshair", None)
        set_cursor.assert_called_once_with(cursor_new.return_value)

    # Off the page the cursor is cleared.
    set_cursor.reset_mock()
    canvas._motion(None, 5000, 5000)
    set_cursor.assert_called_once_with(None)


@pytest.mark.integration
def test_canvas_hocr_empty(mocker: pytest.MockerFixture) -> None:
    """Test Canvas.hocr when empty."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    assert canvas.hocr() == ""


@pytest.mark.integration
def test_canvas_hocr_header_uses_resolved_version(rose_pnm: str) -> None:
    """Canvas hOCR export reports the resolved version, not the Perl placeholder."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.import_hocr(
            HOCR_HEADER
            + """ <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 204 288'>
   <div class='ocr_carea' id='block_1_1' title="bbox 1 14 202 59">
    <span class='ocr_line' id='line_1_1' title="bbox 1 14 202 59">
     <span class='ocr_word' id='word_1_1' title="bbox 1 14 77 48">
      <span class='xocr_word' id='xword_1_1' title="x_wconf 3">The</span>
     </span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
        )
        canvas = Canvas()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(cast("str", page.text_layer))
        canvas.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()
        hocr = canvas.hocr()
        assert f"<meta name='ocr-system' content='scantpaper {VERSION}' />" in hocr
        assert "$Gscan2pdf::Canvas::VERSION" not in hocr


@pytest.mark.integration
def test_canvas_set_offset_clamping() -> None:
    """Test set_offset clamping logic."""
    canvas_obj = Canvas()

    canvas_obj._pixbuf_size = None
    canvas_obj.set_offset(10, 10)
    assert canvas_obj.offset.x == 0
    assert canvas_obj.offset.y == 0

    canvas_obj._pixbuf_size = {
        "width": 100,
        "height": 100,
    }

    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas_obj.get_allocation = MagicMock(return_value=rect)
    canvas_obj.get_width = MagicMock(return_value=rect.width)
    canvas_obj.get_height = MagicMock(return_value=rect.height)
    canvas_obj._to_image_distance = MagicMock(return_value=(200, 200))
    canvas_obj.get_scale_factor = MagicMock(return_value=1)

    canvas_obj.set_offset(0, 0)
    assert canvas_obj.offset.x == 50
    assert canvas_obj.offset.y == 50

    canvas_obj._pixbuf_size = {
        "width": 300,
        "height": 300,
    }
    canvas_obj._to_image_distance = MagicMock(return_value=(200, 200))

    canvas_obj.set_offset(10, 10)
    assert canvas_obj.offset.x == 0
    assert canvas_obj.offset.y == 0

    canvas_obj.set_offset(-150, -150)
    assert canvas_obj.offset.x == -100
    assert canvas_obj.offset.y == -100


@pytest.mark.integration
def test_canvas_scroll() -> None:
    """Test scroll event zooming."""
    canvas_obj = Canvas()
    canvas_obj.zoom = 1.0

    canvas_obj.get_scale_factor = MagicMock(return_value=1)

    canvas_obj._pixbuf_size = {
        "width": 1000,
        "height": 1000,
    }
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas_obj.get_allocation = MagicMock(return_value=rect)
    canvas_obj.get_width = MagicMock(return_value=rect.width)
    canvas_obj.get_height = MagicMock(return_value=rect.height)

    # _scroll zooms around the last pointer position tracked by _motion.
    canvas_obj._motion(None, 50, 50)

    with patch.object(
        canvas_obj, "set_offset", wraps=canvas_obj.set_offset
    ) as mock_set_offset:
        canvas_obj._scroll(canvas_obj, 0.0, -1.0)
        assert canvas_obj.zoom == 2.0
        mock_set_offset.assert_called()

    canvas_obj._scroll(canvas_obj, 0.0, 1.0)
    assert canvas_obj.zoom == 1.0


@pytest.mark.integration
def test_canvas_get_bbox_at() -> None:
    """Test get_bbox_at."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )

    # get_bbox_at uses _find_bbox_at
    result = canvas_obj.get_bbox_at(Rectangle(x=10, y=10, width=1, height=1))
    assert result == line

    # Case where it returns a word and we want the parent
    canvas_obj.add_box(
        text="w", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=line
    )
    result = canvas_obj.get_bbox_at(Rectangle(x=5, y=5, width=1, height=1))
    assert result == line

    # Point outside all boxes
    with pytest.raises(ReferenceError):
        canvas_obj.get_bbox_at(Rectangle(x=200, y=200, width=1, height=1))


def test_rectangle_init() -> None:
    """Test Rectangle init checks."""
    with pytest.raises(AttributeError):
        Rectangle(x=0, y=0, width=10)


def test_list_iter_edge_cases() -> None:
    """Test ListIter edge cases."""
    li = ListIter()

    # An empty index reports "no current word" rather than raising.
    assert li.get_current_bbox() is None

    bbox1 = MagicMock()
    bbox2 = MagicMock()

    li.add_box_to_index(bbox1, 90)
    li.add_box_to_index(bbox2, 80)

    assert li.get_first_bbox() == bbox2
    assert li.get_next_bbox() == bbox1
    assert li.get_previous_bbox() == bbox2
    assert li.get_last_bbox() == bbox1

    li.remove_bbox(bbox1)
    assert li.get_current_bbox() == bbox2

    li.remove_bbox(bbox2)
    assert len(li.list) == 0
    assert li.get_current_bbox() is None

    with patch("scantpaper.canvas.logger") as mock_logger:
        li.add_box_to_index(None, 100)
        mock_logger.warning.assert_called()

        li.insert_after_position(None, 0, 100)
        mock_logger.warning.assert_called()

        li.insert_after_position(bbox1, 100, 100)
        mock_logger.warning.assert_called()


@pytest.mark.integration
def test_bbox_methods_via_canvas() -> None:
    """Test Bbox methods by creating them on canvas."""
    # This avoids segfaults by letting Canvas manage hierarchy
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()

    # 1. Test hierarchy and get_children
    root = canvas_obj.get_root_item()

    # Create 'page'
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    # Create 'parent' (line) attached to page
    parent = canvas_obj.add_box(
        text="parent",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="line",
        parent=page,
    )

    # Add children to parent
    child1 = canvas_obj.add_box(
        text="c1",
        bbox=Rectangle(x=10, y=10, width=10, height=10),
        parent=parent,
    )
    child2 = canvas_obj.add_box(
        text="c2",
        bbox=Rectangle(x=30, y=10, width=10, height=10),
        parent=parent,
    )

    assert parent.get_n_children() >= 2
    children = parent.get_children()
    # Note: get_children filters for Bbox instances. CanvasGroup might contain rect/text items.
    assert len(children) == 2
    assert children[0] == child1
    assert children[1] == child2

    assert parent.get_child_ordinal(child1) >= 0
    assert parent.get_child_ordinal(child2) > parent.get_child_ordinal(child1)

    # 2. Test walk_children
    callback = MagicMock()
    parent.walk_children(callback)
    # child1 and child2 are leaves (words)
    assert callback.call_count == 2
    callback.assert_any_call(child1)
    callback.assert_any_call(child2)

    # 3. Test get_position_index
    assert child1.get_position_index() == 0
    assert child2.get_position_index() == 1


@pytest.mark.integration
def test_canvas_indices() -> None:
    """Test Canvas indices switching and manipulation."""
    canvas_obj = Canvas()

    # Mock indices
    mock_confidence = MagicMock()
    mock_position = MagicMock()
    canvas_obj.confidence_index = mock_confidence
    canvas_obj.position_index = mock_position

    bbox = MagicMock()
    bbox.confidence = 90

    # Mock TreeIter to avoid TypeError: bbox is not a Bbox object
    with patch("scantpaper.canvas.TreeIter") as mock_tree_iter:
        mock_tree_iter.return_value = mock_position

        # Test sort_by_confidence
        canvas_obj.sort_by_confidence()
        assert canvas_obj._current_index == "confidence"

        # Test get_current_bbox delegation
        canvas_obj.get_current_bbox()
        mock_confidence.get_current_bbox.assert_called_once()
        mock_tree_iter.assert_called()

        # Test set_index_by_bbox
        canvas_obj.set_index_by_bbox(bbox)
        mock_confidence.set_index_by_bbox.assert_called_with(bbox, 90)

        # Test set_other_index (swapping)
        canvas_obj.set_other_index(bbox)
        assert canvas_obj.position_index == mock_tree_iter.return_value

        # Test sort_by_position
        canvas_obj.sort_by_position()
        assert canvas_obj._current_index == "position"

        canvas_obj.get_current_bbox()
        mock_position.get_current_bbox.assert_called_once()

        # Test set_index_by_bbox (position)
        canvas_obj.set_index_by_bbox(bbox)
        assert canvas_obj.position_index == mock_tree_iter.return_value

        # Test set_other_index (swapping back to confidence)
        canvas_obj.set_other_index(bbox)
        mock_confidence.set_index_by_bbox.assert_called_with(bbox, 90)


@pytest.mark.integration
def test_bbox_stack_index() -> None:
    """Test get_stack_index_by_position logic."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    parent = canvas_obj.add_box(
        text="parent",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )

    # No internal Rect/Text children in Cairo implementation
    assert parent.get_n_children() == 0

    canvas_obj.add_box(
        text="c1", bbox=Rectangle(x=10, y=0, width=10, height=10), parent=parent
    )
    canvas_obj.add_box(
        text="c3", bbox=Rectangle(x=50, y=0, width=10, height=10), parent=parent
    )

    # Children: c1(centroid x=15), c3(centroid x=55)
    new_bbox = MagicMock()
    new_bbox.get_centroid.return_value = (35, 5)  # between c1(15) and c3(55)

    idx = parent.get_stack_index_by_position(new_bbox)
    assert idx == 1


@pytest.mark.integration
def test_add_box_callbacks() -> None:
    """Test add_box with callbacks and transformation."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    mock_edit = MagicMock()
    parent = canvas_obj.add_box(
        text="parent",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        parent=page,
        textangle=10,
    )

    child = canvas_obj.add_box(
        text="child",
        bbox=Rectangle(x=10, y=10, width=20, height=20),
        edit_callback=mock_edit,
        parent=parent,
    )

    # Call callback directly to avoid GdkEvent conversion issues in tests
    button_press_callback(child, None, 1, mock_edit)
    mock_edit.assert_called_once()


@pytest.mark.integration
def test_bbox_init_zero_width_text() -> None:
    """Test Bbox init with zero width text."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    with patch("scantpaper.canvas.logger"):
        bbox = canvas_obj.add_box(
            text="zerowidth",
            bbox=Rectangle(x=0, y=0, width=10, height=10),
            parent=page,
        )
        # In Cairo implementation, zero-width text just gets a Pango layout
        # No Canvas error is emitted
        assert bbox.text == "zerowidth"


@pytest.mark.integration
def test_tree_iter_navigation() -> None:
    """Test TreeIter navigation methods."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    # Create page without text to keep it simple (no internal Text child)
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    # line without text
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )
    w1 = canvas_obj.add_box(
        text="word1",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=line,
    )
    w2 = canvas_obj.add_box(
        text="word2",
        bbox=Rectangle(x=20, y=0, width=10, height=10),
        type="word",
        parent=line,
    )

    # Test full navigation from page
    ti = TreeIter(page)
    assert ti.get_current_bbox() == page
    assert ti.next_bbox() == line
    assert ti.next_bbox() == w1
    assert ti.next_bbox() == w2
    with pytest.raises(StopIteration):
        ti.next_bbox()

    assert ti.previous_bbox() == w1
    assert ti.previous_bbox() == line
    assert ti.previous_bbox() == page
    with pytest.raises(StopIteration):
        ti.previous_bbox()

    ti = TreeIter(w2)
    assert ti.first_word() == w1
    assert ti.last_word() == w2

    ti = TreeIter(w1)
    assert ti.next_word() == w2
    with pytest.raises(StopIteration):
        ti.next_word()


@pytest.mark.integration
def test_bbox_to_hocr_types() -> None:
    """Test Bbox.to_hocr with different types."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    carea = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=50, height=50),
        type="carea",
        parent=page,
    )
    para = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=40, height=40),
        type="para",
        parent=carea,
    )

    hocr = carea.to_hocr()
    assert "ocr_carea" in hocr
    assert "<div" in hocr

    hocr = para.to_hocr()
    assert "ocr_par" in hocr
    assert "<p" in hocr


@pytest.mark.integration
def test_canvas_event_handlers(mocker: pytest.MockerFixture) -> None:
    """Test Canvas event handlers for coverage."""
    mock_display = MagicMock(spec=Gdk.Display)
    mocker.patch("gi.repository.Gdk.Display.get_default", return_value=mock_display)

    canvas_obj = Canvas()
    canvas_obj.set_cursor = MagicMock()

    # _button_pressed
    with patch("gi.repository.Gdk.Cursor.new_from_name") as mock_cursor_new:
        canvas_obj._button_pressed(_gesture(2), 1, 100, 100)
        assert canvas_obj.dragging
        assert canvas_obj._drag_start == {"x": 100, "y": 100}
        mock_cursor_new.assert_called()

    # _motion: zoom is used in drag calculation
    canvas_obj.get_offset = MagicMock(return_value=Gdk.Rectangle())
    canvas_obj.set_offset = MagicMock()

    canvas_obj._motion(None, 110, 110)
    canvas_obj.set_offset.assert_called()

    # _button_released
    canvas_obj._button_released(_gesture(2), 1, 110, 110)
    assert not canvas_obj.dragging


@pytest.mark.integration
def test_canvas_click_gesture_listens_to_any_button() -> None:
    """The canvas click gesture must receive non-primary buttons.

    GTK4's ``Gtk.GestureClick`` defaults to the primary button, which
    silently dropped middle-button presses and broke middle-click panning
    after the GTK3->4 migration. The gesture must be configured for any
    button (0) so the middle-button branch in ``_button_pressed`` is
    reachable.
    """
    canvas_obj = Canvas()
    controllers = canvas_obj.observe_controllers()
    click_gestures = [
        controllers.get_item(i)
        for i in range(controllers.get_n_items())
        if isinstance(controllers.get_item(i), Gtk.GestureClick)
    ]
    assert len(click_gestures) == 1, "the canvas has exactly one click gesture"
    assert click_gestures[0].get_property("button") == 0, (
        "the click gesture must listen to any button so middle-click pans"
    )


@pytest.mark.integration
def test_bbox_update_box_empty_text_does_not_delete() -> None:
    """Bbox.update_box is a data setter: it never deletes, whatever the text.

    Deleting on empty text is the editor's decision, not the setter's, so that
    an empty control cannot silently destroy a slice behind the user's back.
    The user-visible "emptying a slice deletes it" contract is pinned by
    test_editor_empty_text_deletes_word.
    """
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    line = canvas_obj.add_box(
        text="line",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )
    word = canvas_obj.add_box(
        text="word",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=line,
    )

    word.delete_box = MagicMock()
    word.update_box("", Rectangle(x=0, y=0, width=10, height=10))

    word.delete_box.assert_not_called()
    assert word in line.children


def test_list_iter_more() -> None:
    """Test ListIter additional methods."""
    li = ListIter()
    bbox = MagicMock()
    li.add_box_to_index(bbox, 50)

    li.insert_before_position(bbox, 0, 40)
    assert len(li.list) == 2
    assert li.list[0][1] == 40

    li.insert_after_position(bbox, 1, 60)
    assert len(li.list) == 3
    assert li.list[2][1] == 60

    # Test set_index_by_bbox with multiple same values
    bbox2 = MagicMock()
    li.add_box_to_index(bbox2, 50)
    li.set_index_by_bbox(bbox2, 50)
    assert li.list[li.index][0] == bbox2


@pytest.mark.integration
def test_tree_iter_exceptions() -> None:
    """Test TreeIter exceptions."""
    # Init with non-Bbox
    with pytest.raises(TypeError):
        TreeIter(cast("Bbox", cast("object", "not-a-bbox")))

    # Setup a simple tree
    canvas_obj = Canvas()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    ti = TreeIter(page)

    # next_bbox on leaf/empty
    with pytest.raises(StopIteration):
        ti.next_bbox()

    # previous_bbox on root
    with pytest.raises(StopIteration):
        ti.previous_bbox()

    # previous_word with no words
    with pytest.raises(StopIteration):
        ti.previous_word()


@pytest.mark.integration
def test_bbox_update_box_full() -> None:
    """Test Bbox.update_box with more branches."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )
    word = canvas_obj.add_box(
        text="old",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=line,
    )

    # Update with new text and position
    new_selection = Rectangle(x=5, y=5, width=15, height=15)
    word.update_box("new", new_selection)

    assert word.text == "new"
    assert word.confidence == 100
    assert word.bbox.x == 5

    # Update with same text but different position to trigger move_child branch
    # We need another child to see ordering change
    word2 = canvas_obj.add_box(
        text="word2", bbox=Rectangle(x=30, y=0, width=10, height=10), parent=line
    )
    # word is at x=5, word2 at x=30.
    # Move word to x=40 (after word2)
    word.update_box("new", Rectangle(x=40, y=5, width=15, height=15))
    # word centroid x: 40 + 7.5 = 47.5
    # word2 centroid x: 30 + 5 = 35.
    # visually word2 < word
    assert word2.get_centroid()[0] < word.get_centroid()[0]


@pytest.mark.integration
def test_canvas_set_text_full(rose_pnm: str) -> None:
    """Test Canvas.set_text with real-ish page."""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.text_layer = json.dumps(
            [
                {
                    "depth": 0,
                    "bbox": (0, 0, 100, 100),
                    "type": "page",
                    "text": "page text",
                }
            ]
        )
        canvas_obj = Canvas()
        # Test without idles
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(page.text_layer)
        canvas_obj.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()

        assert canvas_obj.get_pixbuf_size() == {"width": 100, "height": 100}


@pytest.mark.integration
def test_canvas_set_offset_pixbuf_none() -> None:
    """Test Canvas.set_offset when pixbuf_size is None."""
    canvas_obj = Canvas()
    canvas_obj._pixbuf_size = None
    canvas_obj.set_offset(10, 10)
    # Should return early and not crash
    assert canvas_obj.get_offset().x == 0


@pytest.mark.integration
def test_canvas_get_max_min_color_hsv() -> None:
    """Test color HSV getters."""
    canvas_obj = Canvas()
    hsv = canvas_obj.get_max_color_hsv()
    assert "h" in hsv
    hsv = canvas_obj.get_min_color_hsv()
    assert "h" in hsv


@pytest.mark.integration
def test_set_text_empty_list() -> None:
    """Test set_text with an empty list clears the canvas."""
    canvas = Canvas()
    canvas.clear_text = MagicMock()
    callback = MagicMock()
    canvas.set_text(bboxes=[], sorted_word_indices=[], finished_callback=callback)
    canvas.clear_text.assert_called_once()
    callback.assert_called_once()


@pytest.mark.integration
def test_set_text_empty_generator() -> None:
    """Test set_text with an empty generator clears the canvas."""
    canvas = Canvas()

    def empty_gen() -> Generator[dict[str, object], None, None]:
        yield from cast("list[dict[str, object]]", [])

    # Generators are truthy even when empty, so this bypasses 'if not bboxes'
    # but triggers StopIteration on next(itr)
    canvas.set_text(bboxes=cast("list[BBox]", empty_gen()), sorted_word_indices=[])
    # Should return early without crashing or scheduling idles
    assert (
        canvas.get_root_item() is None or canvas.get_root_item().get_n_children() == 0
    )


@pytest.mark.integration
def test_set_text_empty_list_with_none_callback() -> None:
    """Test set_text with an empty list and finished_callback=None."""
    canvas = Canvas()
    canvas.clear_text = MagicMock()
    # This should not raise 'NoneType' object is not callable
    canvas.set_text(bboxes=[], sorted_word_indices=[], finished_callback=None)
    canvas.clear_text.assert_called_once()


@pytest.mark.integration
def test_bbox_button_press_callback() -> None:
    """Test Bbox button_press_callback."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    mock_edit = MagicMock()

    # We need a parent for the bbox that is NOT root to avoid _dragging check issue
    parent = canvas_obj.add_box(
        text="parent", bbox=Rectangle(x=0, y=0, width=100, height=100), parent=page
    )
    child = canvas_obj.add_box(
        text="c", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=parent
    )
    button_press_callback(child, None, 1, mock_edit)
    mock_edit.assert_called_once()


@pytest.mark.integration
def test_bbox_walk_children() -> None:
    """Test Bbox.walk_children."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )
    word = canvas_obj.add_box(
        text="w", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=line
    )

    visited = []

    def callback(bbox: Bbox) -> None:
        visited.append(bbox)

    page.walk_children(callback)
    assert line in visited
    assert word in visited


@pytest.mark.integration
def test_canvas_get_bbox_at_more() -> None:
    """Test Canvas.get_bbox_at."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )

    # get_bbox_at uses _find_bbox_at internally
    res = canvas_obj.get_bbox_at(Rectangle(x=10, y=10, width=1, height=1))
    assert res == line

    # Case where it returns a word -> we want the parent (line)
    canvas_obj.add_box(
        text="w", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=line
    )
    res = canvas_obj.get_bbox_at(Rectangle(x=5, y=5, width=1, height=1))
    assert res == line


@pytest.mark.integration
def test_bbox_to_hocr_more() -> None:
    """Test Bbox.to_hocr with extended properties."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        id="p1",
        parent=root,
    )
    page.baseline = [0.1, 5]
    page.confidence = 85
    page.textangle = 90

    hocr = page.to_hocr()
    assert "id='p1'" in hocr
    assert "baseline 0.1 5" in hocr
    assert "x_wconf 85" in hocr
    assert "textangle 90" in hocr


@pytest.mark.integration
def test_add_box_textangle_serializes_and_round_trips() -> None:
    """A box added with a textangle is drawn/serialised and round-trips."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    canvas_obj._pixbuf_size = {"width": 100, "height": 100}
    root = canvas_obj.get_root_item()
    canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas_obj.add_box(
        text="VERT",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=root.get_child(0),
        textangle=90,
    )
    assert word.textangle == 90

    hocr = canvas_obj.hocr()
    assert "textangle 90" in hocr

    tree = Bboxtree()
    tree.from_hocr(hocr)
    angles = [b.get("textangle") for b in tree.each_bbox() if b.get("type") == "word"]
    assert angles == [90]


@pytest.mark.integration
def test_add_box_default_textangle_is_zero() -> None:
    """A box added without a textangle defaults to 0."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas_obj.add_box(
        text="W",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=page,
    )
    assert word.textangle == 0


@pytest.mark.integration
def test_add_box_inherits_textangle_at_every_depth() -> None:
    """A new box inherits the accumulated textangle of its whole ancestor chain."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    page.textangle = 90
    column = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="column",
        parent=page,
    )
    para = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="para",
        parent=column,
    )
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="line",
        parent=para,
    )
    word = canvas_obj.add_box(
        text="W",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=line,
    )

    # The page's rotation reaches the word through three unrotated levels.
    assert word.transformation[0] == 90


@pytest.mark.integration
def test_add_box_unrotated_tree_has_no_inherited_angle() -> None:
    """With no ancestor rotation the inherited textangle stays zero."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="line",
        parent=page,
    )
    word = canvas_obj.add_box(
        text="W",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=line,
    )
    assert word.transformation[0] == 0


@pytest.mark.integration
def test_bbox_stack_index_coverage() -> None:
    """Test get_stack_index_by_position coverage and robust binary search."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    # Create a page (not a line, so axis=1)
    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    # No internal Rect/Text children in Cairo implementation.
    # children: [Bbox0, Bbox3, Bbox4] (indices 0, 1, 2)
    # y-centroids: b0=5, b3=45, b4=65
    canvas_obj.add_box(
        text="b0", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=page
    )
    canvas_obj.add_box(
        text="b3", bbox=Rectangle(x=0, y=40, width=10, height=10), parent=page
    )
    canvas_obj.add_box(
        text="b4", bbox=Rectangle(x=0, y=60, width=10, height=10), parent=page
    )

    # 1. New box at y=35 (centroid y=40) -> between b0 (y=5) and b3 (y=45)
    new_bbox = MagicMock()
    new_bbox.get_centroid.return_value = (5, 40)

    idx = page.get_stack_index_by_position(new_bbox)
    assert idx == 1

    # 2. New box at y=70 (centroid y=75) -> after b4 (index 3)
    new_bbox.get_centroid.return_value = (5, 75)
    idx = page.get_stack_index_by_position(new_bbox)
    assert idx == 3

    # 3. New box at y=-5 (centroid y=0) -> before b0 (index 0)
    new_bbox.get_centroid.return_value = (5, 0)
    idx = page.get_stack_index_by_position(new_bbox)
    assert idx == 0


@pytest.mark.integration
def test_tree_iter_next_word_stop_iteration() -> None:
    """Test TreeIter.next_word() state restoration on StopIteration."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    # Page -> Line (no words)
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )

    ti = TreeIter(page)
    # ti starts at page.
    # ti.next_bbox() will be line. line.type != "word".
    # Subsequent ti.next_bbox() will raise StopIteration.
    # next_word should restore state and raise StopIteration.

    old_iter = ti._iter.copy()
    old_bbox = ti._bbox.copy()

    with pytest.raises(StopIteration):
        ti.next_word()

    assert ti._iter == old_iter
    assert ti._bbox == old_bbox


@pytest.mark.integration
def test_tree_iter_previous_word_same_node() -> None:
    """Test TreeIter.previous_word() when previous_bbox returns the same node."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="page",
        parent=root,
    )
    w1 = canvas_obj.add_box(
        text="w",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )

    ti = TreeIter(w1)

    # Force previous_bbox to return w1 (which is current_bbox[-1])
    # and ensure it's a word so loop terminates
    with (
        patch.object(TreeIter, "previous_bbox", return_value=w1),
        pytest.raises(StopIteration),
    ):
        ti.previous_word()


def test_list_iter_insert_before_position_warnings(
    mocker: pytest.MockerFixture,
) -> None:
    """Test ListIter.insert_before_position() warnings."""
    li = ListIter()
    mock_logger = mocker.patch("scantpaper.canvas.logger")

    # bbox is None
    li.insert_before_position(None, 0, 100)
    mock_logger.warning.assert_called_with(
        "Attempted to add undefined box to confidence list"
    )

    # position beyond the list length
    bbox = MagicMock()
    li.insert_before_position(bbox, 10, 100)
    mock_logger.warning.assert_called_with(
        "insert_before_position: position $i does not exist in index"
    )


@pytest.mark.integration
def test_bbox_get_position_index_more() -> None:
    """Test Bbox.get_position_index() coverage."""
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    # Create a page first to serve as the root Bbox for TreeIter
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    # Case 1: parent.type == 'line' (sort_direction = 0)
    line = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )
    w1 = canvas_obj.add_box(
        text="w1", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=line
    )
    w2 = canvas_obj.add_box(
        text="w2", bbox=Rectangle(x=20, y=0, width=10, height=10), parent=line
    )
    assert w1.get_position_index() == 0
    assert w2.get_position_index() == 1

    # Case 2: parent.type != 'line' (e.g. 'page', sort_direction = 1)
    l1 = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )
    l2 = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=30, width=100, height=20),
        type="line",
        parent=page,
    )
    # page already has 'line' from Case 1 at index 2 (indices 0,1 are Rect/Text)
    # page children (Bboxes): [line, l1, l2]
    assert l1.get_position_index() == 1
    assert l2.get_position_index() == 2

    # Case 3: Nested non-Bbox parent
    # page -> non-Bbox parent -> word. Since non-Bbox parent has no get_children(),
    # get_position_index raises IndexError when word not found in page's children.
    # We simulate by adding w3 directly to page then patching children
    w3 = canvas_obj.add_box(
        text="w3", bbox=Rectangle(x=0, y=0, width=10, height=10), parent=page
    )
    # Remove w3 from page's children list to simulate orphan
    page.children.remove(w3)
    with pytest.raises(IndexError):
        w3.get_position_index()

    # Case 4: IndexError via mocking
    # We mock get_children to return a list NOT containing self
    with (
        patch.object(Bbox, "get_children", return_value=[w1]),
        pytest.raises(IndexError),
    ):
        w2.get_position_index()


@pytest.mark.integration
def test_canvas_color_setters() -> None:
    """Test max_color and min_color setters update HSV properties."""
    canvas = Canvas()

    # max_color setter
    canvas.max_color = "blue"
    assert canvas.max_color == "blue"
    # blue is h=240 in rgb2hsv
    assert canvas.get_max_color_hsv()["h"] == pytest.approx(240)

    # min_color setter
    canvas.min_color = "green"
    assert canvas.min_color == "green"
    # green is h=120 in rgb2hsv
    assert canvas.get_min_color_hsv()["h"] == pytest.approx(120)


def test_color_functions_coverage() -> None:
    """Test color functions edge cases."""
    # hsv2rgb with h >= 360
    c1 = hsv2rgb({"h": 360, "s": 1.0, "v": 1.0})
    c2 = hsv2rgb({"h": 0, "s": 1.0, "v": 1.0})
    assert_rgba_equal(c1, c2)

    # rgb2hsv with h < 0.0
    # In Python % operator with positive divisor returns non-negative.
    # We would need hsv["h"] to be negative after * 60.
    # Since we can't easily trigger this with normal RGBA, we can check a value
    # that would be negative if not for % 6.
    # Actually, let's just test a color that uses the red case with green < blue.
    res = rgb2hsv(rgba(0.8, 0.1, 0.2))
    assert res["h"] >= 0.0
    assert res["h"] < 360.0


@pytest.mark.integration
def test_canvas_index_none() -> None:
    """Test set_index_by_bbox and set_other_index with a None bbox."""
    canvas = Canvas()

    # set_index_by_bbox raises IndexError if bbox is None
    with pytest.raises(IndexError):
        canvas.set_index_by_bbox(cast("Bbox", cast("object", None)))

    # set_other_index returns early if bbox is None
    # We can check that it doesn't try to access self._current_index or similar
    # by verifying no error is raised and state doesn't change
    canvas._current_index = "position"
    canvas.set_other_index(None)
    assert canvas._current_index == "position"


@pytest.mark.integration
def test_canvas_add_box_with_transformation() -> None:
    """Test add_box with explicit transformation."""
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    # Create page first
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    # Provide explicit transformation
    trans = [10, 20, 30]
    bbox = canvas.add_box(
        text="test",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=page,
        transformation=trans,
    )

    assert bbox.transformation == trans


@pytest.mark.integration
def test_bbox_get_child_ordinal_not_found() -> None:
    """Test Bbox.get_child_ordinal() returns NOT_FOUND."""
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    # Create page bbox to be parent of others
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    bbox1 = canvas.add_box(
        text="b1",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=page,
    )
    bbox2 = canvas.add_box(
        text="b2",
        bbox=Rectangle(x=20, y=0, width=10, height=10),
        parent=page,
    )

    # bbox1 is not a child of bbox2
    assert bbox2.get_child_ordinal(bbox1) == NOT_FOUND


def test_list_iter_set_index_by_bbox_not_found() -> None:
    """Test ListIter.set_index_by_bbox() when the bbox is not found."""
    li = ListIter()
    bbox1 = MagicMock()
    bbox2 = MagicMock()

    # Add bbox1 to list
    li.add_box_to_index(bbox1, 50)

    # Try to find bbox2 which is NOT in the list
    res = li.set_index_by_bbox(bbox2, 50)
    assert res == EMPTY_LIST
    assert li.index == EMPTY_LIST


@pytest.mark.integration
def test_tree_iter_first_last_word() -> None:
    """Test TreeIter.first_word() and last_word() branches."""
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    # Create structure: Page -> Line -> Word
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=20),
        type="line",
        parent=page,
    )

    # To hit 1296: return bbox (where bbox.type == "word")
    # We need a parent that is a Bbox for TreeIter init to work (get_child_ordinal)
    # The 'page' Bbox created earlier is a suitable parent.
    page_word = canvas.add_box(
        text="weird",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=page,
    )
    # Initialize TreeIter while it is still a "page" so it becomes the root of iteration
    ti_p = TreeIter(page_word)

    # Now change type to "word" so first_word() sees a word immediately
    page_word.type = "word"

    assert ti_p.first_word() == page_word

    # To hit 1401: while bbox is not None and bbox.type != "word"
    # Structure: Page -> Word1 -> Line (empty).
    # last_bbox() -> Line. Line != word.
    # previous_bbox() -> Word1. Word1 == word. Loop ends.

    # Page (is a "page" now)
    page.type = "page"
    w1 = canvas.add_box(
        text="w1",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    l1 = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=20, width=100, height=10),
        type="line",
        parent=page,
    )

    ti_l = TreeIter(l1)
    assert ti_l.last_word() == w1


# Performance regression tests
def create_test_page_with_words(num_words: int, words_per_line: int = 10) -> str:
    """Create a test page with the specified number of words."""
    boxes = []

    # Add page
    boxes.append(
        {
            "depth": 0,
            "bbox": [0, 0, 800, 1100],
            "type": "page",
            "text": "",
        }
    )

    # Add lines and words
    for line_num, i in enumerate(range(0, num_words, words_per_line)):
        # Add line
        y_pos = 50 + line_num * 30
        boxes.append(
            {
                "depth": 1,
                "bbox": [50, y_pos, 750, y_pos + 25],
                "type": "line",
                "text": "",
            }
        )

        # Add words in this line
        for j in range(min(words_per_line, num_words - i)):
            x_pos = 60 + j * 70
            boxes.append(
                {
                    "depth": 2,
                    "bbox": [x_pos, y_pos + 2, x_pos + 60, y_pos + 23],
                    "type": "word",
                    "text": f"word{i + j}",
                    "confidence": 50 + (i + j) % 50,  # Vary confidence
                }
            )

    return json.dumps(boxes)


@pytest.mark.slow
@pytest.mark.integration
def test_canvas_no_stack_overflow(rose_pnm: str) -> None:
    """Test that large pages don't cause stack overflow.

    Before optimization, _boxed_text() was recursive and would hit
    Python's recursion limit (~1000) for large pages. This test ensures
    the iterative version can handle arbitrarily large pages.
    """
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )

        # Test with more than Python's default recursion limit
        num_words = 1500
        page.text_layer = create_test_page_with_words(num_words)
        # This should not raise RecursionError
        canvas = Canvas()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(page.text_layer)
        canvas.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=mlp.quit,
        )
        mlp.run()

        # Verify it actually loaded all words
        assert len(canvas.confidence_index.list) == num_words


@pytest.mark.integration
def test_canvas_motion_no_dragging() -> None:
    """Moving the pointer while not dragging leaves the offset alone."""
    canvas = Canvas()
    canvas.dragging = False
    canvas.set_offset = MagicMock()
    canvas._motion(None, 0.0, 0.0)
    canvas.set_offset.assert_not_called()


@pytest.mark.integration
def test_bbox_connect_new_signal(mocker: pytest.MockerFixture) -> None:
    """Test Bbox.connect with a new signal name."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    page = canvas.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    page.connect("custom-signal", lambda: None)
    assert "custom-signal" in page._callbacks


@pytest.mark.integration
def test_bbox_emit_callback(mocker: pytest.MockerFixture) -> None:
    """Test Bbox.emit invokes callback."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    page = canvas.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    callback = MagicMock()
    page.connect("custom-signal", callback)
    page.emit("custom-signal", "arg1")
    callback.assert_called_once_with("arg1")


@pytest.mark.integration
def test_delete_box_both_position_index_stop(mocker: pytest.MockerFixture) -> None:
    """Test delete_box when position_index raises StopIteration on both next/previous."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    page = canvas.add_box(
        text="p",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas.add_box(
        text="w",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    canvas.position_index = MagicMock()
    canvas.position_index.next_word.side_effect = StopIteration
    canvas.position_index.previous_word.side_effect = StopIteration
    word.delete_box()


@pytest.mark.integration
def test_draw_scene_pixbuf_none(mocker: pytest.MockerFixture) -> None:
    """Test _draw_scene returns early when pixbuf_size is None."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = None
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 100, 100)
    ctx = cairo.Context(surface)
    canvas._draw_scene(ctx)


@pytest.mark.integration
def test_draw_bbox_full(mocker: pytest.MockerFixture) -> None:
    """Test _draw_bbox and _draw_tree covering multiple branches."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    page = canvas.add_box(
        text="page title",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
        textangle=45,
        confidence=100,
    )
    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=0, height=10),
        type="word",
        parent=page,
        confidence=100,
    )
    canvas.add_box(
        text="hello",
        bbox=Rectangle(x=0, y=0, width=50, height=10),
        type="word",
        parent=page,
        textangle=0,
        confidence=100,
    )
    canvas.add_box(
        text="world",
        bbox=Rectangle(x=0, y=0, width=50, height=10),
        type="word",
        parent=page,
        textangle=30,
        confidence=100,
    )

    pg_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    pg_ctx = cairo.Context(pg_surface)

    def make_layout(text: str) -> object:
        layout = PangoCairo.create_layout(pg_ctx)
        font_desc = Pango.FontDescription.from_string("Sans 10")
        layout.set_font_description(font_desc)
        layout.set_text(text, -1)
        return layout

    def patched_create_pango_layout(ctx: object, bbox: Bbox) -> object:
        del ctx
        return make_layout(bbox.text)

    canvas._create_pango_layout = patched_create_pango_layout

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    ctx = cairo.Context(surface)
    canvas._draw_scene(ctx)
    canvas._draw_tree(ctx, None)


@pytest.mark.integration
def test_hit_test_reference_error(mocker: pytest.MockerFixture) -> None:
    """Test _hit_test raises ReferenceError when pixbuf or root is None."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    with pytest.raises(ReferenceError):
        canvas._hit_test(10, 10)
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._root_item = None
    with pytest.raises(ReferenceError):
        canvas._hit_test(10, 10)


@pytest.mark.integration
def test_set_zoom_with_center_clamp(mocker: pytest.MockerFixture) -> None:
    """Test _set_zoom_with_center clamps to MAX_ZOOM."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas._set_zoom_with_center(100, 0, 0)
    assert canvas.zoom == MAX_ZOOM


@pytest.mark.integration
def test_draw_bbox_none_confidence(mocker: pytest.MockerFixture) -> None:
    """Test _draw_bbox handles bbox with confidence=None (TypeError regression)."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    ctx = cairo.Context(surface)
    canvas._draw_scene(ctx)


@pytest.mark.integration
def test_hit_test_with_valid_state(mocker: pytest.MockerFixture) -> None:
    """Test _hit_test with valid pixbuf_size and root_item."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )

    result = canvas._hit_test(50, 50)
    assert result is not None


@pytest.mark.integration
def test_hit_test_nonzero_offset(mocker: pytest.MockerFixture) -> None:
    """Test _hit_test with non-zero offset matches forward transform."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 1000, "height": 1000}
    canvas._zoom = 2.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 50
    canvas._offset.y = 30
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=1000, height=1000),
        type="page",
        parent=root,
    )

    canvas.add_box(
        text="",
        bbox=Rectangle(x=30, y=30, width=10, height=10),
        type="line",
        parent=page,
    )

    # For image pixel (35, 35): wx = (35 + 50) * 2 = 170, wy = (35 + 30) * 2 = 130
    # hit_test should recover (35, 35) and find the line
    result = canvas._hit_test(170, 130)
    assert result is not None
    assert result.type == "line"


@pytest.mark.parametrize(
    ("ratio", "factor", "word_bbox", "widget_click"),
    [
        # HiDPI: the widget point is divided by the display scale factor
        (1.0, 2.0, (100, 100, 100, 50), (75, 62)),
        # Non-square resolution: the x axis is additionally divided by ratio
        (0.5, 1.0, (10, 20, 30, 40), (60, 40)),
    ],
)
@pytest.mark.integration
def test_hit_test_maps_widget_click_through_display_transform(
    mocker: pytest.MockerFixture,
    ratio: float,
    factor: float,
    word_bbox: tuple[int, int, int, int],
    widget_click: tuple[int, int],
) -> None:
    """A click focuses the word drawn under the pointer on scaled pages."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 1000, "height": 1000}
    canvas._zoom = 1.0
    canvas._resolution_ratio = ratio
    canvas.get_scale_factor = MagicMock(return_value=factor)
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    canvas.confidence_index = ListIter()
    page_cb = MagicMock()
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=1000, height=1000),
        type="page",
        parent=canvas.get_root_item(),
        edit_callback=page_cb,
    )
    word_cb = MagicMock()
    word = canvas.add_box(
        text="word",
        bbox=Rectangle(
            x=word_bbox[0],
            y=word_bbox[1],
            width=word_bbox[2],
            height=word_bbox[3],
        ),
        type="word",
        parent=page,
        edit_callback=word_cb,
    )

    canvas._button_pressed(_gesture(1), 1, widget_click[0], widget_click[1])

    word_cb.assert_called_once_with(word, canvas)
    page_cb.assert_not_called()


def test_button_press_callback_edge_cases() -> None:
    """Test button_press_callback with button != 1 and no canvas."""
    bbox = MagicMock()
    bbox.canvas = None

    callback = MagicMock()
    button_press_callback(bbox, None, 2, callback)
    callback.assert_not_called()
    bbox.emit.assert_not_called()

    callback = MagicMock()
    button_press_callback(bbox, None, 1, callback)
    callback.assert_called_once_with(bbox, None)
    bbox.emit.assert_called_once_with("clicked")


def test_bbox_connect_duplicate_signal() -> None:
    """Test Bbox.connect when signal already registered."""
    bbox = Bbox()
    cb = MagicMock()
    bbox.connect("sig", cb)
    bbox.connect("sig", cb)
    assert len(bbox._callbacks["sig"]) == 2


@pytest.mark.integration
def test_bbox_get_position_index_non_bbox_parent(mocker: pytest.MockerFixture) -> None:
    """Test get_position_index traverses non-Bbox parents."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    child = canvas_obj.add_box(
        text="c1",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        parent=page,
    )

    class NestedRoot(_CanvasRoot):
        """A root container that is itself nested under a Bbox parent."""

        def __init__(self, parent: Bbox | None) -> None:
            super().__init__()
            self.parent = parent

    # A container that is not a Bbox is what get_position_index has to climb
    # past to reach a word's siblings.
    root = NestedRoot(page)
    root.children.append(child)
    child.parent = root
    idx = child.get_position_index()
    assert idx == 0


@pytest.mark.integration
def test_bbox_walk_children_none_callback(mocker: pytest.MockerFixture) -> None:
    """Test walk_children with None callback."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    canvas_obj.add_box(
        text="child",
        bbox=Rectangle(x=0, y=0, width=50, height=50),
        type="word",
        parent=page,
    )
    page.walk_children(None)


@pytest.mark.integration
def test_bbox_update_box_no_canvas(mocker: pytest.MockerFixture) -> None:
    """Test update_box when canvas is None (covers 302->305, 327->exit)."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas_obj.add_box(
        text="word",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    word.canvas = None
    word.update_box("new", Rectangle(x=5, y=5, width=15, height=15))
    assert word.text == "new"


@pytest.mark.integration
def test_bbox_update_box_page_type_skips_bbox(mocker: pytest.MockerFixture) -> None:
    """Test update_box with type 'page' skips bbox update (covers 307->310)."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    canvas_obj.position_index = MagicMock()
    root = canvas_obj.get_root_item()
    container = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=200, height=200),
        type="line",
        parent=root,
    )
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=container,
    )
    page.update_box("title", Rectangle(x=10, y=10, width=80, height=80))
    assert page.text == "title"
    assert page.bbox.x == 0


@pytest.mark.integration
def test_bbox_update_box_indices_out_of_range(mocker: pytest.MockerFixture) -> None:
    """Test update_box when indices are out of parent_children bounds."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas_obj.add_box(
        text="old",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    with patch.object(Bbox, "get_position_index", side_effect=[0, 99]):
        word.update_box("new", Rectangle(x=5, y=5, width=15, height=15))
    assert word.text == "new"


def test_bbox_delete_box_no_canvas() -> None:
    """Test delete_box with bbox that has no canvas."""
    bbox = Bbox(
        text="test",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
    )
    bbox.delete_box()


@pytest.mark.integration
def test_bbox_delete_box_parent_none_or_not_found(mocker: pytest.MockerFixture) -> None:
    """Test delete_box with parent None or self not found in children."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas_obj.add_box(
        text="w",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    word.parent = None
    word.delete_box()


@pytest.mark.integration
def test_bbox_delete_box_self_not_in_children(mocker: pytest.MockerFixture) -> None:
    """Test delete_box when self is not found in parent_children."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()
    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    word = canvas_obj.add_box(
        text="w",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    page.children.remove(word)
    word.delete_box()


def test_bbox_is_slice_only_true_for_word() -> None:
    """Only a word box is an editable slice."""
    assert Bbox(type="word").is_slice
    for box_type in ("page", "column", "para", "line"):
        assert not Bbox(type=box_type).is_slice


def test_bbox_to_hocr_falsy_bbox_or_type() -> None:
    """Test to_hocr returns empty string when bbox or type is falsy."""
    bbox_no_bbox = Bbox(text="test", type="word")
    assert bbox_no_bbox.to_hocr() == ""

    bbox_no_type = Bbox(
        text="test",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type=None,
    )
    assert bbox_no_type.to_hocr() == ""


@pytest.mark.integration
def test_get_color_for_confidence_lookup_exists(mocker: pytest.MockerFixture) -> None:
    """Test get_color_for_confidence when lookup table already built."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj._color_lookup_table = ["#ff0000"]
    result = canvas_obj.get_color_for_confidence(75)
    assert result == "#ff0000"


@pytest.mark.integration
def test_canvas_set_text_finished_with_rebuild_edge(
    mocker: pytest.MockerFixture, rose_pnm: str
) -> None:
    """Test set_text finished_with_rebuild with missing bbox and no callback."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=rose_pnm,
            format="Portable anymap",
            resolution=POINTS_PER_INCH,
            dir=dirname,
        )
        page.text_layer = json.dumps(
            [
                {
                    "depth": 0,
                    "bbox": (0, 0, 100, 100),
                    "type": "page",
                    "text": "",
                },
                {
                    "depth": 1,
                    "bbox": (0, 0, 50, 20),
                    "type": "word",
                    "text": "",
                    "confidence": 90,
                },
                {
                    "depth": 1,
                    "bbox": (10, 0, 50, 20),
                    "type": "word",
                    "text": "hello",
                    "confidence": 80,
                },
            ]
        )
        canvas_obj = Canvas()
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        bboxes, indices = get_bboxes_and_indices(page.text_layer)
        callback_mock = MagicMock()
        canvas_obj.set_text(
            bboxes=bboxes,
            sorted_word_indices=indices,
            finished_callback=callback_mock,
        )
        GLib.timeout_add(500, mlp.quit)
        mlp.run()
        callback_mock.assert_called_once()


@pytest.mark.integration
def test_canvas_draw_func(mocker: pytest.MockerFixture) -> None:
    """Test the GTK4 draw function handler."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 100, 100)
    ctx = cairo.Context(surface)
    canvas._draw_func(canvas, ctx, 1, 1)


@pytest.mark.integration
def test_draw_bbox_more_branches(mocker: pytest.MockerFixture) -> None:
    """Test _draw_bbox with a per-frame layout, no layout, zero ink, no rotation."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()

    page = canvas.add_box(
        text="title",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
        textangle=0,
        transformation=[0, 0, 0],
        confidence=100,
    )

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    ctx = cairo.Context(surface)

    canvas._draw_scene(ctx)

    word = canvas.add_box(
        text="zero",
        bbox=Rectangle(x=50, y=50, width=50, height=10),
        type="word",
        parent=page,
        textangle=0,
        transformation=[0, 0, 0],
        confidence=100,
    )
    canvas._create_pango_layout = MagicMock(return_value=None)
    canvas._draw_scene(ctx)

    mock_layout = MagicMock()
    ink = MagicMock()
    ink.width = 0
    ink.height = 10
    mock_layout.get_pixel_extents.return_value = (ink, MagicMock())
    del canvas._create_pango_layout
    canvas._layout_cache = {(word, word.text, LAYOUT_FONT_DESCRIPTION): mock_layout}
    canvas._draw_bbox(ctx, word)

    canvas.add_box(
        text="new",
        bbox=Rectangle(x=30, y=30, width=40, height=10),
        type="word",
        parent=page,
        textangle=0,
        transformation=[0, 0, 0],
        confidence=100,
    )
    canvas._draw_scene(ctx)

    canvas._draw_tree(ctx, None)


@pytest.mark.integration
def test_find_bbox_at_edge_cases(mocker: pytest.MockerFixture) -> None:
    """Test _find_bbox_at with item=None and child with bbox=None."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    result = canvas_obj._find_bbox_at(None, 10, 10)
    assert result is None

    root = canvas_obj.get_root_item()
    child = Bbox(text="test")
    root.children.append(child)
    result = canvas_obj._find_bbox_at(root, 10, 10)
    assert result is None


@pytest.mark.integration
def test_boxed_text_no_callback(mocker: pytest.MockerFixture) -> None:
    """Test _boxed_text when finished_callback is falsy."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    canvas.confidence_index = ListIter()
    canvas.position_index = MagicMock()
    parent_mock = MagicMock()
    options = {
        "iter": iter([]),
        "idx": 0,
        "box": {"depth": 0, "bbox": (0, 0, 10, 10), "text": "t"},
        "parents": [parent_mock],
        "edit_callback": None,
        "bbox_map": {},
        "skip_confidence_index": True,
        "finished_callback": None,
    }
    result = canvas._boxed_text(cast("dict[str, object]", cast("object", options)))
    assert result == GLib.SOURCE_REMOVE


@pytest.mark.integration
def test_button_pressed_released_more(mocker: pytest.MockerFixture) -> None:
    """Test _button_pressed and _button_released edge cases."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    rect = Gdk.Rectangle()
    rect.width = 200
    rect.height = 200
    canvas.get_allocation = MagicMock(return_value=rect)
    canvas.get_width = MagicMock(return_value=rect.width)
    canvas.get_height = MagicMock(return_value=rect.height)
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
        edit_callback=MagicMock(),
    )

    canvas._button_pressed(_gesture(1), 1, 50, 50)
    canvas._button_pressed(_gesture(3), 1, 50, 50)

    canvas._pixbuf_size = None
    canvas._button_pressed(_gesture(1), 1, 50, 50)


@pytest.mark.integration
def test_canvas_draw_selection_rectangle(mocker: pytest.MockerFixture) -> None:
    """Dragging on empty space emits a selection-drawn rectangle in image coords."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    root = canvas.get_root_item()
    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
        edit_callback=MagicMock(),
    )
    received = []
    canvas.connect(
        "selection-drawn",
        lambda _c, rect: received.append((rect.x, rect.y, rect.width, rect.height)),
    )

    canvas._button_pressed(_gesture(1), 1, 10, 10)
    canvas._motion(None, 40, 30)
    canvas._button_released(_gesture(1), 1, 40, 30)

    assert received == [(10, 10, 30, 20)]


@pytest.mark.integration
def test_drag_in_container_whitespace_emits_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """A drag in container whitespace emits its rectangle in image coords."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR, edit_callback=MagicMock())
    received = []
    canvas.connect(
        "selection-drawn",
        lambda _c, rect: received.append((rect.x, rect.y, rect.width, rect.height)),
    )

    canvas._button_pressed(_gesture(1), 1, 400, 50)
    canvas._motion(None, 450, 80)
    canvas._button_released(_gesture(1), 1, 450, 80)

    assert received == [(400, 50, 50, 30)]


@pytest.mark.integration
def test_canvas_click_on_bbox_does_not_draw_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """A plain click on an editable word focuses it and never draws a selection."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    canvas.add_box(
        text="word",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="word",
        parent=page,
        edit_callback=MagicMock(),
    )
    received = []
    canvas.connect("selection-drawn", lambda _c, rect: received.append(rect))

    canvas._button_pressed(_gesture(1), 1, 50, 50)
    canvas._motion(None, 60, 60)
    canvas._button_released(_gesture(1), 1, 60, 60)

    assert received == []
    assert not canvas._drawing


@pytest.mark.integration
def test_pan_tool_press_on_word_does_not_focus(
    mocker: pytest.MockerFixture,
) -> None:
    """Under Pan a press on a word pans and never focuses the slice."""
    canvas = _routing_canvas(mocker)
    canvas.tool_mode = DRAGGER_TOOL
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    edit_callback = MagicMock()
    canvas.add_box(
        text="word",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="word",
        parent=page,
        edit_callback=edit_callback,
    )

    canvas._button_pressed(_gesture(Gdk.BUTTON_PRIMARY), 1, 50, 50)
    edit_callback.assert_not_called()
    assert canvas.dragging is True
    canvas._motion(None, 40, 40)
    canvas._button_released(_gesture(Gdk.BUTTON_PRIMARY), 1, 40, 40)

    offset = canvas.get_offset()
    assert (offset.x, offset.y) == (-10, -10)
    assert canvas._drawing is False


@pytest.mark.integration
def test_container_press_does_not_focus_or_crash_in_confidence_order(
    mocker: pytest.MockerFixture,
) -> None:
    """A press in container whitespace draws a selection, not a container edit."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    edit_callback = MagicMock()
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR, edit_callback=edit_callback)
    canvas.sort_by_confidence()

    canvas._button_pressed(_gesture(1), 1, 400, 50)

    edit_callback.assert_not_called()
    assert canvas._drawing


@pytest.mark.integration
def test_plain_click_in_container_whitespace_is_inert(
    mocker: pytest.MockerFixture,
) -> None:
    """A press and release without motion neither focuses nor selects."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    edit_callback = MagicMock()
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR, edit_callback=edit_callback)
    canvas.sort_by_confidence()
    received = []
    canvas.connect("selection-drawn", lambda _c, rect: received.append(rect))

    canvas._button_pressed(_gesture(1), 1, 400, 50)
    canvas._button_released(_gesture(1), 1, 400, 50)

    edit_callback.assert_not_called()
    assert received == []
    assert not canvas._drawing


@pytest.mark.integration
def test_canvas_click_without_pixbuf_does_not_draw(
    mocker: pytest.MockerFixture,
) -> None:
    """Pressing with no image displayed must not start a selection draw."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = None
    canvas._button_pressed(_gesture(1), 1, 10, 10)
    assert not canvas._drawing


@pytest.mark.integration
def test_set_page_extent_allows_drag_without_layer(
    mocker: pytest.MockerFixture,
) -> None:
    """A known page extent lets an empty canvas draw its first selection.

    The page extent is enough to draw and release a selection rectangle
    even though no text layer has been loaded into the canvas.
    """
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    qd = mocker.patch.object(canvas, "queue_draw")
    canvas.set_page_extent(100, 100)
    assert canvas.get_pixbuf_size() == {"width": 100, "height": 100}
    qd.assert_called_once()

    render_background = mocker.patch("gi.repository.Gtk.render_background")
    render_frame = mocker.patch("gi.repository.Gtk.render_frame")
    received = []
    canvas.connect(
        "selection-drawn",
        lambda _c, rect: received.append((rect.x, rect.y, rect.width, rect.height)),
    )

    canvas._button_pressed(_gesture(1), 1, 10, 10)
    assert canvas._drawing
    canvas._motion(None, 40, 30)
    canvas._draw_scene(MagicMock())
    render_background.assert_called_once()
    render_frame.assert_called_once()
    canvas._button_released(_gesture(1), 1, 40, 30)

    assert received == [(10, 10, 30, 20)]


@pytest.mark.integration
def test_hocr_with_extent_and_empty_root_returns_empty(
    mocker: pytest.MockerFixture,
) -> None:
    """hocr() returns '' when the extent is known but the root is empty."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas.set_page_extent(100, 100)
    assert canvas.hocr() == ""


@pytest.mark.integration
def test_canvas_selection_property_redraws(mocker: pytest.MockerFixture) -> None:
    """Setting the canvas selection stores it and schedules a redraw."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    qd = mocker.patch.object(canvas, "queue_draw")
    rect = Rectangle(x=0, y=0, width=10, height=10)
    canvas.selection = rect
    assert canvas.selection.x == 0
    assert canvas.selection.width == 10
    qd.assert_called()


@pytest.mark.integration
def test_canvas_resolution_ratio_property_redraws(
    mocker: pytest.MockerFixture,
) -> None:
    """Setting resolution_ratio via the property stores it and redraws.

    A changed value is stored and queues a redraw; the unchanged value does
    not. This exercises the property getter and the changed-value branch of
    the setter.
    """
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    qd = mocker.patch.object(canvas, "queue_draw")
    assert canvas.resolution_ratio == 1.0
    canvas.resolution_ratio = 0.5
    assert canvas.resolution_ratio == 0.5
    qd.assert_called_once()
    qd.reset_mock()
    canvas.resolution_ratio = 0.5
    qd.assert_not_called()


@pytest.mark.integration
def test_canvas_draw_scene_skips_degenerate_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """A zero-size in-progress selection draws no rubberband."""
    render_bg = mocker.patch("gi.repository.Gtk.render_background")
    render_frame = mocker.patch("gi.repository.Gtk.render_frame")
    canvas = _canvas_with_page(mocker)

    canvas._button_pressed(_gesture(1), 1, 10, 10)
    canvas._draw_scene(MagicMock())

    render_bg.assert_not_called()
    render_frame.assert_not_called()


def _canvas_with_page(mocker: pytest.MockerFixture) -> Canvas:
    """Return a real Canvas with a page box and an image size."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    root = canvas.get_root_item()
    canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    return canvas


def _rubberband_canvas(*, selection: bool) -> Canvas:
    """Return a rendering-ready Canvas showing a 100x100 scene at 1:1."""
    canvas = Canvas()
    canvas._pixbuf_size = {"width": 100, "height": 100}
    canvas._zoom = 1.0
    canvas._offset = Gdk.Rectangle()
    canvas._offset.x = 0
    canvas._offset.y = 0
    if selection:
        canvas.selection = Rectangle(x=10, y=10, width=40, height=30)
    return canvas


def _render_canvas_scene(
    canvas: Canvas, width: int = 60, height: int = 60
) -> cairo.ImageSurface:
    """Render _draw_scene into a white-filled surface."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(1, 1, 1)
    ctx.paint()
    canvas._draw_scene(ctx)
    surface.flush()
    return surface


def _canvas_pixel(surface: cairo.ImageSurface, x: int, y: int) -> tuple[int, int, int]:
    """Return the red, green and blue of one pixel."""
    offset = y * surface.get_stride() + x * 4
    return argb32_rgb(bytes(surface.get_data()), offset)


def _canvas_selection_bounds(canvas: Canvas) -> tuple[int, int, int, int]:
    """Widget coordinates of the fixed selection rectangle."""
    sx, sy = canvas._scale_factors()
    return int(10 * sx), int(10 * sy), int(50 * sx), int(40 * sy)


@pytest.mark.usefixtures("_selection_css")
@pytest.mark.integration
def test_canvas_selection_paints_with_rule() -> None:
    """The shipped .rubberband rule paints the canvas selection visibly."""
    plain = _render_canvas_scene(_rubberband_canvas(selection=False))
    painted = _render_canvas_scene(_rubberband_canvas(selection=True))
    x1, y1, x2, y2 = _canvas_selection_bounds(_rubberband_canvas(selection=False))
    changed = [
        (x, y)
        for y in range(y1, y2)
        for x in range(x1, x2)
        if _canvas_pixel(painted, x, y) != _canvas_pixel(plain, x, y)
    ]
    assert changed, "canvas selection must paint pixels once the rule is attached"
    assert _canvas_pixel(painted, max(x1 - 2, 0), max(y1 - 2, 0)) == _canvas_pixel(
        plain, max(x1 - 2, 0), max(y1 - 2, 0)
    ), "pixels outside the canvas selection must be untouched"


def _canvas_selection_center_pixel() -> tuple[int, int, int]:
    """Return the red, green and blue of a pixel well inside the selection."""
    painted = _render_canvas_scene(_rubberband_canvas(selection=True))
    x1, y1, x2, y2 = _canvas_selection_bounds(_rubberband_canvas(selection=False))
    return _canvas_pixel(painted, (x1 + x2) // 2, (y1 + y2) // 2)


@pytest.mark.usefixtures("_selection_css")
@pytest.mark.integration
def test_canvas_selection_is_themeable() -> None:
    """A user .rubberband rule at higher priority overrides the default."""
    default_pixel = _canvas_selection_center_pixel()
    display = Gdk.Display.get_default()
    override = Gtk.CssProvider()
    override.load_from_data(
        b".rubberband { background-color: rgb(255, 0, 0);"
        b" background-image: none;"
        b" border: 1px solid rgb(255, 0, 0); }"
    )
    Gtk.StyleContext.add_provider_for_display(
        display, override, Gtk.STYLE_PROVIDER_PRIORITY_USER
    )
    try:
        overridden_pixel = _canvas_selection_center_pixel()
    finally:
        Gtk.StyleContext.remove_provider_for_display(display, override)
    assert overridden_pixel != default_pixel, (
        "a user .rubberband rule must change the selection colour"
    )
    assert overridden_pixel == (255, 0, 0), (
        "the user rule's solid red must win over the shipped default"
    )


@pytest.mark.integration
def test_canvas_draw_scene_renders_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """_draw_scene draws the shared selection as a rubberband rectangle."""
    render_bg = mocker.patch("gi.repository.Gtk.render_background")
    render_frame = mocker.patch("gi.repository.Gtk.render_frame")
    canvas = _canvas_with_page(mocker)
    canvas.selection = Rectangle(x=5, y=5, width=10, height=10)

    canvas._draw_scene(MagicMock())

    render_bg.assert_called()
    render_frame.assert_called()


@pytest.mark.parametrize("in_progress", [False, True])
@pytest.mark.integration
def test_canvas_rubberband_does_not_mutate_widget_css(
    mocker: pytest.MockerFixture, *, in_progress: bool
) -> None:
    """The selection style stays on a saved context, not the Canvas node."""
    canvas = _canvas_with_page(mocker)
    if in_progress:
        canvas._button_pressed(_gesture(1), 1, 10, 10)
        canvas._motion(None, 40, 30)
    else:
        canvas.selection = Rectangle(x=5, y=5, width=10, height=10)
    original_classes = tuple(canvas.get_css_classes())
    rendered = []

    def record_style(style: Gtk.StyleContext, _context: object, *_args: object) -> None:
        assert style.has_class(STYLE_CLASS_RUBBERBAND)
        assert not canvas.has_css_class(STYLE_CLASS_RUBBERBAND)
        assert tuple(canvas.get_css_classes()) == original_classes
        rendered.append(True)

    mocker.patch("gi.repository.Gtk.render_background", side_effect=record_style)
    mocker.patch("gi.repository.Gtk.render_frame", side_effect=record_style)

    canvas._draw_scene(MagicMock())

    assert len(rendered) == 2
    assert tuple(canvas.get_css_classes()) == original_classes
    assert not canvas.has_css_class(STYLE_CLASS_RUBBERBAND)


@_requires_widget_color
@pytest.mark.parametrize("in_progress", [False, True])
@pytest.mark.integration
def test_canvas_rubberband_preserves_widget_style(
    mocker: pytest.MockerFixture, *, in_progress: bool
) -> None:
    """The saved rubberband style paints while the Canvas style stays fixed."""
    with css_provider(_RUBBERBAND_STYLE_CSS):
        canvas = _canvas_with_page(mocker)
        if in_progress:
            canvas._button_pressed(_gesture(1), 1, 10, 10)
            canvas._motion(None, 40, 30)
        else:
            canvas.selection = Rectangle(x=5, y=5, width=10, height=10)
        baseline = canvas.get_color().to_string()
        assert baseline != "rgb(50,60,220)"
        rendered = []

        def record_style(
            style: Gtk.StyleContext, _context: object, *_args: object
        ) -> None:
            assert style.get_color().to_string() == "rgb(50,60,220)"
            assert canvas.get_color().to_string() == baseline
            rendered.append(True)

        mocker.patch("gi.repository.Gtk.render_background", side_effect=record_style)
        mocker.patch("gi.repository.Gtk.render_frame", side_effect=record_style)

        canvas._draw_scene(MagicMock())

        assert len(rendered) == 2
        assert canvas.get_color().to_string() == baseline


@pytest.mark.parametrize(
    ("zoom", "offset_x", "offset_y"),
    [
        (2.0, 100, 50),
        (1.0, 100, 50),
        (2.0, 0, 0),
    ],
)
@pytest.mark.integration
def test_canvas_selection_aligns_with_scene(
    mocker: pytest.MockerFixture, zoom: float, offset_x: float, offset_y: int
) -> None:
    """The selection rubberband lands at the scene-corrected widget coords."""
    calls: list[tuple[float, float, float, float]] = []

    def capture_bg(
        _style: object, _cr: object, x: float, y: float, w: float, h: float
    ) -> None:
        calls.append((x, y, w, h))

    mocker.patch("gi.repository.Gtk.render_background", side_effect=capture_bg)
    mocker.patch("gi.repository.Gtk.render_frame")

    canvas = _canvas_with_page(mocker)
    canvas._zoom = zoom
    canvas._offset.x = offset_x
    canvas._offset.y = offset_y
    canvas.selection = Rectangle(x=500, y=300, width=100, height=40)

    canvas._draw_scene(MagicMock())

    assert calls == [
        (
            (500 + offset_x) * zoom,
            (300 + offset_y) * zoom,
            100 * zoom,
            40 * zoom,
        )
    ]


@pytest.mark.parametrize(
    ("ratio", "factor", "expected"),
    [
        # non-square resolution: x axis scaled by zoom / factor / ratio
        (0.5, 1.0, (20.0, 20.0, 60.0, 40.0)),
        # HiDPI: both axes divided by the display scale factor
        (1.0, 2.0, (5.0, 10.0, 15.0, 20.0)),
    ],
)
@pytest.mark.integration
def test_canvas_selection_matches_imageview_ratio_and_factor(
    mocker: pytest.MockerFixture,
    ratio: float,
    factor: float,
    expected: tuple[float, float, float, float],
) -> None:
    """The selection rubberband applies the ImageView's ratio and scale factor."""
    calls: list[tuple[float, float, float, float]] = []

    def capture_bg(
        _style: object, _cr: object, x: float, y: float, w: float, h: float
    ) -> None:
        calls.append((x, y, w, h))

    mocker.patch("gi.repository.Gtk.render_background", side_effect=capture_bg)
    mocker.patch("gi.repository.Gtk.render_frame")

    canvas = _canvas_with_page(mocker)
    canvas._zoom = 1.0
    canvas._resolution_ratio = ratio
    canvas.get_scale_factor = MagicMock(return_value=factor)
    canvas._offset.x = 0
    canvas._offset.y = 0
    canvas.selection = Rectangle(x=10, y=20, width=30, height=40)

    canvas._draw_scene(MagicMock())

    assert calls == [expected]


@pytest.mark.integration
def test_canvas_widget_to_image_rect_is_inverse_transform(
    mocker: pytest.MockerFixture,
) -> None:
    """A widget drag round-trips through the same non-uniform transform."""
    canvas = _canvas_with_page(mocker)
    canvas._zoom = 1.0
    canvas._resolution_ratio = 0.5
    canvas.get_scale_factor = MagicMock(return_value=2.0)
    canvas._offset.x = 0
    canvas._offset.y = 0

    rect = canvas._widget_to_image_rect(10, 5, 70, 15)

    assert (rect.x, rect.y, rect.width, rect.height) == (10, 10, 60, 20)


@pytest.mark.integration
def test_canvas_draw_scene_renders_in_progress_drag(
    mocker: pytest.MockerFixture,
) -> None:
    """While dragging, _draw_scene renders the live rectangle instead."""
    render_bg = mocker.patch("gi.repository.Gtk.render_background")
    render_frame = mocker.patch("gi.repository.Gtk.render_frame")
    canvas = _canvas_with_page(mocker)

    canvas._button_pressed(_gesture(1), 1, 10, 10)
    canvas._motion(None, 40, 30)
    canvas._draw_scene(MagicMock())

    render_bg.assert_called()
    render_frame.assert_called()


def test_list_iter_get_previous_bbox_at_zero() -> None:
    """Test get_previous_bbox when index is already 0."""
    li = ListIter()
    bbox = MagicMock()
    li.add_box_to_index(bbox, 90)
    li.get_first_bbox()
    result = li.get_previous_bbox()
    assert result == bbox
    assert li.index == 0


@pytest.mark.integration
def test_tree_iter_non_bbox_children(mocker: pytest.MockerFixture) -> None:
    """Test TreeIter with non-Bbox children and siblings."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas_obj = Canvas()
    canvas_obj.confidence_index = ListIter()
    root = canvas_obj.get_root_item()

    page = canvas_obj.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=100, height=100),
        type="page",
        parent=root,
    )
    canvas_obj.add_box(
        text="w1",
        bbox=Rectangle(x=0, y=0, width=10, height=10),
        type="word",
        parent=page,
    )
    canvas_obj.add_box(
        text="w2",
        bbox=Rectangle(x=20, y=0, width=10, height=10),
        type="word",
        parent=page,
    )

    non_bbox = MagicMock()
    page.children.insert(0, non_bbox)
    page.children.append(MagicMock())

    ti = TreeIter(page)
    ti.next_bbox()
    ti.next_bbox()


# ---------------------------------------------------------------------------
# Structural edits: the scene graph is the serialisation source of truth
# ---------------------------------------------------------------------------

THREE_WORD_LINE_HOCR = (
    HOCR_HEADER
    + """ <body>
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
)

TWO_LINE_HOCR = (
    HOCR_HEADER
    + """ <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 500 200'>
   <div class='ocr_carea' id='block_1_1' title="bbox 0 0 500 200">
    <p class='ocr_par'>
     <span class='ocr_line' id='line_1_1' title="bbox 0 0 300 100">
      <span class='ocr_word' id='word_1_1' title="bbox 0 0 100 100">
       <span class='xocr_word' id='xword_1_1' title="x_wconf 10">ALPHA</span>
      </span>
      <span class='ocr_word' id='word_1_2' title="bbox 100 0 200 100">
       <span class='xocr_word' id='xword_1_2' title="x_wconf 20">BRAVO</span>
      </span>
     </span>
     <span class='ocr_line' id='line_1_2' title="bbox 0 100 300 200">
      <span class='ocr_word' id='word_2_1' title="bbox 0 100 100 200">
       <span class='xocr_word' id='xword_2_1' title="x_wconf 15">DELTA</span>
      </span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
)

# The shape layer.py:_new_layer_json builds for a fresh annotation layer: a
# page box with words hanging directly off it.
ANNOTATION_LAYER_JSON = json.dumps(
    [
        {"type": "page", "bbox": [0, 0, 500, 100], "depth": 0},
        {"type": "word", "bbox": [0, 0, 100, 100], "text": "NOTE", "depth": 1},
        {"type": "word", "bbox": [100, 0, 200, 100], "text": "TWO", "depth": 1},
    ]
)


def canvas_from_hocr(
    hocr: str,
    json_string: str | None = None,
    edit_callback: Callable[..., object] | None = None,
) -> Canvas:
    """Build a Canvas from hOCR (or a bboxtree JSON string) and wait for it."""
    if json_string is None:
        tree = Bboxtree()
        tree.from_hocr(hocr)
        json_string = tree.json()
    bboxes, indices = get_bboxes_and_indices(json_string)
    canvas = Canvas()
    loop = safe_mainloop()
    canvas.set_text(
        bboxes=bboxes,
        sorted_word_indices=indices,
        edit_callback=edit_callback,
        finished_callback=loop.quit,
    )
    loop.run()
    return canvas


def words_of(canvas: Canvas) -> list[str]:
    """Return the text of every word box in the scene graph, in tree order."""

    def walk(item: Bbox | _CanvasRoot) -> Generator[str, None, None]:
        for child in item.get_children():
            if child.type == "word":
                yield child.text
            yield from walk(child)

    return list(walk(canvas.get_root_item()))


@pytest.mark.integration
def test_delete_word_absent_from_hocr_and_tree() -> None:
    """A deleted word leaves the scene graph and the serialised hOCR."""
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas.sort_by_confidence()
    bbox = canvas.get_first_bbox()
    assert bbox.text == "ALPHA"
    line = bbox.parent

    bbox.delete_box()

    assert words_of(canvas) == ["BRAVO", "CHARLIE"]
    assert bbox not in line.children
    hocr = canvas.hocr()
    assert "ALPHA" not in hocr
    assert "BRAVO" in hocr
    assert "CHARLIE" in hocr


@pytest.mark.integration
def test_delete_word_from_annotation_layer_absent_from_hocr() -> None:
    """A deleted annotation note leaves the tree and the serialised hOCR."""
    canvas = canvas_from_hocr("", ANNOTATION_LAYER_JSON)
    canvas.sort_by_confidence()
    bbox = canvas.get_first_bbox()
    assert bbox.text == "NOTE"
    page = bbox.parent
    assert page.type == "page"

    bbox.delete_box()

    assert words_of(canvas) == ["TWO"]
    assert bbox not in page.children
    assert "NOTE" not in canvas.hocr()
    assert "TWO" in canvas.hocr()


def word_by_text(canvas: Canvas, text: str) -> Bbox:
    """Return the word box carrying the given text."""
    return {word.text: word for word in canvas._words_in_reading_order()}[text]


@pytest.mark.integration
def test_delete_last_word_of_line_leaves_no_empty_line() -> None:
    """Deleting the only word of a line removes the line itself."""
    canvas = canvas_from_hocr(TWO_LINE_HOCR)
    canvas.sort_by_position()

    # DELTA is the only word of line_1_2, so that line must go with it.
    only_word = word_by_text(canvas, "DELTA")
    line = only_word.parent
    assert line.id == "line_1_2"
    assert only_word.parent is not None

    only_word.delete_box()

    hocr = canvas.hocr()
    assert "DELTA" not in hocr
    assert "line_1_2" not in hocr
    assert "line_1_1" in hocr
    assert "ALPHA" in hocr
    assert "BRAVO" in hocr


@pytest.mark.integration
def test_delete_every_word_keeps_page_geometry_only() -> None:
    """Emptying a page leaves the page box and no empty container elements."""
    canvas = canvas_from_hocr(TWO_LINE_HOCR)
    canvas.sort_by_position()
    for text in ["ALPHA", "BRAVO", "DELTA"]:
        word_by_text(canvas, text).delete_box()

    hocr = canvas.hocr()
    assert words_of(canvas) == []
    body = hocr.split("<body>", 1)[1]
    for element in ["ocr_carea", "ocr_par", "ocr_line", "ocr_word"]:
        assert f"class='{element}'" not in body
    assert "class='ocr_page'" in body
    assert "bbox 0 0 500 200" in hocr


@pytest.mark.integration
def test_changed_text_is_redrawn_on_next_frame(
    mocker: pytest.MockerFixture,
) -> None:
    """After a text change the next drawn frame lays out the new text."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas._pixbuf_size = {"width": 500, "height": 100}
    canvas.sort_by_confidence()
    bbox = cast("Bbox", canvas.get_first_bbox())
    canvas.set_index_by_bbox(bbox)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 500, 100)
    ctx = cairo.Context(surface)

    laid_out: list[str] = []
    original = canvas._create_pango_layout

    def recording_create_pango_layout(ctx_arg: object, box: Bbox) -> Pango.Layout:
        """Record the text each layout is built from."""
        if box is bbox:
            laid_out.append(box.text)
        return original(ctx_arg, box)

    cast("object", canvas)._create_pango_layout = recording_create_pango_layout

    canvas._draw_scene(ctx)
    assert laid_out == ["ALPHA"]

    canvas.update_word(bbox, "ALPHA-CORRECTED", bbox.bbox)

    canvas._draw_scene(ctx)
    assert laid_out == ["ALPHA", "ALPHA-CORRECTED"]
    # The layout is cached on the Canvas, keyed on the text, so the corrected
    # word gets its own layout. Nothing drawing-related is retained on the box.
    assert canvas._layout_for(ctx, bbox) is not None
    assert not hasattr(bbox, "pango_layout")


@pytest.mark.integration
def test_one_layout_is_reused_per_box_per_frame(
    mocker: pytest.MockerFixture,
) -> None:
    """A box drawn twice in one frame reuses a single layout."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas._pixbuf_size = {"width": 500, "height": 100}
    canvas.sort_by_confidence()
    bbox = cast("Bbox", canvas.get_first_bbox())
    canvas.set_index_by_bbox(bbox)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 500, 100)
    ctx = cairo.Context(surface)

    canvas._layout_cache = {}
    try:
        first = canvas._layout_for(ctx, bbox)
        second = canvas._layout_for(ctx, bbox)
    finally:
        canvas._layout_cache = None
    assert first is second


@pytest.mark.integration
def test_forward_navigation_visits_only_survivors_in_position_order() -> None:
    """Position order skips deleted words and keeps reading order."""
    for order in ("confidence", "position"):
        canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
        if order == "confidence":
            canvas.sort_by_confidence()
        else:
            canvas.sort_by_position()

        deleted = cast("Bbox", canvas.get_first_bbox())
        assert deleted.text == "ALPHA"
        deleted.delete_box()

        survivors = words_of(canvas)
        visited = [cast("Bbox", canvas.get_current_bbox()).text]
        visited += [
            cast("Bbox", canvas.get_next_bbox()).text for _ in range(len(survivors) - 1)
        ]

        assert visited == survivors == ["BRAVO", "CHARLIE"], order
        assert deleted not in [entry[0] for entry in canvas.confidence_index.list], (
            order
        )


@pytest.mark.integration
def test_hocr_round_trip_preserves_words() -> None:
    """Serialising and reparsing the canvas preserves every word."""
    canvas = canvas_from_hocr(TWO_LINE_HOCR)
    expected = words_of(canvas)
    assert expected == ["ALPHA", "BRAVO", "DELTA"]

    tree = Bboxtree()
    tree.from_hocr(canvas.hocr())
    reparsed = [box["text"] for box in tree.each_bbox() if box["type"] == "word"]
    assert reparsed == expected


@pytest.mark.integration
def test_correction_moves_word_in_confidence_order() -> None:
    """A corrected word leaves its low-confidence rank for the high end."""
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas.sort_by_confidence()
    lowest = cast("Bbox", canvas.get_first_bbox())
    assert lowest.text == "ALPHA"

    def confidence_order() -> list[str]:
        return [word.text for word, _ in canvas.confidence_index.list]

    assert confidence_order() == ["ALPHA", "BRAVO", "CHARLIE"]

    canvas.update_word(lowest, "ALPHA", lowest.bbox)

    assert confidence_order() == ["BRAVO", "CHARLIE", "ALPHA"]
    assert lowest not in [entry[0] for entry in canvas.confidence_index.list[:2]]


@pytest.mark.integration
def test_deleting_last_word_reports_no_current_bbox() -> None:
    """Deleting the final word leaves navigation with nothing current."""
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas.sort_by_confidence()
    for text in ["CHARLIE", "BRAVO", "ALPHA"]:
        word = word_by_text(canvas, text)
        canvas.set_index_by_bbox(word)
        word.delete_box()

    assert words_of(canvas) == []
    assert canvas.confidence_index.list == []
    assert canvas.get_current_bbox() is None


@pytest.mark.integration
def test_deleting_does_not_warn_about_index_state(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Deleting words leaves both indexes defined and logs no index warnings."""
    canvas = canvas_from_hocr(TWO_LINE_HOCR)
    canvas.sort_by_confidence()
    for text in ["ALPHA", "BRAVO", "DELTA"]:
        with caplog.at_level(logging.WARNING):
            word = word_by_text(canvas, text)
            canvas.set_index_by_bbox(word)
            word.delete_box()

    assert "confidence list" not in caplog.text
    assert "not in the index" not in caplog.text


@pytest.mark.integration
def test_moving_a_word_reorders_it_among_its_siblings() -> None:
    """A correction that moves a word right reorders it in the tree and hOCR."""
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas.sort_by_position()
    word = word_by_text(canvas, "ALPHA")
    line = word.parent

    moved = Rectangle.from_bbox(250, 0, 350, 100)
    canvas.update_word(word, "ALPHA", moved)

    assert line.get_children()[-1] is word
    hocr = canvas.hocr()
    assert hocr.index("BRAVO") < hocr.index("CHARLIE") < hocr.index("ALPHA")


@pytest.mark.integration
def test_unchanged_text_reuses_its_layout_across_frames() -> None:
    """Redrawing an unchanged page reuses layouts instead of rebuilding them.

    Zoom, pan and resize each trigger a fresh frame, so the cache has to survive
    the frame or every redraw would re-lay-out the whole page.
    """
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas._pixbuf_size = {"width": 500, "height": 100}
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 500, 100)
    ctx = cairo.Context(surface)
    original = canvas._create_pango_layout
    created: list[str] = []

    def counting_create(ctx_arg: object, box: Bbox) -> Pango.Layout:
        created.append(box.text)
        return original(ctx_arg, box)

    cast("object", canvas)._create_pango_layout = counting_create

    canvas._draw_scene(ctx)
    canvas._draw_scene(ctx)
    canvas._draw_scene(ctx)

    assert created.count("ALPHA") == 1
    assert len(created) == 3


@pytest.mark.integration
def test_deleting_a_word_drops_its_cached_layout() -> None:
    """A deleted word does not keep its layout alive."""
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas._pixbuf_size = {"width": 500, "height": 100}
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 500, 100)
    ctx = cairo.Context(surface)
    canvas._draw_scene(ctx)

    canvas.delete_word(word_by_text(canvas, "ALPHA"))

    assert not any(key[0].text == "ALPHA" for key in canvas._layout_cache)


@pytest.mark.integration
def test_delete_word_without_indexes_still_detaches(
    mocker: pytest.MockerFixture,
) -> None:
    """Deleting a word works even when neither index has been built yet."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    canvas.confidence_index = None
    canvas.position_index = None
    bbox = word_by_text(canvas, "ALPHA")

    canvas.delete_word(bbox)

    assert words_of(canvas) == ["BRAVO", "CHARLIE"]
    assert "ALPHA" not in canvas.hocr()


def test_remove_bbox_shifts_a_cursor_pointing_later() -> None:
    """Removing an entry before the cursor keeps the cursor on the same word."""
    li = ListIter()
    first, second, third = MagicMock(), MagicMock(), MagicMock()
    for bbox, value in [(first, 10), (second, 20), (third, 30)]:
        li.add_box_to_index(bbox, value)

    li.set_index_by_bbox(third, 30)
    assert li.get_current_bbox() is third

    li.remove_bbox(first)

    assert li.index == 1
    assert li.get_current_bbox() is third


def test_remove_bbox_of_an_absent_box_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Removing a box that was never indexed warns instead of corrupting."""
    li = ListIter()
    present = MagicMock()
    li.add_box_to_index(present, 50)

    with caplog.at_level(logging.WARNING):
        li.remove_bbox(MagicMock())

    assert "not in the index" in caplog.text
    assert li.list == [[present, 50]]


@pytest.mark.integration
def test_fully_emptied_page_round_trips_to_zero_words() -> None:
    """A page emptied of every word reparses as zero words, not empty lines."""
    canvas = canvas_from_hocr(THREE_WORD_LINE_HOCR)
    for word in words_of(canvas):
        canvas.delete_word(word_by_text(canvas, word))

    assert words_of(canvas) == []
    hocr = canvas.hocr()
    # The ocr-capabilities meta still names every supported class, so assert on
    # the emitted elements rather than on the substring: no line, paragraph,
    # column or word element survives, while the page keeps its geometry.
    assert "<span class='ocr_line'" not in hocr
    assert "<p class='ocr_par'" not in hocr
    assert "ocrx_word" not in hocr
    assert "<div class='ocr_page' id='page_1' title='bbox 0 0 500 100'>" in hocr

    tree = Bboxtree()
    tree.from_hocr(canvas.hocr())
    reparsed = [box["text"] for box in tree.each_bbox() if box["type"] == "word"]
    assert reparsed == []


def test_bbox_to_hocr_with_font_metrics() -> None:
    """Test that Bbox.to_hocr preserves font metrics."""
    b = Bbox(
        text="hi",
        bbox=Rectangle(x=0, y=0, width=10, height=20),
        x_size=12,
        x_height=18,
        x_ascenders=5,
        x_descenders=3,
        x_fsize=10,
        textangle=0,
        confidence=95,
        baseline=[0, 0],
        id="w1",
        type="word",
    )
    hocr = b.to_hocr()
    assert "x_size 12" in hocr
    assert "x_height 18" in hocr
    assert "x_ascenders 5" in hocr
    assert "x_descenders 3" in hocr
    assert "x_fsize 10" in hocr


@pytest.mark.integration
def test_bbox_text_placement_with_baseline_coverage() -> None:
    """Test baseline alignment path."""
    c = Canvas()
    rect = Gdk.Rectangle()
    rect.x = rect.y = 0
    rect.width = rect.height = 200
    c.get_allocation = MagicMock(return_value=rect)
    c.get_width = MagicMock(return_value=rect.width)
    c.get_height = MagicMock(return_value=rect.height)
    c.confidence_index = ListIter()
    root = c.get_root_item()

    page = c.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=200, height=200),
        type="page",
        parent=root,
        confidence=100,
    )
    w = c.add_box(
        text="hello",
        bbox=Rectangle(x=10, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    w.baseline = [0, 5]
    pg_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    pg_ctx = cairo.Context(pg_surface)
    c._draw_bbox(pg_ctx, w)


@pytest.mark.integration
def test_bbox_text_placement_with_bad_baseline() -> None:
    """Test baseline alignment with bad baseline data falls back to centering."""
    c = Canvas()
    rect = Gdk.Rectangle()
    rect.x = rect.y = 0
    rect.width = rect.height = 200
    c.get_allocation = MagicMock(return_value=rect)
    c.get_width = MagicMock(return_value=rect.width)
    c.get_height = MagicMock(return_value=rect.height)
    c.confidence_index = ListIter()
    root = c.get_root_item()

    page = c.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=200, height=200),
        type="page",
        parent=root,
        confidence=100,
    )
    w = c.add_box(
        text="hello",
        bbox=Rectangle(x=10, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    w.baseline = [None, None]  # ty: ignore[invalid-assignment]  # bad baseline data
    pg_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    pg_ctx = cairo.Context(pg_surface)
    c._draw_bbox(pg_ctx, w)


@pytest.mark.integration
def test_bbox_text_placement_with_bad_baseline2() -> None:
    """Test baseline alignment with short baseline list."""
    c = Canvas()
    rect = Gdk.Rectangle()
    rect.x = rect.y = 0
    rect.width = rect.height = 200
    c.get_allocation = MagicMock(return_value=rect)
    c.get_width = MagicMock(return_value=rect.width)
    c.get_height = MagicMock(return_value=rect.height)
    c.confidence_index = ListIter()
    root = c.get_root_item()

    page = c.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=200, height=200),
        type="page",
        parent=root,
        confidence=100,
    )
    w = c.add_box(
        text="hello",
        bbox=Rectangle(x=10, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    w.baseline = [5]  # short baseline
    pg_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    pg_ctx = cairo.Context(pg_surface)
    c._draw_bbox(pg_ctx, w)


@pytest.mark.integration
def test_bbox_text_placement_with_bad_baseline3() -> None:
    """Test baseline alignment with bad baseline types."""
    c = Canvas()
    rect = Gdk.Rectangle()
    rect.x = rect.y = 0
    rect.width = rect.height = 200
    c.get_allocation = MagicMock(return_value=rect)
    c.get_width = MagicMock(return_value=rect.width)
    c.get_height = MagicMock(return_value=rect.height)
    c.confidence_index = ListIter()
    root = c.get_root_item()

    page = c.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=200, height=200),
        type="page",
        parent=root,
        confidence=100,
    )
    w = c.add_box(
        text="hello",
        bbox=Rectangle(x=10, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    w.baseline = ["bad", "also bad"]  # ty: ignore[invalid-assignment]  # string values
    pg_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    pg_ctx = cairo.Context(pg_surface)
    c._draw_bbox(pg_ctx, w)


@pytest.mark.integration
def test_bbox_text_placement_with_baseline_raises() -> None:
    """Force exception in baseline computation."""
    c = Canvas()
    rect = Gdk.Rectangle()
    rect.x = rect.y = 0
    rect.width = rect.height = 200
    c.get_allocation = MagicMock(return_value=rect)
    c.get_width = MagicMock(return_value=rect.width)
    c.get_height = MagicMock(return_value=rect.height)
    c.confidence_index = ListIter()
    root = c.get_root_item()

    page = c.add_box(
        text="page",
        bbox=Rectangle(x=0, y=0, width=200, height=200),
        type="page",
        parent=root,
        confidence=100,
    )
    w = c.add_box(
        text="hello",
        bbox=Rectangle(x=10, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    w.baseline = [0, 0]
    # Make layout.get_baseline raise
    pg_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    pg_ctx = cairo.Context(pg_surface)
    # Monkey patch
    original = c._layout_for

    def bad_layout_for(ctx: object, bbox: Bbox) -> Pango.Layout | None:
        layout = original(ctx, bbox)
        # break it
        layout.get_baseline = MagicMock(  # ty: ignore[invalid-assignment]
            side_effect=TypeError()
        )
        return layout

    c._layout_for = bad_layout_for
    try:
        c._draw_bbox(pg_ctx, w)
    finally:
        c._layout_for = original


@pytest.mark.integration
def test_baseline_y_abs_shared_from_line() -> None:
    """Baseline Y is derived from the line and shared across words."""
    c = Canvas()
    root = c.get_root_item()
    c.confidence_index = ListIter()
    page = c.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=400, height=400),
        type="page",
        parent=root,
        confidence=100,
    )
    # line bbox y=100..160 (h=60), baseline offset -13 -> absolute Y = 100+60-13 = 147
    line = c.add_box(
        text="",
        bbox=Rectangle(x=0, y=100, width=400, height=60),
        type="line",
        parent=page,
        confidence=100,
        baseline=[0, -13],
    )
    # words with different heights on the same line
    tall = c.add_box(
        text="quick",
        bbox=Rectangle(x=0, y=100, width=100, height=60),
        type="word",
        parent=line,
        confidence=100,
    )
    short = c.add_box(
        text="The",
        bbox=Rectangle(x=100, y=100, width=100, height=47),
        type="word",
        parent=line,
        confidence=100,
    )
    assert c._baseline_y_abs(tall) == 147
    assert c._baseline_y_abs(short) == 147


@pytest.mark.integration
def test_baseline_y_abs_own_and_missing() -> None:
    """Baseline Y uses the word's own bbox or None when unavailable."""
    c = Canvas()
    root = c.get_root_item()
    c.confidence_index = ListIter()
    page = c.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=400, height=400),
        type="page",
        parent=root,
        confidence=100,
    )
    # no line baseline anywhere -> None
    plain = c.add_box(
        text="hi",
        bbox=Rectangle(x=0, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    assert c._baseline_y_abs(plain) is None

    # word with its own baseline -> uses its own bbox bottom + offset
    own = c.add_box(
        text="hi",
        bbox=Rectangle(x=0, y=10, width=50, height=50),
        type="word",
        parent=page,
        confidence=100,
    )
    own.baseline = [0, 5]
    assert c._baseline_y_abs(own) == 10 + 50 + 5


def _ink_layout(mocker: pytest.MockerFixture, width: int, height: int) -> MagicMock:
    """Build a fake Pango layout whose ink extents are the given size."""
    layout = cast("MagicMock", mocker.Mock())
    ink = mocker.Mock()
    ink.width = width
    ink.height = height
    layout.get_pixel_extents.return_value = (ink, mocker.Mock())
    return layout


def _scale_for(canvas: Canvas, ctx: MagicMock, word: Bbox) -> float:
    """Draw a word on a mock context and return the scale it applied."""
    ctx.reset_mock()
    canvas._draw_bbox(ctx, word)
    return cast("float", ctx.scale.call_args.args[0])


def _text_canvas(mocker: pytest.MockerFixture) -> tuple[Canvas, Bbox]:
    """Build a Canvas with an empty page box and ink mocked for any text."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    mocker.patch("scantpaper.canvas.PangoCairo.show_layout")
    canvas = Canvas()
    canvas.confidence_index = ListIter()
    root = canvas.get_root_item()
    page = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=400, height=400),
        type="page",
        parent=root,
    )
    canvas._layout_for = mocker.Mock(return_value=_ink_layout(mocker, 100, 20))
    return canvas, page


@pytest.mark.integration
def test_draw_bbox_180_scales_by_width(mocker: pytest.MockerFixture) -> None:
    """A 180-degree slice is scaled by the box width, like an upright one."""
    canvas, page = _text_canvas(mocker)
    ctx = mocker.Mock()
    upright = canvas.add_box(
        text="hello",
        bbox=Rectangle(x=0, y=0, width=200, height=40),
        type="word",
        parent=page,
        textangle=0,
    )
    flipped = canvas.add_box(
        text="hello",
        bbox=Rectangle(x=0, y=0, width=200, height=40),
        type="word",
        parent=page,
        textangle=180,
    )

    assert _scale_for(canvas, ctx, upright) == pytest.approx(200 / 100)
    assert _scale_for(canvas, ctx, flipped) == pytest.approx(200 / 100)


@pytest.mark.integration
def test_draw_bbox_90_scales_by_height(mocker: pytest.MockerFixture) -> None:
    """A 90-degree slice is scaled by the box height."""
    canvas, page = _text_canvas(mocker)
    ctx = mocker.Mock()
    rotated = canvas.add_box(
        text="hello",
        bbox=Rectangle(x=0, y=0, width=200, height=40),
        type="word",
        parent=page,
        textangle=90,
    )

    assert _scale_for(canvas, ctx, rotated) == pytest.approx(40 / 100)


@pytest.mark.integration
def test_draw_bbox_inherited_180_scales_by_width(
    mocker: pytest.MockerFixture,
) -> None:
    """An inherited 180-degree angle also scales by the box width."""
    canvas, page = _text_canvas(mocker)
    ctx = mocker.Mock()
    line = canvas.add_box(
        text="",
        bbox=Rectangle(x=0, y=0, width=200, height=40),
        type="line",
        parent=page,
        textangle=180,
    )
    word = canvas.add_box(
        text="hello",
        bbox=Rectangle(x=0, y=0, width=200, height=40),
        type="word",
        parent=line,
    )

    assert _scale_for(canvas, ctx, word) == pytest.approx(200 / 100)


@pytest.mark.integration
def test_measure_text_reports_ink_extents(mocker: pytest.MockerFixture) -> None:
    """measure_text returns the ink size of the text at the layout font."""
    mocker.patch("gi.repository.Gdk.Display.get_default")
    canvas = Canvas()
    width, height = canvas.measure_text("hello")
    assert width > 0
    assert height > 0
    # A longer string is wider than a shorter one.
    assert canvas.measure_text("hello there")[0] > width


@pytest.mark.integration
def test_canvas_offset_pushed_while_unmapped_clamps_at_allocation(
    wait_until: Callable[..., None],
) -> None:
    """An offset pushed while unmapped survives and clamps at allocation.

    Regression test for the GTK4 migration: a hidden notebook page has a
    0x0 allocation, and the canvas clamped every incoming offset against
    it, losing the view's fitted offset before the canvas was ever shown.
    """
    canvas = Canvas()
    canvas.set_page_extent(181, 256)
    win = Gtk.Window()
    win.set_default_size(400, 300)
    win.set_child(canvas)

    canvas.set_offset(357, 0)
    assert (canvas.offset.x, canvas.offset.y) == (357, 0), (
        "push stored unclamped while unmapped"
    )
    allocation = canvas.get_allocation()
    assert allocation.width == 0, "no width before allocation"
    assert allocation.height == 0, "no height before allocation"

    win.present()
    wait_until(
        lambda: (
            canvas.get_allocation().width > 0 and canvas.get_allocation().height > 0
        ),
        description="canvas allocation",
    )
    win.destroy()

    # Centred by the clamp against the live allocation.
    assert (canvas.offset.x, canvas.offset.y) == (109, 22), (
        "offset clamped at allocation"
    )


@pytest.mark.integration
def test_canvas_deferred_offset_clamp_emits_once_on_allocate() -> None:
    """The allocation-time re-clamp emits once, then stays silent."""
    canvas = Canvas()
    canvas.set_page_extent(181, 256)
    emitted: list[tuple[int, int]] = []
    canvas.connect(
        "offset-changed",
        lambda _widget, x, y: emitted.append((x, y)),
    )

    canvas.set_offset(357, 0)
    assert emitted == [], "nothing emitted while unmapped"

    canvas.do_size_allocate(400, 300, -1)
    assert (canvas.offset.x, canvas.offset.y) == (109, 22), "clamped on allocate"
    assert emitted == [(109, 22)], "emitted exactly once"

    # The same allocation again: the clamped value is unchanged, no emission.
    canvas.do_size_allocate(400, 300, -1)
    assert emitted == [(109, 22)], "no emission for an unchanged offset"

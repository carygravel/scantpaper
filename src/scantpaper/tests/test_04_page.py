"""Tests for Page class."""

from __future__ import annotations

import io
import pathlib
import subprocess
import tempfile
from typing import IO, TYPE_CHECKING, cast
from unittest.mock import patch

import img2pdf
import pikepdf
import pytest
from gi.repository import GdkPixbuf
from PIL import Image, ImageDraw, ImageFile

from scantpaper import config
from scantpaper.bboxtree import Bboxtree
from scantpaper.const import (
    A4_HEIGHT_MM,
    A4_WIDTH_MM,
    LOW_COLOUR_DEPTH_LEVELS,
    MM_PER_INCH,
    PALETTE_MAX_COLOURS,
    PALETTE_SIZES,
    POINTS_PER_INCH,
    SPOT_CHROMA_MIN,
    SPOT_MAX_CLUSTERS,
    VERSION,
)
from scantpaper.helpers import Proc
from scantpaper.page import (
    PDF_CODEC_FLATE,
    PDF_CODEC_G4,
    PDF_CODEC_JBIG2,
    PDF_CODEC_JP2,
    PDF_CODEC_JPEG,
    PDF_CODEC_PALETTE,
    Page,
    _is_low_colour_depth,
    _neutral_min_from_entries,
    _neutral_minimum,
    _percentile,
    _prepare_scale,
    _spot_clusters,
    _spots_from_entries,
    _used_palette_entries,
    auto_palette_size,
    quantize_image,
    resolve_pdf_codec,
)

if TYPE_CHECKING:
    import os


def test_1(temp_pnm: object, temp_jpg: object) -> None:
    """Tests for Page class."""
    with pytest.raises(TypeError):
        page = Page(image_object=None)
    with tempfile.TemporaryDirectory() as dirname:
        with pytest.raises(ValueError, match="please supply either"):
            page = Page(dir=dirname)
        pathlib.Path(temp_pnm.name).unlink()
        with pytest.raises(FileNotFoundError):
            page = Page(filename=temp_pnm.name, format="PBM", dir=dirname)

        # Create test image
        subprocess.run(
            [
                config.CONVERT_COMMAND,
                "-size",
                f"{A4_WIDTH_MM}x{A4_HEIGHT_MM}",
                "xc:white",
                temp_pnm.name,
            ],
            check=True,
        )
        image_object = Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM))

        #########################

        paper_sizes: dict[str, dict[str, float]] | None = {
            "A4": {
                "x": 210,
                "y": 297,
                "l": 0,
                "t": 0,
            },
            "US Letter": {
                "x": 216,
                "y": 279,
                "l": 0,
                "t": 0,
            },
            "US Legal": {
                "x": 216,
                "y": 356,
                "l": 0,
                "t": 0,
            },
        }

        page = Page(image_object=image_object, dir=dirname)
        assert page.matching_paper_sizes(paper_sizes) == {"A4": MM_PER_INCH}, (
            "from image object"
        )

        page = Page(filename=temp_pnm.name, dir=dirname)
        assert page.matching_paper_sizes(paper_sizes) == {"A4": MM_PER_INCH}, (
            "basic portrait"
        )
        page = Page(filename=temp_pnm.name, dir=dirname)
        assert page.matching_paper_sizes(paper_sizes) == {"A4": MM_PER_INCH}, (
            "basic landscape"
        )

        #########################

        assert page.get_resolution(paper_sizes) == (
            MM_PER_INCH,
            MM_PER_INCH,
            "PixelsPerInch",
        ), "resolution"

        subprocess.run(
            [
                config.CONVERT_COMMAND,
                "-units",
                "PixelsPerInch",
                "-density",
                "300",
                "xc:white",
                temp_jpg.name,
            ],
            check=True,
        )
        page = Page(filename=temp_jpg.name, dir=dirname)
        assert page.get_resolution(paper_sizes) == (
            300.0,
            300.0,
            "PixelsPerInch",
        ), "inches"

        subprocess.run(
            [
                config.CONVERT_COMMAND,
                "-units",
                "PixelsPerCentimeter",
                "-density",
                "118",
                "xc:white",
                temp_jpg.name,
            ],
            check=True,
        )
        page = Page(filename=temp_jpg.name, dir=dirname)
        assert page.get_resolution(paper_sizes) == (
            299.72,
            299.72,
            "PixelsPerCentimeter",
        ), "centimetres"

        subprocess.run(
            [
                config.CONVERT_COMMAND,
                "-units",
                "Undefined",
                "-density",
                "300",
                "xc:white",
                temp_jpg.name,
            ],
            check=True,
        )
        page = Page(filename=temp_jpg.name, dir=dirname)
        assert page.get_resolution(paper_sizes) == (
            300.0,
            300.0,
            "PixelsPerInch",
        ), "undefined"

        #########################

        assert _prepare_scale(1000, 100, 1, 100, 100) == (100, 10.0), "scale x, ratio 1"
        assert _prepare_scale(100, 1000, 1, 100, 100) == (10, 100.0), "scale y, ratio 1"
        assert _prepare_scale(1000, 100, 2, 100, 100) == (100, 20.0), "scale x, ratio 2"
        assert _prepare_scale(100, 1000, 2, 100, 100) == (5, 100.0), "scale y, ratio 2"
        assert _prepare_scale(0, 1000, 2, 100, 100) == (None, None), "invalid"

        #########################

        assert page.export_djvu_txt() is None, "export_djvu_txt() without bboxes"
        assert page.export_text() == "", "export_text() without bboxes"
        assert page.export_djvu_ann() is None, "export_djvu_ann() without bboxes"
        page.text_layer = ""
        assert page._add_txt_to_djvu("file.djvu", dirname) is None, (
            "_add_txt_to_djvu() without bboxes"
        )
        page.annotations = ""
        assert page._add_ann_to_djvu("file.djvu", dirname) is None, (
            "_add_ann_to_djvu() without bboxes"
        )

        page.text_layer = "[]"
        with patch.object(page, "export_djvu_txt", return_value=None):
            assert page._add_txt_to_djvu("file.djvu", dirname) is None, (
                "_add_txt_to_djvu() when export returns None"
            )

        page.annotations = "[]"
        with patch.object(page, "export_djvu_ann", return_value=None):
            assert page._add_ann_to_djvu("file.djvu", dirname) is None, (
                "_add_ann_to_djvu() when export returns None"
            )


def test_2(temp_pnm: object) -> None:
    """Tests for Page class."""
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "-size",
            f"{A4_WIDTH_MM}x{A4_HEIGHT_MM}",
            "xc:white",
            temp_pnm.name,
        ],
        check=True,
    )

    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            filename=temp_pnm.name,
            dir=dirname,
            size=[105, 148, "elephants"],
        )
        with pytest.raises(ValueError, match="unknown units"):
            page.get_resolution()

        page = Page(
            filename=temp_pnm.name,
            dir=dirname,
            size=[105, 148, "pts"],
        )
        assert page.get_resolution() == (
            144.0,
            144.48648648648648,
            "PixelsPerInch",
        ), "from pdfinfo paper size"

        page = Page(
            filename=temp_pnm.name,
            dir=dirname,
        )
        assert page.get_resolution() == (
            POINTS_PER_INCH,
            POINTS_PER_INCH,
            "PixelsPerInch",
        ), "default to 72"

        #########################

        hocr = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='scantpaper {VERSION}' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocr_word'/>
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 420 59'>
    <span class='ocr_line' id='line_1_1' title='bbox 1 14 420 59; baseline -0.003 -17'>
     <span class='ocrx_word' id='word_1_1' title='bbox 1 14 77 48; textangle 90; x_wconf -3'>The</span>
     <span class='ocrx_word' id='word_1_2' title='bbox 92 14 202 59; x_wconf -3'>quick</span>
     <span class='ocrx_word' id='word_1_3' title='bbox 214 14 341 48; x_wconf -3'>brown</span>
     <span class='ocrx_word' id='word_1_4' title='bbox 355 14 420 48; x_wconf -4'>fox</span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
        page.import_hocr(hocr)
        assert (
            page.text_layer
            == '[{"bbox": [0, 0, 422, 61], "type": "page", "id": "page_1", "depth": 0}, '
            '{"bbox": [1, 14, 420, 59], "type": "column", "id": "block_1_1", "depth": 1}, '
            '{"bbox": [1, 14, 420, 59], "baseline": [-0.003, -17], "type": "line", '
            '"id": "line_1_1", "depth": 2}, {"bbox": [1, 14, 77, 48], "textangle": 90, '
            '"confidence": -3, "type": "word", "id": "word_1_1", "text": "The", "depth": 3}, '
            '{"bbox": [92, 14, 202, 59], "confidence": -3, "type": "word", "id": "word_1_2", '
            '"text": "quick", "depth": 3}, '
            '{"bbox": [214, 14, 341, 48], "confidence": -3, "type": "word", "id": "word_1_3", '
            '"text": "brown", "depth": 3}, '
            '{"bbox": [355, 14, 420, 48], "confidence": -4, "type": "word", "id": "word_1_4", '
            '"text": "fox", "depth": 3}]'
        ), "import_hocr()"
        assert (
            page.export_hocr()
            == f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='scantpaper {VERSION}' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocr_word'/>
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 420 59'>
    <p class='ocr_par' title='bbox 1 14 420 59'>
     <span class='ocr_line' title='bbox 1 14 77 48; textangle 90'>
      <span class='ocrx_word' id='word_1_1' title='bbox 1 14 77 48; x_wconf -3'>The</span>
     </span>
     <span class='ocr_line' id='line_1_1' title='bbox 92 14 420 59; baseline -0.003 -17'>
      <span class='ocrx_word' id='word_1_2' title='bbox 92 14 202 59; x_wconf -3'>quick</span>
      <span class='ocrx_word' id='word_1_3' title='bbox 214 14 341 48; x_wconf -3'>brown</span>
      <span class='ocrx_word' id='word_1_4' title='bbox 355 14 420 48; x_wconf -4'>fox</span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
        ), "export_hocr()"

        #########################

        djvu_txt = """(page 0 0 422 61 "The quick brown fox")
"""
        page.import_djvu_txt(djvu_txt)
        assert (
            page.text_layer == '[{"depth": 0, "type": "page", "bbox": [0, 0, 422, 61], '
            '"text": "The quick brown fox"}]'
        ), "import_djvu_txt()"
        assert page.export_djvu_txt() == djvu_txt, "export_djvu_txt()"

        #########################

        assert page.export_text() == "The quick brown fox", "export_text()"

        #########################

        pdftext = """<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
"http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd"><html xmlns="http://www.w3.org/1999/xhtml">
<head>
<title>red</title>
<meta name="Producer" content="Tesseract 3.03"/>
<meta name="CreationDate" content=""/>
</head>
<body>
<doc>
  <page width="464.910000" height="58.630000">
    <word xMin="1.029000" yMin="22.787000" xMax="87.429570" yMax="46.334000">The</word>
    <word xMin="105.029000" yMin="22.787000" xMax="222.286950" yMax="46.334000">quick</word>
    <word xMin="241.029000" yMin="22.787000" xMax="374.744000" yMax="46.334000">brown</word>
    <word xMin="393.029000" yMin="22.787000" xMax="460.914860" yMax="46.334000">fox</word>
  </page>
</doc>
</body>
</html>
"""
        page.import_pdftotext(pdftext)
        assert (
            page.text_layer
            == '[{"type": "page", "bbox": [0, 0, 464, 58], "depth": 0}, '
            '{"type": "word", "bbox": [1, 22, 87, 46], "text": "The", "depth": 1}, '
            '{"type": "word", "bbox": [105, 22, 222, 46], "text": "quick", "depth": 1}, '
            '{"type": "word", "bbox": [241, 22, 374, 46], "text": "brown", "depth": 1}, '
            '{"type": "word", "bbox": [393, 22, 460, 46], "text": "fox", "depth": 1}]'
        ), "import_pdftotext()"

        #########################

        page.import_annotations(hocr)
        assert (
            page.annotations
            == '[{"bbox": [0, 0, 422, 61], "type": "page", "id": "page_1", "depth": 0}, '
            '{"bbox": [1, 14, 420, 59], "type": "column", "id": "block_1_1", "depth": 1}, '
            '{"bbox": [1, 14, 420, 59], "baseline": [-0.003, -17], "type": "line", '
            '"id": "line_1_1", "depth": 2}, '
            '{"bbox": [1, 14, 77, 48], "textangle": 90, "confidence": -3, "type": "word", '
            '"id": "word_1_1", "text": "The", "depth": 3}, '
            '{"bbox": [92, 14, 202, 59], "confidence": -3, "type": "word", "id": "word_1_2", '
            '"text": "quick", "depth": 3}, '
            '{"bbox": [214, 14, 341, 48], "confidence": -3, "type": "word", "id": "word_1_3", '
            '"text": "brown", "depth": 3}, '
            '{"bbox": [355, 14, 420, 48], "confidence": -4, "type": "word", "id": "word_1_4", '
            '"text": "fox", "depth": 3}]'
        ), "import_hocr()"

        #########################

        ann = """(maparea "" "()" (rect 157 3030 84 65) (hilite #cccf00) (xor))
"""
        page.import_djvu_ann(ann)
        assert (
            page.annotations
            == '[{"type": "page", "bbox": [0, 0, 210, 297], "depth": 0}, '
            '{"type": "word", "depth": 1, "text": "()", "bbox": [157, -2798, 241, -2733]}]'
        ), "import_djvu_ann() basic functionality"
        assert page.export_djvu_ann() == ann, "export_djvu_ann()"

        #########################

        pixbuf = page.get_pixbuf()
        assert isinstance(pixbuf, GdkPixbuf.Pixbuf), "get_pixbuf()"

        pixbuf = page.get_pixbuf_at_scale(100, 100)
        assert isinstance(pixbuf, GdkPixbuf.Pixbuf), "get_pixbuf_at_scale()"

        page.image_object = None
        assert page.get_pixbuf() is None, "get_pixbuf() doesn't fall over with an error"
        assert page.get_pixbuf_at_scale(100, 100) is None, (
            "get_pixbuf_at_scale() doesn't fall over with an error"
        )


def test_get_pixbuf_error(mocker: pytest.MockerFixture) -> None:
    """Test error handling in get_pixbuf()."""
    mocker.patch(
        "scantpaper.page.GdkPixbuf.Pixbuf.new_from_data", side_effect=TypeError
    )
    mocker.patch(
        "scantpaper.page.GdkPixbuf.Pixbuf.new_from_file_at_scale", side_effect=TypeError
    )
    page = Page(image_object=Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)))
    assert page.get_pixbuf() is None, "TypeError from Pixbuf.new_from_data not caught"
    assert page.get_pixbuf_at_scale(1, 1) is None, (
        "TypeError from Pixbuf.new_from_file_at_scale not caught"
    )


def test_write_image_for_djvu() -> None:
    """Test write_image_for_djvu()."""
    with (
        tempfile.TemporaryDirectory() as dirname,
        tempfile.NamedTemporaryFile(suffix=".pbm") as filename,
    ):
        page = Page(image_object=Image.new("1", (A4_WIDTH_MM, A4_HEIGHT_MM)))
        page.write_image_for_djvu(filename.name, {"dir": dirname, "pidfile": None})
        assert pathlib.Path(filename.name).is_file(), (
            "write_image_for_djvu() creates a file"
        )


def test_write_image_for_tiff() -> None:
    """Test write_image_for_djvu()."""
    with (
        tempfile.TemporaryDirectory() as dirname,
        tempfile.NamedTemporaryFile(suffix=".tif") as filename,
    ):
        page = Page(image_object=Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)))
        page.resolution = (300, 300, "PixelsPerInch")
        page.write_image_for_tiff(
            filename.name, {"dir": dirname, "options": {"compression": "jpeg"}}
        )
        assert pathlib.Path(filename.name).is_file(), (
            "write_image_for_tiff() creates a file"
        )


def test_write_image_for_djvu_error(mocker: pytest.MockerFixture) -> None:
    """Test error handling in write_image_for_djvu()."""
    with (
        tempfile.TemporaryDirectory() as dirname,
        tempfile.NamedTemporaryFile(suffix=".pbm") as filename,
    ):
        mock_exec = mocker.patch("scantpaper.page.exec_command")
        mock_exec.return_value = Proc(
            returncode=1, stdout="", stderr="compression error"
        )
        page = Page(image_object=Image.new("1", (A4_WIDTH_MM, A4_HEIGHT_MM)))
        # This should log an error but not raise an exception
        page.write_image_for_djvu(filename.name, {"dir": dirname, "pidfile": None})
        mock_exec.assert_called_once()


def test_import_hocr_empty() -> None:
    """Test that importing empty hOCR sets text_layer to None."""
    empty_hocr = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='scantpaper {VERSION}' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocr_word'/>
 </head>
 <body>
 </body>
</html>
"""
    with tempfile.TemporaryDirectory() as dirname:
        page = Page(
            image_object=Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)), dir=dirname
        )
        page.import_hocr(empty_hocr)
        assert page.text_layer is None, "empty hOCR should set text_layer to None"

        empty_page = page.export_hocr()
        assert empty_page.count("class='ocr_page'") == 1, "one empty page box"
        assert "bbox 0 0 210 297" in empty_page, "page box uses the page size"

        page.import_hocr(empty_page)
        assert page.text_layer is None, "empty page box round-trips as no text"

        page.text_layer = "[]"
        assert page.export_hocr().count("class='ocr_page'") == 1, (
            "empty JSON exports one empty page box"
        )


def test_hocr_round_trip_preserves_text_layer() -> None:
    """A canonical hOCR page survives import and export byte for byte."""
    hocr = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='scantpaper {VERSION}' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocr_word'/>
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 422 61'>
   <div class='ocr_carea' id='block_1_1' title='bbox 1 14 420 59'>
    <p class='ocr_par' id='par_1_1' title='bbox 1 14 420 59'>
     <span class='ocr_line' title='bbox 1 14 77 48; textangle 90'>
      <span class='ocrx_word' id='word_1_1' title='bbox 1 14 77 48; x_wconf -3'>The</span>
     </span>
     <span class='ocr_line' id='line_1_1' title='bbox 92 14 420 59; baseline -0.003 -17'>
      <span class='ocrx_word' id='word_1_2' title='bbox 92 14 202 59; x_wconf -3'>quick</span>
      <span class='ocrx_word' id='word_1_3' title='bbox 214 14 341 48; x_wconf -3'>brown</span>
      <span class='ocrx_word' id='word_1_4' title='bbox 355 14 420 48; x_wconf -4'>fox</span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
    page = Page(image_object=Image.new("L", (422, 61)))
    page.import_hocr(hocr)

    assert page.export_hocr() == hocr, "hOCR is reproduced byte for byte"
    boxes = list(Bboxtree(page.text_layer).each_bbox())
    words = [
        (box["text"], box["bbox"], box.get("confidence"))
        for box in boxes
        if box["type"] == "word"
    ]
    assert words == [
        ("The", [1, 14, 77, 48], -3),
        ("quick", [92, 14, 202, 59], -3),
        ("brown", [214, 14, 341, 48], -3),
        ("fox", [355, 14, 420, 48], -4),
    ], "words, boxes, and confidence are preserved"
    rotated = [box for box in boxes if box.get("textangle") == 90]
    assert rotated, "the rotated line is present"
    assert rotated[0]["bbox"] == [1, 14, 77, 48], (
        "the text angle is preserved on its line"
    )


def _grayscale_with_levels(levels: int) -> Image.Image:
    """Return an L-mode image carrying exactly ``levels`` distinct values."""
    image = Image.new("L", (levels, 1))
    if levels == 1:
        image.putdata([0])
        return image
    image.putdata([round(i * 255 / (levels - 1)) for i in range(levels)])
    return image


@pytest.mark.parametrize("levels", [1, 8, LOW_COLOUR_DEPTH_LEVELS])
def test_is_low_colour_depth_grayscale_true(levels: int) -> None:
    """A grayscale image with up to the threshold of levels is low colour depth."""
    assert _is_low_colour_depth(_grayscale_with_levels(levels)) is True


@pytest.mark.parametrize("levels", [LOW_COLOUR_DEPTH_LEVELS + 1, 256])
def test_is_low_colour_depth_grayscale_false(levels: int) -> None:
    """More than the threshold of distinct levels is continuous tone."""
    assert _is_low_colour_depth(_grayscale_with_levels(levels)) is False


def test_is_low_colour_depth_ignores_colour() -> None:
    """Even a posterised colour image is not treated as low colour depth."""
    image = Image.new("RGB", (8, 1))
    image.putdata([((i % 4) * 85, 0, 0) for i in range(8)])
    assert _is_low_colour_depth(image) is False


def _rgb_colours(image: Image.Image, limit: int) -> list[tuple[int, int, int]]:
    """Return the distinct RGB colours in an image."""
    colours = image.convert("RGB").getcolors(limit) or []
    return [cast("tuple[int, int, int]", rgb) for _count, rgb in colours]


def _colour_bands(colours: int, size: tuple[int, int] = (96, 96)) -> Image.Image:
    """Return an RGB image carrying exactly ``colours`` distinct colours."""
    row = Image.new("RGB", (size[0], 1))
    band = max(1, size[0] // colours)
    row.putdata(
        [
            (
                (i // band) * 17 % 256,
                (255 - (i // band) * 17) % 256,
                (i // band) * 7 % 256,
            )
            for i in range(size[0])
        ]
    )
    return row.resize(size, resample=Image.Resampling.NEAREST)


def _photograph(size: tuple[int, int] = (128, 128)) -> Image.Image:
    """Return a colour-noise image with no small usable palette."""
    red = Image.effect_noise(size, 64)
    green = Image.effect_noise(size, 64)
    blue = Image.effect_noise(size, 64)
    return Image.merge("RGB", (red, green, blue))


def _sixteen_colour_noise(
    size: tuple[int, int] = (200, 200),
) -> Image.Image:
    """Return a deterministic high-frequency image with 16 colours."""
    colours = [
        ((index * 37) % 256, (index * 91) % 256, (index * 53) % 256)
        for index in range(16)
    ]
    width, height = size
    data = []
    for y in range(height):
        for x in range(width):
            value = (x * 73856093) ^ (y * 19349663)
            value = (value ^ (value >> 13)) * 1274126177
            data.append(colours[(value ^ (value >> 16)) % 16])
    image = Image.new("RGB", size)
    image.putdata(data)
    return image


def _noisy_form() -> Image.Image:
    """Return a small low-colour form carrying JPEG noise."""
    image = Image.new("RGB", (400, 560), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    for y in range(40, 520, 40):
        draw.line([(30, y), (370, y)], fill=(30, 90, 160), width=2)
    for y in range(55, 520, 40):
        draw.rectangle([50, y - 8, 250, y + 2], fill=(40, 40, 40))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=60)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def _spot_logo_form(size: tuple[int, int] = (600, 800)) -> Image.Image:
    """Return a synthetic form with black text and a small two-tone blue logo.

    The logo covers about 0.2% of the page, matching the real page that
    motivated the spot-colour work without embedding any personal data.
    """
    width, height = size
    image = Image.new("RGB", size, (248, 249, 251))
    draw = ImageDraw.Draw(image)
    for y in range(220, height - 80, 34):
        draw.rectangle([60, y, width - 60, y + 8], fill=(35, 35, 38))
        draw.rectangle([60, y + 14, width - 200, y + 20], fill=(60, 60, 64))
    logo_left = width - 90
    logo_top = 50
    draw.rectangle(
        [logo_left, logo_top, logo_left + 25, logo_top + 20],
        fill=(100, 120, 195),
    )
    draw.rectangle(
        [logo_left + 25, logo_top, logo_left + 50, logo_top + 20],
        fill=(170, 185, 240),
    )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def _neutral_form() -> Image.Image:
    """Return a neutral form with black text and JPEG noise."""
    image = Image.new("RGB", (600, 800), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    for y in range(220, 720, 34):
        draw.rectangle([60, y, 540, y + 8], fill=(35, 35, 38))
        draw.rectangle([60, y + 14, 400, y + 20], fill=(60, 60, 64))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def _blue_form() -> Image.Image:
    """Return a blue-on-white form with JPEG noise and no dark ink."""
    image = Image.new("RGB", (600, 800), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    draw.rectangle([60, 60, 540, 120], fill=(30, 90, 160))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def _tinted_form() -> Image.Image:
    """Return a form with sub-threshold colour noise and no spot colour."""
    image = Image.new("RGB", (600, 800), (240, 248, 252))
    draw = ImageDraw.Draw(image)
    for y in range(220, 720, 34):
        draw.rectangle([60, y, 540, y + 8], fill=(35, 40, 50))
        draw.rectangle([60, y + 14, 400, y + 20], fill=(60, 64, 70))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def _three_spot_form() -> Image.Image:
    """Return a form carrying three well-separated spot colours."""
    image = Image.new("RGB", (600, 800), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    for y in range(220, 720, 34):
        draw.rectangle([60, y, 540, y + 8], fill=(35, 35, 38))
    for index, colour in enumerate([(200, 30, 30), (30, 200, 30), (30, 30, 200)]):
        left = 60 + index * 160
        draw.rectangle([left, 60, left + 80, 140], fill=colour)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def test_spot_clusters_finds_two_tone_logo() -> None:
    """The small blue logo is detected as two distinct spot clusters."""
    spots = _spot_clusters(_spot_logo_form())
    assert len(spots) == 2
    for _count, (red, green, blue) in spots:
        assert blue > red
        assert blue > green


def test_spot_clusters_ignores_chroma_noise() -> None:
    """JPEG chroma noise around neutral text is not a spot colour."""
    assert _spot_clusters(_neutral_form()) == []


def test_spot_clusters_merges_near_duplicates() -> None:
    """Two nearly identical blues become one cluster."""
    image = Image.new("RGB", (100, 100), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, 49, 99], fill=(100, 120, 195))
    draw.rectangle([50, 0, 99, 99], fill=(105, 125, 200))
    assert len(_spot_clusters(image)) == 1


def test_spot_clusters_caps_at_the_limit() -> None:
    """No more than the configured number of spot clusters are returned."""
    image = Image.new("RGB", (400, 100), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    colours = [(200, 30, 30), (30, 200, 30), (30, 30, 200), (200, 30, 200)]
    for index, colour in enumerate(colours):
        draw.rectangle([index * 100, 0, (index + 1) * 100 - 1, 99], fill=colour)
    assert len(_spot_clusters(image)) == SPOT_MAX_CLUSTERS


def test_neutral_minimum_counts_paper_and_ink() -> None:
    """A page with paper and dark text reserves two neutral entries."""
    assert _neutral_minimum(_spot_logo_form()) == 2


def test_neutral_minimum_without_dark_ink() -> None:
    """A blue-on-white form reserves one neutral entry."""
    image = Image.new("RGB", (600, 800), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    draw.rectangle([60, 60, 540, 120], fill=(30, 90, 160))
    assert _neutral_minimum(image) == 1


def test_spots_from_entries_empty() -> None:
    """An empty analysis palette has no spot clusters."""
    assert _spots_from_entries([]) == []


def test_neutral_min_from_entries_empty() -> None:
    """An empty analysis palette reserves one neutral entry."""
    assert _neutral_min_from_entries([]) == 1


def test_quantize_image_large_page_decimates_analysis() -> None:
    """A large page is analysed from a decimated sample."""
    image = _spot_logo_form((1200, 2000))
    result = quantize_image(image, 4)
    assert result.size == image.size


def test_quantize_image_preserves_exact_colours() -> None:
    """A page already within the limit keeps its exact pixels."""
    image = _colour_bands(3)
    result = quantize_image(image, PALETTE_MAX_COLOURS)
    assert result.mode == "P"
    assert len(result.getcolors(PALETTE_MAX_COLOURS + 1) or []) == 3
    assert result.convert("RGB").tobytes() == image.tobytes()


def test_quantize_image_caps_colours() -> None:
    """A photographic page is reduced to at most the requested colours."""
    result = quantize_image(_photograph(), 4)
    colours = result.getcolors(5)
    assert colours is not None
    assert len(colours) <= 4


def test_quantize_image_preserves_spot_colours() -> None:
    """Distinct spot colours survive exact-colour reduction."""
    expected = {(255, 255, 255), (30, 90, 160), (200, 20, 30)}
    image = Image.new("RGB", (30, 1))
    image.putdata([sorted(expected)[i % 3] for i in range(30)])
    result = quantize_image(image, 3)
    actual = {colour for _count, colour in result.convert("RGB").getcolors(4) or []}
    assert actual == expected


def test_quantize_image_keeps_two_tone_spot_at_four_colours() -> None:
    """A small two-tone logo keeps both blues at four colours."""
    result = quantize_image(_spot_logo_form(), 4)
    colours = _rgb_colours(result, 5)
    blues = [rgb for rgb in colours if rgb[2] > rgb[0] + 20 and rgb[2] > rgb[1] + 20]
    assert len(blues) == 2


def test_quantize_image_two_colour_blue_form_keeps_blue() -> None:
    """A blue-on-white form reduced to two colours keeps paper and blue."""
    result = quantize_image(_blue_form(), 2)
    colours = _rgb_colours(result, 3)
    assert len(colours) == 2
    assert any(rgb[2] > rgb[0] + 20 and rgb[2] > rgb[1] + 20 for rgb in colours)
    assert any(min(rgb) > 200 for rgb in colours)


def test_quantize_image_neutral_page_uses_octree() -> None:
    """A page without a spot colour keeps the plain octree result."""
    image = _neutral_form()
    expected = image.quantize(
        colors=4,
        method=Image.Quantize.FASTOCTREE,
        dither=Image.Dither.NONE,
    )
    result = quantize_image(image, 4)
    assert result.tobytes() == expected.tobytes()


@pytest.mark.parametrize("colours", [2, 4, 16])
def test_quantize_image_spot_form_caps_colours(colours: int) -> None:
    """The spot-preserving palette never exceeds the requested size."""
    result = quantize_image(_spot_logo_form(), colours)
    used = result.getcolors(colours + 1)
    assert used is not None
    assert len(used) <= colours


def test_quantize_image_does_not_dither() -> None:
    """A uniform area maps to one palette entry, not a dither pattern."""
    image = Image.new("RGB", (100, 100), (128, 128, 128))
    image.putpixel((0, 0), (0, 0, 0))
    image.putpixel((1, 0), (255, 255, 255))
    result = quantize_image(image, 2)
    patch = result.crop((10, 10, 90, 90)).convert("RGB")
    assert len(patch.getcolors(256) or []) == 1


@pytest.mark.parametrize("mode", ["1", "RGBA", "CMYK"])
def test_quantize_image_rejects_unsupported_modes(mode: str) -> None:
    """Bilevel, alpha and CMYK pages are not quantized."""
    with pytest.raises(ValueError, match="Cannot reduce"):
        quantize_image(Image.new(mode, (4, 4)), 4)


def test_quantize_image_accepts_palette_input() -> None:
    """An existing palette can be reduced further."""
    palette = quantize_image(_colour_bands(16), 16)
    result = quantize_image(palette, 4)
    colours = result.getcolors(5)
    assert colours is not None
    assert len(colours) <= 4


def test_used_palette_entries_reports_over_cap() -> None:
    """A palette with more entries than the cap reports one past the cap."""
    image = Image.new("P", (PALETTE_MAX_COLOURS + 2, 1))
    image.putdata(list(range(PALETTE_MAX_COLOURS + 2)))
    assert _used_palette_entries(image) == PALETTE_MAX_COLOURS + 1


def test_percentile_empty_histogram_is_zero() -> None:
    """An empty histogram has no value to report."""
    assert _percentile([0] * 256, 0.99) == 0


def test_percentile_fraction_above_one_returns_last_bin() -> None:
    """A fraction beyond the histogram falls back to the final bin."""
    assert _percentile([0, 4], 1.1) == 1


@pytest.mark.parametrize("colours", PALETTE_SIZES)
def test_auto_palette_size_exact(colours: int) -> None:
    """An exact palette is detected with its own colour count."""
    assert auto_palette_size(_colour_bands(colours)) == colours


def test_auto_palette_size_noisy_form() -> None:
    """A noisy low-colour form is detected."""
    assert auto_palette_size(_noisy_form()) in PALETTE_SIZES


def test_auto_palette_size_keeps_spot_colours() -> None:
    """The chosen size preserves both blues of a small two-tone logo."""
    form = _spot_logo_form()
    size = auto_palette_size(form)
    assert size is not None
    assert size >= 4
    result = quantize_image(form, size)
    colours = _rgb_colours(result, 17)
    blues = [rgb for rgb in colours if rgb[2] > rgb[0] + 20 and rgb[2] > rgb[1] + 20]
    assert len(blues) == 2


def test_auto_palette_size_rejects_sizes_that_cannot_hold_spots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No palette size is chosen when none can hold every spot colour."""
    monkeypatch.setattr("scantpaper.page.PALETTE_SIZES", (2, 4))
    assert auto_palette_size(_three_spot_form()) is None


def test_auto_palette_size_ignores_chroma_noise() -> None:
    """Sub-threshold colour noise does not reserve a spot entry."""
    form = _tinted_form()
    assert _spot_clusters(form) == []
    size = auto_palette_size(form)
    assert size is not None
    result = quantize_image(form, size)
    colours = _rgb_colours(result, 17)
    assert all(max(rgb) - min(rgb) < SPOT_CHROMA_MIN for rgb in colours)


def test_auto_palette_size_rejects_photograph() -> None:
    """Photographic tone is not reduced to a small palette."""
    assert auto_palette_size(_photograph()) is None
    assert auto_palette_size(Image.linear_gradient("L").convert("RGB")) is None


def test_auto_palette_size_rejects_photo_inset() -> None:
    """A small photographic inset keeps the page on JPEG."""
    image = _noisy_form()
    image.paste(_photograph((60, 60)), (200, 200))
    assert auto_palette_size(image) is None


def test_auto_palette_size_ignores_non_rgb() -> None:
    """Only RGB pages are palette candidates."""
    assert auto_palette_size(Image.new("L", (16, 16))) is None


def test_auto_palette_size_rejects_palette_larger_than_jpeg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A palette that does not encode smaller than JPEG is not chosen."""

    def not_smaller(*_args: object) -> bool:
        return False

    monkeypatch.setattr("scantpaper.page._palette_is_smaller", not_smaller)
    assert auto_palette_size(_noisy_form()) is None


def test_to_stored_bytes_grayscale_tiff_is_jpeg(temp_tif: object) -> None:
    """continuous-tone TIFF pages are stored as JPEG."""
    Image.linear_gradient("L").save(temp_tif.name)
    page = Page(filename=temp_tif.name)
    stored = page.to_stored_bytes()
    assert Image.open(io.BytesIO(stored)).format == "JPEG"


def test_to_stored_bytes_low_colour_depth_grayscale_is_png(
    temp_tif: object,
) -> None:
    """A posterised grayscale TIFF is stored losslessly, preserving its levels."""
    image = _grayscale_with_levels(8)
    image.save(temp_tif.name)
    page = Page(filename=temp_tif.name)
    stored = page.to_stored_bytes()
    reopened = Image.open(io.BytesIO(stored))
    assert reopened.format == "PNG"
    assert len([count for count in reopened.histogram() if count]) == 8


def test_to_stored_bytes_bilevel_is_png(temp_tif: object) -> None:
    """1-bit pages are stored losslessly as PNG."""
    Image.new("1", (A4_WIDTH_MM, A4_HEIGHT_MM), 0).save(temp_tif.name)
    page = Page(filename=temp_tif.name)
    stored = page.to_stored_bytes()
    assert Image.open(io.BytesIO(stored)).format == "PNG"


def test_to_stored_bytes_rgba_is_png() -> None:
    """Images with an alpha channel are stored losslessly."""
    page = Page(image_object=Image.new("RGBA", (A4_WIDTH_MM, A4_HEIGHT_MM)))
    stored = page.to_stored_bytes()
    image = Image.open(io.BytesIO(stored))
    assert image.format == "PNG"
    assert image.mode == "RGBA"


def test_to_stored_bytes_palette_is_png() -> None:
    """A reduced palette page is stored as a palette PNG."""
    palette = quantize_image(_colour_bands(4), 4)
    page = Page(image_object=palette)
    stored = page.to_stored_bytes()
    image = Image.open(io.BytesIO(stored))
    assert image.format == "PNG"
    assert image.mode == "P"
    assert image.convert("RGB").tobytes() == palette.convert("RGB").tobytes()


def test_to_stored_bytes_palette_reload_preserves_colours() -> None:
    """A stored palette page reloads with the same palette and pixels."""
    palette = quantize_image(_colour_bands(4), 4)
    stored = Page(image_object=palette).to_stored_bytes()
    reloaded = Page.from_bytes(stored)
    assert reloaded.image_object.mode == "P"
    assert (
        reloaded.image_object.convert("RGB").tobytes()
        == palette.convert("RGB").tobytes()
    )
    assert reloaded.to_stored_bytes() == stored


def test_to_stored_bytes_jpeg_file_passthrough(temp_jpg: object) -> None:
    """Importing a JPEG file stores the original bytes."""
    Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)).save(temp_jpg.name, format="JPEG")
    with pathlib.Path(temp_jpg.name).open("rb") as fhd:
        original = fhd.read()
    page = Page(filename=temp_jpg.name)
    assert page.to_stored_bytes() == original


def test_to_stored_bytes_png_file_passthrough(temp_png: object) -> None:
    """Importing a PNG file stores the original bytes."""
    Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)).save(temp_png.name, format="PNG")
    with pathlib.Path(temp_png.name).open("rb") as fhd:
        original = fhd.read()
    page = Page(filename=temp_png.name)
    assert page.to_stored_bytes() == original


def test_get_pixbuf_at_scale_downscales_before_save(
    mocker: pytest.MockerFixture,
) -> None:
    """Thumbnails are produced from a downscaled image, not a full-size one."""
    page = Page(image_object=Image.new("RGB", (1000, 1000)))
    saved_sizes = []
    original_save = Image.Image.save

    def spy_save(
        self: Image.Image,
        fp: object,
        fmt: object = None,
        **kwargs: object,
    ) -> None:
        saved_sizes.append(self.size)
        return original_save(
            self,
            cast("str | bytes | os.PathLike[str] | os.PathLike[bytes] | IO[bytes]", fp),
            cast("str | None", fmt),
            **kwargs,
        )

    mocker.patch.object(Image.Image, "save", spy_save)
    pixbuf = page.get_pixbuf_at_scale(100, 100)
    assert pixbuf is not None, "get_pixbuf_at_scale()"
    assert pixbuf.get_width() == 100, "downscaled pixbuf width"
    assert pixbuf.get_height() == 100, "downscaled pixbuf height"
    assert saved_sizes == [(100, 100)], "image downscaled before save"


def test_get_pixbuf_at_scale_uses_decimate_then_lanczos(
    mocker: pytest.MockerFixture,
) -> None:
    """Thumbnails are produced via Image.reduce then a LANCZOS resize."""
    reduce_spy = mocker.spy(Image.Image, "reduce")
    resize_spy = mocker.spy(Image.Image, "resize")
    page = Page(image_object=Image.new("RGB", (1000, 1000)))
    pixbuf = page.get_pixbuf_at_scale(100, 100)
    assert pixbuf is not None, "get_pixbuf_at_scale()"
    assert reduce_spy.called, "expected an Image.reduce decimation step"
    assert resize_spy.called, "expected a final resize step"
    for _call in resize_spy.call_args_list:
        kwargs = _call.kwargs
        assert kwargs.get("resample") == Image.Resampling.LANCZOS, (
            "resize must use LANCZOS resampling"
        )
    assert pixbuf.get_width() == 100, "downscaled pixbuf width"
    assert pixbuf.get_height() == 100, "downscaled pixbuf height"


def test_get_pixbuf_at_scale_respects_resolution_ratio() -> None:
    """Non-uniform x/y resolution produces an aspect-correct thumbnail."""
    page = Page(image_object=Image.new("RGB", (2000, 1000)))
    page.resolution = (300, 150, "PixelsPerInch")
    pixbuf = page.get_pixbuf_at_scale(100, 100)
    assert pixbuf is not None, "get_pixbuf_at_scale()"
    # xresolution / yresolution = 2, so width is halved: 1000x1000 -> 100x100
    assert pixbuf.get_width() == 100, "resolution-adjusted width"
    assert pixbuf.get_height() == 100, "resolution-adjusted height"


def test_get_pixbuf_at_scale_upscales_small_image_to_fill_box() -> None:
    """A source image smaller than the thumbnail box is resized to fill it."""
    page = Page(image_object=Image.new("RGB", (70, 46)))
    pixbuf = page.get_pixbuf_at_scale(100, 100)
    assert pixbuf is not None, "get_pixbuf_at_scale()"
    assert pixbuf.get_width() == 100, "resized to fill box width"
    assert pixbuf.get_height() == 65, "resized to fill box height"


def test_get_pixbuf_at_scale_antialiases_bilevel_source(
    mocker: pytest.MockerFixture,
) -> None:
    """A bilevel source yields an anti-aliased thumbnail, not a 2-tone one."""
    page = Page(image_object=Image.new("1", (1000, 1000), 1))
    page.image_object.paste(0, (100, 100, 900, 900))
    saved = []
    original_save = Image.Image.save

    def spy_save(
        self: Image.Image,
        fp: object,
        fmt: object = None,
        **kwargs: object,
    ) -> None:
        saved.append(self)
        return original_save(
            self,
            cast("str | bytes | os.PathLike[str] | os.PathLike[bytes] | IO[bytes]", fp),
            cast("str | None", fmt),
            **kwargs,
        )

    mocker.patch.object(Image.Image, "save", spy_save)
    page.get_pixbuf_at_scale(100, 100)
    assert saved, "thumbnail image saved"
    levels = len([c for c in saved[0].histogram() if c])
    assert levels > 2, "bilevel thumbnail must be anti-aliased, got 2 tones"


def test_get_pixbuf_at_scale_antialiases_palette_source(
    mocker: pytest.MockerFixture,
) -> None:
    """A palette source yields an anti-aliased thumbnail at the box size."""
    page = Page(image_object=Image.new("P", (1000, 1000), 255))
    page.image_object.putpalette([i for i in range(256) for _ in range(3)])
    page.image_object.paste(0, (100, 100, 900, 900))
    saved = []
    original_save = Image.Image.save

    def spy_save(
        self: Image.Image,
        fp: object,
        fmt: object = None,
        **kwargs: object,
    ) -> None:
        saved.append(self)
        return original_save(
            self,
            cast("str | bytes | os.PathLike[str] | os.PathLike[bytes] | IO[bytes]", fp),
            cast("str | None", fmt),
            **kwargs,
        )

    mocker.patch.object(Image.Image, "save", spy_save)
    pixbuf = page.get_pixbuf_at_scale(100, 100)
    assert pixbuf is not None, "get_pixbuf_at_scale()"
    assert pixbuf.get_width() == 100, "thumbnail box width"
    assert pixbuf.get_height() == 100, "thumbnail box height"
    im = saved[0].convert("L")
    levels = len([c for c in im.histogram() if c])
    assert levels > 2, "palette thumbnail must be anti-aliased"


@pytest.mark.parametrize(
    ("mode", "compression", "expected"),
    [
        ("1", "auto", PDF_CODEC_G4),
        ("1", None, PDF_CODEC_G4),
        # A uniform L image carries a single level, so it is low colour depth.
        ("L", "auto", PDF_CODEC_FLATE),
        ("RGB", "auto", PDF_CODEC_JPEG),
        ("CMYK", "auto", PDF_CODEC_JPEG),
        ("RGBA", "auto", PDF_CODEC_FLATE),
        ("LA", "auto", PDF_CODEC_FLATE),
        ("RGB", "g4", PDF_CODEC_G4),
        ("1", "jpg", PDF_CODEC_JPEG),
        ("RGB", "jpg", PDF_CODEC_JPEG),
        ("RGB", "jpeg", PDF_CODEC_JPEG),
        ("RGB", "png", PDF_CODEC_FLATE),
        ("RGB", "none", PDF_CODEC_FLATE),
        ("1", "jp2", PDF_CODEC_G4),
        ("1", "jpeg2000", PDF_CODEC_G4),
        ("L", "jp2", PDF_CODEC_JP2),
        ("RGB", "jp2", PDF_CODEC_JP2),
        ("RGB", "jpeg2000", PDF_CODEC_JP2),
        ("CMYK", "jp2", PDF_CODEC_JP2),
        ("RGBA", "jp2", PDF_CODEC_FLATE),
        ("LA", "jp2", PDF_CODEC_FLATE),
        ("1", "jb2", PDF_CODEC_G4),
        ("L", "jb2", PDF_CODEC_G4),
        ("RGB", "jb2", PDF_CODEC_G4),
        ("CMYK", "jb2", PDF_CODEC_G4),
        ("RGBA", "jb2", PDF_CODEC_FLATE),
        ("LA", "jb2", PDF_CODEC_FLATE),
        ("RGB", PDF_CODEC_JBIG2, PDF_CODEC_G4),
    ],
)
def test_resolve_pdf_codec(mode: str, compression: str | None, expected: str) -> None:
    """The resolver maps colour models and options to a concrete codec."""
    image = _photograph() if mode == "RGB" else Image.new(mode, (4, 4))
    assert resolve_pdf_codec(image, compression) == expected


def test_resolve_pdf_codec_low_colour_rgb_is_palette() -> None:
    """A low-colour RGB page resolves to indexed Flate under auto."""
    image = _colour_bands(4)
    assert resolve_pdf_codec(image, "auto") == PDF_CODEC_PALETTE
    assert resolve_pdf_codec(image, None) == PDF_CODEC_PALETTE
    # Explicit choices still force their codec.
    assert resolve_pdf_codec(image, "jpg") == PDF_CODEC_JPEG
    assert resolve_pdf_codec(image, "png") == PDF_CODEC_FLATE


def test_resolve_pdf_codec_palette_transparency() -> None:
    """A palette image with transparency resolves losslessly."""
    image = Image.new("P", (17, 1))
    image.putdata(list(range(17)))
    assert resolve_pdf_codec(image, "auto") == PDF_CODEC_JPEG
    image.info["transparency"] = 0
    assert resolve_pdf_codec(image, "auto") == PDF_CODEC_FLATE


def test_resolve_pdf_codec_small_palette_is_palette() -> None:
    """A palette page within the cap resolves to indexed Flate."""
    image = Image.new("P", (4, 1))
    image.putdata([0, 1, 2, 3])
    assert resolve_pdf_codec(image, "auto") == PDF_CODEC_PALETTE


def test_resolve_pdf_codec_continuous_tone_grayscale_is_jpeg() -> None:
    """A genuinely continuous-tone grayscale image still resolves to JPEG."""
    image = Image.linear_gradient("L")
    assert _is_low_colour_depth(image) is False
    assert resolve_pdf_codec(image, "auto") == PDF_CODEC_JPEG
    assert resolve_pdf_codec(image, None) == PDF_CODEC_JPEG


def test_resolve_pdf_codec_low_colour_depth_grayscale_is_flate() -> None:
    """A posterised grayscale image resolves to lossless Flate under auto."""
    image = _grayscale_with_levels(8)
    assert resolve_pdf_codec(image, "auto") == PDF_CODEC_FLATE
    assert resolve_pdf_codec(image, None) == PDF_CODEC_FLATE
    # An explicit lossy option still forces its codec.
    assert resolve_pdf_codec(image, "jpg") == PDF_CODEC_JPEG


def test_write_image_for_pdf_bilevel_auto_writes_pnm() -> None:
    """An ``auto`` save of a bilevel page writes 1-bit PNM for Group 4."""
    page = Page(image_object=Image.new("1", (A4_WIDTH_MM, A4_HEIGHT_MM), 1))
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "auto"}})
        with pathlib.Path(filename.name).open("rb") as fhd:
            output = fhd.read()
    assert output[:2] == b"P4", "bilevel PBM header written for Group 4"


def test_write_image_for_pdf_flate_writes_png() -> None:
    """A Flate save (explicit ``png`` or ``auto`` with alpha) writes a PNG."""
    image = Image.new("RGBA", (A4_WIDTH_MM, A4_HEIGHT_MM), (1, 2, 3, 4))
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "png"}})
        with pathlib.Path(filename.name).open("rb") as fhd:
            output = fhd.read()
    assert output[:8] == b"\x89PNG\r\n\x1a\n", "PNG written for Flate"
    with Image.open(io.BytesIO(output)) as saved:
        assert saved.mode == "RGBA", "alpha preserved"


def test_write_image_for_pdf_low_colour_auto_writes_indexed_png() -> None:
    """Automatic compression writes a low-colour colour page as indexed PNG."""
    page = Page(image_object=_colour_bands(4, (300, 300)))
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "auto"}})
        with Image.open(filename.name) as saved:
            assert saved.format == "PNG"
            assert saved.mode == "P"
            colours = saved.getcolors(5)
            assert colours is not None
            assert len(colours) <= 4


def test_write_image_for_pdf_low_colour_jpeg_reencodes_as_palette() -> None:
    """A low-colour imported JPEG is re-encoded instead of passed through."""
    buffer = io.BytesIO()
    _colour_bands(4, (300, 300)).save(buffer, format="JPEG", quality=92)
    stored = buffer.getvalue()
    page = Page.from_bytes(stored, original=True)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "auto"}})
        output = pathlib.Path(filename.name).read_bytes()
    assert output != stored
    assert output[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(output)) as saved:
        assert saved.mode == "P"
        colours = saved.getcolors(PALETTE_MAX_COLOURS + 1)
        assert colours is not None
        assert len(colours) <= PALETTE_MAX_COLOURS


@pytest.mark.slow
def test_spot_palette_page_is_indexed_flate(tmp_path: pathlib.Path) -> None:
    """A spot-colour form saves as indexed Flate with the spot in the palette."""
    page = Page(image_object=_spot_logo_form())
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    png = tmp_path / "spot.png"
    page.write_image_for_pdf(str(png), {"options": {"compression": "auto"}})
    pdf = tmp_path / "spot.pdf"
    pdf.write_bytes(img2pdf.convert(str(png)))

    with pikepdf.open(pdf) as document:
        xobjects = document.pages[0].obj.get("/Resources").get("/XObject")
        images = [
            obj
            for _key, obj in xobjects.items()
            if isinstance(obj, pikepdf.Stream)
            and obj.get("/Subtype") == pikepdf.Name("/Image")
        ]
        assert images, "page has an image XObject"
        stream = images[0]
        assert stream.get("/Filter") == pikepdf.Name("/FlateDecode")
        colour_space = stream.get("/ColorSpace")
        assert isinstance(colour_space, pikepdf.Array)
        assert colour_space[0] == pikepdf.Name("/Indexed")
        lookup = bytes(colour_space[3])
        for rgb in ((169, 185, 244), (101, 119, 199)):
            assert bytes(rgb) in lookup


@pytest.mark.slow
def test_jpeg_fallback_page_is_dct_encoded(tmp_path: pathlib.Path) -> None:
    """A 16-colour low-quality page embeds as JPEG, not indexed Flate."""
    page = Page(image_object=_sixteen_colour_noise())
    page.resolution = (300, 300, "PixelsPerInch")
    png = tmp_path / "fallback.png"
    page.write_image_for_pdf(
        str(png), {"options": {"compression": "auto", "quality": 10}}
    )
    pdf = tmp_path / "fallback.pdf"
    pdf.write_bytes(img2pdf.convert(str(png)))

    with pikepdf.open(pdf) as document:
        xobjects = document.pages[0].obj.get("/Resources").get("/XObject")
        images = [
            obj
            for _key, obj in xobjects.items()
            if isinstance(obj, pikepdf.Stream)
            and obj.get("/Subtype") == pikepdf.Name("/Image")
        ]
        assert images, "page has an image XObject"
        assert images[0].get("/Filter") == pikepdf.Name("/DCTDecode")


def test_write_image_for_pdf_palette_page_preserves_palette() -> None:
    """An existing palette page is embedded without re-quantizing."""
    palette = quantize_image(_colour_bands(4, (300, 300)), 4)
    page = Page(image_object=palette)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        codec = page.write_image_for_pdf(
            filename.name, {"options": {"compression": "auto"}}
        )
        assert codec == PDF_CODEC_PALETTE
        with Image.open(filename.name) as saved:
            assert saved.mode == "P"
            assert saved.convert("RGB").tobytes() == palette.convert("RGB").tobytes()


def test_write_image_for_pdf_prefers_jpeg_when_smaller(
    tmp_path: pathlib.Path,
) -> None:
    """A 16-colour page falls back to JPEG when that is smaller."""
    page = Page(image_object=_sixteen_colour_noise())
    page.resolution = (300, 300, "PixelsPerInch")
    target = tmp_path / "page.png"
    codec = page.write_image_for_pdf(
        str(target), {"options": {"compression": "auto", "quality": 10}}
    )
    assert codec == PDF_CODEC_JPEG
    with Image.open(target) as saved:
        assert saved.format == "JPEG"


def test_write_image_for_pdf_prefers_palette_when_smaller(
    tmp_path: pathlib.Path,
) -> None:
    """A low-colour form stays on the smaller palette stream."""
    page = Page(image_object=_spot_logo_form())
    page.resolution = (300, 300, "PixelsPerInch")
    target = tmp_path / "page.png"
    codec = page.write_image_for_pdf(str(target), {"options": {"compression": "auto"}})
    assert codec == PDF_CODEC_PALETTE
    with Image.open(target) as saved:
        assert saved.format == "PNG"
        assert saved.mode == "P"


def test_write_image_for_pdf_explicit_flate_ignores_size(
    tmp_path: pathlib.Path,
) -> None:
    """An explicit Flate choice is not replaced by a smaller JPEG."""
    page = Page(image_object=_sixteen_colour_noise())
    page.resolution = (300, 300, "PixelsPerInch")
    target = tmp_path / "page.png"
    codec = page.write_image_for_pdf(
        str(target), {"options": {"compression": "png", "quality": 10}}
    )
    assert codec == PDF_CODEC_FLATE
    with Image.open(target) as saved:
        assert saved.format == "PNG"


def test_write_image_for_pdf_downsample_prefers_jpeg(
    tmp_path: pathlib.Path,
) -> None:
    """Downsampling compares the downsampled palette and JPEG streams."""
    page = Page(image_object=_sixteen_colour_noise((400, 400)))
    page.get_size()
    page.resolution = (300, 300, "PixelsPerInch")
    target = tmp_path / "page.png"
    codec = page.write_image_for_pdf(
        str(target),
        {
            "options": {
                "compression": "auto",
                "quality": 10,
                "downsample": True,
                "downsample dpi": 150,
            }
        },
    )
    assert codec == PDF_CODEC_JPEG
    with Image.open(target) as saved:
        assert saved.format == "JPEG"
        assert saved.size == (200, 200)


def test_write_image_for_pdf_palette_codec_resolves_size() -> None:
    """A caller-supplied palette codec resolves the palette size itself."""
    palette = quantize_image(_colour_bands(4, (300, 300)), 4)
    page = Page(image_object=palette)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, None, codec=PDF_CODEC_PALETTE)
        with Image.open(filename.name) as saved:
            assert saved.mode == "P"
            colours = saved.getcolors(5)
            assert colours is not None
            assert len(colours) <= 4
            assert saved.convert("RGB").tobytes() == palette.convert("RGB").tobytes()


def test_write_image_for_pdf_rgb_palette_codec_resolves_size(
    tmp_path: pathlib.Path,
) -> None:
    """An RGB palette codec resolves its own size and stays palette."""
    image = _colour_bands(4, (300, 300))
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    target = tmp_path / "page.png"
    codec = page.write_image_for_pdf(str(target), None, codec=PDF_CODEC_PALETTE)
    assert codec == PDF_CODEC_PALETTE
    with Image.open(target) as saved:
        assert saved.mode == "P"
        colours = saved.getcolors(5)
        assert colours is not None
        assert len(colours) <= 4


@pytest.mark.parametrize("palette_size", [None, 4])
def test_write_image_for_pdf_explicit_palette_codec_quantizes_rgb(
    tmp_path: pathlib.Path, palette_size: int | None
) -> None:
    """An explicit palette codec quantizes an RGB page without comparing."""
    image = _colour_bands(4, (300, 300))
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    target = tmp_path / "page.png"
    codec = page.write_image_for_pdf(
        str(target),
        {"options": {"compression": "png"}},
        codec=PDF_CODEC_PALETTE,
        palette_size=palette_size,
    )
    assert codec == PDF_CODEC_PALETTE
    with Image.open(target) as saved:
        assert saved.mode == "P"
        colours = saved.getcolors(5)
        assert colours is not None
        assert len(colours) <= 4


def test_write_image_for_pdf_downsample_palette_keeps_colour_count() -> None:
    """A downsampled palette page keeps its own colour count."""
    palette = quantize_image(_colour_bands(4, (300, 300)), 4)
    page = Page(image_object=palette)
    page.get_size()
    page.resolution = (300, 300, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(
            filename.name,
            {"options": {"downsample": True, "downsample dpi": 150}},
        )
        with Image.open(filename.name) as saved:
            assert saved.mode == "P"
            assert saved.size == (150, 150)
            colours = saved.getcolors(5)
            assert colours is not None
            assert len(colours) <= 4


def test_write_image_for_pdf_quality_controls_jpeg() -> None:
    """Lower JPEG quality produces a smaller generated stream."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128).convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    sizes = {}
    for quality in (30, 95):
        with tempfile.NamedTemporaryFile(suffix=".png") as filename:
            page.write_image_for_pdf(
                filename.name, {"options": {"compression": "jpg", "quality": quality}}
            )
            sizes[quality] = pathlib.Path(filename.name).stat().st_size
    assert sizes[30] < sizes[95], "lower quality stream is smaller"


def test_write_image_for_pdf_float_quality_writes_jpeg() -> None:
    """A float-typed quality is coerced to an integer for JPEG encoding."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128).convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(
            filename.name, {"options": {"compression": "jpg", "quality": 75.0}}
        )
        output = pathlib.Path(filename.name).read_bytes()
    assert output[:2] == b"\xff\xd8", "valid JPEG stream written"
    with Image.open(io.BytesIO(output)) as saved:
        assert saved.format == "JPEG"


def test_write_image_for_pdf_float_quality_jb2_writes_pnm() -> None:
    """A float-typed quality is tolerated by the JBIG2 bilevel codec path."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128).convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(
            filename.name, {"options": {"compression": "jb2", "quality": 75.0}}
        )
        output = pathlib.Path(filename.name).read_bytes()
    assert output[:2] == b"P4", "bilevel PBM header written for JBIG2 page"


@pytest.mark.parametrize("compression", ["g4", "jb2"])
def test_write_image_for_pdf_quality_ignored_for_bilevel(compression: str) -> None:
    """Quality does not change the embedded image for a bilevel save."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128).convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    outputs = []
    for quality in (30, 95):
        with tempfile.NamedTemporaryFile(suffix=".png") as filename:
            page.write_image_for_pdf(
                filename.name,
                {"options": {"compression": compression, "quality": quality}},
            )
            outputs.append(pathlib.Path(filename.name).read_bytes())
    assert outputs[0] == outputs[1], "quality does not affect bilevel output"


@pytest.mark.parametrize("mode", ["L", "RGB"])
def test_write_image_for_pdf_jb2_matches_g4_threshold(mode: str) -> None:
    """A continuous-tone page saved with JBIG2 binarizes as with Group 4."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128)
    if mode == "RGB":
        image = image.convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    saved = []
    for compression in ("jb2", "g4"):
        with tempfile.NamedTemporaryFile(suffix=".png") as filename:
            page.write_image_for_pdf(
                filename.name, {"options": {"compression": compression}}
            )
            with Image.open(filename.name) as loaded:
                saved.append(loaded.convert("1"))
    assert saved[0].mode == "1", "JBIG2 page extracts as 1-bit"
    assert saved[0].tobytes() == saved[1].tobytes(), (
        "JBIG2 page matches the Group 4 threshold"
    )


def test_write_image_for_pdf_stored_jpeg_passes_through() -> None:
    """A continuous-tone stored JPEG is written without re-encoding."""
    buf = io.BytesIO()
    _photograph((A4_WIDTH_MM, A4_HEIGHT_MM)).save(buf, format="JPEG", quality=92)
    stored = buf.getvalue()
    page = Page.from_bytes(stored, original=True)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, None)
        with pathlib.Path(filename.name).open("rb") as fhd:
            assert fhd.read() == stored, "bytes passed through"


def test_write_image_for_pdf_reenocodes_with_options() -> None:
    """Downsampling or compression forces a re-encode."""
    buf = io.BytesIO()
    Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)).save(buf, format="JPEG", quality=92)
    stored = buf.getvalue()
    page = Page.from_bytes(stored)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        options = {"options": {"downsample": True, "downsample dpi": 36}}
        page.write_image_for_pdf(filename.name, options)
        with pathlib.Path(filename.name).open("rb") as fhd:
            output = fhd.read()
        assert output != stored, "downsampled image re-encoded"
        assert Image.open(io.BytesIO(output)).size == (105, 148), "downsampled size"
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        options = {"options": {"compression": "g4"}}
        page.write_image_for_pdf(filename.name, options)
        with pathlib.Path(filename.name).open("rb") as fhd:
            output = fhd.read()
        assert output != stored, "compressed image re-encoded"
        assert Image.open(io.BytesIO(output)).mode == "1", "thresholded to bilevel"


def test_write_image_for_pdf_downsample_bilevel() -> None:
    """A downsampled bilevel page stays bilevel at the target size."""
    image = Image.new("1", (300, 150), 1)
    image.paste(0, (100, 50, 200, 100))
    page = Page(image_object=image)
    page.get_size()
    page.resolution = (300, 300, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as filename:
        page.write_image_for_pdf(
            filename.name,
            {"options": {"downsample": True, "downsample dpi": 150}},
        )
        with Image.open(filename.name) as loaded:
            assert loaded.mode == "1", "resampled page stays bilevel"
            assert loaded.size == (150, 75), "resampled to the target resolution"


@pytest.mark.parametrize(
    ("transparency", "expected_mode"), [(None, "RGB"), (0, "RGBA")]
)
def test_write_image_for_pdf_downsample_palette(
    transparency: int | None, expected_mode: str
) -> None:
    """A downsampled palette page is resampled in its true colours."""
    image = Image.new("RGB", (300, 150), (10, 20, 30)).convert("P")
    if transparency is not None:
        image.info["transparency"] = transparency
    page = Page(image_object=image)
    page.get_size()
    page.resolution = (300, 300, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as filename:
        page.write_image_for_pdf(
            filename.name,
            {
                "options": {
                    "compression": "none",
                    "downsample": True,
                    "downsample dpi": 150,
                }
            },
        )
        with Image.open(filename.name) as loaded:
            assert loaded.mode == expected_mode, "palette resampled in true colour"
            assert loaded.size == (150, 75), "resampled to the target resolution"


def test_write_image_for_pdf_jp2_writes_jpeg2000() -> None:
    """An explicit ``jp2`` save writes a JPEG 2000 (JP2) stream."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128).convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(
            filename.name, {"options": {"compression": "jp2", "quality": 75}}
        )
        output = pathlib.Path(filename.name).read_bytes()
    assert output[4:8] == b"jP  ", "JP2 signature box written for JPEG 2000"


def test_write_image_for_pdf_jp2_bilevel_writes_pnm() -> None:
    """A ``jp2`` save of a bilevel page stays Group 4, not JPEG 2000."""
    page = Page(image_object=Image.new("1", (A4_WIDTH_MM, A4_HEIGHT_MM), 1))
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "jp2"}})
        output = pathlib.Path(filename.name).read_bytes()
    assert output[:2] == b"P4", "bilevel PBM written for Group 4"


def test_write_image_for_pdf_jp2_alpha_writes_png() -> None:
    """A ``jp2`` save of an image with alpha stays lossless Flate."""
    image = Image.new("RGBA", (A4_WIDTH_MM, A4_HEIGHT_MM), (1, 2, 3, 4))
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "jp2"}})
        output = pathlib.Path(filename.name).read_bytes()
    assert output[:8] == b"\x89PNG\r\n\x1a\n", "PNG written when alpha present"


def test_write_image_for_pdf_jp2_quality_controls_stream() -> None:
    """Lower JPEG 2000 quality produces a smaller generated stream."""
    image = Image.effect_noise((A4_WIDTH_MM, A4_HEIGHT_MM), 128).convert("RGB")
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    sizes = {}
    for quality in (30, 95):
        with tempfile.NamedTemporaryFile(suffix=".png") as filename:
            page.write_image_for_pdf(
                filename.name, {"options": {"compression": "jp2", "quality": quality}}
            )
            sizes[quality] = pathlib.Path(filename.name).stat().st_size
    assert sizes[30] < sizes[95], "lower quality stream is smaller"


@pytest.mark.parametrize("mode", ["P", "I"])
def test_write_image_for_pdf_jp2_converts_unsupported_modes(mode: str) -> None:
    """Palette and 16-bit integer modes are converted before JPEG 2000 encoding."""
    image = Image.new(mode, (A4_WIDTH_MM, A4_HEIGHT_MM))
    if mode == "P":
        image.putpalette([0, 0, 0, 255, 255, 255] + [0] * 254 * 3)
    page = Page(image_object=image)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(
            filename.name, {"options": {"compression": "jp2", "quality": 75}}
        )
        output = pathlib.Path(filename.name).read_bytes()
    assert output[4:8] == b"jP  ", "JP2 written after mode conversion"


def test_write_image_for_pdf_jp2_oserror_falls_back_to_flate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A JPEG 2000 encoder failure degrades to a lossless PNG instead of failing."""

    def _boom(_image: Image.Image, _quality: int) -> bytes:
        msg = "no JPEG 2000 support"
        raise OSError(msg)

    monkeypatch.setattr("scantpaper.page._encode_jp2", _boom)
    page = Page(image_object=Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)))
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(filename.name, {"options": {"compression": "jp2"}})
        output = pathlib.Path(filename.name).read_bytes()
    assert output[:8] == b"\x89PNG\r\n\x1a\n", "fell back to PNG (Flate)"


def test_write_image_for_pdf_jp2_does_not_passthrough_stored_jpeg() -> None:
    """A ``jp2`` save re-encodes a stored JPEG rather than embedding it."""
    buf = io.BytesIO()
    Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)).save(buf, format="JPEG", quality=92)
    stored = buf.getvalue()
    page = Page.from_bytes(stored, original=True)
    page.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch")
    with tempfile.NamedTemporaryFile(suffix=".png") as filename:
        page.write_image_for_pdf(
            filename.name, {"options": {"compression": "jp2", "quality": 75}}
        )
        output = pathlib.Path(filename.name).read_bytes()
    assert output != stored, "stored bytes not passed through"
    assert output[4:8] == b"jP  ", "re-encoded as JPEG 2000"


def test_from_bytes_png_blob_readable() -> None:
    """PNG blobs from sessions before this change remain readable."""
    img = Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    page = Page.from_bytes(buf.getvalue(), id=1)
    assert page.image_object.format == "PNG", "stored format detected"
    assert page.get_size() == (A4_WIDTH_MM, A4_HEIGHT_MM), "page size read from blob"
    assert isinstance(page.get_pixbuf(), GdkPixbuf.Pixbuf), "PNG blob displays"


def test_page_image_is_not_decoded_at_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Constructing a page from stored bytes must not decode its image."""
    decodes = 0
    original_load = ImageFile.ImageFile.load

    def counting_load(_self: ImageFile.ImageFile) -> None:
        nonlocal decodes
        decodes += 1
        original_load(_self)

    monkeypatch.setattr(ImageFile.ImageFile, "load", counting_load)

    buf = io.BytesIO()
    Image.new("RGB", (A4_WIDTH_MM, A4_HEIGHT_MM)).save(buf, format="JPEG", quality=92)
    page = Page.from_bytes(buf.getvalue())
    image = page.image_object
    # Pillow 11 renamed the decoded core image from ``im`` to ``_im``; older
    # distributions (e.g. Pillow 10 on Ubuntu) still expose it as ``im``.
    core_attr = "_im" if hasattr(image, "_im") else "im"
    assert getattr(image, core_attr) is None, (
        "page construction must not decode the image"
    )
    assert decodes == 0, "no decode is attempted while constructing the page"

    first = image.tobytes()
    assert decodes == 1, "first pixel access decodes the image"
    decoded = getattr(image, core_attr)
    second = image.tobytes()
    assert first == second, "decoded bytes stay stable across accesses"
    assert getattr(image, core_attr) is decoded, (
        "second pixel access reuses the decoded image"
    )


def test_get_pixbuf_alpha_modes() -> None:
    """Test get_pixbuf() handles alpha modes correctly."""
    # Test RGBA
    img = Image.new("RGBA", (10, 10), (255, 0, 0, 128))
    page = Page(image_object=img)
    pb = page.get_pixbuf()
    assert isinstance(pb, GdkPixbuf.Pixbuf)

    # Test LA
    img = Image.new("LA", (10, 10), (128, 64))
    page = Page(image_object=img)
    pb = page.get_pixbuf()
    assert isinstance(pb, GdkPixbuf.Pixbuf)

    # Test PA
    img = Image.new("P", (10, 10))
    img.putpixel((0, 0), 1)
    img.putpalette([0, 0, 0, 255, 0, 0, 255, 255, 255] + [0] * 252 * 3)
    # Convert to PA-like by adding transparency
    img_pa = img.convert("PA")
    page = Page(image_object=img_pa)
    pb = page.get_pixbuf()
    assert isinstance(pb, GdkPixbuf.Pixbuf)

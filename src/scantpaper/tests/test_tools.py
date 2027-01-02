"""Test Document tools."""

from __future__ import annotations

import pathlib
import re
import subprocess
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import gi
import pytest
from PIL import Image

from scantpaper import config
from scantpaper.const import IN_PROCESS_WAIT_MS, REAL_TOOL_WAIT_MS, VERSION
from scantpaper.document import Document
from scantpaper.loop_helpers import safe_mainloop

if TYPE_CHECKING:
    from collections.abc import Callable

    from scantpaper.basethread import Response

gi.require_version("Gtk", "4.0")


pytestmark = pytest.mark.integration


def test_rotate(
    rose_jpg: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test rotating."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)
    assert slist.data[0][1].get_height() == 65, "thumbnail height before rotation"
    assert slist.data[0][1].get_width() == 100, "thumbnail width before rotation"

    asserts = 0

    def display_cb(_response: Response) -> None:
        nonlocal asserts
        assert True, "Triggered display callback"
        asserts += 1

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.rotate(
        angle=-90,
        page=slist.data[0][2],
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", "valid JPG created"
    assert not slist.thread.pages_saved(), "modification removed saved tag"
    assert slist.data[0][1].get_height() == 100, "thumbnail height after rotation"
    assert slist.data[0][1].get_width() == 65, "thumbnail width after rotation"


@pytest.mark.parametrize("angle", [270, -270])
def test_rotate_quarter_turn_swaps_page_and_thumbnail_dimensions(
    rose_jpg: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    get_page_sync: Callable[..., object],
    angle: int,
) -> None:
    """A quarter-turn rotation swaps page dims, resolution and thumbnail aspect."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)
    assert slist.data[0][1].get_width() == 100, "thumbnail width before rotation"
    assert slist.data[0][1].get_height() == 65, "thumbnail height before rotation"

    pre_page = get_page_sync(slist.thread, id=1)
    pre_width, pre_height = pre_page.get_size()
    pre_resolution = tuple(pre_page.resolution)
    assert (pre_width, pre_height) == (70, 46), "page size before rotation"

    asserts = 0

    def display_cb(_response: Response) -> None:
        nonlocal asserts
        assert True, "Triggered display callback"
        asserts += 1

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.rotate(
        angle=angle,
        page=slist.data[0][2],
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.size == (pre_height, pre_width), "rotated pixel dimensions"
    assert page.get_size() == (pre_height, pre_width), (
        "page dimensions follow the rotated pixels"
    )
    assert page.resolution == (
        pre_resolution[1],
        pre_resolution[0],
        pre_resolution[2],
    ), "x/y resolution swapped"
    assert slist.data[0][1].get_width() == 65, (
        "thumbnail width follows the rotated page"
    )
    assert slist.data[0][1].get_height() == 100, (
        "thumbnail height follows the rotated page"
    )


def test_rotate_quarter_turn_swaps_resolution(
    rose_jpg: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_resolution_in_mainloop: Callable[[object, str, float, float], None],
    get_page_sync: Callable[..., object],
) -> None:
    """A quarter-turn rotation swaps a non-uniform x/y resolution."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    page_id = slist.data[0][2]
    set_resolution_in_mainloop(slist, cast("str", page_id), 300, 200)
    set_saved_in_mainloop(slist, 1, saved=True)

    pre_page = get_page_sync(slist.thread, id=1)
    pre_width, pre_height = pre_page.get_size()
    assert pre_page.resolution == (300, 200, "PixelsPerInch"), (
        "non-uniform resolution set before rotation"
    )

    asserts = 0

    def display_cb(_response: Response) -> None:
        nonlocal asserts
        assert True, "Triggered display callback"
        asserts += 1

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.rotate(
        angle=270,
        page=page_id,
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.resolution == (200, 300, "PixelsPerInch"), (
        "x/y resolution swapped after quarter-turn rotation"
    )
    assert page.get_size() == (pre_height, pre_width), (
        "page dimensions swapped after quarter-turn rotation"
    )


def test_rotate_180_keeps_page_dimensions(
    rose_jpg: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    get_page_sync: Callable[..., object],
) -> None:
    """A 180-degree rotation leaves page dimensions, resolution and thumbnail unchanged."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)

    pre_page = get_page_sync(slist.thread, id=1)
    pre_width, pre_height = pre_page.get_size()
    pre_resolution = tuple(pre_page.resolution)
    pre_thumb_width = slist.data[0][1].get_width()
    pre_thumb_height = slist.data[0][1].get_height()

    asserts = 0

    def display_cb(_response: Response) -> None:
        nonlocal asserts
        assert True, "Triggered display callback"
        asserts += 1

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.rotate(
        angle=180,
        page=slist.data[0][2],
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.get_size() == (pre_width, pre_height), (
        "page dimensions unchanged after 180 degrees"
    )
    assert tuple(page.resolution) == pre_resolution, (
        "resolution unchanged after 180 degrees"
    )
    assert slist.data[0][1].get_width() == pre_thumb_width, (
        "thumbnail width unchanged after 180 degrees"
    )
    assert slist.data[0][1].get_height() == pre_thumb_height, (
        "thumbnail height unchanged after 180 degrees"
    )


def test_analyse_blank(
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    clean_up_files: Callable[[list[str]], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test analyse."""
    subprocess.run(
        [config.CONVERT_COMMAND, "-size", "10x10", "xc:white", "white.pgm"], check=True
    )

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, ["white.pgm"])

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.std_dev == [0.0], "Found blank page"

    #########################

    clean_up_files(["white.pgm"])


def test_analyse_dark(
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    clean_up_files: Callable[[list[str]], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test analyse."""
    subprocess.run([config.CONVERT_COMMAND, "xc:black", "black.pgm"], check=True)

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, ["black.pgm"])

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.mean == [0.0], "Found dark page"

    #########################

    clean_up_files(["black.pgm"])


def test_threshold(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
) -> None:
    """Test threshold."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)
    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox":["0","0","783","1057"],"id":"page_1",'
        '"type":"page","depth":0},{"depth":1,"id":"word_1_2","type":"word",'
        '"confidence":"93","text":"ACCOUNT","bbox":["218","84","401","109"]}]',
    )

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.threshold(
        threshold=20,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert len(page.mean) == 1, "depth == 1"
    assert re.search("ACCOUNT", page.text_layer), "OCR output still there"
    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_reduce_colours(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
) -> None:
    """Reduce a colour page to a palette and keep its text layer."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)
    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox":["0","0","783","1057"],"id":"page_1",'
        '"type":"page","depth":0},{"depth":1,"id":"word_1_2","type":"word",'
        '"confidence":"93","text":"ACCOUNT","bbox":["218","84","401","109"]}]',
    )

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.reduce_colours(
        colours=4,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "P"
    colours = page.image_object.getcolors(5)
    assert colours is not None
    assert len(colours) <= 4
    assert re.search("ACCOUNT", page.text_layer), "OCR output still there"
    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_reduce_colours_undo_batch(
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
    tmp_path: pathlib.Path,
) -> None:
    """A page-range reduction undoes as one step."""
    images = []
    with pathlib.Path(rose_jpg).open("rb") as fhd:
        data = fhd.read()
    for index in range(3):
        path = tmp_path / f"{index}.jpg"
        path.write_bytes(data)
        images.append(str(path))

    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, images)
    pages = [slist.data[i][2] for i in range(3)]

    slist.begin_undo_batch()
    for page in pages:
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        slist.reduce_colours(
            colours=4,
            page=page,
            finished_callback=lambda _response, loop=mlp: loop.quit(),
        )
        mlp.run()
    slist.end_undo_batch()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.undo(finished_callback=mlp.quit)
    mlp.run()

    for page_id in (1, 2, 3):
        page = get_page_sync(slist.thread, id=page_id)
        assert page.image_object.mode == "RGB", "undo restored the original"


def test_reduce_colours_skips_transparent(
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
    tmp_path: pathlib.Path,
) -> None:
    """A transparent page is left unchanged while an RGB page is reduced."""
    transparent = tmp_path / "transparent.png"
    Image.new("RGBA", (40, 40), (255, 0, 0, 128)).save(transparent)
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg, str(transparent)])

    for index in (0, 1):
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        slist.reduce_colours(
            colours=4,
            page=slist.data[index][2],
            finished_callback=lambda _response, loop=mlp: loop.quit(),
        )
        mlp.run()

    rgb_page = get_page_sync(slist.thread, id=1)
    alpha_page = get_page_sync(slist.thread, id=2)
    assert rgb_page.image_object.mode == "P"
    assert alpha_page.image_object.mode == "RGBA"


def test_brightness_contrast_palette(
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
) -> None:
    """Brightness / Contrast accepts a reduced palette page."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.reduce_colours(
        colours=4,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.brightness_contrast(
        brightness=65,
        contrast=65,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", "palette converted for editing"


def test_unsharp_bilevel(
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
) -> None:
    """Unsharp Mask accepts a thresholded bilevel page."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.threshold(
        threshold=20,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.unsharp(
        radius=1,
        percent=200,
        threshold=3,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", "bilevel converted for editing"


image_types = [
    ["pnm", "L", 255, 255],
    ["png", "RGBA", (255, 255, 255, 255), 255],
]
xfail_image_types = [
    pytest.param("png", "P", 255, 1.0, marks=pytest.mark.xfail),
]


@pytest.mark.parametrize(
    ("suffix", "mode", "white", "expected_mean"), image_types + xfail_image_types
)
def test_negate(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    tmp_path: pathlib.Path,
    suffix: str,
    mode: str,
    white: object,
    expected_mean: float,
    get_page_sync: Callable[..., object],
) -> None:
    """Test negate."""
    image = str(tmp_path / f"white.{suffix}")
    im = Image.new(mode, [1, 1], color=cast("str", white))
    im.save(image)

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [image])
    set_saved_in_mainloop(slist, 1, saved=True)
    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox":["0","0","783","1057"],"id":"page_1",'
        '"type":"page","depth":0},{"depth":1,"id":"word_1_2","type":"word",'
        '"confidence":"93","text":"ACCOUNT","bbox":["218","84","401","109"]}]',
    )

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    page = get_page_sync(slist.thread, id=1)
    assert min(page.mean) == expected_mean, "mean before"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.negate(
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert max(page.mean) == 0, "mean afterwards"
    assert re.search("ACCOUNT", page.text_layer), "OCR output still there"
    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_unsharp_mask(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
) -> None:
    """Test unsharp mask."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)
    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox":["0","0","783","1057"],"id":"page_1",'
        '"type":"page","depth":0},{"depth":1,"id":"word_1_2","type":"word",'
        '"confidence":"93","text":"ACCOUNT","bbox":["218","84","401","109"]}]',
    )

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    page = get_page_sync(slist.thread, id=1)
    assert page.mean == [
        179.97422360248447,
        65.09254658385093,
        99.69409937888199,
    ], "mean before"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.unsharp(
        radius=1,
        percent=200,
        threshold=3,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.mean != [
        179.97422360248447,
        65.09254658385093,
        99.69409937888199,
    ], "mean after"
    assert re.search("ACCOUNT", page.text_layer), "OCR output still there"
    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_crop(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    temp_gif: object,
    get_page_sync: Callable[..., object],
) -> None:
    """Test brightness contrast."""
    subprocess.run([config.CONVERT_COMMAND, "rose:", temp_gif.name], check=True)

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_gif.name])

    page = get_page_sync(slist.thread, id=1)
    assert page.width == 70, "width before crop"
    assert page.height == 46, "height before crop"

    set_saved_in_mainloop(slist, 1, saved=True)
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
  <div class='ocr_page' title='bbox 0 0 70 46'>
      <span class='ocrx_word' title='bbox 1 1 9 9'>beyond br</span>
      <span class='ocrx_word' title='bbox 5 5 15 15'>on br</span>
      <span class='ocrx_word' title='bbox 11 11 19 19'>inside</span>
      <span class='ocrx_word' title='bbox 15 15 25 25'>on tl</span>
      <span class='ocrx_word' title='bbox 21 21 29 29'>beyond tl</span>
  </div>
 </body>
</html>
"""
    page = get_page_sync(slist.thread, id=1)
    page.import_hocr(hocr)
    set_text_in_mainloop(slist, cast("str", cast("object", 1)), page.text_layer)

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.crop(
        x=10,
        y=10,
        w=10,
        h=10,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    page = get_page_sync(slist.thread, id=1)
    assert page.width == 10, "page width after crop"
    assert page.height == 10, "page height after crop"
    image = page.image_object
    assert image.width == 10, "image width after crop"
    assert image.height == 10, "image height after crop"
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
  <div class='ocr_page' title='bbox 0 0 10 10'>
   <p class='ocr_par' title='bbox 0 0 10 10'>
    <span class='ocr_line' title='bbox 0 0 10 10'>
     <span class='ocrx_word' title='bbox 0 0 5 5'>on br</span>
     <span class='ocrx_word' title='bbox 1 1 9 9'>inside</span>
     <span class='ocrx_word' title='bbox 5 5 10 10'>on tl</span>
    </span>
   </p>
  </div>
 </body>
</html>
"""
    assert page.export_hocr() == hocr, "cropped hocr"
    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_split(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    temp_gif: object,
    get_page_sync: Callable[..., object],
) -> None:
    """Test split."""
    subprocess.run([config.CONVERT_COMMAND, "rose:", temp_gif.name], check=True)

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_gif.name])

    page = get_page_sync(slist.thread, id=1)
    assert page.width == 70, "width before crop"
    assert page.height == 46, "height before crop"

    set_saved_in_mainloop(slist, 1, saved=True)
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
  <div class='ocr_page' title='bbox 0 0 70 46'>
   <span class='ocrx_word' title='bbox 0 0 9 46'>left</span>
   <span class='ocrx_word' title='bbox 10 0 45 46'>middle</span>
   <span class='ocrx_word' title='bbox 46 0 70 46'>right</span>
  </div>
 </body>
</html>
"""
    page.import_hocr(hocr)
    set_text_in_mainloop(slist, cast("str", cast("object", 1)), page.text_layer)

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.split_page(
        direction="v",
        position=35,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    page = get_page_sync(slist.thread, id=1)
    assert page.width == 35, "1st page width after split"
    assert page.height == 46, "1st page height after split"
    assert page.id == 1, "1st page keeps its initial page id after split"
    image = page.image_object
    assert image.width == 35, "1st image width after split"
    assert image.height == 46, "1st image height after split"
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
  <div class='ocr_page' title='bbox 0 0 35 46'>
   <p class='ocr_par' title='bbox 0 0 35 46'>
    <span class='ocr_line' title='bbox 0 0 35 46'>
     <span class='ocrx_word' title='bbox 0 0 9 46'>left</span>
     <span class='ocrx_word' title='bbox 10 0 35 46'>middle</span>
    </span>
   </p>
  </div>
 </body>
</html>
"""
    assert page.export_hocr() == hocr, "split hocr"

    page = get_page_sync(slist.thread, id=slist.data[1][2])
    assert page.width == 35, "2nd page width after split"
    assert page.height == 46, "2nd page height after split"
    assert page.id == slist.data[1][2], "2nd page id after split"
    image = page.image_object
    assert image.width == 35, "2nd image width after split"
    assert image.height == 46, "2nd image height after split"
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
  <div class='ocr_page' title='bbox 0 0 35 46'>
   <p class='ocr_par' title='bbox 0 0 35 46'>
    <span class='ocr_line' title='bbox 0 0 35 46'>
     <span class='ocrx_word' title='bbox 0 0 10 46'>middle</span>
     <span class='ocrx_word' title='bbox 11 0 35 46'>right</span>
    </span>
   </p>
  </div>
 </body>
</html>
"""
    assert page.export_hocr() == hocr, "split hocr"

    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_brightness_contrast(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_saved_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    rose_jpg: str,
    get_page_sync: Callable[..., object],
) -> None:
    """Test brightness contrast."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    set_saved_in_mainloop(slist, 1, saved=True)
    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox":["0","0","783","1057"],"id":"page_1",'
        '"type":"page","depth":0},{"depth":1,"id":"word_1_2","type":"word",'
        '"confidence":"93","text":"ACCOUNT","bbox":["218","84","401","109"]}]',
    )
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    mean = [179.97422360248447, 65.09254658385093, 99.69409937888199]
    page = get_page_sync(slist.thread, id=1)
    assert page.mean == mean, "mean before"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.brightness_contrast(
        brightness=65,
        contrast=65,
        page=slist.data[0][2],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    slist.analyse(
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()
    page = get_page_sync(slist.thread, id=1)
    assert page.mean != mean, "mean after"
    assert re.search("ACCOUNT", page.text_layer), "OCR output still there"
    assert not slist.thread.pages_saved(), "modification removed saved tag"


def test_race_condition_rotate_save(
    rose_pnm: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test that saving a page while it's being rotated doesn't cause an error."""
    slist = Document(db=temp_db.name)

    # Import a page
    import_in_mainloop(slist, [rose_pnm])
    page_id = slist.data[0][2]

    # Queue a rotate operation. This will eventually call replace_page and increment action_id.
    slist.rotate(page=page_id, angle=90)

    # IMMEDIATELY queue a save operation with the same page_id.
    # It will be behind the rotate operation in the DocThread's queue.
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    error_callback = MagicMock()

    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[page_id],
        error_callback=error_callback,
        finished_callback=lambda _x: mlp.quit(),
    )

    # Wait for both to finish
    mlp.run()

    error_callback.assert_not_called()


def test_race_condition_rotate_rotate(
    rose_pnm: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test rotating the same page twice in a row before the first rotate finishes."""
    slist = Document(db=temp_db.name)

    # Import a page
    import_in_mainloop(slist, [rose_pnm])
    page_id = slist.data[0][2]

    # Queue two rotate operations on the same page_id.
    # The first one will replace page_id with a new one.
    # The second one will fail if it uses the old page_id.
    slist.rotate(page=page_id, angle=90)

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    error_callback = MagicMock()

    slist.rotate(
        page=page_id,
        angle=90,
        error_callback=error_callback,
        finished_callback=lambda _x: mlp.quit(),
    )

    # Wait for both to finish
    mlp.run()
    error_callback.assert_not_called()

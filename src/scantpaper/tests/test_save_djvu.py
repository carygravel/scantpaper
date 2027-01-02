"""Test saving a djvu."""

from __future__ import annotations

import codecs
import datetime as dt
import pathlib
import re
import subprocess
import tempfile
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from PIL import Image

from scantpaper import config
from scantpaper.const import IN_PROCESS_WAIT_MS, REAL_TOOL_WAIT_MS
from scantpaper.document import Document
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.tests.environment import requires_tool

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import SimpleNamespace

    from scantpaper.basethread import Response


pytestmark = pytest.mark.integration


@requires_tool("cjb2")
def test_save_djvu1(
    import_in_mainloop: Callable[[object, list[str]], None],
    rose_pnm: str,
    temp_db: object,
    temp_djvu: object,
) -> None:
    """Test saving a djvu."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    assert pathlib.Path(temp_djvu.name).stat().st_size > 0, (
        "DjVu created with expected size"
    )
    assert slist.thread.pages_saved(), "pages tagged as saved"


@requires_tool("cjb2")
def test_save_djvu_text_layer(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    rose_pnm: str,
    temp_db: object,
    temp_djvu: object,
    temp_txt: object,
) -> None:
    """Test saving a djvu with text layer."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
        '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
        '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
        '{"bbox": [1, 14, 77, 48], "type": "word", "text": "The quick brown fox", "depth": 3}]',
    )
    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        options={
            "post_save_hook": "djvutxt %i " + temp_txt.name,
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    with pathlib.Path(temp_txt.name).open(encoding="utf-8") as f:
        capture = f.read()
    assert len(capture) > 0, "ran post-save hook"
    assert re.search(r"The quick brown fox", capture), "DjVu with expected text"


@requires_tool("cjb2")
def test_save_djvu_with_hocr(
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    set_annotations_in_mainloop: Callable[[object, str, object], None],
    rose_pnm: str,
    temp_db: object,
    temp_djvu: object,
    get_page_sync: Callable[..., object],
) -> None:
    """Test saving a djvu with text layer from HOCR."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    hocr = """<!DOCTYPE html
 PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN
 http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
 <head>
  <meta content="ocr_line ocr_page" name="ocr-capabilities"/>
  <meta content="en" name="ocr-langs"/>
  <meta content="Latn" name="ocr-scripts"/>
  <meta content="" name="ocr-microformats"/>
  <title>OCR Output</title>
 </head>
 <body>
  <div class="ocr_page" title="bbox 0 0 70 46>
   <p class="ocr_par">
    <span class="ocr_line" title="bbox 10 10 60 11">The quick — brown fox·</span>
   </p>
  </div>
 </body>
</html>
"""
    page = get_page_sync(slist.thread, id=1)
    page.import_hocr(hocr)
    set_text_in_mainloop(slist, cast("str", cast("object", 1)), page.text_layer)
    page.import_annotations(hocr)
    set_annotations_in_mainloop(slist, cast("str", cast("object", 1)), page.annotations)
    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    capture = subprocess.check_output(["djvutxt", temp_djvu.name], text=True)
    assert re.search(r"The quick — brown fox", capture), "DjVu with expected text"

    capture = subprocess.check_output(
        ["djvused", temp_djvu.name, "-e", "select 1; print-ant"]
    )
    assert re.search(
        r"The quick — brown fox", codecs.escape_decode(capture)[0].decode("utf-8")
    ), "DjVu with expected annotation"


@requires_tool("cjb2")
def test_cancel_save_djvu(
    rose_pnm: str,
    temp_db: object,
    temp_jpg: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_djvu: object,
) -> None:
    """Test cancel saving a DjVu."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
        '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
        '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
        '{"bbox": [1, 14, 77, 48], "type": "word", "text": "The quick brown fox", "depth": 3}]',
    )

    finished_callback = MagicMock()
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    called = False

    def cancelled_callback(_response: object) -> None:
        nonlocal called
        called = True
        mlp.quit()

    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=finished_callback,
    )
    slist.cancel(cancelled_callback)
    mlp.run()
    finished_callback.assert_not_called()

    assert called, "Cancelled callback"

    slist.save_image(
        path=temp_jpg.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    mlp.run()

    img = Image.open(temp_jpg.name)
    assert img.format == "JPEG", (
        "can create a valid JPG after cancelling save PDF process"
    )


@requires_tool("cjb2")
def test_save_djvu_with_error(
    rose_pnm: str,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    read_only_session: SimpleNamespace,
) -> None:
    """Test saving a djvu and triggering an error."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as dirname:
        slist = Document(dir=dirname)
        asserts = 0

        import_in_mainloop(slist, [rose_pnm])

        read_only_session.read_only = True

        def error_callback1(response: Response) -> None:
            """No write access."""
            assert "unable to write to" in (response.status or "")
            nonlocal asserts
            asserts += 1
            mlp.quit()

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        slist.save_djvu(
            path=temp_djvu.name,
            list_of_pages=[slist.data[0][2]],
            error_callback=error_callback1,
        )
        mlp.run()

        def error_callback2(_response: Response) -> None:
            assert True, "save_djvu caught error injected in queue"
            nonlocal asserts
            asserts += 1
            mlp.quit()

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        slist.save_djvu(
            path=temp_djvu.name,
            list_of_pages=[slist.data[0][2]],
            error_callback=error_callback2,
        )
        mlp.run()

        assert asserts == 2, "ran all callbacks"


@requires_tool("cjb2")
def test_save_djvu_with_float_resolution(
    rose_png: str,
    temp_db: object,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_resolution_in_mainloop: Callable[[object, str, float, float], None],
) -> None:
    """Test saving a djvu with resolution as float."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    set_resolution_in_mainloop(slist, cast("str", cast("object", 1)), 299.72, 299.72)

    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    assert pathlib.Path(temp_djvu.name).stat().st_size > 0, (
        "DjVu created with expected size"
    )


@requires_tool("cjb2")
def test_save_djvu_different_resolutions(
    temp_png: object,
    temp_db: object,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test saving a djvu with different resolutions."""
    subprocess.run(
        [config.CONVERT_COMMAND, "rose:", "-density", "100x200", temp_png.name],
        check=True,
    )

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_png.name])

    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    capture = subprocess.check_output(["djvudump", temp_djvu.name], text=True)
    assert re.search(r"DjVu 140x46, v24, 200 dpi, gamma=2.2", capture), (
        "created djvu with expect size and resolution"
    )


@requires_tool("cjb2")
def test_save_djvu_with_metadata(
    rose_pnm: str,
    temp_db: object,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test saving a djvu with metadata."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "metadata title",
    }
    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        options={"set_timestamp": True},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    info = subprocess.check_output(
        ["djvused", temp_djvu.name, "-e", "print-meta"], text=True
    )
    assert re.search(r"metadata title", info) is not None, "metadata title in DjVu"
    assert re.search(r"2016-02-10", info) is not None, "metadata ModDate in DjVu"

    stb = pathlib.Path(temp_djvu.name).stat()
    assert dt.datetime.fromtimestamp(stb.st_mtime, tz=dt.timezone.utc) == dt.datetime(
        2016, 2, 10, 0, 0, 0, tzinfo=dt.timezone.utc
    ), "timestamp"


@requires_tool("cjb2")
def test_save_djvu_non_ascii_layers_and_metadata(
    rose_pnm: str,
    temp_db: object,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
) -> None:
    """Non-ASCII text and metadata survive the DjVu round trip."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
        '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
        '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
        '{"bbox": [1, 14, 77, 48], "type": "word", '
        '"text": "Příliš žluťoučký", "depth": 3}]',
    )
    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "Žluťoučký kůň",
    }
    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    capture = subprocess.check_output(["djvutxt", temp_djvu.name], text=True)
    assert "Příliš žluťoučký" in capture, "non-ASCII text layer in DjVu"

    info = subprocess.check_output(
        ["djvused", "-u", temp_djvu.name, "-e", "print-meta"], text=True
    )
    assert "Žluťoučký kůň" in info, "non-ASCII metadata in DjVu"


@requires_tool("cjb2")
def test_save_djvu_keeps_page_layers_separate(
    rose_pnm: str,
    rose_png: str,
    temp_db: object,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
) -> None:
    """Each page keeps its own text layer in the merged DjVu."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm, rose_png])

    for page_id, word in ((1, "alpha"), (2, "omega")):
        set_text_in_mainloop(
            slist,
            cast("str", cast("object", page_id)),
            '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
            '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
            '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
            '{"bbox": [1, 14, 77, 48], "type": "word", '
            f'"text": "{word}", "depth": 3}}]',
        )

    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2], slist.data[1][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    first = subprocess.check_output(["djvutxt", "-page=1", temp_djvu.name], text=True)
    second = subprocess.check_output(["djvutxt", "-page=2", temp_djvu.name], text=True)
    assert "alpha" in first, "first page keeps its own text"
    assert "omega" not in first, "first page does not inherit a later layer"
    assert "omega" in second, "second page keeps its own text"
    assert "alpha" not in second, "second page does not inherit an earlier layer"


@requires_tool("cjb2")
def test_save_djvu_with_old_metadata(
    rose_pnm: str,
    temp_db: object,
    temp_djvu: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test saving a djvu with old metadata."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    called = False

    def error_callback(_result: object) -> None:
        nonlocal called
        called = True
        mlp.quit()

    metadata = {
        "datetime": dt.datetime(1966, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "metadata title",
    }
    slist.save_djvu(
        path=temp_djvu.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        options={"set_timestamp": True},
        finished_callback=lambda _response: mlp.quit(),
        error_callback=error_callback,
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    assert called, "caught errors setting timestamp"

    info = subprocess.check_output(
        ["djvused", temp_djvu.name, "-e", "print-meta"], text=True
    )
    assert re.search(r"metadata title", info) is not None, "metadata title in DjVu"
    assert re.search(r"1966-02-10", info) is not None, "metadata ModDate in DjVu"

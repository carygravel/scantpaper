"""Test writing multipage PDF with utf8."""

from __future__ import annotations

import datetime as dt
import pathlib
import re
import subprocess
import tempfile
from typing import TYPE_CHECKING, cast

import img2pdf
import pikepdf
import pytest

from scantpaper.const import REAL_TOOL_WAIT_MS
from scantpaper.document import Document
from scantpaper.loop_helpers import safe_mainloop

if TYPE_CHECKING:
    from collections.abc import Callable


pytestmark = pytest.mark.integration


def test_save_multipage_pdf(
    rose_pnm: str,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    temp_pdf: object,
) -> None:
    """Test writing multipage PDF."""
    num = 3  # number of pages
    files = [rose_pnm for i in range(num)]
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, files)

    pages = []
    for i in range(num):
        set_text_in_mainloop(
            slist,
            cast("str", cast("object", 1)),
            '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
            '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
            '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
            '{"bbox": [1, 14, 77, 48], "type": "word", "text": "hello world", "depth": 3}]',
        )
        pages.append(i + 1)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=pages,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    capture = subprocess.check_output(["pdffonts", temp_pdf.name], text=True)
    # The text layer is now rendered, so the OCR text is embedded in a real
    # font. Whether that is the NotoSans font or ocrmypdf's GlyphLessFont
    # fallback depends on the ocrmypdf/qpdf/ghostscript combination, so only
    # require that the layer is actually present and searchable.
    assert re.search(r"NotoSans|GlyphLessFont", capture), (
        "text layer font embedded in multipage PDF"
    )
    text = subprocess.check_output(["pdftotext", temp_pdf.name, "-"], text=True)
    # GlyphLessFont drops spaces (and can merge glyphs), so only require that
    # the OCR'd word content is extractable, not an exact match.
    assert "world" in text, "multipage PDF text layer is searchable"


@pytest.mark.xfail(reason="OCRmyPDF doesn't yet support non-latin characters")
def test_save_multipage_pdf_with_utf8(
    rose_pnm: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_pdf: object,
) -> None:
    """Test writing multipage PDF with utf8."""
    num = 3  # number of pages
    files = [rose_pnm for i in range(num)]
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, files)

    pages = []
    for i in range(num):
        set_text_in_mainloop(
            slist,
            cast("str", cast("object", 1)),
            '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
            '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
            '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
            '{"bbox": [1, 14, 77, 48], "type": "word", "text": '
            '"пени способствовала сохранению", "depth": 3}]',
        )
        pages.append(i + 1)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=pages,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert (
        len(
            re.findall(
                "TrueType",
                subprocess.check_output(["pdffonts", temp_pdf.name], text=True),
            )
        )
        == 1
    ), "font embedded once in multipage PDF"


def test_save_multipage_pdf_as_ps(
    rose_pnm: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing multipage PDF as Postscript."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm, rose_pnm])

    with (
        tempfile.NamedTemporaryFile(suffix=".ps", prefix=" ") as temp_ps,
        tempfile.NamedTemporaryFile(suffix=".ps") as temp_ps2,
    ):
        slist.save_pdf(
            path=temp_pdf.name,
            list_of_pages=[1, 2],
            # metadata and timestamp should be ignored for Postscript output
            metadata={},
            options={
                "ps": temp_ps.name,
                "pstool": "pdf2ps",
                "post_save_hook": f"cp %i {temp_ps2.name}",
                "set_timestamp": True,
            },
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        mlp.run()

        assert pathlib.Path(temp_ps.name).stat().st_size > 194000, (
            "non-empty postscript created"
        )
        assert pathlib.Path(temp_ps2.name).stat().st_size > 194000, "ran post-save hook"


def test_save_multipage_pdf_as_ps2(
    rose_pnm: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing multipage PDF as Postscript."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm, rose_pnm])

    with (
        tempfile.NamedTemporaryFile(suffix=".ps", prefix=" ") as temp_ps,
        tempfile.NamedTemporaryFile(suffix=".ps") as temp_ps2,
    ):
        slist.save_pdf(
            path=temp_pdf.name,
            list_of_pages=[1, 2],
            # metadata and timestamp should be ignored for Postscript output
            metadata={},
            options={
                "ps": temp_ps.name,
                "pstool": "pdftops",
                "post_save_hook": f"cp %i {temp_ps2.name}",
                "set_timestamp": True,
            },
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        mlp.run()

        assert pathlib.Path(temp_ps.name).stat().st_size > 14000, (
            "non-empty postscript created"
        )
        assert pathlib.Path(temp_ps2.name).stat().st_size > 14000, "ran post-save hook"


def test_prepend_pdf(
    rose_pnm: str,
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test prepending a page to a PDF."""
    temp_pdf.write(img2pdf.convert(rose_png))
    temp_pdf.flush()

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[1],
        options={
            "prepend": temp_pdf.name,
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        assert len(pdf.pages) == 2, "PDF prepended"
    assert pathlib.Path(f"{temp_pdf.name}.bak").is_file(), "Backed up original"

    #########################

    clean_up_files([f"{temp_pdf.name}.bak"])


def test_append_pdf(
    rose_pnm: str,
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test appending a page to a PDF."""
    temp_pdf.write(img2pdf.convert(rose_png))
    temp_pdf.flush()

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[1],
        options={
            "append": temp_pdf.name,
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        assert len(pdf.pages) == 2, "PDF appended"
    assert pathlib.Path(f"{temp_pdf.name}.bak").is_file(), "Backed up original"

    #########################

    clean_up_files([f"{temp_pdf.name}.bak"])


def test_prepend_with_space(
    rose_pnm: str,
    rose_png: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test prepending a page to a PDF with a space."""
    with pathlib.Path("te st.pdf").open("wb") as temp_pdf:
        temp_pdf.write(img2pdf.convert(rose_png))
        temp_pdf.flush()

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    slist.save_pdf(
        path="te st.pdf",
        list_of_pages=[1],
        options={
            "prepend": "te st.pdf",
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    with pikepdf.open("te st.pdf") as pdf:
        assert len(pdf.pages) == 2, "PDF prepended"
    assert pathlib.Path("te st.pdf.bak").is_file(), "Backed up original"

    #########################

    clean_up_files(["te st.pdf", "te st.pdf.bak"])


def test_prepend_with_inverted_comma(
    rose_pnm: str,
    rose_png: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test prepending a page to a PDF."""
    with pathlib.Path("te'st.pdf").open("wb") as temp_pdf:
        temp_pdf.write(img2pdf.convert(rose_png))
        temp_pdf.flush()

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    slist.save_pdf(
        path="te'st.pdf",
        list_of_pages=[1],
        options={
            "prepend": "te'st.pdf",
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    with pikepdf.open("te'st.pdf") as pdf:
        assert len(pdf.pages) == 2, "PDF prepended"
    assert pathlib.Path("te'st.pdf.bak").is_file(), "Backed up original"

    #########################

    clean_up_files(["te'st.pdf", "te'st.pdf.bak"])


def test_append_pdf_with_timestamp(
    rose_pnm: str,
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test appending a page to a PDF with a timestamp."""
    temp_pdf.write(img2pdf.convert(rose_png))
    temp_pdf.flush()

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[1],
        metadata={
            "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
            "title": "metadata title",
        },
        options={
            "append": temp_pdf.name,
            "set_timestamp": True,
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        assert len(pdf.pages) == 2, "PDF appended"
    assert pathlib.Path(f"{temp_pdf.name}.bak").is_file(), "Backed up original"
    stb = pathlib.Path(temp_pdf.name).stat()
    assert dt.datetime.fromtimestamp(stb.st_mtime, tz=dt.timezone.utc) == dt.datetime(
        2016, 2, 10, 0, 0, 0, tzinfo=dt.timezone.utc
    ), "timestamp"

    #########################

    clean_up_files([f"{temp_pdf.name}.bak"])

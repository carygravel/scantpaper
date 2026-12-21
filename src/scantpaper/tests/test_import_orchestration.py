"""Synchronous import-orchestration tests using an injected tool boundary."""

from __future__ import annotations

import pathlib
import subprocess
from typing import TYPE_CHECKING

import pytest
from PIL import Image

from scantpaper.basethread import CancelledError, Request, ResponseType
from scantpaper.helpers import Proc
from scantpaper.importthread import Importhread
from scantpaper.tests.tool_mocks import FakeToolBoundary

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from scantpaper.page import Page

_HEADER = (
    "page   num  type   width height color comp bpc  enc interp"
    "  object ID x-ppi y-ppi size ratio\n"
    "--------------------------------------------------------------------------------------------\n"
)
_IMAGE_ROW = (
    "   1     0 image     600   200  gray    1   8  image  no"
    "        20  0    72    72  992B 0.8%\n"
)
_PDF_INFO = """Title:          A title
Author:         An author
Pages:          2
Page size:      595 x 842 pts
"""


class StubImportThread(Importhread):
    """Import worker recording added pages and requests."""

    def __init__(self, tools: FakeToolBoundary) -> None:
        """Create the stub worker with the given boundary."""
        super().__init__(tools)
        self.pages: list[Page] = []
        self.progress: list[object] = []

    def add_page(self, page: Page) -> list[object]:
        """Record an imported page."""
        self.pages.append(page)
        return [len(self.pages), None, str(len(self.pages))]


@pytest.fixture
def make_thread() -> Generator[
    Callable[[FakeToolBoundary], StubImportThread], None, None
]:
    """Build stub import workers and release their GLib resources."""
    created: list[StubImportThread] = []

    def make(tools: FakeToolBoundary) -> StubImportThread:
        thread = StubImportThread(tools)
        created.append(thread)
        return thread

    yield make
    for thread in created:
        thread.release_resources()


def _request(thread: Importhread, name: str, *args: object) -> Request:
    return Request(name, args, thread.responses)


def test_get_file_info_pdf_metadata_and_password(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """PDF verification extracts metadata, page size, and forwards the password."""
    tools = FakeToolBoundary()
    tools.run_results = [Proc(0, "PDF document, version 1.7", "")]
    tools.checked_results = [subprocess.CompletedProcess(["pdfinfo"], 0, _PDF_INFO, "")]
    thread = make_thread(tools)
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF")

    info = thread.do_get_file_info(_request(thread, "get_file_info", str(pdf), "pw"))

    assert tools.run_calls[0][0] == ["file", "-Lb", str(pdf)]
    assert tools.checked_calls[0][0] == [
        "pdfinfo",
        "-isodates",
        "-upw",
        "pw",
        str(pdf),
    ]
    assert info["format"] == "Portable Document Format"
    assert info["pages"] == 2
    assert info["page_size"] == [595.0, 842.0, "pts"]
    assert info["title"] == "A title"
    assert info["author"] == "An author"


def test_get_file_info_encrypted_pdf_is_reported(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """An incorrect PDF password is reported without raising."""
    tools = FakeToolBoundary()
    tools.run_results = [Proc(0, "PDF document", "")]
    tools.checked_results = [
        subprocess.CalledProcessError(
            1, ["pdfinfo"], output="", stderr="Incorrect password"
        )
    ]
    thread = make_thread(tools)
    pdf = tmp_path / "locked.pdf"
    pdf.write_bytes(b"%PDF")

    info = thread.do_get_file_info(_request(thread, "get_file_info", str(pdf), None))

    assert info["format"] == "Portable Document Format"
    assert info["encrypted"] is True


def test_get_file_info_djvu_metadata(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """DjVu verification parses page geometry and metadata."""
    tools = FakeToolBoundary()
    tools.run_results = [
        Proc(0, "DjVu document. 1 page", ""),
        Proc(
            0,
            "DjVu 100x200, v24, 300 dpi\n 1 page\n",
            "",
        ),
        Proc(0, 'Title\t"Scanned"\nAuthor\t"Ada"\n', ""),
    ]
    thread = make_thread(tools)
    djvu = tmp_path / "doc.djvu"
    djvu.write_bytes(b"AT&TFORM")

    info = thread.do_get_file_info(_request(thread, "get_file_info", str(djvu), None))

    assert [call[0][0] for call in tools.run_calls] == [
        "file",
        "djvudump",
        "djvused",
    ]
    assert info["format"] == "DJVU"
    assert info["pages"] == 1
    assert info["width"] == [100]
    assert info["height"] == [200]
    assert info["ppi"] == [300]
    assert info["title"] == "Scanned"
    assert info["author"] == "Ada"


def test_get_file_info_tiff_pages_and_progress(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """TIFF verification counts pages and reports each page's size."""
    tools = FakeToolBoundary()
    tiffinfo = (
        "TIFF Directory at offset 0x1\n"
        "  Image Width: 100 Image Length: 200\n"
        "TIFF Directory at offset 0x2\n"
        "  Image Width: 300 Image Length: 400\n"
    )
    tools.run_results = [
        Proc(0, "TIFF image data, little-endian", ""),
        Proc(0, tiffinfo, ""),
    ]
    thread = make_thread(tools)
    tif = tmp_path / "doc.tif"
    tif.write_bytes(b"II*\0")

    request = _request(thread, "get_file_info", str(tif), None)
    info = thread.do_get_file_info(request)

    assert info["format"] == "Tagged Image File Format"
    assert info["pages"] == 2
    assert info["width"] == [100, 300]
    assert info["height"] == [200, 400]
    messages = []
    Request("test", (), thread.responses).put(None, ResponseType.FINISHED)
    while not thread.responses.empty():
        response = thread.responses.get_nowait()
        if response.type.name == "DATA":
            messages.append(response.info)
    assert "Page 1 is 100x200" in messages
    assert "Page 2 is 300x400" in messages


def test_get_file_info_image_and_sqlite_formats(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """Pillow identifies image files; SQLite signature identifies sessions."""
    image_path = tmp_path / "page.png"
    Image.new("RGB", (12, 34), "white").save(image_path)
    tools = FakeToolBoundary()
    tools.run_results = [
        Proc(0, "PNG image data, 12 x 34", ""),
        Proc(0, "SQLite 3.x database, last consolidated", ""),
    ]
    thread = make_thread(tools)

    image_info = thread.do_get_file_info(
        _request(thread, "get_file_info", str(image_path), None)
    )
    session_path = tmp_path / "session.sdb"
    session_path.write_bytes(b"SQLite")
    session_info = thread.do_get_file_info(
        _request(thread, "get_file_info", str(session_path), None)
    )

    assert image_info["format"] == "PNG"
    assert image_info["width"] == [12]
    assert image_info["height"] == [34]
    assert image_info["pages"] == 1
    assert session_info["format"] == "session file"
    assert session_info["path"] == str(session_path)


def test_import_pdf_sequences_extraction_and_text(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PDF import extracts images, imports text, and adds a page."""
    monkeypatch.chdir(tmp_path)
    tools = FakeToolBoundary()
    calls: list[str | list[str]] = []

    def checked(
        cmd: str | list[str],
        pidfile: object = None,
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        del pidfile, kwargs
        assert isinstance(cmd, list)
        calls.append(cmd)
        if "-list" in cmd:
            return subprocess.CompletedProcess(cmd, 0, _HEADER + _IMAGE_ROW, "")
        assert cmd[0] in {"pdfimages", "pdftotext"}, f"unexpected command: {cmd}"
        if cmd[0] == "pdfimages":
            Image.new("L", (10, 20), 128).save(tmp_path / "x-000.pgm")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        pathlib.Path(cmd[-1]).write_text("<html><body></body></html>", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    tools.checked_side_effect = checked
    thread = make_thread(tools)
    args = {
        "first": 1,
        "last": 1,
        "dir": str(tmp_path),
        "password": None,
        "info": {"path": str(tmp_path / "doc.pdf")},
    }
    request = _request(thread, "import_file", args, None)

    thread._do_import_pdf(request)

    assert [call[0] for call in calls if isinstance(call, list)] == [
        "pdfimages",
        "pdfimages",
        "pdftotext",
    ]
    assert len(thread.pages) == 1
    page = thread.pages[0]
    assert page.resolution == (72.0, 72.0, "PixelsPerInch")
    assert not (tmp_path / "x-000.pgm").exists()


def test_import_pdf_cancellation_stops_before_adding_page(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancel during PDF image extraction stops the import."""
    monkeypatch.chdir(tmp_path)
    tools = FakeToolBoundary()
    thread = make_thread(tools)

    def cancel(
        cmd: str | list[str], *_args: object, **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        assert isinstance(cmd, list)
        if "-list" in cmd:
            thread.cancel = True
            return subprocess.CompletedProcess(cmd, 0, _HEADER + _IMAGE_ROW, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    tools.checked_side_effect = cancel
    args = {
        "first": 1,
        "last": 1,
        "dir": str(tmp_path),
        "password": None,
        "info": {"path": str(tmp_path / "doc.pdf")},
    }

    with pytest.raises(CancelledError):
        thread._do_import_pdf(_request(thread, "import_file", args, None))

    assert thread.pages == []


def test_import_djvu_sequences_extraction_and_layers(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """DjVu import extracts page image, text, and annotations per page."""
    tools = FakeToolBoundary()
    text_layer = '(page 0 0 10 20)\n(line 0 0 10 20)\n(word 0 0 10 20 "hello")\n'

    def checked(
        cmd: str | list[str],
        pidfile: object = None,
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        del pidfile, kwargs
        assert isinstance(cmd, list)
        assert cmd[0] in {"ddjvu", "djvused"}, f"unexpected command: {cmd}"
        if cmd[0] == "ddjvu":
            Image.new("L", (10, 20), 128).save(cmd[-1])
            return subprocess.CompletedProcess(cmd, 0, "", "")
        output = text_layer if "print-txt" in cmd[-1] else ""
        return subprocess.CompletedProcess(cmd, 0, output, "")

    tools.checked_side_effect = checked
    thread = make_thread(tools)
    args = {
        "first": 1,
        "last": 1,
        "dir": str(tmp_path),
        "info": {
            "path": str(tmp_path / "doc.djvu"),
            "ppi": [300],
            "width": [10],
            "height": [20],
        },
    }
    request = _request(thread, "import_file", args, None)

    thread._do_import_djvu(request)

    assert len(thread.pages) == 1
    page = thread.pages[0]
    assert page.resolution == (300, 300, "PixelsPerInch")
    assert page.text_layer is not None
    assert page.annotations is not None


def test_import_file_tiff_pages_uses_boundary(
    make_thread: Callable[[FakeToolBoundary], StubImportThread],
    tmp_path: pathlib.Path,
) -> None:
    """Multi-page TIFF import splits and adds one page per selected page."""
    tools = FakeToolBoundary()

    def checked(
        cmd: str | list[str],
        pidfile: object = None,
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        del pidfile, kwargs
        assert isinstance(cmd, list)
        assert cmd[0] == "tiffcp"
        Image.new("L", (10, 20), 128).save(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, "", "")

    tools.checked_side_effect = checked
    thread = make_thread(tools)
    args = {
        "first": 1,
        "last": 2,
        "dir": str(tmp_path),
        "info": {
            "path": str(tmp_path / "doc.tif"),
            "format": "Tagged Image File Format",
            "width": [10, 20],
            "height": [20, 30],
        },
    }
    request = _request(thread, "import_file", args, None)

    thread.do_import_file(request)

    assert len(thread.pages) == 2
    assert len(tools.checked_calls) == 2

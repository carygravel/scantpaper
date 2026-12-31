"""Synchronous save-orchestration tests using an injected tool boundary."""

from __future__ import annotations

import datetime as dt
import io
import logging
import pathlib
import subprocess
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import pikepdf
import pytest
from PIL import Image

from scantpaper.basethread import CancelledError, Request, ResponseType
from scantpaper.helpers import Proc
from scantpaper.importthread import ToolBoundary
from scantpaper.page import Page
from scantpaper.savethread import (
    SaveThread,
    SaveToolBoundary,
    _append_pdf,
    _encrypt_pdf,
    _post_save_hook,
)
from scantpaper.tests.tool_mocks import FakeSaveToolBoundary, FakeToolBoundary

if TYPE_CHECKING:
    from collections.abc import Generator


def _minimal_pdf_bytes() -> bytes:
    """Return a valid single-page PDF."""
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page(page_size=(100, 100))
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


class StubSaveThread(SaveThread):
    """SaveThread with in-memory pages and recorded saved markers."""

    def __init__(self, tools: FakeSaveToolBoundary) -> None:
        """Create the stub worker with the given tool boundary."""
        super().__init__(tools)
        self.pages: dict[int, Page] = {}
        self.saved: list[tuple[object, ...]] = []

    def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
        """Return a page from the in-memory mapping."""
        page_key = cast("int", kwargs.get("id", page_id))
        return self.pages[page_key]

    def do_set_saved(self, request: Request) -> None:
        """Record a saved marker instead of writing to a session."""
        self.saved.append(request.args)


@pytest.fixture
def save_tools() -> FakeSaveToolBoundary:
    """Return a recording save tool boundary returning a valid PDF."""
    tools = FakeSaveToolBoundary()
    tools.pdf_result = _minimal_pdf_bytes()
    return tools


@pytest.fixture
def save_thread(
    save_tools: FakeSaveToolBoundary,
) -> Generator[StubSaveThread, None, None]:
    """Return a synchronous save worker with one page and cleanup."""
    thread = StubSaveThread(save_tools)
    page = Page(image_object=Image.new("RGB", (8, 8)))
    page.resolution = (300, 300, "PixelsPerInch")
    thread.pages[1] = page
    yield thread
    thread.release_resources()


def _pdf_options(tmp_path: pathlib.Path, **options: object) -> dict[str, object]:
    return {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.pdf"),
        "list_of_pages": [1],
        "metadata": {
            "datetime": dt.datetime(2024, 1, 2, 3, 4, tzinfo=dt.timezone.utc),
            "title": "My Title",
        },
        "options": options,
    }


def test_save_pdf_sequences_phases_and_metadata(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PDF save assembles, embeds text, finalizes metadata, and marks pages."""
    monkeypatch.setattr("scantpaper.savethread._lossless_pdfa_always", lambda: True)
    options = _pdf_options(
        tmp_path,
        post_save_hook="echo %i " + str(tmp_path / "hook.txt"),
        set_timestamp=True,
        compression="jpg",
    )
    request = Request("save_pdf", (options,), save_thread.responses)

    save_thread.do_save_pdf(request)

    assert len(save_tools.pdf_calls) == 1
    assert save_tools.ocr_calls[0][2] == {"pdfa_image_compression": "lossless"}
    assert save_tools.checked_calls[0][0][:2] == ["echo", str(tmp_path / "output.pdf")]
    assert save_thread.saved == [([1], True)]
    progress = []
    Request("test", (), save_thread.responses).put(None, ResponseType.FINISHED)
    while not save_thread.responses.empty():
        response = save_thread.responses.get_nowait()
        if response.type.name == "DATA":
            progress.append(response.info)
    assert 1 / 2 in progress
    assert save_tools.pdf_calls[0][1]["title"] == "My Title"
    assert save_tools.pdf_calls[0][1]["creator"].startswith("scantpaper v")
    with pikepdf.open(tmp_path / "output.pdf") as pdf:
        assert str(pdf.docinfo["/Creator"]).startswith("scantpaper v")


def test_save_pdf_cancelled_after_embed_stops_remaining_phases(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
) -> None:
    """Cancellation after OCR skips JBIG2, finalization, and saved markers."""
    options = _pdf_options(tmp_path, compression="jb2")
    request = Request("save_pdf", (options,), save_thread.responses)

    def cancel() -> None:
        save_thread.cancel = True

    save_tools.ocr_side_effect = cancel

    with pytest.raises(CancelledError):
        save_thread.do_save_pdf(request)

    assert save_tools.jbig2_calls == []
    assert save_thread.saved == []


def test_save_pdf_ocr_fallback_keeps_usable_pdf(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failing OCR embed falls back to the assembled PDF and still completes."""
    options = _pdf_options(tmp_path)

    def fail_ocr() -> None:
        msg = "no text layer"
        raise RuntimeError(msg)

    save_tools.ocr_side_effect = fail_ocr
    request = Request("save_pdf", (options,), save_thread.responses)

    with caplog.at_level(logging.WARNING):
        save_thread.do_save_pdf(request)

    assert "Could not embed text layer" in caplog.text
    assert (tmp_path / "output.pdf").read_bytes().startswith(b"%PDF")
    assert save_thread.saved == [([1], True)]


def test_save_pdf_jbig2_request_runs_boundary(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A JBIG2 request delegates conversion and tolerates a conversion failure."""
    monkeypatch.setattr("scantpaper.savethread.jbig2_available", lambda: True)

    def fail_jbig2() -> None:
        msg = "boom"
        raise RuntimeError(msg)

    save_tools.jbig2_side_effect = fail_jbig2
    options = _pdf_options(tmp_path, compression="jb2")
    request = Request("save_pdf", (options,), save_thread.responses)

    save_thread.do_save_pdf(request)

    assert save_tools.jbig2_calls == [
        (tmp_path / "output.pdf", pathlib.Path(save_tools.ocr_calls[0][0]))
    ]
    assert save_thread.saved == [([1], True)]


def test_save_tiff_and_ps_commands_use_boundary(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
) -> None:
    """TIFF save runs tiffcp and optional tiff2ps through the boundary."""
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.tif"),
        "list_of_pages": [1],
        "options": {
            "compression": "jpeg",
            "quality": 75,
            "ps": str(tmp_path / "out.ps"),
        },
        "pidfile": None,
    }
    request = Request("save_tiff", (options,), save_thread.responses)

    save_thread.do_save_tiff(request)

    assert [call[0][0] for call in save_tools.checked_calls] == ["tiffcp"]
    assert "-c" in save_tools.checked_calls[0][0]
    assert save_tools.run_calls[0][0][0] == "tiff2ps"
    assert save_thread.saved == [([1], True)]


def _write_tiff_output(
    cmd: str | list[str],
    pidfile: object = None,
    **_kwargs: object,
) -> subprocess.CompletedProcess[str]:
    """Simulate tiffcp writing the destination file."""
    del pidfile
    assert isinstance(cmd, list)
    if cmd[0] == "tiffcp":
        pathlib.Path(cmd[-1]).write_bytes(b"II*\x00")
    return subprocess.CompletedProcess(cmd, 0, "", "")


def test_save_tiff_without_hook_command_skips_hook(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
) -> None:
    """A TIFF with the hook enabled but no command saves without a hook."""
    output = tmp_path / "output.tif"
    save_tools.checked_side_effect = _write_tiff_output
    options = {
        "dir": str(tmp_path),
        "path": str(output),
        "list_of_pages": [1],
        "options": {
            "compression": "jpeg",
            "quality": 75,
            "post_save_hook": None,
        },
        "pidfile": None,
    }
    request = Request("save_tiff", (options,), save_thread.responses)

    save_thread.do_save_tiff(request)

    assert output.is_file()
    assert [call[0][0] for call in save_tools.checked_calls] == ["tiffcp"]
    assert save_thread.saved == [([1], True)]


def test_save_tiff_runs_stored_hook_command(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
) -> None:
    """A TIFF with the hook enabled runs the stored command with the path."""
    output = tmp_path / "output.tif"
    save_tools.checked_side_effect = _write_tiff_output
    options = {
        "dir": str(tmp_path),
        "path": str(output),
        "list_of_pages": [1],
        "options": {
            "compression": "jpeg",
            "quality": 75,
            "post_save_hook": "echo %i",
        },
        "pidfile": None,
    }
    request = Request("save_tiff", (options,), save_thread.responses)

    save_thread.do_save_tiff(request)

    assert output.is_file()
    assert save_tools.checked_calls[-1][0] == ["echo", str(output)]
    assert save_thread.saved == [([1], True)]


def test_save_djvu_merges_and_embeds_layers_with_boundary(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
) -> None:
    """DjVu save merges page files and embeds text, annotations, and metadata."""
    page = save_thread.pages[1]
    page.text_layer = '[{"type": "page"}]'
    page.annotations = '[{"type": "page"}]'
    dyn_page = page
    dyn_page.export_djvu_txt = lambda: "(page)"
    dyn_page.export_djvu_ann = lambda: "(maparea)"
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.djvu"),
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(dt.timezone.utc), "title": "T"},
        "options": {},
        "pidfile": None,
    }
    request = Request("save_djvu", (options,), save_thread.responses)

    save_thread.do_save_djvu(request)

    assert save_tools.run_calls[0][0][0] == "djvm"
    assert [call[1] for call in save_tools.djvu_calls] == [
        "select 1; set-txt",
        "select 1; set-ant",
        "set-meta",
    ]
    assert save_thread.saved == [([1], True)]


def test_save_image_text_and_hocr_use_boundary_hook(
    save_thread: StubSaveThread,
    save_tools: FakeSaveToolBoundary,
    tmp_path: pathlib.Path,
) -> None:
    """Image, text, and hOCR saves are synchronous and run post-save hooks."""
    page = save_thread.pages[1]
    dyn_page = page
    dyn_page.export_text = lambda: "hello"
    dyn_page.export_hocr = lambda: "<html><body><p>hello</p></body></html>"

    image_options = {
        "path": str(tmp_path / "page.png"),
        "list_of_pages": [1],
        "options": {"post_save_hook": "echo %i"},
    }
    save_thread.do_save_image(
        Request("save_image", (image_options,), save_thread.responses)
    )
    text_options = {
        "path": str(tmp_path / "page.txt"),
        "list_of_pages": [1],
        "options": {"post_save_hook": "echo %i"},
    }
    save_thread.do_save_text(
        Request("save_text", (text_options,), save_thread.responses)
    )
    hocr_options = {
        "path": str(tmp_path / "page.hocr"),
        "list_of_pages": [1],
        "options": {"post_save_hook": "echo %i"},
    }
    save_thread.do_save_hocr(
        Request("save_hocr", (hocr_options,), save_thread.responses)
    )

    assert (tmp_path / "page.png").is_file()
    assert (tmp_path / "page.txt").read_text(encoding="utf-8") == "hello"
    assert "hello" in (tmp_path / "page.hocr").read_text(encoding="utf-8")
    assert [call[0][1] for call in save_tools.checked_calls] == [
        str(tmp_path / "page.png"),
        str(tmp_path / "page.txt"),
        str(tmp_path / "page.hocr"),
    ]


def test_standalone_save_helpers_use_boundary() -> None:
    """Append, hook, and encryption helpers invoke the injected boundary."""
    tools = FakeSaveToolBoundary()
    request = Request("save", (), None)
    options = {
        "path": "/tmp/out.pdf",
        "options": {"post_save_hook": "echo %i"},
    }

    _post_save_hook(
        "/tmp/file.pdf",
        cast("dict[str, object] | None", cast("object", options["options"])),
        tools=tools,
    )
    assert tools.checked_calls[0][0] == ["echo", "/tmp/file.pdf"]

    with patch("scantpaper.savethread.pathlib.Path.rename"):
        status = _append_pdf(
            "/tmp/out.pdf",
            {"options": {"prepend": "/tmp/existing.pdf"}, "pidfile": None},
            request,
            tools=tools,
        )
    assert status == 0
    assert tools.run_calls[0][0][0] == "pdfunite"

    status = _encrypt_pdf(
        "/tmp/out.pdf",
        {
            "path": "/tmp/encrypted.pdf",
            "options": {"user-password": "secret"},
        },
        request,
        tools=tools,
    )
    assert status == 0
    assert tools.checked_calls[-1][0][0] == "qpdf"


def test_default_tool_boundaries_delegate_to_helpers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """The production boundaries wrap command, conversion, and OCR hooks."""
    calls: list[tuple[str, object]] = []

    def fake_exec(cmd: list[str], pidfile: object = None) -> Proc:
        calls.append(("exec", (cmd, pidfile)))
        return Proc(0, "out", "err")

    def fake_run(
        cmd: str | list[str], pidfile: object = None, **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        calls.append(("run", (cmd, pidfile, kwargs)))
        return subprocess.CompletedProcess(cmd, 0, "out", "err")

    monkeypatch.setattr("scantpaper.importthread.exec_command", fake_exec)
    monkeypatch.setattr("scantpaper.importthread.exec_command_run", fake_run)
    monkeypatch.setattr("scantpaper.savethread.exec_command", fake_exec)
    monkeypatch.setattr("scantpaper.savethread.exec_command_run", fake_run)

    import_boundary = ToolBoundary()
    assert import_boundary.run(["file", "x"]).stdout == "out"
    assert import_boundary.run_checked(["pdfinfo", "x"], check=True).returncode == 0

    save_boundary = SaveToolBoundary()
    assert save_boundary.run(["djvm", "x"]).returncode == 0
    assert save_boundary.run_checked(["tiffcp", "x"], check=True).returncode == 0
    assert [name for name, _ in calls] == ["exec", "run", "exec", "run"]

    converted = SaveToolBoundary()
    monkeypatch.setattr(
        "scantpaper.savethread.img2pdf.convert",
        lambda filenames, **metadata: (
            b"pdf" + str(len(filenames) + len(metadata)).encode()
        ),
    )
    assert converted.convert_pdf(["a"], title="T") == b"pdf2"

    monkeypatch.setattr(
        "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf",
        lambda outdir, filename, **kwargs: calls.append(
            ("ocr", (outdir, filename, kwargs))
        ),
    )
    converted.embed_text_layer(
        tmp_path,
        tmp_path / "out.pdf",
        call_kwargs={"pdfa_image_compression": "lossless"},
    )
    assert calls[-1][0] == "ocr"
    ocr_call = cast("tuple[object, object, dict[str, object]]", calls[-1][1])
    assert ocr_call[2]["plugins"] == ["scantpaper.savethread"]

    monkeypatch.setattr(
        "scantpaper.savethread.djvu.embed_payload",
        lambda *args, **_kwargs: subprocess.CompletedProcess(args, 0, "", ""),
    )
    result = converted.embed_djvu_payload(
        "out.djvu", "set-txt", "payload", dirname=str(tmp_path), pidfile=None
    )
    assert result.returncode == 0

    jbig2_calls: list[tuple[pathlib.Path, pathlib.Path]] = []
    monkeypatch.setattr(
        "scantpaper.savethread._convert_bilevel_images_to_jbig2",
        lambda path, root: jbig2_calls.append((path, root)),
    )
    converted.convert_bilevel_to_jbig2(tmp_path / "a.pdf", tmp_path)
    assert jbig2_calls == [(tmp_path / "a.pdf", tmp_path)]


def test_fake_boundaries_exercise_configured_results(tmp_path: pathlib.Path) -> None:
    """The test fakes cover their configured-result and side-effect paths."""
    boundary = FakeToolBoundary()
    boundary.run_results = [Proc(1, "bad", "err"), RuntimeError("run failed")]
    assert boundary.run(["x"]).returncode == 1
    with pytest.raises(RuntimeError, match="run failed"):
        boundary.run(["x"])
    boundary.run_side_effect = lambda cmd, pidfile: Proc(2, cmd[0], str(pidfile))
    assert boundary.run(["y"]).returncode == 2
    boundary.run_side_effect = None

    boundary.checked_results = [
        subprocess.CompletedProcess(["x"], 1, "o", "e"),
        RuntimeError("checked failed"),
    ]
    assert boundary.run_checked(["x"]).returncode == 1
    with pytest.raises(RuntimeError, match="checked failed"):
        boundary.run_checked(["x"])
    boundary.checked_side_effect = lambda cmd, pidfile, **kwargs: (
        subprocess.CompletedProcess(cmd, 3, str(pidfile), str(sorted(kwargs)))
    )
    assert boundary.run_checked(["y"], check=False).returncode == 3
    boundary.checked_side_effect = None
    assert boundary.run(["z"]).returncode == 0
    assert boundary.run_checked(["z"]).returncode == 0

    save = FakeSaveToolBoundary()
    save.pdf_side_effect = lambda filenames, **metadata: (
        str(len(filenames)) + str(len(metadata))
    ).encode()
    assert save.convert_pdf(["a"], title="T") == b"11"
    save.pdf_side_effect = None
    assert save.convert_pdf(["a"]) == b"pdf_data"
    save.ocr_side_effect = lambda: None
    (tmp_path / "origin.pdf").write_bytes(b"origin")
    save.embed_text_layer(tmp_path, tmp_path / "out.pdf", call_kwargs={})
    assert (tmp_path / "out.pdf").read_bytes() == b"origin"
    assert save.djvu_result.returncode == 0
    assert (
        save.embed_djvu_payload("out.djvu", "set-txt", "p", dirname=None).returncode
        == 0
    )
    save.convert_bilevel_to_jbig2(pathlib.Path("/tmp/a"), pathlib.Path("/tmp"))
    save.jbig2_side_effect = lambda: None
    save.convert_bilevel_to_jbig2(pathlib.Path("/tmp/a"), pathlib.Path("/tmp"))

    import_boundary = FakeToolBoundary()
    assert import_boundary.run(["x"]).returncode == 0
    assert import_boundary.run_checked(["x"]).returncode == 0

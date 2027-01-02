"""Tests for savethread.py."""

from __future__ import annotations

import datetime as dt
import io
import json
import locale
import logging
import os
import pathlib
import queue
import re
import subprocess
import tempfile
import threading
import warnings
import weakref
import zlib
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import ANY, MagicMock, mock_open, patch

import img2pdf
import ocrmypdf.api
import pikepdf
import pytest
from PIL import Image, ImageDraw
from typing_extensions import override

from scantpaper import config
from scantpaper.basethread import Request, Response
from scantpaper.bboxtree import Bboxtree
from scantpaper.conftest import load_font_from
from scantpaper.const import IN_PROCESS_WAIT_MS, POINTS_PER_INCH, REAL_TOOL_WAIT_MS
from scantpaper.dependencies import (
    _ghostscript_rewrites_bilevel_to_flate,
    ghostscript_version,
    jbig2_available,
)
from scantpaper.docthread import DocThread
from scantpaper.document import Document
from scantpaper.i18n import _
from scantpaper.importthread import CancelledError
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.page import PDF_CODEC_PALETTE, Page
from scantpaper.savethread import (
    _2GIB,
    _JBIG2_OPTIONS,
    SaveThread,
    SaveThreadProgressBar,
    _add_annotations_to_pdf,
    _append_pdf,
    _bbox2markup,
    _convert_bilevel_images_to_jbig2,
    _current_request_for_progress,
    _encrypt_pdf,
    _estimate_page_pdf_size,
    _fix_pdf_metadata,
    _group4_filter_and_parms,
    _is_unconverted_bilevel_image,
    _jbig2_requested,
    _load_fpdf,
    _lossless_pdfa_always,
    _page_xobjects,
    _parse_ocrmypdf_version,
    _pdfa_image_compression,
    _post_save_hook,
    _restore_bilevel_g4,
    _restore_inline_bilevel_g4,
    _set_timestamp,
    _without_ligature_shaping,
    get_progressbar_class,
    page_images,
    prepare_output_metadata,
)
from scantpaper.tests.environment import (
    DE_LOCALE,
    requires_jbig2,
    requires_locale,
    requires_pillow_feature,
    requires_tool,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo


class MockSaveThread(SaveThread):
    """Mock subclass of SaveThread for testing."""

    def __init__(self) -> None:
        """Initialise MockSaveThread."""
        super().__init__()
        self.responses = MagicMock()
        self.paper_sizes = {}
        self.cancel = False
        self._write_tid = None
        self.progress = 0
        self.message = ""
        self.mock_pages = {}

    def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
        """Mock get_page."""
        del page_id
        return cast("Page", (self.mock_pages[kwargs.get("id")]))

    def do_set_saved(self, request: Request) -> None:
        """Mock do_set_saved."""

    def replace_page(self, _page: Page, _initial_page_id: int) -> list[object]:
        """Mock replace_page."""
        return [1, None, "uuid"]


@pytest.fixture
def mock_thread_instance() -> MockSaveThread:
    """Fixture for MockSaveThread."""
    return MockSaveThread()


@pytest.fixture
def mock_page_instance() -> MagicMock:
    """Fixture for mocked Page."""
    page = MagicMock(spec=Page)
    page.id = 1
    page.uuid = "uuid1"
    page.resolution = (300, 300, "PixelsPerInch")
    page.get_resolution.return_value = (300, 300, "PixelsPerInch")
    page.text_layer = None
    page.annotations = None
    page.write_image_for_pdf = MagicMock()
    page.write_image_for_djvu = MagicMock()
    page.write_image_for_tiff = MagicMock()
    page.export_text.return_value = "Page Text"
    page.export_hocr.return_value = (
        "<html><body><div class='ocr_page'>HOCR</div></body></html>"
    )
    page.image_object = MagicMock()
    page.image_object.mode = "1"
    page.image_object.width = 10
    page.image_object.height = 10
    return page


def test_save_pdf(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory") as mock_tempdir,
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch(
            "scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"
        ) as mock_img2pdf,
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch(
            "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"
        ) as mock_hocr_to_ocr_pdf,
        patch("scantpaper.savethread._fix_pdf_metadata") as mock_fix_metadata,
        patch("scantpaper.savethread._restore_bilevel_g4") as mock_restore,
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook") as mock_post_save_hook,
        patch("scantpaper.savethread.pathlib.Path") as mock_path,
    ):
        mock_tempdir.return_value.__enter__.return_value = "/tmp/tempdir"
        mock_path.return_value.__truediv__.return_value = "/tmp/tempdir/file"

        mock_thread_instance.do_save_pdf(request)

        assert mock_img2pdf.called
        assert mock_hocr_to_ocr_pdf.called
        assert mock_page_instance.write_image_for_pdf.called
        assert mock_post_save_hook.called
        mock_fix_metadata.assert_called_once_with("/tmp/output.pdf", remove_title=True)
        mock_restore.assert_called_once()
        assert mock_restore.call_args.args[0] == "/tmp/output.pdf"


def test_save_pdf_with_hocr(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf method with HOCR."""
    mock_page_instance.text_layer = "some text layer data"
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch(
            "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"
        ) as mock_hocr_to_ocr_pdf,
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path"),
    ):
        mock_thread_instance.do_save_pdf(request)

        # Verify HOCR was exported/written
        assert mock_page_instance.export_hocr.called
        mock_hocr_to_ocr_pdf.assert_called()


def test_save_pdf_cancelled_during_text_embed_raises(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A cancel landing during the OCR embed stops the PDF save.

    The save must stop at the phase boundary after the text-layer embed
    instead of completing and reporting the export as finished.
    """
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    def cancel_during_embed(*_args: object, **_kwargs: object) -> bool:
        """Simulate a cancel landing while the text layer is embedded."""
        mock_thread_instance.cancel = True
        return True

    with (
        patch.object(mock_thread_instance, "_assemble_pdf", return_value=[]),
        patch.object(
            mock_thread_instance,
            "_embed_text_layer",
            side_effect=cancel_during_embed,
        ) as mock_embed,
        patch.object(mock_thread_instance, "_maybe_convert_to_jbig2") as mock_jbig2,
        patch.object(mock_thread_instance, "_finalize_pdf") as mock_finalize,
        patch.object(mock_thread_instance, "do_set_saved") as mock_set_saved,
        pytest.raises(CancelledError),
    ):
        mock_thread_instance.do_save_pdf(request)

    assert mock_embed.call_args.kwargs["has_lossless"] is False
    mock_jbig2.assert_not_called()
    mock_finalize.assert_not_called()
    mock_set_saved.assert_not_called()


def test_save_pdf_cancelled_during_finalize_raises(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A cancel landing during finalization stops the PDF save."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    def cancel_during_finalize(*_args: object, **_kwargs: object) -> None:
        """Simulate a cancel landing while the PDF is finalized."""
        mock_thread_instance.cancel = True

    with (
        patch.object(mock_thread_instance, "_assemble_pdf", return_value=[]),
        patch.object(mock_thread_instance, "_embed_text_layer", return_value=True),
        patch.object(mock_thread_instance, "_maybe_convert_to_jbig2"),
        patch.object(
            mock_thread_instance, "_finalize_pdf", side_effect=cancel_during_finalize
        ),
        patch.object(mock_thread_instance, "do_set_saved") as mock_set_saved,
        pytest.raises(CancelledError),
    ):
        mock_thread_instance.do_save_pdf(request)

    mock_set_saved.assert_not_called()


def test_save_pdf_with_title_keeps_title(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf brands metadata but does not strip a provided title."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {
            "datetime": dt.datetime.now(_LOCAL_TZ),
            "title": "My Title",
        },
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread._fix_pdf_metadata") as mock_fix_metadata,
    ):
        mock_thread_instance.do_save_pdf(request)

        mock_fix_metadata.assert_called_once_with("/tmp/output.pdf", remove_title=False)


def test_save_pdf_hocr_error_fallback(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test ocrmypdf failure falls back to saving without text layer."""
    mock_page_instance.text_layer = "some text layer data"
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    class _EmptyError(Exception):
        """exception with empty str() like ocrmypdf errors."""

        @override
        def __str__(self) -> str:
            return ""

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch(
            "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf",
            side_effect=_EmptyError(),
        ),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._fix_pdf_metadata") as mock_fix_metadata,
        patch("scantpaper.savethread._append_pdf") as mock_append,
        patch("scantpaper.savethread._post_save_hook") as mock_post_save,
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread.shutil.copyfile") as mock_copyfile,
        patch("scantpaper.savethread.logger.warning") as mock_warning,
    ):
        mock_thread_instance.do_save_pdf(request)

        # Should fall back to copying origin.pdf without error
        mock_copyfile.assert_called_once()
        mock_warning.assert_called_once()
        assert "_EmptyError" in mock_warning.call_args[0][1]

        # Subsequent pikepdf operations must be skipped on fallback
        mock_fix_metadata.assert_not_called()
        mock_append.assert_not_called()
        mock_post_save.assert_called_once()


def test_save_pdf_metadata_fixup_failure_is_non_fatal(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test a metadata fixup failure warns but does not fail the save."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch(
            "scantpaper.savethread._fix_pdf_metadata",
            side_effect=RuntimeError("no branding"),
        ),
        patch("scantpaper.savethread._post_save_hook") as mock_post_save,
        patch("scantpaper.savethread._restore_bilevel_g4"),
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread.logger.warning") as mock_warning,
    ):
        mock_thread_instance.do_save_pdf(request)

        mock_warning.assert_called_once()
        assert "Could not fix PDF metadata" in str(mock_warning.call_args)
        mock_post_save.assert_called_once()


@pytest.mark.parametrize("estimated_size", [_2GIB, _2GIB + 1])
def test_save_pdf_rejects_oversized_output(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    estimated_size: int,
) -> None:
    """Test save_pdf rejects output at or above 2 GiB with RuntimeError."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory") as mock_tempdir,
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path") as mock_path,
        patch(
            "scantpaper.savethread._estimate_page_pdf_size",
            return_value=estimated_size,
        ),
    ):
        mock_tempdir.return_value.__enter__.return_value = "/tmp/tempdir"

        with pytest.raises(RuntimeError) as excinfo:
            mock_thread_instance.do_save_pdf(request)

        assert str(excinfo.value) == (
            "The estimated PDF size (2.0 GiB) exceeds 2 GiB. Please save fewer pages."
        )
        # Temp files must be cleaned up before the error is raised
        assert mock_path.return_value.unlink.called


def test_save_djvu(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """Test save_djvu method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], 0, "", "")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.do_save_djvu(request)

        assert mock_page_instance.write_image_for_djvu.called
        # Check djvm call
        args, _ = mock_exec.call_args
        assert args[0][0] == "djvm"

        # Check metadata call
        assert embed.call_args.args[0] == "/tmp/output.djvu"
        assert embed.call_args.args[1] == "set-meta"
        assert embed.call_args.kwargs["pidfile"] == "pidfile"


def test_save_djvu_failure(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """Test save_djvu method with merging failure."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], 0, "", "")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 1

        mock_thread_instance.do_save_djvu(request)

        assert mock_thread_instance.responses.put.called
        # Verify the error message was sent
        args, _ = mock_thread_instance.responses.put.call_args
        assert args[0].type.name == "ERROR"


def test_save_djvu_embeds_page_layers(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """Text and annotation layers are embedded into the page DjVu."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_page_instance.text_layer = '[{"type": "page"}]'
    mock_page_instance.annotations = '[{"type": "page"}]'
    mock_page_instance.export_djvu_txt.return_value = "(page 0 0 1 1)"
    mock_page_instance.export_djvu_ann.return_value = "(maparea)"
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], 0, "", "")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.do_save_djvu(request)

    assert [call.args[1] for call in embed.call_args_list] == [
        "select 1; set-txt",
        "select 1; set-ant",
    ]
    assert [call.args[2] for call in embed.call_args_list] == [
        "(page 0 0 1 1)",
        "(maparea)",
    ]
    for call in embed.call_args_list:
        assert call.args[0] == "/tmp/temp.djvu"
        assert call.kwargs == {"dirname": "/tmp", "pidfile": "pidfile"}


def test_save_djvu_without_layers_does_not_embed(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """A page without layers embeds nothing."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.do_save_djvu(request)

    assert not embed.called


def test_save_djvu_skips_unparseable_layer(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A stored layer that is not valid JSON is skipped with a warning."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_page_instance.text_layer = "not json"
    mock_page_instance.export_djvu_txt.side_effect = json.decoder.JSONDecodeError(
        "Expecting value", "not json", 0
    )
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        caplog.at_level(logging.WARNING),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.do_save_djvu(request)

    assert "Skipping the text layer" in caplog.text
    assert not embed.called


def test_save_djvu_skips_layer_with_empty_export(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """A stored layer whose export yields no data is skipped."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_page_instance.text_layer = "[]"
    mock_page_instance.annotations = "[]"
    mock_page_instance.export_djvu_txt.return_value = None
    mock_page_instance.export_djvu_ann.return_value = ""
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.do_save_djvu(request)

    assert not embed.called


def test_save_djvu_layer_failure_reports_error(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """A failed layer embedding reports an error and never finishes."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_page_instance.text_layer = '[{"type": "page"}]'
    mock_page_instance.export_djvu_txt.return_value = "(page 0 0 1 1)"
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], 1, "", "djvused exploded")
    pidfile = io.StringIO()
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "options": {},
        "pidfile": pidfile,
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.handler_wrapper(request, mock_thread_instance.do_save_djvu)

    responses = [
        call.args[0] for call in mock_thread_instance.responses.put.call_args_list
    ]
    types = [response.type.name for response in responses]
    assert "ERROR" in types
    assert "FINISHED" not in types
    error = next(response for response in responses if response.type.name == "ERROR")
    assert "text layer" in (error.status or "")
    assert "djvused exploded" in (error.status or "")


def test_save_djvu_layer_embedding_reports_cancelled(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """A layer embedding killed by a cancel reports CANCELLED, not ERROR."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.cancel = True
    mock_page_instance.text_layer = '[{"type": "page"}]'
    mock_page_instance.export_djvu_txt.return_value = "(page 0 0 1 1)"
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], -9, "", "")
    pidfile = io.StringIO()
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "options": {},
        "pidfile": pidfile,
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.handler_wrapper(request, mock_thread_instance.do_save_djvu)

    types = [
        call.args[0].type.name
        for call in mock_thread_instance.responses.put.call_args_list
    ]
    assert "CANCELLED" in types
    assert "ERROR" not in types
    assert "FINISHED" not in types


def test_save_tiff(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_tiff method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.tif",
        "list_of_pages": [1],
        "options": {"compression": "jpeg", "quality": 75},
        "pidfile": "pidfile",
    }
    request = Request("save_tiff", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.tif"

        mock_thread_instance.do_save_tiff(request)

        assert mock_page_instance.write_image_for_tiff.called
        assert mock_run.called
        assert "tiffcp" in mock_run.call_args[0][0]
        assert "-c" in mock_run.call_args[0][0]
        assert "jpeg:75" in mock_run.call_args[0][0]


def test_save_tiff_ps(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_tiff method to PS."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.tif",
        "list_of_pages": [1],
        "options": {"ps": "/tmp/output.ps"},
        "pidfile": "pidfile",
    }
    request = Request("save_tiff", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.exec_command_run"),
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_exec.return_value.returncode = 0
        mock_exec.return_value.stderr = ""

        mock_thread_instance.do_save_tiff(request)

        assert mock_exec.called
        assert "tiff2ps" in mock_exec.call_args[0][0]


def test_save_tiff_ps_failure(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_tiff method to PS with failure."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.tif",
        "list_of_pages": [1],
        "options": {"ps": "/tmp/output.ps"},
        "pidfile": "pidfile",
    }
    request = Request("save_tiff", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.exec_command_run"),
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_exec.return_value.returncode = 1
        mock_exec.return_value.stderr = "Error converting"

        mock_thread_instance.do_save_tiff(request)

        assert mock_exec.called
        assert mock_thread_instance.responses.put.called
        args, _ = mock_thread_instance.responses.put.call_args
        assert args[0].type.name == "ERROR"


def test_save_image(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_image method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.png",
        "list_of_pages": [1],
        "options": {},
    }
    request = Request("save_image", (options,), mock_thread_instance.responses)

    with patch("scantpaper.savethread._post_save_hook") as mock_hook:
        mock_thread_instance.do_save_image(request)
        assert mock_page_instance.image_object.save.called
        mock_hook.assert_called_with(
            "/tmp/output.png", {}, pidfile=None, tools=mock_thread_instance.tools
        )


def test_save_image_multiple(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_image method with multiple pages."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.mock_pages[2] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output-%d.png",
        "list_of_pages": [1, 2],
        "options": {},
    }
    request = Request("save_image", (options,), mock_thread_instance.responses)

    with patch("scantpaper.savethread._post_save_hook") as mock_hook:
        mock_thread_instance.do_save_image(request)
        assert mock_page_instance.image_object.save.call_count == 2
        mock_hook.assert_any_call(
            "/tmp/output-1.png", {}, pidfile=None, tools=mock_thread_instance.tools
        )
        mock_hook.assert_any_call(
            "/tmp/output-2.png", {}, pidfile=None, tools=mock_thread_instance.tools
        )


def test_save_text(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_text method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {"path": "/tmp/output.txt", "list_of_pages": [1]}
    request = Request("save_text", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.pathlib.Path.open", mock_open()) as mock_file,
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_thread_instance.do_save_text(request)

        assert mock_page_instance.export_text.called
        mock_file().write.assert_called_with("Page Text")


def test_save_hocr(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_hocr method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {"path": "/tmp/output.hocr", "list_of_pages": [1], "options": {}}
    request = Request("save_hocr", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.pathlib.Path.open", mock_open()) as mock_file,
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_thread_instance.do_save_hocr(request)

        assert mock_page_instance.export_hocr.called
        mock_file().write.assert_called()


def test_user_defined(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test user_defined method."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "page": 1,
        "dir": "/tmp",
        "command": "echo %i %o %r",
        "uuid": "uuid",
        "page_uuid": "page_uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.Image.open"),
        patch("scantpaper.savethread.Page"),
    ):
        # Mock the context manager return values directly
        mock_infile = MagicMock()
        mock_infile.name = "infile"
        mock_outfile = MagicMock()
        mock_outfile.name = "outfile"

        mock_temp.return_value.__enter__.side_effect = [
            mock_infile,
            mock_outfile,
        ]

        mock_run.return_value.stdout = "stdout"
        mock_run.return_value.stderr = ""

        mock_thread_instance.do_user_defined(request)

        assert mock_page_instance.image_object.save.called
        assert mock_run.called
        assert mock_run.call_args.kwargs["check"] is True
        assert mock_run.call_args.kwargs["capture_output"] is True
        assert mock_run.call_args.kwargs["text"] is True
        assert mock_thread_instance.responses.put.called


def test_user_defined_copy_failure(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test user_defined method with copy failure."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "page": 1,
        "dir": "/tmp",
        "command": "echo %i",  # No %o here
        "uuid": "uuid",
        "page_uuid": "page_uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.shutil.copy2", return_value=None) as mock_copy,
    ):
        mock_infile = MagicMock()
        mock_infile.name = "infile"
        mock_outfile = MagicMock()
        mock_outfile.name = "outfile"

        mock_temp.return_value.__enter__.side_effect = [
            mock_infile,
            mock_outfile,
        ]

        mock_thread_instance.do_user_defined(request)

        assert mock_copy.called
        assert mock_thread_instance.responses.put.called
        args, _ = mock_thread_instance.responses.put.call_args
        assert args[0].type.name == "ERROR"


def test_user_defined_exception(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test user_defined method with PermissionError."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "page": 1,
        "dir": "/tmp",
        "command": "echo %i %o",
        "uuid": "uuid",
        "page_uuid": "page_uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with patch(
        "scantpaper.savethread.tempfile.NamedTemporaryFile",
        side_effect=PermissionError("Permission denied"),
    ):
        mock_thread_instance.do_user_defined(request)

        assert mock_thread_instance.responses.put.called
        args, _ = mock_thread_instance.responses.put.call_args
        assert args[0].type.name == "ERROR"
        assert "Permission denied" in args[0].info


def test_user_defined_batch_rejects_per_page(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Batch mode refuses a tool using %o or %r."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "pages": [1],
        "dir": "/tmp",
        "command": "convert %i %o",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with patch("scantpaper.savethread.exec_command_run") as mock_run:
        mock_thread_instance.do_user_defined(request)

        assert not mock_run.called
        assert mock_thread_instance.responses.put.called
        args, _ = mock_thread_instance.responses.put.call_args
        assert args[0].type.name == "ERROR"
        assert "Batch" in args[0].info


def test_user_defined_batch_runs_once(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Batch runs the command once and replaces every changed page."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.mock_pages[2] = mock_page_instance
    options = {
        "pages": [1, 2],
        "dir": "/tmp",
        "command": "echo %i",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.mkstemp") as mock_mkstemp,
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.os.close"),
        patch("scantpaper.savethread.Image.open"),
        patch("scantpaper.savethread.Page"),
        patch.object(
            mock_thread_instance, "replace_page", return_value=[1, None, "uuid"]
        ) as mock_replace,
        patch(
            "scantpaper.savethread._file_digest",
            side_effect=[b"a", b"b", b"c", b"d"],
        ),
    ):
        mock_mkstemp.side_effect = [(3, "/tmp/1.png"), (3, "/tmp/2.png")]
        mock_run.return_value.stdout = "stdout"
        mock_run.return_value.stderr = "some warning"

        mock_thread_instance.do_user_defined(request)

        mock_run.assert_called_once()
        args, kwargs = mock_run.call_args
        assert args[0] == "echo /tmp/1.png /tmp/2.png"
        assert kwargs["check"] is True
        assert kwargs["capture_output"] is True
        assert kwargs["text"] is True
        assert mock_replace.call_count == 2, "both changed pages replaced"


def test_user_defined_batch_no_changes(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Batch leaves unchanged pages alone and reports a user message."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "pages": [1],
        "dir": "/tmp",
        "command": "echo %i",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.mkstemp") as mock_mkstemp,
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.os.close"),
        patch("scantpaper.savethread.Image.open"),
        patch("scantpaper.savethread.Page"),
        patch.object(
            mock_thread_instance, "replace_page", return_value=[1, None, "uuid"]
        ) as mock_replace,
        patch(
            "scantpaper.savethread._file_digest",
            side_effect=[b"a", b"a"],
        ),
    ):
        mock_mkstemp.side_effect = [(3, "/tmp/1.png")]
        mock_run.return_value.stdout = "stdout"
        mock_run.return_value.stderr = ""

        mock_thread_instance.do_user_defined(request)

        mock_run.assert_called_once()
        mock_replace.assert_not_called()
        assert mock_thread_instance.responses.put.called
        put_args = [
            call.args[0] for call in mock_thread_instance.responses.put.call_args_list
        ]
        infos = [
            info for info in put_args if isinstance(getattr(info, "info", None), dict)
        ]
        assert any(info.info.get("type") == "user-message" for info in infos), (
            "no-changes user message emitted"
        )
        assert not any(info.info.get("type") == "message" for info in infos), (
            "empty stderr must not emit a message"
        )


def test_user_defined_batch_mixed(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A mixed batch replaces only the working files whose digest changed."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.mock_pages[2] = mock_page_instance
    options = {
        "pages": [1, 2],
        "dir": "/tmp",
        "command": "echo %i",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.mkstemp") as mock_mkstemp,
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.os.close"),
        patch("scantpaper.savethread.Image.open"),
        patch("scantpaper.savethread.Page"),
        patch.object(
            mock_thread_instance, "replace_page", return_value=[1, None, "uuid"]
        ) as mock_replace,
        patch(
            "scantpaper.savethread._file_digest",
            side_effect=[b"a", b"b", b"a", b"d"],
        ),
    ):
        mock_mkstemp.side_effect = [(3, "/tmp/1.png"), (3, "/tmp/2.png")]
        mock_run.return_value.stdout = "stdout"
        mock_run.return_value.stderr = ""

        mock_thread_instance.do_user_defined(request)

        mock_run.assert_called_once()
        assert mock_replace.call_count == 1, "only the changed page replaced"


def test_user_defined_batch_failure(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A failing batch emits one error and replaces no pages."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "pages": [1],
        "dir": "/tmp",
        "command": "echo %i",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.mkstemp") as mock_mkstemp,
        patch(
            "scantpaper.savethread.exec_command_run",
            side_effect=subprocess.CalledProcessError(1, "echo"),
        ),
        patch("scantpaper.savethread.os.close"),
        patch.object(
            mock_thread_instance, "replace_page", return_value=[1, None, "uuid"]
        ) as mock_replace,
        patch("scantpaper.savethread._file_digest", return_value=b"a"),
    ):
        mock_mkstemp.side_effect = [(3, "/tmp/1.png")]

        mock_thread_instance.do_user_defined(request)

        mock_replace.assert_not_called()
        assert mock_thread_instance.responses.put.called
        put_args = [
            call.args[0] for call in mock_thread_instance.responses.put.call_args_list
        ]
        errors = [r for r in put_args if r.type.name == "ERROR"]
        assert len(errors) == 1, "exactly one error for the whole batch"


def test_user_defined_batch_cancelled(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A cancelled batch performs no copy-back."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.cancel = True
    options = {
        "pages": [1],
        "dir": "/tmp",
        "command": "echo %i",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.mkstemp") as mock_mkstemp,
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.os.close"),
        patch.object(
            mock_thread_instance, "replace_page", return_value=[1, None, "uuid"]
        ) as mock_replace,
        patch("scantpaper.savethread._file_digest", return_value=b"a"),
    ):
        mock_mkstemp.side_effect = [(3, "/tmp/1.png")]
        with pytest.raises(CancelledError):
            mock_thread_instance.do_user_defined(request)

        mock_run.assert_called_once()
        mock_replace.assert_not_called()


def test_user_defined_batch_oserror(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """An OSError during batch setup is reported as a single error."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "pages": [1],
        "dir": "/tmp",
        "command": "echo %i",
        "uuid": "uuid",
    }
    request = Request("user_defined", (options,), mock_thread_instance.responses)

    with (
        patch(
            "scantpaper.savethread.tempfile.mkstemp",
            side_effect=OSError("boom"),
        ),
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.os.close"),
        patch.object(
            mock_thread_instance, "replace_page", return_value=[1, None, "uuid"]
        ) as mock_replace,
        patch("scantpaper.savethread._file_digest", return_value=b"a"),
    ):
        mock_thread_instance.do_user_defined(request)

        mock_run.assert_not_called()
        mock_replace.assert_not_called()
        assert mock_thread_instance.responses.put.called
        args, _ = mock_thread_instance.responses.put.call_args
        assert args[0].type.name == "ERROR"
        assert "boom" in args[0].info


def test_set_timestamp() -> None:
    """Test _set_timestamp function."""
    options = {
        "path": "/tmp/file",
        "metadata": {
            "datetime": dt.datetime(2023, 1, 1, 12, 0, 0, tzinfo=_LOCAL_TZ),
        },
        "options": {"set_timestamp": True},
    }

    with patch("scantpaper.savethread.os.utime") as mock_utime:
        _set_timestamp(options)
        assert mock_utime.called


def test_set_timestamp_naive_converts_to_utc() -> None:
    """Test _set_timestamp converts a naive datetime to a UTC-aware one."""
    options = {
        "path": "/tmp/file",
        # Intentionally naive to exercise the tzinfo-is-None branch in _set_timestamp
        "metadata": {
            "datetime": dt.datetime(2023, 1, 1, 12, 0, 0),  # noqa: DTZ001
        },
        "options": {"set_timestamp": True},
    }

    with patch("scantpaper.savethread.os.utime") as mock_utime:
        _set_timestamp(options)
    mock_utime.assert_called_once()
    args, _ = mock_utime.call_args
    assert isinstance(args[1][0], float), "epoch timestamp is a float"


@pytest.mark.parametrize("remove_title", [True, False], ids=["remove", "keep"])
def test_fix_pdf_metadata_removes_title(
    temp_pdf: object, *, remove_title: bool
) -> None:
    """Test _fix_pdf_metadata removes the docinfo /Title when remove_title is set."""
    with pikepdf.Pdf.new() as pdf:
        if remove_title:
            pdf.docinfo["/Title"] = "placeholder"
        pdf.add_blank_page(page_size=(200, 200))
        pdf.save(temp_pdf.name)

    _fix_pdf_metadata(temp_pdf.name, remove_title=remove_title)

    with pikepdf.open(temp_pdf.name) as pdf:
        if remove_title:
            assert "/Title" not in pdf.docinfo, "placeholder title removed from docinfo"
        assert "/Creator" in pdf.docinfo, "creator set on PDF"


def test_post_save_hook() -> None:
    """Test _post_save_hook function."""
    with patch("scantpaper.savethread.exec_command_run") as mock_run:
        _post_save_hook("/tmp/file", {"post_save_hook": "echo %i"})
        assert mock_run.called
        assert "echo" in mock_run.call_args[0][0]
        assert "/tmp/file" in mock_run.call_args[0][0]
        assert mock_run.call_args.kwargs["check"] is True


@pytest.mark.parametrize(
    "options",
    [
        None,
        {},
        {"post_save_hook": None},
        {"post_save_hook": ""},
        {"post_save_hook": True},
    ],
)
def test_post_save_hook_without_command(
    options: dict[str, object] | None, caplog: pytest.LogCaptureFixture
) -> None:
    """A hook without a non-empty string command is skipped and logged."""
    with (
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        caplog.at_level(logging.DEBUG),
    ):
        _post_save_hook("/tmp/file", options)
    mock_run.assert_not_called()
    assert "Skipping post-save hook" in caplog.text


def test_encrypt_pdf() -> None:
    """Test _encrypt_pdf function."""
    request = MagicMock()
    with patch("scantpaper.savethread.exec_command_run") as mock_run:
        mock_run.return_value.returncode = 0
        options = {"path": "/tmp/output.pdf", "options": {"user-password": "password"}}
        ret = _encrypt_pdf("/tmp/input.pdf", options, request)
        assert ret == 0
        assert mock_run.called
        cmd = mock_run.call_args[0][0]
        assert "qpdf" in cmd
        assert cmd[:6] == [
            "qpdf",
            "--encrypt",
            "password",
            "password",
            "256",
            "--allow-insecure",
        ]
        assert mock_run.call_args.kwargs["check"] is True
        assert mock_run.call_args.kwargs["capture_output"] is True
        assert mock_run.call_args.kwargs["text"] is True


def test_encrypt_pdf_failure() -> None:
    """Test _encrypt_pdf function when qpdf fails."""
    request = MagicMock()
    options = {"path": "/tmp/output.pdf", "options": {"user-password": "password"}}
    mock_spo = MagicMock()
    mock_spo.returncode = 1
    mock_spo.stderr = "qpdf error"
    with patch("scantpaper.savethread.exec_command_run", return_value=mock_spo):
        ret = _encrypt_pdf("/tmp/input.pdf", options, request)
        assert ret == 1
        assert request.error.called
        args, _ = request.error.call_args
        assert "qpdf error" in args[0]


def test_prepare_output_metadata() -> None:
    """Test prepare_output_metadata function."""
    metadata = {
        "datetime": dt.datetime(2023, 1, 1, 12, 0, 0, tzinfo=_LOCAL_TZ),
        "author": "Author",
        "title": "Title",
    }
    out = prepare_output_metadata("PDF", metadata)
    assert out["author"] == "Author"
    assert out["creationdate"] == metadata["datetime"]
    assert out["creator"].startswith("scantpaper v")


def test_save_pdf_prepend(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf method with prepend."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {"prepend": "/tmp/existing.pdf"},
        "pidfile": "pidfile",
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread.os.rename"),
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path") as mock_path,
    ):
        mock_exec.return_value.returncode = 0
        mock_thread_instance.do_save_pdf(request)

        assert mock_path.return_value.rename.called
        assert mock_exec.called
        assert "pdfunite" in mock_exec.call_args[0][0]


def test_add_annotations_to_pdf() -> None:
    """Test _add_annotations_to_pdf function."""
    mock_pdf_page = MagicMock()
    mock_gs_page = MagicMock()
    mock_gs_page.get_resolution.return_value = (300, 300, "units")
    mock_gs_page.height = 1000
    mock_gs_page.annotations = {
        "bbox": [[0, 0, 100, 100]],
        "children": [{"type": "text", "text": "foo", "bbox": [10, 10, 50, 50]}],
    }

    with (
        patch("scantpaper.savethread.Bboxtree") as mock_bboxtree,
        patch("scantpaper.savethread.px2pt", side_effect=lambda x, _y: x),
    ):
        mock_bboxtree.return_value.each_bbox.return_value = [
            {"type": "highlight", "text": "foo", "bbox": [10, 10, 50, 50]}
        ]

        _add_annotations_to_pdf(mock_pdf_page, mock_gs_page)

        assert mock_pdf_page.annotation.called


def test_save_pdf_with_password(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf method with password protection."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {"user-password": "password"},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread._encrypt_pdf", return_value=0) as mock_encrypt,
    ):
        mock_thread_instance.do_save_pdf(request)

        assert mock_encrypt.called


def test_save_pdf_with_password_failure(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf method with password protection failure."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {"user-password": "password"},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp") as mock_timestamp,
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread._encrypt_pdf", return_value=1) as mock_encrypt,
    ):
        mock_thread_instance.do_save_pdf(request)

        assert mock_encrypt.called
        assert not mock_timestamp.called


def test_save_pdf_ps_failure(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test save_pdf method with PS conversion failure."""
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {"ps": "/tmp/output.ps", "pstool": "pdf2ps"},
        "pidfile": "pidfile",
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread.exec_command") as mock_exec,
    ):
        # Simulate failure
        mock_exec.return_value.returncode = 1
        mock_exec.return_value.stderr = "Error converting"

        mock_thread_instance.do_save_pdf(request)

        assert mock_exec.called
        assert mock_thread_instance.responses.put.called


def test_append_pdf_rename_failure() -> None:
    """Test _append_pdf function when Path.rename raises ValueError."""
    request = MagicMock()
    options = {"options": {"prepend": "/tmp/prepend.pdf"}, "pidfile": "pidfile"}
    with patch(
        "scantpaper.savethread.pathlib.Path.rename",
        side_effect=ValueError("Rename error"),
    ):
        ret = _append_pdf("/tmp/temp.pdf", options, request)
        assert ret is None
        assert request.error.called


def test_append_pdf_pdfunite_failure() -> None:
    """Test _append_pdf function when pdfunite fails."""
    request = MagicMock()
    options = {"options": {"prepend": "/tmp/prepend.pdf"}, "pidfile": "pidfile"}
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.stderr = "pdfunite error"
    with (
        patch("scantpaper.savethread.pathlib.Path.rename"),
        patch("scantpaper.savethread.exec_command", return_value=mock_proc),
    ):
        ret = _append_pdf("/tmp/temp.pdf", options, request)
        assert ret == 1
        assert request.error.called


def test_savethread_progressbar_basic() -> None:
    """Test SaveThreadProgressBar basic functionality."""
    mock_request = MagicMock()
    mock_request.data = MagicMock()
    progressbar = SaveThreadProgressBar(
        request=mock_request, total=10, desc="Test operation", unit="page"
    )

    assert progressbar.current == 0
    assert progressbar.total == 10
    assert progressbar.desc == "Test operation"

    # Test update with increment
    progressbar.update(n=5)
    assert progressbar.current == 5
    mock_request.data.assert_any_call(0.5)
    mock_request.data.assert_called_with("Test operation")

    # Test update with completed value
    progressbar.update(completed=8)
    assert progressbar.current == 8
    mock_request.data.assert_any_call(0.8)
    mock_request.data.assert_called_with("Test operation")


def test_savethread_progressbar_context_manager() -> None:
    """Test SaveThreadProgressBar as context manager."""
    mock_request = MagicMock()

    with SaveThreadProgressBar(
        request=mock_request, total=5, desc="Context test", unit="item"
    ) as pbar:
        assert pbar is not None
        pbar.update(n=2)
        assert pbar.current == 2


def test_savethread_progressbar_disabled() -> None:
    """Test SaveThreadProgressBar when disabled."""
    mock_request = MagicMock()
    mock_request.data = MagicMock()
    progressbar = SaveThreadProgressBar(
        request=mock_request,
        total=10,
        desc="Disabled test",
        unit="page",
        disable=True,
    )

    progressbar.update(n=5)
    # Should not update thread when disabled
    mock_request.data.assert_not_called()


def test_savethread_progressbar_no_thread() -> None:
    """Test SaveThreadProgressBar when thread_instance is None."""
    progressbar = SaveThreadProgressBar(
        request=cast("Request", cast("object", None)),
        total=10,
        desc="No thread test",
        unit="page",
    )

    # Should not raise error
    progressbar.update(n=5)
    assert progressbar.current == 5


def test_get_progressbar_class_hook() -> None:
    """Test get_progressbar_class hook implementation."""
    mock_request = MagicMock()
    mock_request.data = MagicMock()

    # Set the current request
    _current_request_for_progress[0] = mock_request

    try:
        # Get the progress bar class factory
        factory = get_progressbar_class()
        assert callable(factory)

        # Create a progress bar using the factory
        pbar = factory(total=20, desc="Hook test", unit="page", disable=False)
        assert isinstance(pbar, SaveThreadProgressBar)
        assert pbar.request == mock_request
        assert pbar.total == 20

        # Test that it updates the thread
        pbar.update(n=10)
        mock_request.data.assert_called_with("Hook test")

    finally:
        _current_request_for_progress[0] = None


def test_save_pdf_with_progress_hooks(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test that ocrmypdf progress hooks are used during PDF save."""
    mock_page_instance.text_layer = "text layer data"
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch(
            "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"
        ) as mock_hocr_to_ocr_pdf,
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path") as mock_path,
    ):
        mock_path.return_value.glob.return_value = []

        mock_thread_instance.do_save_pdf(request)

        # Verify that _hocr_to_ocr_pdf was called
        assert mock_hocr_to_ocr_pdf.called

        # Check that the request instance was set for progress reporting
        # (it should be None after the operation completes)
        assert _current_request_for_progress[0] is None


def test_save_pdf_progress_updates_during_ocr(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test that progress is updated during OCR embedding."""
    mock_page_instance.text_layer = "text layer"
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)
    request.data = MagicMock()

    progress_values = []
    message_values = []

    def track_progress(*args: object, **kwargs: object) -> None:
        """Capture progress values during the call."""
        del args, kwargs
        progress_values.append(mock_thread_instance.progress)
        message_values.append(mock_thread_instance.message)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch(
            "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf",
            side_effect=track_progress,
        ),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path") as mock_path,
    ):
        mock_path.return_value.glob.return_value = []

        mock_thread_instance.do_save_pdf(request)

        # Verify progress was updated during the operation
        request.data.assert_called_with(1.0)


def test_save_pdf_per_page_progress(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """Test that per-page progress is reported during the image-write loop."""
    mock_page_instance.text_layer = "text layer data"
    mock_thread_instance.mock_pages[1] = mock_page_instance

    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)
    request.data = MagicMock()

    events = []

    def record_data(*_args: object, **_kwargs: object) -> None:
        """Record each request.data call."""
        events.append(("data", _args[0]))

    def convert(*_args: object, **_kwargs: object) -> bytes:
        """Record when img2pdf.convert runs."""
        events.append(("convert", None))
        return b"pdf_data"

    request.data.side_effect = record_data

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", side_effect=convert),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path") as mock_path,
    ):
        mock_path.return_value.glob.return_value = []

        mock_thread_instance.do_save_pdf(request)

    assert 1 / 2 in [
        value for kind, value in events if kind == "data" and isinstance(value, float)
    ], "per-page fraction reported during the image-write loop"

    convert_index = next(i for i, event in enumerate(events) if event[0] == "convert")
    writing_page_indices = [
        i
        for i, event in enumerate(events)
        if event[0] == "data"
        and isinstance(event[1], str)
        and event[1].startswith(_("Writing page"))
    ]
    assert writing_page_indices, "per-page message reported"
    assert max(writing_page_indices) < convert_index, (
        "per-page message reported before img2pdf.convert"
    )

    writing_pdf_indices = [
        i
        for i, event in enumerate(events)
        if event[0] == "data" and event[1] == _("Writing PDF")
    ]
    assert writing_pdf_indices, '"Writing PDF" message reported'
    assert writing_pdf_indices[0] < convert_index, (
        '"Writing PDF" message reported before img2pdf.convert'
    )


@pytest.mark.integration
def test_hocr_flat_tree_embeds_searchable_text(
    rose_png: str,
) -> None:
    """A flat text layer still produces a searchable text layer on save."""
    pdftext = """<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
"http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd"><html xmlns="http://www.w3.org/1999/xhtml">
<body>
<doc>
  <page width="100.000000" height="60.000000">
    <word xMin="1.000000" yMin="1.000000" xMax="40.000000" yMax="20.000000">hello</word>
    <word xMin="45.000000" yMin="1.000000" xMax="90.000000" yMax="20.000000">world</word>
    <word xMin="1.000000" yMin="30.000000" xMax="50.000000" yMax="50.000000">second</word>
  </page>
</doc>
</body>
</html>
"""
    tree = Bboxtree()
    tree.from_pdftotext(pdftext, (POINTS_PER_INCH, POINTS_PER_INCH), (100, 60))
    hocr = tree.to_hocr()
    assert "class='ocr_par'" in hocr, "flat tree wrapped in ocr_par"

    with tempfile.TemporaryDirectory() as tempdir:
        outdir = pathlib.Path(tempdir)
        (outdir / "000001_ocr_hocr.hocr").write_text(hocr, encoding="utf-8")
        (outdir / "000001_hocr.json").write_text(
            json.dumps({"pageno": 0, "orientation_correction": 0}),
            encoding="utf-8",
        )
        (outdir / "origin.pdf").write_bytes(img2pdf.convert([rose_png]))
        result = outdir / "result.pdf"
        ocrmypdf.api._hocr_to_ocr_pdf(
            outdir,
            result,
            optimize=0,
            plugins=["scantpaper.savethread"],
        )

        text = subprocess.run(
            ["pdftotext", str(result), "-"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "hello world" in text, "flat text layer is searchable after save"
        assert "second" in text, "second row preserved"


@pytest.mark.integration
def test_hocr_manual_word_inside_para_embeds_searchable_text(
    rose_png: str,
) -> None:
    """A word added inside an OCR paragraph survives the real save path."""
    tree = Bboxtree()
    tree.bbox_tree = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 70, 46]},
        {"type": "para", "depth": 1, "bbox": [0, 0, 70, 46]},
        {"type": "line", "depth": 2, "bbox": [1, 1, 30, 15]},
        {"type": "word", "depth": 3, "bbox": [1, 1, 30, 15], "text": "OCRWORD"},
        {
            "type": "word",
            "depth": 2,
            "bbox": [1, 25, 60, 40],
            "text": "MANUALWORD",
        },
    ]
    hocr = tree.to_hocr()
    assert hocr.count("class='ocr_line'") == 2, "the manual word gets a line"

    with tempfile.TemporaryDirectory() as tempdir:
        outdir = pathlib.Path(tempdir)
        (outdir / "000001_ocr_hocr.hocr").write_text(hocr, encoding="utf-8")
        (outdir / "000001_hocr.json").write_text(
            json.dumps({"pageno": 0, "orientation_correction": 0}),
            encoding="utf-8",
        )
        (outdir / "origin.pdf").write_bytes(img2pdf.convert([rose_png]))
        result = outdir / "result.pdf"
        ocrmypdf.api._hocr_to_ocr_pdf(
            outdir,
            result,
            optimize=0,
            plugins=["scantpaper.savethread"],
        )

        text = subprocess.run(
            ["pdftotext", str(result), "-"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "OCRWORD" in text, "OCR word is searchable after save"
        assert "MANUALWORD" in text, "manual word inside the paragraph survives"


def test_save_pdf_releases_pages_during_assembly(tmp_path: pathlib.Path) -> None:
    """A multi-page save holds at most the page being processed, not all of them.

    Each page's image must be released once its contribution is written, so a
    large document does not keep every decoded page resident while the text
    layer is embedded.
    """
    pages: list[weakref.ReferenceType[Page]] = []

    class TrackingPagesSaveThread(MockSaveThread):
        """MockSaveThread handing out fresh, weakly-referenced pages."""

        @override
        def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
            del page_id, kwargs
            page = Page(image_object=Image.new("RGB", (8, 8)))
            page.resolution = (300, 300, "PixelsPerInch")
            pages.append(weakref.ref(page))
            return page

    thread = TrackingPagesSaveThread()
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.pdf"),
        "list_of_pages": [1, 2, 3],
        "options": {"compression": "auto"},
    }
    request = Request("save_pdf", (options,), thread.responses)

    with patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"):
        resolutions = thread._assemble_pdf(tmp_path, options, request, metadata={})

    assert resolutions == [(300, 300), (300, 300), (300, 300)], (
        "the save returns one resolution pair per page and no Page objects"
    )
    assert pages, "the save must have processed pages"
    assert all(ref() is None for ref in pages), (
        "each page is released after its contribution is written, so the save "
        "holds at most the page being processed"
    )


class TestJbig2Requested:
    """Test ``_jbig2_requested`` selection logic."""

    def test_explicit_jb2(self) -> None:
        """An explicit jb2 compression requests the pass."""
        assert _jbig2_requested({"options": {"compression": "jb2"}}) is True

    def test_auto_with_jb2_preference(self) -> None:
        """Auto with the jb2 bilevel preference requests the pass."""
        options = {"options": {"bilevel compression": "jb2"}}
        assert _jbig2_requested(options) is True

    @pytest.mark.parametrize("compression", [None, "", "auto"])
    def test_auto_with_g4_preference(self, compression: str | None) -> None:
        """Auto with the g4 preference does not request the pass."""
        options = {"options": {"compression": compression, "bilevel compression": "g4"}}
        assert _jbig2_requested(options) is False

    def test_explicit_other_compression_ignores_preference(self) -> None:
        """An explicit non-bilevel compression wins over the preference."""
        options = {"options": {"compression": "jpg", "bilevel compression": "jb2"}}
        assert _jbig2_requested(options) is False

    def test_missing_options(self) -> None:
        """No options never requests the pass."""
        assert _jbig2_requested({}) is False


def test_maybe_convert_to_jbig2_skips_when_not_requested(
    mock_thread_instance: MockSaveThread,
) -> None:
    """The pass is not run when the save did not ask for JBIG2."""
    with patch(
        "scantpaper.savethread._convert_bilevel_images_to_jbig2"
    ) as mock_convert:
        mock_thread_instance._maybe_convert_to_jbig2(
            {"options": {"compression": "g4"}},
            pathlib.Path("/tmp"),
            "/tmp/output.pdf",
            MagicMock(),
        )
    mock_convert.assert_not_called()


def test_maybe_convert_to_jbig2_skips_without_encoder(
    mock_thread_instance: MockSaveThread,
) -> None:
    """The pass is not run when the encoder is absent."""
    with (
        patch("scantpaper.savethread.jbig2_available", return_value=False),
        patch("scantpaper.savethread._convert_bilevel_images_to_jbig2") as mock_convert,
    ):
        mock_thread_instance._maybe_convert_to_jbig2(
            {"options": {"compression": "jb2"}},
            pathlib.Path("/tmp"),
            "/tmp/output.pdf",
            MagicMock(),
        )
    mock_convert.assert_not_called()


def test_maybe_convert_to_jbig2_runs_when_requested(
    mock_thread_instance: MockSaveThread,
) -> None:
    """A jb2 request with the encoder present runs the pass and reports it."""
    request = MagicMock()
    with (
        patch("scantpaper.savethread.jbig2_available", return_value=True),
        patch("scantpaper.savethread._convert_bilevel_images_to_jbig2") as mock_convert,
    ):
        mock_thread_instance._maybe_convert_to_jbig2(
            {"options": {"compression": "jb2"}},
            pathlib.Path("/tmp"),
            "/tmp/output.pdf",
            request,
        )
    mock_convert.assert_called_once_with(
        pathlib.Path("/tmp/output.pdf"), pathlib.Path("/tmp")
    )
    request.data.assert_called_once_with(_("Converting to JBIG2"))


def test_maybe_convert_to_jbig2_is_best_effort(
    mock_thread_instance: MockSaveThread,
) -> None:
    """A conversion failure warns but does not fail the save."""
    with (
        patch("scantpaper.savethread.jbig2_available", return_value=True),
        patch(
            "scantpaper.savethread._convert_bilevel_images_to_jbig2",
            side_effect=RuntimeError("boom"),
        ),
        patch("scantpaper.savethread.logger.warning") as mock_warning,
    ):
        mock_thread_instance._maybe_convert_to_jbig2(
            {"options": {"compression": "jb2"}},
            pathlib.Path("/tmp"),
            "/tmp/output.pdf",
            MagicMock(),
        )
    mock_warning.assert_called_once()
    assert "Could not convert bilevel images to JBIG2" in str(mock_warning.call_args)


def test_convert_bilevel_images_to_jbig2_noop_without_images(
    temp_pdf: object,
) -> None:
    """A PDF with no bilevel images is left untouched."""
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page(page_size=(200, 200))
        pdf.save(temp_pdf.name)

    with tempfile.TemporaryDirectory() as tempdir:
        _convert_bilevel_images_to_jbig2(
            pathlib.Path(temp_pdf.name), pathlib.Path(tempdir)
        )

    with pikepdf.open(temp_pdf.name) as pdf:
        assert len(pdf.pages) == 1, "blank page still present"


def test_convert_bilevel_images_to_jbig2_converts_images(
    tmp_path: pathlib.Path,
) -> None:
    """A PDF with bilevel images runs the encoder and saves the result."""
    pdf = MagicMock()
    pdf.__enter__.return_value = pdf
    pdf.__exit__.return_value = False
    with (
        patch("scantpaper.savethread.pikepdf.open", return_value=pdf),
        patch(
            "scantpaper.savethread.optimize.extract_images_jbig2",
            return_value=["image"],
        ) as mock_extract,
        patch("scantpaper.savethread.optimize.convert_to_jbig2") as mock_convert,
    ):
        _convert_bilevel_images_to_jbig2(pathlib.Path("/tmp/in.pdf"), tmp_path)
    mock_extract.assert_called_once_with(pdf, tmp_path, _JBIG2_OPTIONS)
    mock_convert.assert_called_once_with(pdf, ["image"], tmp_path, _JBIG2_OPTIONS, ANY)
    pdf.save.assert_called_once_with(pathlib.Path("/tmp/in.pdf"))


def _write_flate_image_pdf(
    path: pathlib.Path,
    *,
    bits: int = 1,
    colorspace: str = "/DeviceGray",
    codec: str = "/FlateDecode",
) -> None:
    """Write a one-page PDF whose image uses the given stream settings."""
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(8, 8))
        row_bytes = (8 * bits + 7) // 8
        stream = pdf.make_stream(zlib.compress(bytes(row_bytes * 8)))
        stream.Type = pikepdf.Name.XObject
        stream.Subtype = pikepdf.Name.Image
        stream.Width = 8
        stream.Height = 8
        stream.BitsPerComponent = bits
        stream.ColorSpace = pikepdf.Name(colorspace)
        stream.Filter = pikepdf.Name(codec)
        page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=stream))
        page.obj.Contents = pdf.make_stream(b"q 8 0 0 8 0 0 cm /Im0 Do Q")
        pdf.save(path)


def _inline_image_content(
    *, bits: int = 1, colorspace: str = "/DeviceGray", codec: str = "/Fl"
) -> bytes:
    """Return a content stream that paints a single inline image."""
    row_bytes = (8 * bits + 7) // 8
    data = zlib.compress(bytes(row_bytes * 8))
    return (
        b"q 8 0 0 8 0 0 cm\nBI\n"
        + f"/CS{colorspace}\n/W 8\n/H 8\n/BPC {bits}\n/F{codec}\n\nID ".encode()
        + data
        + b"\nEI\nQ\n"
    )


def _write_inline_image_pdf(
    path: pathlib.Path,
    *,
    bits: int = 1,
    colorspace: str = "/DeviceGray",
    codec: str = "/Fl",
    existing_xobject: bool = False,
    resources: bool = True,
) -> None:
    """Write a one-page PDF with an inline image and optional resources."""
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(8, 8))
        page.obj.Contents = pdf.make_stream(
            _inline_image_content(bits=bits, colorspace=colorspace, codec=codec)
        )
        if not resources:
            del page.obj.Resources
        elif existing_xobject:
            existing = pdf.make_stream(zlib.compress(bytes(8)))
            existing.Type = pikepdf.Name.XObject
            existing.Subtype = pikepdf.Name.Image
            existing.Width = 8
            existing.Height = 8
            existing.BitsPerComponent = 8
            existing.ColorSpace = pikepdf.Name.DeviceGray
            existing.Filter = pikepdf.Name.FlateDecode
            page.obj.Resources = pikepdf.Dictionary(
                XObject=pikepdf.Dictionary(ScantpaperIm0=existing)
            )
        pdf.save(path)


def _write_form_xobject_image_pdf(path: pathlib.Path) -> None:
    """Write a one-page PDF whose only image is inside a form XObject."""
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(8, 8))
        image = pdf.make_stream(zlib.compress(bytes(8)))
        image.Type = pikepdf.Name.XObject
        image.Subtype = pikepdf.Name.Image
        image.Width = 8
        image.Height = 8
        image.BitsPerComponent = 8
        image.ColorSpace = pikepdf.Name.DeviceGray
        image.Filter = pikepdf.Name.FlateDecode
        form = pdf.make_stream(b"q 8 0 0 8 0 0 cm /Nested Do Q")
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 8, 8])
        form.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Nested=image))
        page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form))
        page.obj.Contents = pdf.make_stream(b"q 8 0 0 8 0 0 cm /Fm0 Do Q")
        pdf.save(path)


def test_page_xobjects_creates_missing_resources() -> None:
    """A page with no resources gets a fresh XObject dictionary."""
    page = MagicMock()
    page.obj.get.return_value = None

    xobjects = _page_xobjects(page)

    assert isinstance(xobjects, pikepdf.Dictionary)
    assert isinstance(page.obj.Resources, pikepdf.Dictionary)
    assert "/XObject" in page.obj.Resources


@pytest.mark.parametrize(
    ("bits", "colorspace", "filters", "expected"),
    [
        (1, "/DeviceGray", ["/FlateDecode"], True),
        (8, "/DeviceGray", ["/FlateDecode"], False),
        (1, "/DeviceRGB", ["/FlateDecode"], False),
        (1, "/DeviceGray", ["/CCITTFaxDecode"], False),
        (1, "/DeviceGray", ["/JBIG2Decode"], False),
    ],
)
def test_is_unconverted_bilevel_image(
    bits: int, colorspace: str, filters: list[object], *, expected: bool
) -> None:
    """Only unconverted 1-bit DeviceGray images need the Group 4 rewrite."""
    assert _is_unconverted_bilevel_image(bits, colorspace, filters) is expected


def test_restore_bilevel_g4_reencodes_flate_image(tmp_path: pathlib.Path) -> None:
    """A 1-bit Flate image is replaced with CCITT Group 4."""
    path = tmp_path / "flate.pdf"
    _write_flate_image_pdf(path)

    _restore_bilevel_g4(path, tmp_path)

    with pikepdf.open(path) as pdf:
        stream = cast("pikepdf.Stream", page_images(pdf.pages[0])["/Im0"])
        image = pikepdf.PdfImage(stream)
        assert "/CCITTFaxDecode" in {str(codec) for codec in image.filters}
        assert image.bits_per_component == 1
        assert image.as_pil_image().mode == "1"
        parms = cast("pikepdf.Array", stream.get("/DecodeParms"))[0]
        assert int(parms.K) == -1, "CCITT Group 4, not Group 3"
        assert "/Decode" not in stream


@pytest.mark.parametrize(
    ("bits", "colorspace", "codec", "expected_codec"),
    [
        (8, "/DeviceGray", "/FlateDecode", "/FlateDecode"),
        (1, "/DeviceRGB", "/FlateDecode", "/FlateDecode"),
        (1, "/DeviceGray", "/CCITTFaxDecode", "/CCITTFaxDecode"),
        (1, "/DeviceGray", "/JBIG2Decode", "/JBIG2Decode"),
    ],
)
def test_restore_bilevel_g4_leaves_other_images_alone(
    tmp_path: pathlib.Path,
    bits: int,
    colorspace: str,
    codec: str,
    expected_codec: str,
) -> None:
    """Only unconverted 1-bit DeviceGray images are re-encoded."""
    path = tmp_path / "other.pdf"
    _write_flate_image_pdf(path, bits=bits, colorspace=colorspace, codec=codec)

    _restore_bilevel_g4(path, tmp_path)

    with pikepdf.open(path) as pdf:
        stream = cast("pikepdf.Stream", page_images(pdf.pages[0])["/Im0"])
        assert str(stream.get("/Filter")) == expected_codec


def test_restore_bilevel_g4_converts_inline_flate_image(
    tmp_path: pathlib.Path,
) -> None:
    """An inline 1-bit Flate image is promoted to a Group 4 XObject."""
    path = tmp_path / "inline.pdf"
    _write_inline_image_pdf(path, resources=False)

    _restore_bilevel_g4(path, tmp_path)

    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        instructions = pikepdf.parse_content_stream(page)
        assert not any(
            isinstance(item, pikepdf.ContentStreamInlineImage) for item in instructions
        )
        assert any(str(item.operator) == "Do" for item in instructions)
        stream = cast("pikepdf.Stream", page_images(page)["/ScantpaperIm0"])
        assert "/CCITTFaxDecode" in {
            str(codec) for codec in pikepdf.PdfImage(stream).filters
        }


@pytest.mark.parametrize(
    ("bits", "colorspace", "codec"),
    [(8, "/DeviceGray", "/Fl"), (1, "/DeviceRGB", "/Fl"), (1, "/DeviceGray", "/CCF")],
)
def test_restore_bilevel_g4_leaves_other_inline_images_alone(
    tmp_path: pathlib.Path, bits: int, colorspace: str, codec: str
) -> None:
    """An inline image that is not unconverted bilevel stays inline."""
    path = tmp_path / "inline.pdf"
    _write_inline_image_pdf(path, bits=bits, colorspace=colorspace, codec=codec)

    _restore_bilevel_g4(path, tmp_path)

    with pikepdf.open(path) as pdf:
        instructions = pikepdf.parse_content_stream(pdf.pages[0])
        assert any(
            isinstance(item, pikepdf.ContentStreamInlineImage) for item in instructions
        )


def test_restore_bilevel_g4_uses_unique_inline_name(tmp_path: pathlib.Path) -> None:
    """A converted inline image does not overwrite an existing XObject name."""
    path = tmp_path / "inline.pdf"
    _write_inline_image_pdf(path, existing_xobject=True)

    _restore_bilevel_g4(path, tmp_path)

    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        assert "/ScantpaperIm1" in page.obj.Resources.XObject
        assert b"/ScantpaperIm1 Do" in bytes(page.obj.Contents.read_bytes())


def test_restore_bilevel_g4_noop_without_images(temp_pdf: object) -> None:
    """A PDF with no images is left untouched."""
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page(page_size=(200, 200))
        pdf.save(temp_pdf.name)

    with tempfile.TemporaryDirectory() as tempdir:
        _restore_bilevel_g4(temp_pdf.name, pathlib.Path(tempdir))

    with pikepdf.open(temp_pdf.name) as pdf:
        assert len(pdf.pages) == 1, "blank page still present"


def test_restore_inline_bilevel_g4_reports_no_change_for_blank_page(
    tmp_path: pathlib.Path,
) -> None:
    """A page with no inline images is not reported as changed."""
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page(page_size=(200, 200))
        assert _restore_inline_bilevel_g4(pdf, pdf.pages[0], tmp_path) is False


def test_jbig2_options_expose_fields_ocrmypdf_reads() -> None:
    """The options namespace must satisfy OCRmyPDF's optimize pass.

    OCRmyPDF 16.x groups bitonal pages when ``jbig2_page_group_size > 1``
    (lossy) and computes ``pageno // jbig2_page_group_size``, so the lossless
    single-image path requires exactly 1. Newer OCRmyPDF reads these fields
    without getattr, so they must be present either way.
    """
    assert _JBIG2_OPTIONS.jbig2_threshold == 0.85
    assert _JBIG2_OPTIONS.jobs == 1
    assert _JBIG2_OPTIONS.progress_bar is False
    assert _JBIG2_OPTIONS.jbig2_lossy is False
    assert _JBIG2_OPTIONS.jbig2_page_group_size == 1


def test_estimate_page_pdf_size_uses_stream_for_verbatim_codecs(
    tmp_path: pathlib.Path,
) -> None:
    """JPEG and JPEG 2000 are embedded verbatim, so the file size is exact."""
    written = tmp_path / "page.bin"
    written.write_bytes(b"\x00" * 1234)
    image = Image.new("RGB", (100, 100))
    assert _estimate_page_pdf_size(image, str(written), {"compression": "jpg"}) == 1234
    assert _estimate_page_pdf_size(image, str(written), {"compression": "jp2"}) == 1234


def test_estimate_page_pdf_size_uses_stream_for_palette(
    tmp_path: pathlib.Path,
) -> None:
    """A palette page is embedded from its PNG, so the file size is exact."""
    written = tmp_path / "page.png"
    written.write_bytes(b"\x00" * 1234)
    image = Image.new("RGB", (100, 100))
    assert (
        _estimate_page_pdf_size(
            image, str(written), {"compression": "auto"}, codec=PDF_CODEC_PALETTE
        )
        == 1234
    )


def test_assemble_pdf_records_lossless_flag_for_palette(
    tmp_path: pathlib.Path,
) -> None:
    """A low-colour RGB page is recorded as a lossless palette save."""

    class OnePageThread(MockSaveThread):
        """MockSaveThread returning one uniform RGB page."""

        @override
        def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
            del page_id, kwargs
            page = Page(image_object=Image.new("RGB", (8, 8)))
            page.resolution = (300, 300, "PixelsPerInch")
            return page

    thread = OnePageThread()
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.pdf"),
        "list_of_pages": [1],
        "options": {"compression": "auto"},
    }
    request = MagicMock()
    request.data = MagicMock()
    request.args = (options,)

    with patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"):
        thread._assemble_pdf(tmp_path, options, request, metadata={})

    assert thread._saw_lossless_image is True


def test_assemble_pdf_jpeg_fallback_is_not_lossless(
    tmp_path: pathlib.Path,
) -> None:
    """A palette candidate that writes JPEG does not set the lossless flag."""

    def sixteen_colour_noise() -> Image.Image:
        colours = [
            ((index * 37) % 256, (index * 91) % 256, (index * 53) % 256)
            for index in range(16)
        ]
        data = []
        for y in range(200):
            for x in range(200):
                value = (x * 73856093) ^ (y * 19349663)
                value = (value ^ (value >> 13)) * 1274126177
                data.append(colours[(value ^ (value >> 16)) % 16])
        image = Image.new("RGB", (200, 200))
        image.putdata(data)
        return image

    class OnePageThread(MockSaveThread):
        """MockSaveThread returning one 16-colour page."""

        @override
        def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
            del page_id, kwargs
            page = Page(image_object=sixteen_colour_noise())
            page.resolution = (300, 300, "PixelsPerInch")
            return page

    thread = OnePageThread()
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.pdf"),
        "list_of_pages": [1],
        "options": {"compression": "auto", "quality": 10},
    }
    request = MagicMock()
    request.data = MagicMock()
    request.args = (options,)

    with patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"):
        thread._assemble_pdf(tmp_path, options, request, metadata={})

    assert thread._saw_lossless_image is False


def test_assemble_pdf_writes_no_sidecar_without_text_layer(
    tmp_path: pathlib.Path,
) -> None:
    """A page without a text layer produces no hOCR sidecar files."""

    class OnePageThread(MockSaveThread):
        """MockSaveThread returning one page with no text layer."""

        @override
        def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
            del page_id, kwargs
            page = Page(image_object=Image.new("RGB", (8, 8)))
            page.resolution = (300, 300, "PixelsPerInch")
            return page

    thread = OnePageThread()
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.pdf"),
        "list_of_pages": [1],
        "options": {"compression": "auto"},
    }
    request = MagicMock()
    request.data = MagicMock()
    request.args = (options,)

    with patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"):
        thread._assemble_pdf(tmp_path, options, request, metadata={})

    assert not list(tmp_path.glob("*_ocr_hocr.hocr"))
    assert not list(tmp_path.glob("*_hocr.json"))


def test_estimate_page_pdf_size_uses_pixels_for_bilevel() -> None:
    """A JBIG2-requested bilevel page is estimated from pixel data."""
    image = Image.new("1", (10, 20))
    assert (
        _estimate_page_pdf_size(image, "/does/not/exist", {"compression": "jb2"}) == 25
    )


def test_estimate_page_pdf_size_downsample_uses_pixels() -> None:
    """A downsampled JPEG page is re-encoded, so the pixel estimate is used."""
    image = Image.new("RGB", (10, 10))
    assert (
        _estimate_page_pdf_size(
            image, "/does/not/exist", {"compression": "jpg", "downsample": 2}
        )
        == 300
    )


class TestOcrmypdfVersionGate:
    """Parsing the OCRmyPDF version and selecting the PDF/A request."""

    def test_parse_release(self) -> None:
        """A plain release string yields its major and minor components."""
        assert _parse_ocrmypdf_version("17.10.0") == (17, 10)

    def test_parse_prerelease(self) -> None:
        """A pre-release suffix does not disturb the leading components."""
        assert _parse_ocrmypdf_version("17.6.0rc1") == (17, 6)

    def test_parse_distro_suffix(self) -> None:
        """A distribution suffix does not disturb the leading components."""
        assert _parse_ocrmypdf_version("16.13.0+dfsg1") == (16, 13)

    def test_parse_malformed(self) -> None:
        """An unparseable version takes the conservative older branch."""
        assert _parse_ocrmypdf_version("garbage") == (0, 0)
        assert _parse_ocrmypdf_version("17") == (0, 0)

    def test_lossless_pdfa_always_at_17_6_and_later(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """17.6 and later keep lossless images by default."""
        monkeypatch.setattr("scantpaper.savethread.ocrmypdf.__version__", "17.6.0")
        assert _lossless_pdfa_always() is True
        monkeypatch.setattr("scantpaper.savethread.ocrmypdf.__version__", "17.10.0")
        assert _lossless_pdfa_always() is True

    def test_lossless_pdfa_always_before_17_6(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Before 17.6 lossless images need an explicit request."""
        monkeypatch.setattr("scantpaper.savethread.ocrmypdf.__version__", "16.13.0")
        assert _lossless_pdfa_always() is False

    def test_pdfa_compression_always_lossless_on_modern(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On 17.6+ lossless is requested even for an all-JPEG save."""
        monkeypatch.setattr("scantpaper.savethread._lossless_pdfa_always", lambda: True)
        assert _pdfa_image_compression(has_lossless=False) == "lossless"

    def test_pdfa_compression_lossless_image_on_older(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Before 17.6 a lossless image triggers the explicit request."""
        monkeypatch.setattr(
            "scantpaper.savethread._lossless_pdfa_always", lambda: False
        )
        assert _pdfa_image_compression(has_lossless=True) == "lossless"

    def test_pdfa_compression_omitted_for_jpeg_only_on_older(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Before 17.6 an all-JPEG save leaves OCRmyPDF's default untouched."""
        monkeypatch.setattr(
            "scantpaper.savethread._lossless_pdfa_always", lambda: False
        )
        assert _pdfa_image_compression(has_lossless=False) is None


class TestWithoutLigatureShaping:
    """Disable fpdf2 ligatures so Ghostscript cannot drop their text mapping."""

    def test_disables_ligatures(self) -> None:
        """The default shaping request is told to keep ligatures off."""
        fpdf = pytest.importorskip("fpdf")
        pytest.importorskip("uharfbuzz")
        original = fpdf.FPDF.set_text_shaping

        with _without_ligature_shaping():
            pdf = fpdf.FPDF()
            pdf.set_text_shaping()
            assert pdf.text_shaping is not None
            assert pdf.text_shaping["features"] == {"liga": False}

        assert fpdf.FPDF.set_text_shaping is original

    def test_keeps_explicit_features(self) -> None:
        """A caller that already chose shaping features keeps them."""
        fpdf = pytest.importorskip("fpdf")
        pytest.importorskip("uharfbuzz")

        with _without_ligature_shaping():
            pdf = fpdf.FPDF()
            enabled = True
            pdf.set_text_shaping(enabled, {"kern": False})
            assert pdf.text_shaping is not None
            assert pdf.text_shaping["features"] == {"kern": False}

            pdf.set_text_shaping(True, features={"kern": True})
            assert pdf.text_shaping is not None
            assert pdf.text_shaping["features"] == {"kern": True}

    def test_ignores_disabled_shaping(self) -> None:
        """A request that disables shaping is passed through unchanged."""
        fpdf = pytest.importorskip("fpdf")

        with _without_ligature_shaping():
            pdf = fpdf.FPDF()
            pdf.set_text_shaping(False)
            assert pdf.text_shaping is None

    def test_noop_without_fpdf(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An OCRmyPDF without the fpdf2 renderer is left alone."""
        monkeypatch.setattr("scantpaper.savethread._fpdf", None)

        with _without_ligature_shaping():
            pass

    def test_load_fpdf_returns_none_when_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A missing fpdf2 package is reported as absent rather than raising."""

        def missing(*_args: object, **_kwargs: object) -> None:
            raise ImportError

        monkeypatch.setattr("scantpaper.savethread.importlib.import_module", missing)
        assert _load_fpdf() is None


@pytest.mark.parametrize(
    ("mode", "compression", "expected"),
    [
        ("L", "png", True),
        ("1", "g4", True),
        ("RGB", "jpg", False),
        ("RGB", "auto", False),
    ],
)
def test_assemble_pdf_records_lossless_flag(
    tmp_path: pathlib.Path,
    mode: str,
    compression: str,
    *,
    expected: bool,
) -> None:
    """Assembly records whether any page image was written losslessly."""

    class OnePageThread(MockSaveThread):
        """MockSaveThread returning one freshly built page."""

        @override
        def get_page(self, page_id: int | None = None, **kwargs: object) -> Page:
            del page_id, kwargs
            image = Image.new(mode, (8, 8))
            if mode == "RGB" and compression == "auto":
                # A grayscale photo keeps the automatic JPEG choice.
                image = Image.effect_noise((8, 8), 64).convert("RGB")
            page = Page(image_object=image)
            page.resolution = (300, 300, "PixelsPerInch")
            return page

    thread = OnePageThread()
    options = {
        "dir": str(tmp_path),
        "path": str(tmp_path / "output.pdf"),
        "list_of_pages": [1],
        "options": {"compression": compression},
    }
    request = Request("save_pdf", (options,), thread.responses)

    with patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"):
        thread._assemble_pdf(tmp_path, options, request, metadata={})

    assert thread._saw_lossless_image is expected


def test_embed_text_layer_requests_lossless_pdfa_on_modern(
    mock_thread_instance: MockSaveThread, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A save on OCRmyPDF 17.6+ requests lossless PDF/A image handling."""
    monkeypatch.setattr("scantpaper.savethread._lossless_pdfa_always", lambda: True)
    with patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf") as mock_pdf:
        mock_thread_instance._embed_text_layer(
            pathlib.Path("/tmp"), "/tmp/out.pdf", MagicMock(), has_lossless=False
        )
    assert mock_pdf.call_args.kwargs["pdfa_image_compression"] == "lossless"


def test_embed_text_layer_requests_lossless_for_lossless_save_on_older(
    mock_thread_instance: MockSaveThread, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before 17.6 a lossless save still requests lossless PDF/A."""
    monkeypatch.setattr("scantpaper.savethread._lossless_pdfa_always", lambda: False)
    with patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf") as mock_pdf:
        mock_thread_instance._embed_text_layer(
            pathlib.Path("/tmp"), "/tmp/out.pdf", MagicMock(), has_lossless=True
        )
    assert mock_pdf.call_args.kwargs["pdfa_image_compression"] == "lossless"


def test_embed_text_layer_omits_pdfa_request_for_jpeg_only_on_older(
    mock_thread_instance: MockSaveThread, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An all-JPEG save before 17.6 leaves the PDF/A default untouched."""
    monkeypatch.setattr("scantpaper.savethread._lossless_pdfa_always", lambda: False)
    with patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf") as mock_pdf:
        mock_thread_instance._embed_text_layer(
            pathlib.Path("/tmp"), "/tmp/out.pdf", MagicMock(), has_lossless=False
        )
    assert "pdfa_image_compression" not in mock_pdf.call_args.kwargs


def test_load_fpdf_returns_the_imported_module(
    mocker: pytest.MockerFixture,
) -> None:
    """_load_fpdf returns the module when the import succeeds."""
    module = object()
    mocker.patch("scantpaper.savethread.importlib.import_module", return_value=module)

    assert _load_fpdf() is module


def test_progressbar_exit_does_not_suppress_exceptions() -> None:
    """The progress bar context manager does not hide exceptions."""
    bar = SaveThreadProgressBar(request=MagicMock(), total=1, desc="Exit", unit="page")

    assert bar.__exit__(None, None, None) is False


def test_progressbar_factory_defaults_to_enabled() -> None:
    """The OCRmyPDF hook leaves progress reporting enabled by default."""
    _current_request_for_progress[0] = MagicMock()
    try:
        factory = get_progressbar_class()
        bar = factory(total=1, desc="Hook", unit="page")
        assert bar.disable is False
    finally:
        _current_request_for_progress[0] = None


def test_embed_text_layer_fallback_returns_false_and_names_error(
    tmp_path: pathlib.Path,
) -> None:
    """A failed text layer is reported and the original PDF is kept."""
    origin = tmp_path / "origin.pdf"
    origin.write_bytes(b"%PDF-origin")
    output = tmp_path / "output.pdf"
    request = MagicMock()

    class _EmptyError(Exception):
        """An exception whose str() is empty, like ocrmypdf's."""

        @override
        def __str__(self) -> str:
            return ""

    with (
        patch(
            "scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf",
            side_effect=_EmptyError(),
        ),
        patch("scantpaper.savethread.logger.warning") as mock_warning,
    ):
        result = MockSaveThread()._embed_text_layer(
            tmp_path, str(output), request, has_lossless=False
        )

    assert result is False
    assert output.read_bytes() == b"%PDF-origin"
    assert mock_warning.call_args[0][2] == "_EmptyError"


def test_save_tiff_progress_uses_a_page_fraction(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """TIFF progress reports the current page as a fraction of the total."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.mock_pages[2] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.tif",
        "list_of_pages": [1, 2],
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_tiff", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.exec_command_run"),
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_thread_instance.do_save_tiff(request)

    infos = [
        call.args[0].info for call in mock_thread_instance.responses.put.call_args_list
    ]
    assert 1 / 3 in infos


def test_save_hocr_without_a_body_skips_the_page(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """HOCR without a body is not copied into the output file."""
    mock_page_instance.export_hocr.return_value = "no body here"
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {"path": "/tmp/output.hocr", "list_of_pages": [1], "options": {}}
    request = Request("save_hocr", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.pathlib.Path.open", mock_open()) as mock_file,
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_thread_instance.do_save_hocr(request)

    mock_file().write.assert_not_called()


def test_group4_parms_mark_black_as_one() -> None:
    """The CCITT Group 4 parameters use the PDF black-is-one convention."""
    _filter, parms = _group4_filter_and_parms(10, 20)

    dictionary = parms[0]
    assert dictionary.BlackIs1 is True
    assert int(dictionary.Columns) == 10
    assert int(dictionary.Rows) == 20
    assert int(dictionary.K) == -1


def test_restore_bilevel_g4_does_not_save_without_changes(
    mocker: pytest.MockerFixture,
) -> None:
    """A PDF with nothing to restore is not rewritten."""
    pdf = MagicMock()
    pdf.__enter__.return_value = pdf
    pdf.__exit__.return_value = False
    pdf.pages = []
    mocker.patch("scantpaper.savethread.pikepdf.open", return_value=pdf)

    _restore_bilevel_g4("unused.pdf", pathlib.Path("/tmp"))

    pdf.save.assert_not_called()


def test_page_images_uses_the_non_deprecated_accessor(
    tmp_path: pathlib.Path,
) -> None:
    """A pikepdf that provides get_images is not made to warn."""
    path = tmp_path / "images.pdf"
    _write_flate_image_pdf(path)

    with pikepdf.open(path) as pdf:
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            images = page_images(pdf.pages[0])

        assert list(images) == ["/Im0"]


def test_page_images_uses_get_images_when_the_page_provides_it() -> None:
    """The shim calls the accessor even where pikepdf is too old to have it."""
    images = {"/Im0": object()}
    get_images = MagicMock(return_value=images)
    page = cast("pikepdf.Page", SimpleNamespace(get_images=get_images))

    assert page_images(page, recursive=True) is images

    get_images.assert_called_once_with(recursive=True)


def test_page_images_falls_back_to_the_deprecated_property() -> None:
    """A pikepdf without get_images still returns the page's images."""
    fallback = {"/Im0": object()}
    page = cast("pikepdf.Page", SimpleNamespace(images=fallback))

    assert page_images(page) is fallback


def test_page_images_ignores_images_inside_form_xobjects(
    tmp_path: pathlib.Path,
) -> None:
    """recursive=False preserves the deprecated property's direct-only set."""
    path = tmp_path / "form.pdf"
    _write_form_xobject_image_pdf(path)

    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        assert list(page_images(page)) == []
        expected = ["/Nested"] if hasattr(page, "get_images") else []
        assert list(page_images(page, recursive=True)) == expected


def test_fix_pdf_metadata_leaves_the_producer_alone(temp_pdf: object) -> None:
    """Pikepdf must not stamp its own producer onto the saved document."""
    with pikepdf.Pdf.new() as pdf:
        pdf.docinfo["/Producer"] = "original producer"
        pdf.add_blank_page(page_size=(200, 200))
        pdf.save(temp_pdf.name)

    _fix_pdf_metadata(temp_pdf.name, remove_title=False)

    with pikepdf.open(temp_pdf.name) as pdf:
        assert str(pdf.docinfo["/Producer"]) == "original producer"
        with pdf.open_metadata() as metadata:
            assert metadata.get("pdf:Producer") is None
            assert metadata.get("xmp:MetadataDate") is None


def test_fix_pdf_metadata_preserves_pdfa_and_linearizes(
    mocker: pytest.MockerFixture,
) -> None:
    """The metadata fixup asks pikepdf to keep PDF/A and linearize."""
    pdf = MagicMock()
    pdf.__enter__.return_value = pdf
    pdf.__exit__.return_value = False
    pdf.docinfo = {}
    mocker.patch("scantpaper.savethread.pikepdf.open", return_value=pdf)

    _fix_pdf_metadata("output.pdf", remove_title=False)

    pdf.save.assert_called_once_with("output.pdf", preserve_pdfa=True, linearize=True)


@pytest.mark.parametrize(
    ("moment", "raises"),
    [
        (dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), False),
        (dt.datetime(1970, 1, 1, 0, 0, 0, 500000, tzinfo=dt.timezone.utc), False),
        (
            dt.datetime(1969, 12, 31, 23, 59, 59, 500000, tzinfo=dt.timezone.utc),
            True,
        ),
    ],
    ids=["epoch", "just-after", "just-before"],
)
def test_set_timestamp_epoch_boundaries(moment: dt.datetime, *, raises: bool) -> None:
    """Only timestamps before the epoch are rejected."""
    options = {
        "path": "/tmp/file",
        "metadata": {"datetime": moment},
        "options": {"set_timestamp": True},
    }

    with patch("scantpaper.savethread.os.utime") as mock_utime:
        if raises:
            with pytest.raises(ValueError, match="prior to 1970"):
                _set_timestamp(options)
            mock_utime.assert_not_called()
        else:
            _set_timestamp(options)
            mock_utime.assert_called_once()


def test_bbox2markup_flips_the_vertical_axis() -> None:
    """The markup box is measured down from the top of the page."""
    bbox = [0, 4, 10, 10]

    assert _bbox2markup(100, 100, 100, bbox) == [
        0,
        100 - 10 / 100 * POINTS_PER_INCH,
        10 / 100 * POINTS_PER_INCH,
        100 - 10 / 100 * POINTS_PER_INCH,
        0,
        100 - 4 / 100 * POINTS_PER_INCH,
        10 / 100 * POINTS_PER_INCH,
        100 - 4 / 100 * POINTS_PER_INCH,
    ]


def test_add_annotations_skips_pages_and_empty_text() -> None:
    """Only non-page boxes with text become annotations."""
    page = MagicMock()
    gs_page = MagicMock()
    gs_page.get_resolution.return_value = (300, 300, "units")
    gs_page.height = 1000

    with (
        patch("scantpaper.savethread.Bboxtree") as mock_bboxtree,
        patch("scantpaper.savethread.px2pt", side_effect=lambda x, _y: x),
    ):
        mock_bboxtree.return_value.each_bbox.return_value = [
            {"type": "page", "text": "page text", "bbox": [0, 0, 10, 10]},
            {"type": "line", "text": "", "bbox": [0, 0, 10, 10]},
            {"type": "line", "bbox": [0, 0, 10, 10]},
        ]

        _add_annotations_to_pdf(page, gs_page)

    page.annotation.assert_not_called()


def test_add_annotations_uses_the_configured_colour() -> None:
    """The highlight colour is converted from the hex constant."""
    page = MagicMock()
    gs_page = MagicMock()
    gs_page.get_resolution.return_value = (300, 300, "units")
    gs_page.height = 1000

    with (
        patch("scantpaper.savethread.Bboxtree") as mock_bboxtree,
        patch("scantpaper.savethread.px2pt", side_effect=lambda x, _y: x),
    ):
        mock_bboxtree.return_value.each_bbox.return_value = [
            {"type": "line", "text": "foo", "bbox": [10, 10, 50, 50]},
        ]

        _add_annotations_to_pdf(page, gs_page)

    color = page.annotation.return_value.markup.call_args.kwargs["color"]
    assert color == pytest.approx([204 / 255, 207 / 255, 0.0])


def test_save_djvu_progress_uses_a_page_fraction(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """DjVu progress reports the current page as a fraction of the total."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    mock_thread_instance.mock_pages[2] = mock_page_instance
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], 0, "", "")
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1, 2],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.do_save_djvu(request)

    infos = [
        call.args[0].info for call in mock_thread_instance.responses.put.call_args_list
    ]
    assert 1 / 3 in infos
    assert 2 / 3 in infos


def test_save_djvu_metadata_failure_is_reported(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    mocker: pytest.MockerFixture,
) -> None:
    """The djvu metadata command fails the save when it returns non-zero."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    embed = mocker.patch("scantpaper.djvu.embed_payload")
    embed.return_value = subprocess.CompletedProcess([], 2, "", "bad metadata")
    pidfile = io.StringIO()
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.djvu",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {},
        "pidfile": pidfile,
    }
    request = Request("save_djvu", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile") as mock_temp,
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_temp.return_value.__enter__.return_value.name = "/tmp/temp.djvu"
        mock_exec.return_value.returncode = 0

        mock_thread_instance.handler_wrapper(request, mock_thread_instance.do_save_djvu)

    responses = [
        call.args[0] for call in mock_thread_instance.responses.put.call_args_list
    ]
    types = [response.type.name for response in responses]
    assert "ERROR" in types
    assert "FINISHED" not in types
    error = next(response for response in responses if response.type.name == "ERROR")
    assert "metadata" in (error.status or "")
    assert "bad metadata" in (error.status or "")
    assert embed.call_args.args[1] == "set-meta"


def test_save_tiff_marks_the_pages_saved(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A successful TIFF save flags every page as saved."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.tif",
        "list_of_pages": [1],
        "options": {},
        "pidfile": "pidfile",
    }
    request = Request("save_tiff", (options,), mock_thread_instance.responses)
    saved_requests: list[Request] = []

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.exec_command_run") as mock_run,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._post_save_hook"),
        patch.object(
            mock_thread_instance,
            "do_set_saved",
            side_effect=saved_requests.append,
        ),
    ):
        mock_thread_instance.do_save_tiff(request)

    assert mock_run.call_args.kwargs["check"] is True
    assert saved_requests[0].args == ([1], True)


@pytest.mark.parametrize(
    ("returncode", "stderr", "expects_error"),
    [
        (0, "", False),
        (0, None, False),
        (0, "warning", True),
        (1, "", True),
        (-1, "", True),
    ],
    ids=["clean", "no-stderr", "stderr-only", "rc-one", "rc-minus-one"],
)
def test_save_tiff_ps_error_conditions(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    *,
    returncode: int,
    stderr: str | None,
    expects_error: bool,
) -> None:
    """The tiff2ps failure check reacts to either a non-zero code or stderr."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.tif",
        "list_of_pages": [1],
        "options": {"ps": "/tmp/output.ps"},
        "pidfile": "pidfile",
    }
    request = Request("save_tiff", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.exec_command_run"),
        patch("scantpaper.savethread.exec_command") as mock_exec,
        patch("scantpaper.savethread.pathlib.Path.unlink"),
        patch("scantpaper.savethread._post_save_hook"),
    ):
        mock_exec.return_value.returncode = returncode
        mock_exec.return_value.stderr = stderr

        mock_thread_instance.do_save_tiff(request)

    errors = [
        call.args[0]
        for call in mock_thread_instance.responses.put.call_args_list
        if call.args[0].type.name == "ERROR"
    ]
    assert bool(errors) is expects_error


@pytest.mark.parametrize(
    ("returncode", "stderr", "expects_error"),
    [
        (0, "", False),
        (0, None, False),
        (0, "warning", True),
        (1, "", True),
        (-1, "", True),
    ],
    ids=["clean", "no-stderr", "stderr-only", "rc-one", "rc-minus-one"],
)
def test_save_pdf_ps_error_conditions(
    mock_thread_instance: MockSaveThread,
    mock_page_instance: MagicMock,
    *,
    returncode: int,
    stderr: str | None,
    expects_error: bool,
) -> None:
    """The pdf2ps failure check reacts to either a non-zero code or stderr."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {
        "dir": "/tmp",
        "path": "/tmp/output.pdf",
        "list_of_pages": [1],
        "metadata": {"datetime": dt.datetime.now(_LOCAL_TZ)},
        "options": {"ps": "/tmp/output.ps", "pstool": "pdf2ps"},
        "pidfile": "pidfile",
    }
    request = Request("save_pdf", (options,), mock_thread_instance.responses)

    with (
        patch("scantpaper.savethread.tempfile.TemporaryDirectory"),
        patch("scantpaper.savethread.tempfile.NamedTemporaryFile"),
        patch("scantpaper.savethread.open", mock_open()),
        patch("scantpaper.savethread.img2pdf.convert", return_value=b"pdf_data"),
        patch("scantpaper.savethread.ocrmypdf.api._pdf_to_hocr"),
        patch("scantpaper.savethread.ocrmypdf.api._hocr_to_ocr_pdf"),
        patch("scantpaper.savethread._fix_pdf_metadata"),
        patch("scantpaper.savethread.os.remove"),
        patch("scantpaper.savethread._set_timestamp"),
        patch("scantpaper.savethread._post_save_hook"),
        patch("scantpaper.savethread.pathlib.Path"),
        patch("scantpaper.savethread.exec_command") as mock_exec,
    ):
        mock_exec.return_value.returncode = returncode
        mock_exec.return_value.stderr = stderr

        mock_thread_instance.do_save_pdf(request)

    errors = [
        call.args[0]
        for call in mock_thread_instance.responses.put.call_args_list
        if call.args[0].type.name == "ERROR"
    ]
    assert bool(errors) is expects_error


def test_save_image_marks_the_pages_saved(
    mock_thread_instance: MockSaveThread, mock_page_instance: MagicMock
) -> None:
    """A successful image save flags every page as saved."""
    mock_thread_instance.mock_pages[1] = mock_page_instance
    options = {"path": "/tmp/output.png", "list_of_pages": [1], "options": {}}
    request = Request("save_image", (options,), mock_thread_instance.responses)
    saved_requests: list[Request] = []

    with (
        patch("scantpaper.savethread._post_save_hook"),
        patch.object(
            mock_thread_instance,
            "do_set_saved",
            side_effect=saved_requests.append,
        ),
    ):
        mock_thread_instance.do_save_image(request)

    assert saved_requests[0].args == ([1], True)


def get_page_size(path: str) -> tuple[float, float]:
    """Get page size from PDF using pikepdf. Returns (width, height) in points."""
    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        width = float(page.MediaBox[2]) - float(page.MediaBox[0])
        height = float(page.MediaBox[3]) - float(page.MediaBox[1])
        return width, height


def _page_content(page: pikepdf.Page) -> bytes:
    """Return a page's decoded content stream bytes."""
    contents = page.obj.get("/Contents")
    return bytes(cast("pikepdf.Stream", contents).read_bytes())


def _form_xobject_streams(
    resources: object, seen: set[tuple[int, int]]
) -> Iterator[bytes]:
    """Yield decoded content streams from recursive Form XObjects."""
    if not isinstance(resources, pikepdf.Dictionary):
        return
    xobjects = resources.get("/XObject")
    if not isinstance(xobjects, pikepdf.Dictionary):
        return
    for obj in dict(xobjects).values():
        if not isinstance(obj, pikepdf.Stream):
            continue
        if obj.get("/Subtype") != pikepdf.Name("/Form"):
            continue
        key = obj.objgen if obj.objgen != (0, 0) else (id(obj), 0)
        if key in seen:
            continue
        seen.add(key)
        yield bytes(obj.read_bytes())
        yield from _form_xobject_streams(obj.get("/Resources"), seen)


def _page_content_streams(page: pikepdf.Page) -> list[bytes]:
    """Return the page content and every Form XObject content stream."""
    forms = _form_xobject_streams(page.obj.get("/Resources"), set())
    return [_page_content(page), *forms]


def _has_rotated_text(content: bytes) -> bool:
    """Return whether text is rotated by a Tm or a surrounding cm."""
    if not re.search(rb"\bBT\b", content):
        return False
    pattern = re.compile(
        rb"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)"
        rb"\s+([-\d.]+)\s+([-\d.]+)\s+(?:Tm|cm)"
    )
    for match in pattern.finditer(content):
        _a, b, c, _d, _e, _f = (float(value) for value in match.groups())
        if abs(b) > 1e-6 or abs(c) > 1e-6:
            return True
    return False


def _create_large_bilevel_image(font_path: str | None = None) -> Image.Image:
    """Create a page-sized bilevel image with enough content for JBIG2.

    OCRmyPDF's PDF/A step inlines very small images, which would leave the
    post-embed JBIG2 pass nothing to convert, so the codec tests use a
    realistically sized page.
    """
    image = Image.new("1", (2480, 3508), 1)
    draw = ImageDraw.Draw(image)
    font = load_font_from(font_path, 120)
    for line in range(10):
        draw.text(
            (120, 200 + line * 300),
            "scantpaper JBIG2 test page",
            fill=0,
            font=font,
        )
    return image


@pytest.fixture(scope="session")
def large_bilevel_pbm(test_font_path: str | None) -> Iterator[str]:
    """Return a session-scoped page-sized bilevel PBM."""
    fd, path = tempfile.mkstemp(suffix=".pbm")
    os.close(fd)
    _create_large_bilevel_image(test_font_path).save(path, "PPM")
    yield path
    pathlib.Path(path).unlink()


def _bilevel_canary_expectation(
    *, jbig2: bool, ghostscript_rewrites: bool
) -> tuple[dict[str, object], frozenset[str], bool]:
    """Return the canary's save options, acceptable codecs, and restore flag.

    The expectation is selected from the runtime capabilities rather than a
    per-distribution table: an installed JBIG2 encoder lets the canary ask for
    JBIG2 and accept either bilevel codec, while a Ghostscript that rewrites
    bilevel images to Flate makes the Group 4 restore path mandatory. The
    universal invariant is the same in every case: the saved image is Group 4
    or JBIG2, never Flate.
    """
    acceptable = {"/CCITTFaxDecode"}
    if jbig2:
        acceptable.add("/JBIG2Decode")
        return (
            {"bilevel compression": "jb2"},
            frozenset(acceptable),
            (ghostscript_rewrites),
        )
    return {}, frozenset(acceptable), ghostscript_rewrites


def _save_bilevel_pages(
    slist: Document, output: str, options: dict[str, object]
) -> None:
    """Save the imported pages of ``slist`` to ``output``."""
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=output,
        list_of_pages=[slist.data[0][2]],
        options=options,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()


def _save_bilevel_page(
    source: str,
    *,
    db_name: str,
    output: str,
    options: dict[str, object],
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Import ``source`` and save it to ``output`` through the real pipeline."""
    slist = Document(db=db_name)
    import_in_mainloop(slist, [source])
    _save_bilevel_pages(slist, output, options)


def test_create_large_bilevel_image_is_page_sized() -> None:
    """The canary's synthetic page is a page-sized bilevel image."""
    image = _create_large_bilevel_image()
    assert image.mode == "1"
    assert image.size == (2480, 3508)
    assert image.getextrema() == (0, 1), "page has text and paper"


def test_bilevel_canary_expectation_follows_capabilities() -> None:
    """The canary selects its request and codecs from the runtime probes."""
    group4 = frozenset({"/CCITTFaxDecode"})
    either = frozenset({"/CCITTFaxDecode", "/JBIG2Decode"})
    assert _bilevel_canary_expectation(jbig2=True, ghostscript_rewrites=True) == (
        {"bilevel compression": "jb2"},
        either,
        True,
    )
    assert _bilevel_canary_expectation(jbig2=True, ghostscript_rewrites=False) == (
        {"bilevel compression": "jb2"},
        either,
        False,
    )
    assert _bilevel_canary_expectation(jbig2=False, ghostscript_rewrites=True) == (
        {},
        group4,
        True,
    )
    assert _bilevel_canary_expectation(jbig2=False, ghostscript_rewrites=False) == (
        {},
        group4,
        False,
    )


def _ccitt_group(parms: object) -> str:
    """Return ``Group4`` for a negative CCITT ``/K``, otherwise ``Group3``.

    ``/DecodeParms`` is a dictionary for a bare filter and an array when the
    filter itself is an array (img2pdf's XObject form).
    """
    if isinstance(parms, pikepdf.Array):
        entries: list[object] = [parms[i] for i in range(len(parms))]
    elif parms is None:
        entries = []
    else:
        entries = [parms]
    for entry in entries:
        if isinstance(entry, pikepdf.Dictionary):
            k = entry.get("/K")
            if k is not None and int(k) < 0:
                return "Group4"
    return "Group3"


def get_pdf_image_codecs(path: str) -> list[str]:
    """Return the codecs used by every image, whether XObject or inline.

    A CCITT image is reported additionally as ``Group4`` or ``Group3`` so tests
    can distinguish the two, whether the image survives as an XObject (its
    ``/DecodeParms`` carries ``/K``) or is inlined into the content stream
    (shortened filter ``/F/CCF``).
    """
    codecs: list[str] = []
    with pikepdf.open(path) as pdf:
        for page in pdf.pages:
            images = page_images(page)
            for key in images:
                stream = cast("pikepdf.Stream", images[key])
                img = pikepdf.PdfImage(stream)
                filters = [str(f) for f in img.filters]
                codecs.extend(filters)
                if "/CCITTFaxDecode" in filters:
                    codecs.append(_ccitt_group(stream.get("/DecodeParms")))
            content = _page_content(page)
            if b"/F/CCF" in content:
                codecs.append("/CCITTFaxDecode")
                codecs.append(
                    "Group4" if re.search(rb"/K\s*-1\b", content) else "Group3"
                )
    return codecs


def _page_image_xobjects(page: pikepdf.Page) -> list[pikepdf.Stream]:
    """Return the image XObject streams referenced by a page."""
    resources = page.obj.get("/Resources")
    xobjects = resources.get("/XObject")
    return [
        obj
        for _key, obj in xobjects.items()
        if isinstance(obj, pikepdf.Stream)
        and obj.get("/Subtype") == pikepdf.Name("/Image")
    ]


def get_raw_image_streams(path: str) -> list[bytes]:
    """Return the raw (undecoded) bytes of each XObject image in a PDF."""
    with pikepdf.open(path) as pdf:
        return [
            bytes(obj.read_raw_bytes())
            for page in pdf.pages
            for obj in _page_image_xobjects(page)
        ]


def _strip_trailing_eoi(data: bytes) -> bytes:
    """Drop redundant JPEG end-of-image markers some writers append."""
    while data.endswith(b"\xff\xd9"):
        data = data[:-2]
    return data


def test_ccitt_group_from_decodeparms() -> None:
    """Group 4 is detected from a bare or array-wrapped DecodeParms /K."""
    assert _ccitt_group(None) == "Group3"
    assert _ccitt_group(pikepdf.Dictionary(K=0)) == "Group3"
    assert _ccitt_group(pikepdf.Dictionary(K=-1)) == "Group4"
    assert _ccitt_group(pikepdf.Array([pikepdf.Dictionary(K=-1)])) == "Group4"
    assert _ccitt_group(pikepdf.Array([pikepdf.Dictionary(K=0)])) == "Group3"
    assert _ccitt_group(pikepdf.Name("/NotADictionary")) == "Group3"


def test_form_xobject_streams_skip_non_forms_and_cycles() -> None:
    """Only Form XObjects are yielded, once, including nested resources."""
    pdf = pikepdf.new()
    form = pdf.make_stream(b"q 1 0 0 1 0 0 cm Q")
    form["/Subtype"] = pikepdf.Name("/Form")
    image = pdf.make_stream(b"\x00")
    image["/Subtype"] = pikepdf.Name("/Image")
    form["/Resources"] = pikepdf.Dictionary(
        XObject=pikepdf.Dictionary(
            Image=image,
            NotAStream=pikepdf.Name("/Foo"),
            Again=form,
        )
    )
    resources = pikepdf.Dictionary(
        XObject=pikepdf.Dictionary(Form=form, NotADictionary=pikepdf.Name("/Foo"))
    )

    assert list(_form_xobject_streams(resources, set())) == [b"q 1 0 0 1 0 0 cm Q"]
    assert list(_form_xobject_streams(pikepdf.Name("/NoResources"), set())) == []
    assert list(_form_xobject_streams(pikepdf.Dictionary(), set())) == []
    assert (
        list(
            _form_xobject_streams(
                pikepdf.Dictionary(XObject=pikepdf.Name("/No")), set()
            )
        )
        == []
    )


def test_has_rotated_text_ignores_non_text_content() -> None:
    """A content stream without BT is not treated as rotated text."""
    assert not _has_rotated_text(b"0 0 m 10 10 l S")


def test_get_pdf_image_codecs_ccitt_xobject(tmp_path: pathlib.Path) -> None:
    """A CCITT Group 4 XObject is reported from its DecodeParms.

    This covers the XObject form independently of whether ocrmypdf inlines the
    bilevel image in the content stream.
    """
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(72, 72))
    page.obj["/Contents"] = pdf.make_stream(b"")
    image = pdf.make_stream(b"\x00")
    image["/Type"] = pikepdf.Name("/XObject")
    image["/Subtype"] = pikepdf.Name("/Image")
    image["/Width"] = 1
    image["/Height"] = 1
    image["/BitsPerComponent"] = 1
    image["/ColorSpace"] = pikepdf.Name("/DeviceGray")
    image["/Filter"] = pikepdf.Name("/CCITTFaxDecode")
    image["/DecodeParms"] = pikepdf.Dictionary(Columns=1, Rows=1, K=-1, BlackIs1=True)
    page.obj["/Resources"] = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image))
    path = tmp_path / "ccitt.pdf"
    pdf.save(str(path))
    assert get_pdf_image_codecs(str(path)) == ["/CCITTFaxDecode", "Group4"]


@pytest.mark.parametrize(
    ("k", "group"),
    [(-1, "Group4"), (0, "Group3")],
)
def test_get_pdf_image_codecs_inline_ccitt(
    tmp_path: pathlib.Path, k: int, group: str
) -> None:
    """An inlined CCITT image is reported from its shortened filter.

    Ghostscript inlines small bilevel images during OCRmyPDF's PDF/A step.
    That form is not guaranteed by every toolchain, so exercise it directly
    rather than relying on a particular encoder to produce it.
    """
    content = (
        b"q 1 0 0 1 0 0 cm /BI /W 1 /H 1 /BPC 1 /CS /G "
        b"/F/CCF /DP << /K " + str(k).encode() + b" >> ID \x00 EI Q"
    )
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(72, 72))
    page.obj["/Contents"] = pdf.make_stream(content)
    path = tmp_path / f"ccitt-inline-{group}.pdf"
    pdf.save(str(path))
    assert get_pdf_image_codecs(str(path)) == ["/CCITTFaxDecode", group]


@pytest.mark.parametrize("codec", ["/FlateDecode", "/JBIG2Decode", "/DCTDecode"])
def test_get_pdf_image_codecs_other_filters(tmp_path: pathlib.Path, codec: str) -> None:
    """A non-CCITT image reports its filter without a group marker."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(72, 72))
    page.obj["/Contents"] = pdf.make_stream(b"")
    image = pdf.make_stream(b"\x00")
    image["/Type"] = pikepdf.Name("/XObject")
    image["/Subtype"] = pikepdf.Name("/Image")
    image["/Width"] = 1
    image["/Height"] = 1
    image["/BitsPerComponent"] = 1
    image["/ColorSpace"] = pikepdf.Name("/DeviceGray")
    image["/Filter"] = pikepdf.Name(codec)
    page.obj["/Resources"] = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image))
    path = tmp_path / "other.pdf"
    pdf.save(str(path))
    assert get_pdf_image_codecs(str(path)) == [codec]


def test_get_raw_image_streams_returns_xobject_bytes(tmp_path: pathlib.Path) -> None:
    """Only image XObjects are reported, by their raw stream bytes."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(72, 72))
    page.obj["/Contents"] = pdf.make_stream(b"")
    raw = zlib.compress(b"raw-image-bytes")
    image = pdf.make_stream(raw)
    image["/Type"] = pikepdf.Name("/XObject")
    image["/Subtype"] = pikepdf.Name("/Image")
    image["/Width"] = 1
    image["/Height"] = 1
    image["/Filter"] = pikepdf.Name("/FlateDecode")
    form = pdf.make_stream(b"form-bytes")
    form["/Subtype"] = pikepdf.Name("/Form")
    page.obj["/Resources"] = pikepdf.Dictionary(
        XObject=pikepdf.Dictionary(Im0=image, Fm0=form)
    )
    path = tmp_path / "streams.pdf"
    pdf.save(str(path))
    assert get_raw_image_streams(str(path)) == [raw]


@pytest.mark.integration
def test_do_save_pdf(rose_pnm: str, temp_db: object, temp_pdf: object) -> None:
    """Test writing basic PDF."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    with tempfile.TemporaryDirectory() as tdir:
        _number, _thumb, page_id = thread.add_page(
            Page(
                filename=rose_pnm,
                dir=tdir,
                delete=True,
                format="Portable anymap",
                resolution=(POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch"),
                width=70,
                height=46,
            ),
        )
        options = {
            "dir": tdir,
            "path": temp_pdf.name,
            "list_of_pages": [page_id],
            "options": {},
        }
        request = Request("save_pdf", (options,), queue.Queue())
        thread.do_save_pdf(request)
        width, height = get_page_size(temp_pdf.name)
        assert (width, height) == pytest.approx((70, 46), 0.1), "valid PDF created"


@pytest.mark.integration
def test_save_pdf_end_to_end(
    rose_pnm: str,
    temp_db: object,
    temp_pdf: object,
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test writing basic PDF."""
    slist = Document(db=temp_db.name)

    asserts = 0

    def import_files_started_cb(response: object) -> None:
        nonlocal asserts
        assert response.request.process in ["get_file_info", "import_file"]
        asserts += 1

    def import_files_finished_cb(_response: object) -> None:
        nonlocal asserts
        assert not slist.thread.pages_saved(), "pages not tagged as saved"
        asserts += 1
        mlp.quit()

    slist.import_files(
        paths=[rose_pnm],
        started_callback=import_files_started_cb,
        finished_callback=import_files_finished_cb,
    )
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    mlp.run()

    def save_pdf_started_cb(result: object) -> None:
        nonlocal asserts
        assert result.request.process == "save_pdf", "save_pdf"
        asserts += 1

    def save_pdf_finished_cb(_result: object) -> None:
        nonlocal asserts
        width, height = get_page_size(temp_pdf.name)
        assert (width, height) == pytest.approx((70, 46), 0.1), "valid PDF created"
        assert slist.thread.pages_saved(), "pages tagged as saved"
        asserts += 1
        mlp.quit()

    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={
            "post_save_hook": "pdftoppm %i test",
        },
        started_callback=save_pdf_started_cb,
        finished_callback=save_pdf_finished_cb,
    )
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    mlp.run()
    assert asserts == 5, "ran all callbacks"

    img = Image.open("test-1.ppm")
    assert img.format == "PPM", "ran post-save hook on pdf"
    assert img.size == (146, 96), "post-save hook dimensions"

    #########################

    clean_up_files(["test-1.ppm"])


@requires_locale(DE_LOCALE, locale.LC_CTYPE)
@pytest.mark.integration
def test_save_pdf_with_locale(
    rose_pnm: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test with non-English locale."""
    locale.setlocale(locale.LC_CTYPE, DE_LOCALE)

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=mlp.quit,
    )
    mlp.run()

    width, height = get_page_size(temp_pdf.name)
    assert (width, height) == pytest.approx((70, 46), 0.1), "valid PDF created"


@pytest.mark.integration
def test_save_pdf_with_error(
    rose_pnm: str,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    read_only_session: SimpleNamespace,
) -> None:
    """Test saving a PDF and triggering an error."""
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
        slist.save_pdf(
            path=temp_pdf.name,
            list_of_pages=[slist.data[0][2]],
            error_callback=error_callback1,
        )
        mlp.run()

        def error_callback2(_response: Response) -> None:
            assert True, "save_pdf caught error injected in queue"
            nonlocal asserts
            asserts += 1
            mlp.quit()

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        slist.save_pdf(
            path=temp_pdf.name,
            list_of_pages=[slist.data[0][2]],
            error_callback=error_callback2,
        )
        mlp.run()

        assert asserts == 2, "ran all callbacks"


@pytest.mark.integration
def test_save_pdf_different_resolutions(
    temp_png: object,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test saving a PDF with different resolutions in the height and width directions."""
    # Create test image
    subprocess.run(
        [config.CONVERT_COMMAND, "rose:", "-density", "100x200", temp_png.name],
        check=True,
    )

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_png.name])

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    width, height = get_page_size(temp_pdf.name)
    assert (width, height) == pytest.approx((50.4, 16.56), 0.1), "valid PDF created"


@requires_tool("qpdf")
@pytest.mark.integration
def test_save_encrypted_pdf(
    rose_jpg: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test saving an encrypted PDF."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        options={"user-password": "123"},
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pytest.raises(pikepdf.PasswordError):
        pikepdf.open(temp_pdf.name)


@pytest.mark.integration
def test_save_pdf_with_hocr_end_to_end(
    import_in_mainloop: Callable[..., None],
    set_text_in_mainloop: Callable[[object, str, str], None],
    temp_db: object,
    temp_pdf: object,
    temp_png: object,
    get_page_sync: Callable[..., object],
) -> None:
    """Test writing PDF with text layer from hocr."""
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "label:The quick brown fox",
            "-alpha",
            "Off",
            "-depth",
            "1",
            "-colorspace",
            "Gray",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            "-units",
            "PixelsPerInch",
            "-density",
            "300",
            "-border",
            "20x10",
            temp_png.name,
        ],
        check=True,
    )
    img = Image.open(temp_png.name)
    width, height = img.size

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_png.name])

    hocr = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
    "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <title></title>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8"/>
  <meta name='ocr-system' content='tesseract 5.3.4' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocrx_word ocrp_wconf'/>
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 136 38; ppageno 0; scan_res 300 300'>
   <div class='ocr_carea' id='block_1_1' title="bbox 20 13 115 26">
    <p class='ocr_par' id='par_1_1' lang='eng' title="bbox 20 13 115 26">
     <span class='ocr_line' id='line_1_1' title="bbox 20 13 115 26; baseline 0 -3; x_size 21.25; x_descenders 5.5; x_ascenders 5.25">
      <span class='ocrx_word' id='word_1_1' title='bbox 16 4 36 33; x_wconf 66'>The</span>
      <span class='ocrx_word' id='word_1_2' title='bbox 40 13 115 26; x_wconf 17'>quick brown</span>
      <span class='ocrx_word' id='word_1_3' title='bbox 100 4 118 33; x_wconf 65'>fox</span>
     </span>
    </p>
   </div>
  </div>
 </body>
</html>
"""
    page = get_page_sync(slist.thread, id=1)
    page.import_hocr(hocr)
    set_text_in_mainloop(slist, cast("str", cast("object", 1)), page.text_layer)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    capture = subprocess.check_output(["pdftotext", temp_pdf.name, "-"], text=True)
    assert re.search(  # some tesseract installations find an extra "r"
        r"Thr?e.*quick.*brow[mn].*f", capture, re.DOTALL
    ), "PDF with expected text"

    import_in_mainloop(slist, [temp_pdf.name], timeout=REAL_TOOL_WAIT_MS)

    # Because we cannot reproduce the exact typeface used
    # in the original, we cannot expect to be able to
    # round-trip the text layer. Here, at least we can check
    # that we have scaled the page size correctly.
    page = get_page_sync(slist.thread, id=slist.data[1][2])
    regex = re.search(r"bbox\s0\s0\s(\d+)\s(\d+)", page.export_hocr())
    assert regex is not None, "hOCR contains a page bbox"
    page_width, page_height = int(regex.group(1)), int(regex.group(2))
    assert abs(page_width - width) < 2, "imported page width correct"
    assert abs(page_height - height) < 2, "imported page height correct"


@pytest.mark.integration
def test_save_pdf_with_rotated_text_layer(
    temp_png: object,
    temp_pdf: object,
    temp_db: object,
    tmp_path: pathlib.Path,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
) -> None:
    """A rotated word is rendered rotated in the saved PDF text layer."""
    Image.new("L", (200, 120), 255).save(temp_png.name)
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [temp_png.name])
    page_id = cast("str", slist.data[0][2])

    horizontal = (
        '[{"type": "page", "bbox": [0, 0, 200, 120], "depth": 0}, '
        '{"type": "carea", "bbox": [10, 10, 190, 110], "depth": 1}, '
        '{"type": "para", "bbox": [10, 10, 190, 110], "depth": 2}, '
        '{"type": "line", "bbox": [20, 30, 100, 60], "depth": 3}, '
        '{"type": "word", "bbox": [20, 30, 100, 60], "text": "FLAT", '
        '"depth": 4}]'
    )
    set_text_in_mainloop(slist, page_id, horizontal)
    horizontal_pdf = tmp_path / "horizontal.pdf"
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=str(horizontal_pdf),
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(horizontal_pdf) as pdf:
        streams = _page_content_streams(pdf.pages[0])
    assert not any(_has_rotated_text(content) for content in streams), (
        "horizontal control is unrotated"
    )

    rotated = (
        '[{"type": "page", "bbox": [0, 0, 200, 120], "depth": 0}, '
        '{"type": "carea", "bbox": [10, 10, 190, 110], "depth": 1}, '
        '{"type": "para", "bbox": [10, 10, 190, 110], "depth": 2}, '
        '{"type": "line", "bbox": [20, 30, 100, 60], "depth": 3}, '
        '{"type": "word", "bbox": [20, 30, 100, 60], "text": "FLAT", '
        '"depth": 4}, '
        '{"type": "word", "bbox": [120, 10, 160, 100], "text": "UP", '
        '"textangle": 90, "depth": 1}]'
    )
    set_text_in_mainloop(slist, page_id, rotated)
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        streams = _page_content_streams(pdf.pages[0])
    assert any(_has_rotated_text(content) for content in streams), (
        "rotated word has a rotated text transform"
    )

    extracted = subprocess.check_output(["pdftotext", temp_pdf.name, "-"], text=True)
    assert "FLAT" in extracted, "horizontal text remains extractable"
    assert "UP" in extracted, "rotated text remains extractable"


def _pdftotext_word_boxes(path: str) -> list[tuple[str, float, float, float, float]]:
    """Return (text, xMin, yMin, xMax, yMax) for every word pdftotext reports."""
    xml = subprocess.check_output(["pdftotext", "-bbox", path, "-"], text=True)
    boxes: list[tuple[str, float, float, float, float]] = []
    pattern = re.compile(
        r'<word xMin="([\d.]+)" yMin="([\d.]+)" '
        r'xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>'
    )
    for match in pattern.finditer(xml):
        x_1, y_1, x_2, y_2, text = match.groups()
        boxes.append((text, float(x_1), float(y_1), float(x_2), float(y_2)))
    return boxes


@pytest.mark.integration
def test_save_pdf_mixed_angle_flat_layer_keeps_upright_size(
    temp_png: object,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
) -> None:
    """Upright words keep their size when a tall rotated word is present.

    A flat layer with no line structure is wrapped into synthetic lines on
    save. A tall rotated word must not widen the grouping tolerance and pull
    the upright rows into one giant line, which would render them at the
    rotated word's scale and blow up search highlights.
    """
    image_width, image_height = 200, 120
    Image.new("L", (image_width, image_height), 255).save(temp_png.name)
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [temp_png.name])
    page_id = cast("str", slist.data[0][2])

    # Three upright rows (15 px tall) plus one tall rotated word (110 px).
    layer = (
        '[{"type": "page", "bbox": [0, 0, 200, 120], "depth": 0}, '
        '{"type": "word", "bbox": [10, 10, 60, 25], "text": "aa", "depth": 1}, '
        '{"type": "word", "bbox": [70, 10, 120, 25], "text": "bb", "depth": 1}, '
        '{"type": "word", "bbox": [10, 40, 60, 55], "text": "cc", "depth": 1}, '
        '{"type": "word", "bbox": [70, 40, 120, 55], "text": "dd", "depth": 1}, '
        '{"type": "word", "bbox": [10, 70, 60, 85], "text": "ee", "depth": 1}, '
        '{"type": "word", "bbox": [70, 70, 120, 85], "text": "ff", "depth": 1}, '
        '{"type": "word", "bbox": [175, 5, 195, 115], "text": "RR", '
        '"textangle": 90, "depth": 1}]'
    )
    set_text_in_mainloop(slist, page_id, layer)
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page_height_pt = get_page_size(temp_pdf.name)[1]
    points_per_px = page_height_pt / image_height
    upright_source_pt = 15 * points_per_px

    words = _pdftotext_word_boxes(temp_pdf.name)
    upright = [box for box in words if box[0] in {"aa", "bb", "cc", "dd", "ee", "ff"}]
    assert len(upright) == 6, "all upright words extract"
    for _text, _x_1, y_1, _x_2, y_2 in upright:
        height = y_2 - y_1
        assert height <= 2.5 * upright_source_pt, (
            f"upright word ({height:.1f}pt) should stay near its source size "
            f"({upright_source_pt:.1f}pt), not the rotated word's scale"
        )

    with pikepdf.open(temp_pdf.name) as pdf:
        streams = _page_content_streams(pdf.pages[0])
    assert any(_has_rotated_text(content) for content in streams), (
        "the rotated word is still rendered rotated"
    )


@pytest.mark.xfail(
    reason="ocrmypdf GlyphlessFont + PDF/A conversion mangles non-ASCII text extraction"
)
@pytest.mark.integration
def test_save_pdf_with_utf8(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_text_in_mainloop: Callable[[object, str, str], None],
) -> None:
    """Test writing PDF with utf8 in text layer."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    set_text_in_mainloop(
        slist,
        cast("str", cast("object", 1)),
        '[{"bbox": [0, 0, 422, 61], "type": "page", "depth": 0}, '
        '{"bbox": [1, 14, 420, 59], "type": "column", "depth": 1}, '
        '{"bbox": [1, 14, 420, 59], "type": "line", "depth": 2}, '
        '{"bbox": [1, 14, 20, 48], "type": "word", "text": "пени", "depth": 3}, '
        '{"bbox": [21, 14, 50, 48], "type": "word", "text": "способствовала", "depth": 3}, '
        '{"bbox": [51, 14, 77, 48], "type": "word", "text": "сохранению", "depth": 3}]',
    )

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    out = subprocess.check_output(["pdftotext", temp_pdf.name, "-"], text=True)
    assert re.search(r"пени\s*способствовала\s*сохранению", out) is not None, (
        "PDF with expected text"
    )


@pytest.mark.integration
def test_save_pdf_with_1bpp(
    temp_pbm: object,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test writing PDF with a 1bpp image."""
    subprocess.run(
        [config.CONVERT_COMMAND, "magick:netscape", temp_pbm.name], check=True
    )

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_pbm.name])

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    subprocess.run(["pdfimages", temp_pdf.name, "x"], check=True)
    img = Image.open(next(pathlib.Path().glob("x-000.p*m")))
    assert img.mode == "1", "PDF with 1bpp created"
    assert "/CCITTFaxDecode" in get_pdf_image_codecs(temp_pdf.name), (
        "auto-selected bilevel page embedded with Group 4"
    )
    assert "Group4" in get_pdf_image_codecs(temp_pdf.name), "CCITT Group 4, not G3"

    #########################

    clean_up_files(cast("list[str]", pathlib.Path().glob("x-000.p*m")))


@pytest.mark.integration
def test_save_pdf_g4(
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test writing PDF with group 4 compression."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={
            "compression": "g4",
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    subprocess.run(["pdfimages", temp_pdf.name, "x"], check=True)
    img = Image.open(next(pathlib.Path().glob("x-000.p*m")))
    assert img.mode == "1", "PDF with 1bpp created from 8-bit image"
    assert "/CCITTFaxDecode" in get_pdf_image_codecs(temp_pdf.name), (
        "explicit Group 4 page embedded with CCITT Group 4"
    )
    assert "Group4" in get_pdf_image_codecs(temp_pdf.name), "CCITT Group 4, not G3"

    #########################

    clean_up_files(cast("list[str]", pathlib.Path().glob("x-000.p*m")))


@pytest.mark.integration
def test_save_pdf_g4_alpha(
    temp_tif: object,
    temp_png: object,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[..., None],
) -> None:
    """Test writing PDF with group 4 compression."""
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "rose:",
            "-define",
            "tiff:rows-per-strip=1",
            "-compress",
            "group4",
            temp_tif.name,
        ],
        check=True,
    )

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_tif.name], timeout=REAL_TOOL_WAIT_MS)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={
            "compression": "g4",
        },
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    subprocess.run(
        [
            "gs",
            "-q",
            "-dNOPAUSE",
            "-dBATCH",
            "-sDEVICE=pnggray",
            "-g70x46",
            "-dPDFFitPage",
            "-dUseCropBox",
            f"-sOutputFile={temp_png.name}",
            temp_pdf.name,
        ],
        check=True,
    )
    example = subprocess.check_output(
        [
            config.CONVERT_COMMAND,
            temp_png.name,
            "-depth",
            "1",
            "-alpha",
            "off",
            "txt:-",
        ],
        text=True,
    )
    expected = subprocess.check_output(
        [
            config.CONVERT_COMMAND,
            temp_tif.name,
            "-depth",
            "1",
            "-alpha",
            "off",
            "txt:-",
        ],
        text=True,
    )
    assert example == expected, "valid G4 PDF created from multi-strip TIFF"


@pytest.mark.integration
def test_save_pdf_auto_colour_is_jpeg(
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Automatic compression embeds a continuous-tone page as JPEG."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={"quality": 75},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert "/DCTDecode" in get_pdf_image_codecs(temp_pdf.name), "colour page as JPEG"


@pytest.mark.integration
def test_save_pdf_low_colour_depth_grayscale_is_flate(
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[..., None],
) -> None:
    """Automatic compression embeds a posterised grayscale page as Flate."""
    with tempfile.NamedTemporaryFile(suffix=".tif") as src:
        image = Image.new("L", (64, 64))
        image.putdata([(i % 8) * 36 for i in range(64 * 64)])
        image.save(src.name)
        slist = Document(db=temp_db.name)
        import_in_mainloop(slist, [src.name], timeout=REAL_TOOL_WAIT_MS)
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        slist.save_pdf(
            path=temp_pdf.name,
            list_of_pages=[slist.data[0][2]],
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/FlateDecode" in codecs, "posterised page written losslessly"
    assert "/DCTDecode" not in codecs, "posterised page not JPEG"


@pytest.mark.integration
def test_save_pdf_quality_shrinks_jpeg_stream(
    rose_png: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """A lower JPEG quality produces a smaller embedded image stream."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    sizes = {}
    for quality in (20, 95):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as out:
            mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
            slist.save_pdf(
                path=out.name,
                list_of_pages=[slist.data[0][2]],
                options={"quality": quality},
                finished_callback=lambda _response, mlp=mlp: mlp.quit(),
            )
            mlp.run()
            streams = get_raw_image_streams(out.name)
            assert streams, "PDF contains an image"
            sizes[quality] = sum(len(stream) for stream in streams)
    assert sizes[20] < sizes[95], "lower quality stream is smaller"


@requires_pillow_feature("jpg_2000", "JPEG 2000")
@pytest.mark.integration
def test_save_pdf_jp2(
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """An explicit jp2 save embeds a continuous-tone page as JPEG 2000."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={"compression": "jp2", "quality": 75},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    subprocess.run(["pdfimages", "-all", temp_pdf.name, "x"], check=True)
    with Image.open("x-000.jp2") as img:
        assert img.size == (70, 46), "JPEG 2000 image extracted"
    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/JPXDecode" in codecs, "page as JPEG 2000"
    assert "/DCTDecode" not in codecs, "not JPEG"

    clean_up_files(["x-000.jp2"])


@requires_pillow_feature("jpg_2000", "JPEG 2000")
@pytest.mark.integration
def test_save_pdf_jp2_quality_shrinks_stream(
    rose_png: str,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """A lower jp2 quality produces a smaller embedded image stream."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    sizes = {}
    for quality in (20, 95):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as out:
            mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
            slist.save_pdf(
                path=out.name,
                list_of_pages=[slist.data[0][2]],
                options={"compression": "jp2", "quality": quality},
                finished_callback=lambda _response, mlp=mlp: mlp.quit(),
            )
            mlp.run()
            streams = get_raw_image_streams(out.name)
            assert streams, "PDF contains an image"
            sizes[quality] = sum(len(stream) for stream in streams)
    assert sizes[20] < sizes[95], "lower quality stream is smaller"


@pytest.mark.integration
def test_save_pdf_jp2_bilevel_is_group4(
    temp_pbm: object,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """An explicit jp2 save of a bilevel page stays CCITT Group 4."""
    subprocess.run(
        [config.CONVERT_COMMAND, "magick:netscape", temp_pbm.name], check=True
    )
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [temp_pbm.name])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={"compression": "jp2", "quality": 75},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/CCITTFaxDecode" in codecs, "bilevel page as Group 4"
    assert "Group4" in codecs, "CCITT Group 4, not G3"
    assert "/JPXDecode" not in codecs, "bilevel page not JPEG 2000"


@pytest.mark.integration
def test_save_pdf_jp2_alpha_is_flate(
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """An explicit jp2 save of an image with alpha stays lossless Flate."""
    with tempfile.NamedTemporaryFile(suffix=".png") as alpha:
        subprocess.run(
            [config.CONVERT_COMMAND, "rose:", "-alpha", "set", alpha.name], check=True
        )
        slist = Document(db=temp_db.name)
        import_in_mainloop(slist, [alpha.name])
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        slist.save_pdf(
            path=temp_pdf.name,
            list_of_pages=[slist.data[0][2]],
            options={"compression": "jp2", "quality": 75},
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/JPXDecode" not in codecs, "alpha page not JPEG 2000"


@pytest.mark.integration
def test_save_pdf_flate_stays_flate_through_pdfa(
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """An explicit Flate save survives the PDF/A conversion as Flate."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={"compression": "png"},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/FlateDecode" in codecs, "lossless page stays Flate through PDF/A"
    assert "/DCTDecode" not in codecs, "lossless page not transcoded to JPEG"


@pytest.mark.integration
def test_save_pdf_jpeg_stays_jpeg_through_pdfa(
    rose_jpg: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """An explicit JPEG save survives the PDF/A conversion as JPEG."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={"compression": "jpg"},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/DCTDecode" in codecs, "JPEG page stays JPEG through PDF/A"
    assert "/FlateDecode" not in codecs, "JPEG page not re-encoded losslessly"


@pytest.mark.slow
@pytest.mark.integration
def test_bilevel_page_keeps_a_bilevel_codec(
    large_bilevel_pbm: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """A bilevel page is saved as Group 4 or JBIG2, never Flate.

    The expectation is selected from the installed toolchain, so the same
    invariant proves both a Ghostscript that rewrites bilevel images to Flate
    (the restore path) and one that keeps Group 4 natively.
    """
    jbig2 = jbig2_available()
    ghostscript_rewrites = _ghostscript_rewrites_bilevel_to_flate(ghostscript_version())
    options, acceptable_codecs, restore_expected = _bilevel_canary_expectation(
        jbig2=jbig2, ghostscript_rewrites=ghostscript_rewrites
    )
    _save_bilevel_page(
        large_bilevel_pbm,
        db_name=temp_db.name,
        output=temp_pdf.name,
        options=options,
        import_in_mainloop=import_in_mainloop,
    )

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert set(codecs) & acceptable_codecs, (
        f"expected one of {sorted(acceptable_codecs)} with jbig2={jbig2} and "
        f"ghostscript_rewrites={restore_expected}"
    )
    assert "/FlateDecode" not in codecs, "bilevel page never left as Flate"


@pytest.mark.slow
@requires_jbig2()
@pytest.mark.integration
def test_bilevel_page_saved_as_jbig2_is_smaller_than_g4(
    large_bilevel_pbm: str,
    temp_db: object,
    tmp_path: pathlib.Path,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Explicit JBIG2 embeds the page as JBIG2 and shrinks it versus Group 4."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [large_bilevel_pbm])
    sizes: dict[str, int] = {}
    codecs: dict[str, list[str]] = {}
    for compression in ("g4", "jb2"):
        output = str(tmp_path / f"bilevel-{compression}.pdf")
        _save_bilevel_pages(slist, output, {"compression": compression})
        streams = get_raw_image_streams(output)
        assert streams, "PDF contains an image"
        sizes[compression] = sum(len(stream) for stream in streams)
        codecs[compression] = get_pdf_image_codecs(output)

    assert "/JBIG2Decode" in codecs["jb2"], "explicit jb2 embedded as JBIG2"
    assert "/CCITTFaxDecode" not in codecs["jb2"], "jb2 save is not Group 4"
    assert "/CCITTFaxDecode" in codecs["g4"], "g4 save is Group 4"
    assert sizes["jb2"] < sizes["g4"], "JBIG2 stream smaller than Group 4"


@pytest.mark.slow
@pytest.mark.integration
def test_bilevel_page_jb2_without_encoder_falls_back_to_g4(
    large_bilevel_pbm: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A jb2 request without the encoder degrades to Group 4, not an error."""
    monkeypatch.setattr("scantpaper.savethread.jbig2_available", lambda: False)
    _save_bilevel_page(
        large_bilevel_pbm,
        db_name=temp_db.name,
        output=temp_pdf.name,
        options={"compression": "jb2"},
        import_in_mainloop=import_in_mainloop,
    )

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/CCITTFaxDecode" in codecs, "fell back to Group 4"
    assert "Group4" in codecs, "CCITT Group 4, not G3"
    assert "/JBIG2Decode" not in codecs, "no JBIG2 without the encoder"


@pytest.mark.slow
@pytest.mark.integration
def test_auto_palette_page_is_indexed_flate(
    tmp_path: pathlib.Path,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """A low-colour page saves as indexed Flate and the PDF/A step keeps it."""
    source = tmp_path / "form.png"
    image = Image.new("RGB", (2480, 3508), (248, 249, 251))
    draw = ImageDraw.Draw(image)
    for y in range(80, 3400, 120):
        draw.line([(200, y), (2200, y)], fill=(30, 90, 160), width=6)
    for y in range(140, 3400, 120):
        draw.rectangle([300, y - 30, 1600, y + 10], fill=(40, 40, 40))
    image.save(source)

    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [str(source)])
    _save_bilevel_pages(slist, temp_pdf.name, {"compression": "auto", "quality": 75})

    with pikepdf.open(temp_pdf.name) as pdf:
        page = pdf.pages[0]
        images = _page_image_xobjects(page)
        assert images, "page has an image XObject"
        stream = images[0]
        assert stream.get("/Filter") == pikepdf.Name("/FlateDecode")
        colour_space = stream.get("/ColorSpace")
        assert isinstance(colour_space, pikepdf.Array)
        assert colour_space[0] == pikepdf.Name("/Indexed")


@requires_jbig2()
@pytest.mark.integration
def test_save_pdf_auto_jbig2_preference_keeps_jpeg(
    rose_png: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """The bilevel preference never switches continuous-tone pages from JPEG."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_png])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        options={"bilevel compression": "jb2", "quality": 75},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    codecs = get_pdf_image_codecs(temp_pdf.name)
    assert "/DCTDecode" in codecs, "continuous-tone page stays JPEG"
    assert "/JBIG2Decode" not in codecs, "continuous-tone page not JBIG2"


@pytest.mark.integration
def test_save_pdf_auto_imported_jpeg_verbatim(
    rose_jpg: str,
    temp_db: object,
    temp_pdf: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """An unmodified imported JPEG is embedded without re-encoding under auto."""
    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [rose_jpg])
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    original = pathlib.Path(rose_jpg).read_bytes()
    streams = get_raw_image_streams(temp_pdf.name)
    assert len(streams) == 1, "one embedded image stream"
    assert _strip_trailing_eoi(streams[0]) == _strip_trailing_eoi(original), (
        "original JPEG bytes embedded verbatim (not re-encoded)"
    )


@pytest.mark.integration
def test_save_pdf_with_metadata(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF with metadata."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "metadata title",
        "subject": "",
    }
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        options={"set_timestamp": True},
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        docinfo = pdf.docinfo or {}
        assert docinfo.get("/Title") == "metadata title", "metadata title in PDF"
        assert "/Subject" not in docinfo or docinfo["/Subject"] != "", (
            "don't add blank metadata"
        )
        creationdate = str(cast("dict[str, object]", docinfo).get("/CreationDate", ""))
        assert "20160210" in creationdate, "metadata CreationDate in PDF"
    stb = pathlib.Path(temp_pdf.name).stat()
    assert dt.datetime.fromtimestamp(stb.st_mtime, tz=dt.timezone.utc) == dt.datetime(
        2016, 2, 10, 0, 0, 0, tzinfo=dt.timezone.utc
    ), "timestamp"


@pytest.mark.integration
def test_save_pdf_without_title_has_no_placeholder_title(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF without title gets no placeholder title."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
    }
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        docinfo = pdf.docinfo or {}
        assert "/Title" not in docinfo, "no placeholder title in docinfo"
        with pdf.open_metadata() as md:
            assert "dc:title" not in md, "no placeholder title in XMP"
    pdfinfo = subprocess.run(
        ["pdfinfo", temp_pdf.name], capture_output=True, text=True, check=True
    )
    assert "Title:" not in pdfinfo.stdout, "no placeholder title in pdfinfo"


@pytest.mark.integration
def test_save_pdf_with_title_retains_title_in_xmp(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF with title retains it in docinfo and XMP."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "metadata title",
    }
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        docinfo = pdf.docinfo or {}
        assert docinfo.get("/Title") == "metadata title", "metadata title in docinfo"
        with pdf.open_metadata() as md:
            assert md.get("dc:title") == "metadata title", "metadata title in XMP"


@pytest.mark.integration
def test_save_pdf_creator_branded(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF brands scantpaper as creator, keeping toolchain provenance."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
    }
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        docinfo = pdf.docinfo or {}
        creator = str(cast("dict[str, object]", docinfo).get("/Creator", ""))
        assert creator.startswith("scantpaper v"), "scantpaper first in Creator"
        assert "OCRmyPDF" in creator, "OCRmyPDF provenance retained"
        assert "Tesseract" in creator, "Tesseract provenance retained"
        producer = str(cast("dict[str, object]", docinfo).get("/Producer", ""))
        assert producer.startswith("pikepdf"), "producer untouched"
        with pdf.open_metadata() as md:
            assert md.get("xmp:CreatorTool") == creator, "XMP creator matches docinfo"
            assert str(md.get("pdf:Producer")).startswith("pikepdf"), (
                "XMP producer untouched"
            )
            assert md.get("pdfaid:part") is not None, "PDF/A identification kept"


@pytest.mark.integration
def test_save_pdf_creator_branded_with_title(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF with a title still brands scantpaper as creator."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "metadata title",
    }
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with pikepdf.open(temp_pdf.name) as pdf:
        docinfo = pdf.docinfo or {}
        assert docinfo.get("/Title") == "metadata title", "user title kept"
        creator = str(cast("dict[str, object]", docinfo).get("/Creator", ""))
        assert creator.startswith("scantpaper v"), "branded despite user title"
        assert "OCRmyPDF" in creator, "toolchain provenance retained"
        with pdf.open_metadata() as md:
            assert md.get("dc:title") == "metadata title", "user title in XMP"
            assert md.get("xmp:CreatorTool") == creator, "XMP creator matches docinfo"
            assert md.get("pdfaid:part") is not None, "PDF/A identification kept"


@pytest.mark.integration
def test_save_import_without_title_roundtrip(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test saving without title and re-importing yields no title."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
    }
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    asserts = 0

    def metadata_cb(response: object) -> None:
        assert "title" not in cast("dict[str, object]", response), (
            "no title in re-imported metadata"
        )
        nonlocal asserts
        asserts += 1

    slist2 = Document(db=temp_db.name)
    mlp2 = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist2.import_files(
        paths=[temp_pdf.name],
        metadata_callback=metadata_cb,
        finished_callback=lambda _response: mlp2.quit(),
    )
    mlp2.run()

    assert asserts == 1, "metadata callback ran"


@pytest.mark.integration
def test_save_pdf_with_old_metadata(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF with old metadata."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    metadata = {
        "datetime": dt.datetime(1966, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "title": "metadata title",
    }

    called = False

    def error_callback(_result: object) -> None:
        nonlocal called
        called = True
        mlp.quit()

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        metadata=metadata,
        options={"set_timestamp": True},
        finished_callback=lambda _response: mlp.quit(),
        error_callback=error_callback,
    )
    mlp.run()

    assert called, "caught errors setting timestamp"

    with pikepdf.open(temp_pdf.name) as pdf:
        docinfo = pdf.docinfo or {}
        assert docinfo.get("/Title") == "metadata title", "metadata title in PDF"
        creationdate = str(cast("dict[str, object]", docinfo).get("/CreationDate", ""))
        assert "19660210" in creationdate, "metadata CreationDate in PDF"


@pytest.mark.integration
def test_save_pdf_with_downsample(
    temp_png: object,
    temp_pdf: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test writing PDF with downsampled image."""
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "-density",
            "300",
            "label:The quick brown fox",
            "-alpha",
            "Off",
            "-depth",
            "1",
            "-colorspace",
            "Gray",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            temp_png.name,
        ],
        check=True,
    )

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_png.name])

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    with tempfile.NamedTemporaryFile(suffix=".pdf") as temp_pdf2:
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        slist.save_pdf(
            path=temp_pdf2.name,
            list_of_pages=[slist.data[0][2]],
            options={
                "downsample": True,
                "downsample dpi": 150,
            },
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        assert (
            pathlib.Path(temp_pdf.name).stat().st_size
            > pathlib.Path(temp_pdf2.name).stat().st_size
        ), "downsampled PDF smaller than original"

        subprocess.run(["pdfimages", temp_pdf2.name, "x"], check=True)
        img = Image.open("x-000.pbm")
        assert img.mode == "1", "downsampled"
        assert img.size[0] > 0, "downsampled dimensions"
        assert img.size[1] > 0, "downsampled dimensions"

    clean_up_files(["x-000.pbm"])


@pytest.mark.integration
def test_cancel_save_pdf(
    rose_pnm: str,
    temp_pdf: object,
    temp_db: object,
    temp_jpg: object,
    import_in_mainloop: Callable[[object, list[str]], None],
) -> None:
    """Test writing PDF with downsampled image."""
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [rose_pnm])

    finished_callback = MagicMock()
    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    called = False

    def cancelled_callback(_response: object) -> None:
        nonlocal called
        called = True
        mlp.quit()

    slist.save_pdf(
        path=temp_pdf.name,
        list_of_pages=[slist.data[0][2]],
        finished_callback=finished_callback,
    )
    slist.cancel(cancelled_callback)
    mlp.run()
    finished_callback.assert_not_called()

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


@pytest.mark.integration
def test_import_pdf_without_text_and_resave(
    rose_png: str,
    temp_db: object,
    import_in_mainloop: Callable[..., None],
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Regression test for importing a PDF without a text layer.

    Re-saving it as a PDF would fail with: 'HocrTransform' object has no
    attribute 'width'.
    """
    # Create a PDF from a TIFF (no text layer)
    with (
        tempfile.NamedTemporaryFile(suffix=".pdf") as temp_pdf1,
        tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as temp_pdf2,
    ):
        temp_pdf1.write(img2pdf.convert(rose_png))
        temp_pdf1.flush()

        # Import the PDF without text layer
        slist = Document(db=temp_db.name)
        import_in_mainloop(slist, [temp_pdf1.name], timeout=REAL_TOOL_WAIT_MS)

        assert len(slist.data) == 1, "imported 1 page"

        # Re-save it as PDF - this should not fail
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

        slist.save_pdf(
            path=temp_pdf2.name,
            list_of_pages=[slist.data[0][2]],
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        # Verify the output PDF is valid
        width, height = get_page_size(temp_pdf2.name)
        assert width > 0, "valid PDF created"
        assert height > 0, "valid PDF created"

        clean_up_files([temp_pdf2.name])


@pytest.mark.integration
def test_import_pdf_from_transparent_image_creates_one_page(
    temp_db: object, tmp_path: pathlib.Path
) -> None:
    """Regression test for issue #43: opening a transparent-image PDF.

    Import a single page, not an extra page for the alpha mask. The imported
    page must be the image composited over a white background.
    """
    image = Image.new("LA", (100, 50), (255, 0))
    image.putpixel((5, 5), (0, 255))
    image.putpixel((6, 5), (0, 128))
    png = str(tmp_path / "transparent.png")
    image.save(png)

    with tempfile.NamedTemporaryFile(suffix=".pdf") as temp_pdf:
        temp_pdf.write(img2pdf.convert(png))
        temp_pdf.flush()

        slist = Document(db=temp_db.name)
        error_cb = MagicMock()

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

        slist.import_files(
            paths=[temp_pdf.name],
            error_callback=error_cb,
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        assert len(slist.data) == 1, "exactly one page imported"
        error_cb.assert_not_called()

        page = slist.thread.get_page(id=slist.data[0][2])
        imported = page.image_object.convert("L")
        assert imported.size == (100, 50)
        assert imported.getpixel((5, 5)) == 0, "opaque pixel stays black"
        assert imported.getpixel((6, 5)) == 127, (
            "half-transparent pixel blended with white"
        )
        assert imported.getpixel((0, 0)) == 255, "transparent pixel becomes white"


@pytest.mark.integration
def test_save_pdf_with_empty_text_layer(
    rose_pnm: str, temp_db: object, temp_pdf: object
) -> None:
    """Regression test for saving a PDF with text_layer set to '[]'.

    An empty JSON array, as produced by tesseract when no text is found,
    would fail with: 'HocrTransform' object has no attribute 'width'.
    """
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    with tempfile.TemporaryDirectory() as tdir:
        _number, _thumb, page_id = thread.add_page(
            Page(
                filename=rose_pnm,
                dir=tdir,
                delete=True,
                format="Portable anymap",
                resolution=(POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch"),
                width=70,
                height=46,
                text_layer="[]",
            ),
        )
        options = {
            "dir": tdir,
            "path": temp_pdf.name,
            "list_of_pages": [page_id],
            "options": {},
        }
        request = Request("save_pdf", (options,), queue.Queue())
        thread.do_save_pdf(request)
        width, height = get_page_size(temp_pdf.name)
        assert (width, height) == pytest.approx((70, 46), 0.1), "valid PDF created"


def test_has_rotated_text_distinguishes_translation_from_rotation() -> None:
    """A translation-only text matrix is not mistaken for rotation."""
    assert _has_rotated_text(b"BT 1 0 0 1 10 20 Tm (x) Tj ET") is False
    assert _has_rotated_text(b"BT 0 1 -1 0 10 20 Tm (x) Tj ET") is True

"""Tests for document.py."""

from __future__ import annotations

import datetime as dt
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest.mock
import weakref
from collections import defaultdict
from functools import partial
from types import FunctionType
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, Mock, patch

import gi
import img2pdf
import pytest
from PIL import Image

from scantpaper import config
from scantpaper.basethread import Request
from scantpaper.const import REAL_TOOL_WAIT_MS, VERSION
from scantpaper.dialog.scan import Scan
from scantpaper.docthread import DocThread
from scantpaper.document import Document, _extract_metadata
from scantpaper.helpers import (
    Proc,
    _program_version,
    collate_metadata,
    exec_command,
    expand_metadata_pattern,
)
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.page import Page
from scantpaper.savethread import _bbox2markup, _set_timestamp, prepare_output_metadata
from scantpaper.tests.environment import requires_tool

gi.require_version("Gtk", "4.0")

from gi.repository import (  # noqa: E402
    GLib,
    Gtk,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from scantpaper.payload import DocumentOptions, ResponseInfo


pytestmark = pytest.mark.integration


class _LifetimeMarker:
    """Weak-referenceable marker stored in an options dict."""


class MockResponse:
    """A mock response class."""

    def __init__(self, info: object) -> None:
        """Initialize mock response."""
        self.info = info


class MockThread:
    """A mock thread class."""

    def __init__(self) -> None:
        """Initialize mock thread."""
        self.get_file_info = unittest.mock.Mock()
        self.import_file = unittest.mock.Mock()
        self.import_page = unittest.mock.Mock()
        self.split_page = unittest.mock.Mock()
        self.unpaper = unittest.mock.Mock()
        self.user_defined = unittest.mock.Mock()
        self.undo = unittest.mock.Mock()
        self.redo = unittest.mock.Mock()
        self.get_selection = unittest.mock.Mock()
        self.get_resolution = unittest.mock.Mock()
        self.send = unittest.mock.Mock()


def create_doc() -> Document:
    """Create a mock document instance."""
    with unittest.mock.patch(
        "scantpaper.document.BaseDocument.__init__", return_value=None
    ):
        d = Document()
        d.thread = MockThread()
        d.create_pidfile = unittest.mock.Mock(return_value="pidfile")
        d.dir = "/tmp"
        d.add_page = unittest.mock.Mock()
        d.get_selected_indices = unittest.mock.Mock(return_value=[0])
        d.select = unittest.mock.Mock()
        d.row_changed_signal = "row-changed"
        d.selection_changed_signal = "selection-changed"
        d.get_model = unittest.mock.Mock()
        d.get_selection = unittest.mock.Mock()
        d._data_list = []
        return d


def test_import_files_encrypted() -> None:
    """Test import_files with encrypted file."""
    doc = create_doc()
    password_callback = unittest.mock.Mock(return_value="password")
    doc.import_files(paths=["file.pdf"], password_callback=password_callback)
    kwargs = doc.thread.get_file_info.call_args[1]
    kwargs["finished_callback"](MockResponse({"encrypted": True}))
    assert doc.thread.get_file_info.call_count == 2


def test_import_files_multiple_success() -> None:
    """Test success importing multiple single-page files."""
    doc = create_doc()
    metadata_callback = unittest.mock.Mock()
    finished_callback = unittest.mock.Mock()
    info = [
        {"format": "image", "path": "i1.png", "pages": 1, "title": "T1"},
        {"format": "image", "path": "i2.png", "pages": 1, "title": "T2"},
    ]
    options: DocumentOptions = {
        "metadata_callback": metadata_callback,
        "finished_callback": finished_callback,
        "paths": ["i1.png", "i2.png"],
        "error_callback": None,
    }
    doc._get_file_info_finished_callback2_multiple_files(
        cast("list[dict[str, object]]", cast("object", info)), options
    )
    assert metadata_callback.call_count == 2
    assert doc.thread.import_file.call_count == 2


def test_multiple_files_renumber_once_on_finish() -> None:
    """Test a multi-file import renumbers once at the end of the batch."""
    doc = create_doc()
    finished_callback = unittest.mock.Mock()
    info = [
        {"format": "image", "path": "i1.png", "pages": 1, "title": "T1"},
        {"format": "image", "path": "i2.png", "pages": 1, "title": "T2"},
    ]
    options: DocumentOptions = {
        "finished_callback": finished_callback,
        "paths": ["i1.png", "i2.png"],
        "error_callback": None,
    }
    with unittest.mock.patch.object(doc, "renumber") as mock_renumber:
        doc._get_file_info_finished_callback2_multiple_files(
            cast("list[dict[str, object]]", cast("object", info)), options
        )

        # Only the last import_file carries the batch finished_callback
        last_kwargs = doc.thread.import_file.call_args_list[-1][1]
        assert "finished_callback" in last_kwargs
        last_kwargs["finished_callback"](MockResponse(None))

        assert mock_renumber.call_count == 1
        finished_callback.assert_called_once()


def test_get_file_info_finished_callback2_pagerange() -> None:
    """Test pagerange_callback."""
    doc = create_doc()
    pagerange_callback = unittest.mock.Mock(return_value=(2, 3))
    info = [{"format": "PDF", "path": "f.pdf", "pages": 5}]
    doc._get_file_info_finished_callback2(
        cast("list[dict[str, object]]", cast("object", info)),
        {"pagerange_callback": pagerange_callback},
    )
    assert doc.thread.import_file.call_args[1]["first"] == 2


def test_get_file_info_finished_callback2_no_pagerange() -> None:
    """Test pagerange_callback."""
    doc = create_doc()
    pagerange_callback = unittest.mock.Mock(return_value=(None, 3))
    info = [{"format": "PDF", "path": "f.pdf", "pages": 5}]
    assert (
        doc._get_file_info_finished_callback2(
            cast("list[dict[str, object]]", cast("object", info)),
            {"pagerange_callback": pagerange_callback},
        )
        is None
    )


def test_get_file_info_finished_callback2_session_file() -> None:
    """Test session file handling in get_file_info_finished_callback2."""
    doc = create_doc()
    info = [{"format": "session file", "path": "f.session"}]
    options: DocumentOptions = {"finished_callback": unittest.mock.Mock()}
    with unittest.mock.patch.object(doc, "open_session") as open_session:
        doc._get_file_info_finished_callback2(
            cast("list[dict[str, object]]", cast("object", info)), options
        )
        open_session.assert_called_with(db="f.session", **options)


def test_post_process_rotate() -> None:
    """Test _post_process_rotate."""
    doc = create_doc()
    doc.rotate = unittest.mock.Mock()
    options: DocumentOptions = {
        "rotate": 90,
        "finished_callback": unittest.mock.Mock(),
    }
    doc._post_process_rotate(cast("int", cast("object", "uuid")), options)
    doc.rotate.assert_called()

    updated_page_callback = doc.rotate.call_args[1]["updated_page_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))
        mock_pps.assert_called_with("new_uuid", options)


def test_post_process_unpaper() -> None:
    """Test _post_process_unpaper."""
    doc = create_doc()
    doc.unpaper = unittest.mock.Mock()
    unpaper_obj = unittest.mock.Mock()
    options: DocumentOptions = {
        "unpaper": unpaper_obj,
        "finished_callback": unittest.mock.Mock(),
    }
    doc._post_process_unpaper(cast("int", cast("object", "uuid")), options)
    doc.unpaper.assert_called()

    updated_page_callback = doc.unpaper.call_args[1]["updated_page_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))
        mock_pps.assert_called()


def test_post_process_udt() -> None:
    """Test _post_process_udt."""
    doc = create_doc()
    doc.user_defined = unittest.mock.Mock()
    options: DocumentOptions = {
        "udt": "cmd",
        "finished_callback": unittest.mock.Mock(),
    }
    doc._post_process_udt(cast("int", cast("object", "uuid")), options)
    doc.user_defined.assert_called()
    assert "finished_callback" not in doc.user_defined.call_args[1]

    updated_page_callback = doc.user_defined.call_args[1]["updated_page_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))
        mock_pps.assert_called()


def test_post_process_udt_before_ocr_reports_completion_once() -> None:
    """A tool step does not report scan completion before OCR finishes."""
    doc = create_doc()
    doc.user_defined = unittest.mock.Mock()
    doc.ocr_pages = unittest.mock.Mock()
    finished_callback = unittest.mock.Mock()
    options = {
        "udt": "cmd",
        "ocr": True,
        "engine": "tesseract",
        "language": "eng",
        "finished_callback": finished_callback,
    }

    doc._post_process_scan(cast("int", cast("object", "uuid")), options)

    doc.user_defined.assert_called_once()
    assert "finished_callback" not in doc.user_defined.call_args[1]
    doc.ocr_pages.assert_not_called()
    finished_callback.assert_not_called()

    updated_page_callback = doc.user_defined.call_args[1]["updated_page_callback"]
    updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))

    doc.ocr_pages.assert_called_once()
    finished_callback.assert_not_called()

    ocr_finished_callback = doc.ocr_pages.call_args[1]["finished_callback"]
    ocr_finished_callback(None)

    finished_callback.assert_called_once_with(None)


def test_post_process_udt_only_reports_completion_once() -> None:
    """A tool-only scan completes once through the postprocessing chain."""
    doc = create_doc()
    doc.user_defined = unittest.mock.Mock()
    finished_callback = unittest.mock.Mock()
    options = {"udt": "cmd", "finished_callback": finished_callback}

    doc._post_process_scan(cast("int", cast("object", "uuid")), options)

    doc.user_defined.assert_called_once()
    assert "finished_callback" not in doc.user_defined.call_args[1]
    finished_callback.assert_not_called()

    updated_page_callback = doc.user_defined.call_args[1]["updated_page_callback"]
    updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))

    finished_callback.assert_called_once_with(None)


def test_post_process_ocr() -> None:
    """Test _post_process_ocr."""
    doc = create_doc()
    doc.ocr_pages = unittest.mock.Mock()
    options: DocumentOptions = {
        "ocr": True,
        "engine": "t",
        "language": "l",
        "psm": "7",
        "engine_mode": "lstm",
        "variables": "user_words_file=/tmp/words.txt",
        "finished_callback": unittest.mock.Mock(),
    }
    doc._post_process_ocr(cast("int", cast("object", "uuid")), options)
    doc.ocr_pages.assert_called()
    assert doc.ocr_pages.call_args[1]["variables"] == "user_words_file=/tmp/words.txt"
    assert doc.ocr_pages.call_args[1]["psm"] == "7"
    assert doc.ocr_pages.call_args[1]["engine_mode"] == "lstm"

    ocr_finished_callback = doc.ocr_pages.call_args[1]["finished_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        ocr_finished_callback(None)
        mock_pps.assert_called_with(None, options)


def _captured_options(callback: object) -> dict[str, object]:
    """Return the options captured by a partial or closure callback."""
    if isinstance(callback, partial):
        return cast("dict[str, object]", callback.keywords["options"])
    assert isinstance(callback, FunctionType)
    closure = callback.__closure__ or ()
    cells = dict(zip(callback.__code__.co_freevars, closure, strict=True))
    return cast("dict[str, object]", cells["kwargs"].cell_contents)


def _track_options(options: dict[str, object]) -> weakref.ReferenceType[object]:
    """Track whether an options dict stays alive through a weak marker."""
    marker = _LifetimeMarker()
    options["_lifetime_marker"] = marker
    return weakref.ref(marker)


def test_generated_and_direct_callbacks_stay_out_of_options() -> None:
    """Callbacks are passed separately so their options are refcounted."""
    doc = create_doc()
    doc.split_page(page=1)
    direct_kwargs = doc.thread.split_page.call_args.kwargs
    direct_callback = direct_kwargs["data_callback"]
    direct_options = _captured_options(direct_callback)
    assert "data_callback" not in direct_options

    options_ref = _track_options(direct_options)
    doc.thread.split_page.reset_mock()
    del direct_kwargs, direct_callback, direct_options
    assert options_ref() is None, "direct options released without cyclic GC"


@pytest.mark.parametrize("method", ["unpaper", "user_defined"])
def test_unpaper_and_user_defined_keep_callback_out_of_options(method: str) -> None:
    """The remaining direct methods also avoid a self-referencing options dict."""
    doc = create_doc()
    getattr(doc, method)(page=1)
    thread_method = getattr(doc.thread, method)
    request_kwargs = thread_method.call_args.kwargs
    callback = request_kwargs["data_callback"]
    options = _captured_options(callback)
    assert "data_callback" not in options

    options_ref = _track_options(options)
    thread_method.reset_mock()
    del request_kwargs, callback, options
    assert options_ref() is None, "options released without cyclic GC"


def test_import_file_keeps_callback_out_of_options() -> None:
    """Import callbacks capture the outer options without a cycle."""
    doc = create_doc()
    doc.import_file(info={}, first_page=1, last_page=1)

    request_kwargs = doc.thread.import_file.call_args.kwargs
    callback = request_kwargs["data_callback"]
    options = _captured_options(callback)
    assert "data_callback" not in options

    assert doc.create_pidfile.call_args.args[1] == "import_file"
    options_ref = _track_options(options)
    doc.thread.import_file.reset_mock()
    doc.create_pidfile.reset_mock()
    del request_kwargs, callback, options
    assert options_ref() is None, "options released without cyclic GC"


def test_import_file_continues_without_pidfile() -> None:
    """A failed pidfile leaves the import running without cancellation support."""
    doc = create_doc()
    doc.create_pidfile = unittest.mock.Mock(return_value=None)

    doc.import_file(info={}, first_page=1, last_page=1)

    doc.create_pidfile.assert_called_once()
    assert doc.thread.import_file.call_args.kwargs["pidfile"] is None


def test_file_info_pidfile_uses_process_name() -> None:
    """File information requests name their process in create_pidfile()."""
    doc = create_doc()
    doc.import_files(paths=["file.pdf"])
    assert doc.create_pidfile.call_args.args[1] == "get_file_info"


def test_import_scan_remains_cycle_free() -> None:
    """The copy-based scan callback construction stays cycle-free."""
    doc = create_doc()
    doc.import_scan(resolution=300, rotate=None)

    request_kwargs = doc.thread.import_page.call_args.kwargs
    callback = request_kwargs["data_callback"]
    options = _captured_options(callback)
    assert "data_callback" not in options

    options_ref = _track_options(options)
    doc.thread.import_page.reset_mock()
    del request_kwargs, callback, options
    assert options_ref() is None, "scan options released without cyclic GC"


def test_import_scan() -> None:
    """Test import_scan."""
    doc = create_doc()
    doc.import_scan(resolution=300, rotate=None)
    data_callback = doc.thread.import_page.call_args[1]["data_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        data_callback(MockResponse({"type": "page", "row": [0, 0, "uuid"]}))
        mock_pps.assert_called()


def test_post_process_enforce_depth() -> None:
    """Test _post_process_enforce_depth converts via the threshold handler."""
    doc = create_doc()
    doc.threshold = unittest.mock.Mock()
    options = {
        "enforce_depth": True,
        "depth_threshold": 20,
        "finished_callback": unittest.mock.Mock(),
    }
    doc._post_process_scan(cast("int", cast("object", "uuid")), options)
    doc.threshold.assert_called()
    assert doc.threshold.call_args[1]["threshold"] == 20
    assert doc.threshold.call_args[1]["page"] == "uuid"
    assert "finished_callback" not in doc.threshold.call_args[1]

    updated_page_callback = doc.threshold.call_args[1]["updated_page_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))
        assert mock_pps.call_args[0][0] == "new_uuid"
        chained = mock_pps.call_args[0][1]
        assert "enforce_depth" not in chained, "flag consumed after conversion"
        assert chained["depth_threshold"] == 20
        assert chained["finished_callback"] is options["finished_callback"]


def test_post_process_enforce_depth_runs_before_rotate() -> None:
    """The depth conversion is the first post-process step."""
    doc = create_doc()
    doc.threshold = unittest.mock.Mock()
    doc.rotate = unittest.mock.Mock()
    options = {
        "enforce_depth": True,
        "depth_threshold": 20,
        "rotate": 90,
        "finished_callback": unittest.mock.Mock(),
    }
    doc._post_process_scan(cast("int", cast("object", "uuid")), options)
    doc.threshold.assert_called()
    doc.rotate.assert_not_called()

    updated_page_callback = doc.threshold.call_args[1]["updated_page_callback"]
    with unittest.mock.patch.object(doc, "_post_process_scan") as mock_pps:
        updated_page_callback(MockResponse({"type": "page", "row": [0, 0, "new_uuid"]}))
        mock_pps.assert_called()


def test_post_process_scan_without_enforce_depth() -> None:
    """Imports without the flag do not convert."""
    doc = create_doc()
    doc.threshold = unittest.mock.Mock()
    doc._post_process_scan(
        cast("int", cast("object", "uuid")), {"finished_callback": None}
    )
    doc.threshold.assert_not_called()


def test_split_page() -> None:
    """Test split_page."""
    doc = create_doc()
    doc.split_page(first_page=1, last_page=1)
    data_callback = doc.thread.split_page.call_args[1]["data_callback"]
    data_callback(MockResponse({"type": "page", "row": [0, 0, "uuid"]}))
    doc.add_page.assert_called()


def test_split_page_no_info() -> None:
    """Test split_page with improper input."""
    doc = create_doc()
    logger_callback = unittest.mock.Mock()
    doc.split_page(first_page=1, last_page=1, logger_callback=logger_callback)
    data_callback = doc.thread.split_page.call_args[1]["data_callback"]
    data_callback(MockResponse({}))
    logger_callback.assert_called()


def test_ocr_pages() -> None:
    """Test ocr_pages."""
    doc = create_doc()
    doc.tesseract = unittest.mock.Mock()
    doc.ocr_pages(pages=["uuid"], engine="tesseract")
    doc.tesseract.assert_called()


def test_unpaper_method() -> None:
    """Test unpaper."""
    doc = create_doc()
    doc.unpaper(page="uuid")
    data_callback = doc.thread.unpaper.call_args[1]["data_callback"]
    data_callback(MockResponse({"type": "page", "row": [0, 0, "uuid"]}))
    doc.add_page.assert_called()


def test_unpaper_no_info() -> None:
    """Test unpaper with improper input."""
    doc = create_doc()
    logger_callback = unittest.mock.Mock()
    doc.unpaper(page="uuid", logger_callback=logger_callback)
    data_callback = doc.thread.unpaper.call_args[1]["data_callback"]
    data_callback(MockResponse({}))
    logger_callback.assert_called()


def test_user_defined_method() -> None:
    """Test user_defined method."""
    doc = create_doc()
    doc.user_defined(page="uuid", command="ls")
    data_callback = doc.thread.user_defined.call_args[1]["data_callback"]
    data_callback(MockResponse({"type": "page", "row": [0, 0, "uuid"]}))
    doc.add_page.assert_called()


def test_undo_redo() -> None:
    """Test undo and redo."""
    doc = create_doc()
    # Mock data property using patch.object on Document class
    with unittest.mock.patch.object(
        Document, "data", new_callable=unittest.mock.PropertyMock
    ) as mock_data:
        mock_data.side_effect = lambda *args: (
            doc._data_list if not args else setattr(doc, "_data_list", args[0])
        )

        def mock_send(process: str, *_args: object, **kwargs: object) -> None:
            if process == "undo":
                cast("Callable[..., object]", kwargs["finished_callback"])(
                    MockResponse({"snapshot": "new_data", "selection": [0]})
                )
            elif process == "redo":
                cast("Callable[..., object]", kwargs["finished_callback"])(
                    MockResponse({"snapshot": "newer_data", "selection": [0]})
                )

        doc.thread.send = mock_send

        doc.undo()
        assert doc._data_list == "new_data"
        doc.unundo()
        assert doc._data_list == "newer_data"


def test_undo_redo_with_error_callback() -> None:
    """Test undo and redo with an error callback."""
    doc = create_doc()
    error_callback = unittest.mock.Mock()
    with unittest.mock.patch.object(
        Document, "data", new_callable=unittest.mock.PropertyMock
    ) as mock_data:
        mock_data.return_value = doc._data_list

        last_call = {}

        def mock_send(process: str, *_args: object, **kwargs: object) -> None:
            last_call.update(kwargs)
            if process in ("undo", "redo"):
                cast("Callable[..., object]", kwargs["finished_callback"])(
                    MockResponse({"snapshot": "new_data", "selection": [0]})
                )

        doc.thread.send = mock_send

        doc.undo(error_callback=error_callback)
        assert last_call["error_callback"] is error_callback
        doc.unundo(error_callback=error_callback)
        assert last_call["error_callback"] is error_callback


def test_get_selected_properties() -> None:
    """Test get_selected_properties."""
    doc = create_doc()
    mock_p1 = unittest.mock.Mock()
    mock_p1.resolution = [300, 300]
    doc._data_list = [[0, 0, mock_p1]]
    with unittest.mock.patch.object(
        Document, "data", new_callable=unittest.mock.PropertyMock
    ) as mock_data:
        mock_data.return_value = doc._data_list
        doc.thread.get_resolution.return_value = (300, 300)
        assert doc.get_selected_properties() == (300, 300)


def test_extract_metadata_isoformat() -> None:
    """Test _extract_metadata."""
    info = {
        "format": "Portable Document Format",
        "datetime": "2023-01-01T12:00:00Z",
        "author": "Me",
    }
    meta = _extract_metadata(info)
    assert meta["author"] == "Me"
    assert isinstance(meta["datetime"], dt.datetime)

    # test ValueError in fromisoformat
    info["format"] = "Portable Document Format"
    info["datetime"] = "2023-13-01T12:00:00Z"  # Invalid month 13
    meta = _extract_metadata(info)
    assert "datetime" not in meta

    # test without minutes in timezone
    info["datetime"] = "2023-01-01T12:00:00+01"
    meta = _extract_metadata(info)
    assert isinstance(meta["datetime"], dt.datetime)

    # test with NONE value
    info["title"] = "NONE"
    meta = _extract_metadata(info)
    assert "title" not in meta

    # test invalid datetime
    info["datetime"] = "invalid"
    meta = _extract_metadata(info)
    assert "datetime" not in meta

    # test compatibility code for older python versions (sys.version_info < 3.11)
    with unittest.mock.patch("sys.version_info", (3, 10)):
        # Z to +00:00
        info["format"] = "Portable Document Format"
        info["datetime"] = "2023-01-01T12:00:00Z"
        meta = _extract_metadata(info)
        assert isinstance(meta["datetime"], dt.datetime)

        # Append :00 to timezone without minutes
        info["datetime"] = "2023-01-01T12:00:00+01"
        meta = _extract_metadata(info)
        assert isinstance(meta["datetime"], dt.datetime)

        # test DJVU format too
        info["format"] = "DJVU"
        info["datetime"] = "2023-01-01T12:00:00Z"
        meta = _extract_metadata(info)
        assert isinstance(meta["datetime"], dt.datetime)


def test_extract_metadata_placeholder_title() -> None:
    """Test _extract_metadata with placeholder titles."""
    info = {
        "format": "Portable Document Format",
        "datetime": "2023-01-01T12:00:00Z",
    }
    for title in ["Untitled", "'Untitled'", "UNTITLED", "  untitled  "]:
        info["title"] = title
        meta = _extract_metadata(info)
        assert "title" not in meta, f"placeholder title {title!r} dropped"

    info["title"] = "La Voz de Galicia"
    meta = _extract_metadata(info)
    assert meta["title"] == "La Voz de Galicia"


def test_begin_undo_batch_forwards_to_thread() -> None:
    """begin_undo_batch sends a begin_batch request to the thread."""
    doc = create_doc()
    doc.begin_undo_batch()
    doc.thread.send.assert_called_once_with("begin_batch")


def test_end_undo_batch_forwards_to_thread() -> None:
    """end_undo_batch sends an end_batch request to the thread."""
    doc = create_doc()
    doc.end_undo_batch()
    doc.thread.send.assert_called_once_with("end_batch")


def get_page_index_all_callback(_uuid: object, _process: str, _message: str) -> None:
    """React to get_page_index for all pages."""
    assert True, "error in all"


def page_number_rows(thread: DocThread) -> list[list[object]]:
    """Return the page number table rows, explicitly typed."""
    return cast("list[list[object]]", thread.page_number_table())


def page_image(thread: DocThread, page_id: int) -> bytes:
    """Return the stored image blob for a page."""
    thread._execute(
        """SELECT image.image FROM page
           JOIN image ON image.id = page.image_id
           WHERE page.id = ?""",
        (page_id,),
    )
    return cast("bytes", cast("tuple[object, ...]", thread._fetchone())[0])


def get_page_index_selected_callback(
    _uuid: object, _process: str, _message: str
) -> None:
    """React to get_page_index for selected pages."""
    assert True, "error in selected"


def test_basics(temp_db: object) -> None:
    """Test basics."""
    slist = Document(db=temp_db.name)

    selected = slist.get_page_index("all", get_page_index_all_callback)
    assert selected == [], "no pages"

    slist.get_model().handler_block(slist.row_changed_signal)
    slist.data = [[2, None, None]]

    selected = slist.get_page_index("selected", get_page_index_selected_callback)
    assert selected == [], "none selected"

    slist.select(0)
    get_page_index_selected_callback2 = Mock()
    selected = slist.get_page_index("selected", get_page_index_selected_callback2)
    get_page_index_selected_callback2.assert_not_called()
    assert selected == [0], "selected"

    get_page_index_all_callback2 = Mock()
    selected = slist.get_page_index("all", get_page_index_all_callback2)
    get_page_index_all_callback2.assert_not_called()
    assert selected == [0], "all"

    slist.data = [[1, None, None], [3, None, None], [5, None, None]]

    #########################

    slist.renumber()
    assert (slist.data[0][0], slist.data[1][0], slist.data[2][0]) == (
        1,
        2,
        3,
    ), "renumber makes numbers consecutive"


def test_indexing(temp_db: object) -> None:
    """Test indexing."""
    slist = Document(db=temp_db.name)
    slist.data = [[1, None, None], [6, None, None], [7, None, None], [8, None, None]]
    slist.renumber()
    assert [row[0] for row in slist.data] == [
        1,
        2,
        3,
        4,
    ], "renumber makes numbers consecutive"

    #########################

    slist.data = [
        [1, None, 1],
        [3, None, 2],
        [5, None, 3],
        [7, None, 4],
        [9, None, 5],
        [11, None, 6],
        [13, None, 7],
        [15, None, 8],
        [17, None, 9],
        [19, None, 10],
    ]
    slist.renumber()
    assert [row[0] for row in slist.data] == list(range(1, 11)), (
        "renumber gives consecutive page numbers"
    )
    assert len(slist.data) == 10, "renumber does not create pages"

    #########################

    assert slist.find_page_by_uuid("someuuid") is None, (
        "no warning if a page has no uuid for some reason"
    )

    #########################

    assert list(slist.indices2pages([0, 9])) == [1, 10], "indices2pages"

    #########################

    slist.data = [[1, None, 1], [2, None, 2]]
    slist.select(0)
    slist.data[0][0] = 3
    assert slist.get_selected_indices() == [1], (
        "correctly selected page after manual renumber"
    )


def test_file_dates(temp_txt: object) -> None:
    """Test file dates."""
    options = defaultdict(
        None,
        {
            "path": temp_txt.name,
            "options": {"set_timestamp": True},
            "metadata": {
                "datetime": dt.datetime(
                    2016,
                    2,
                    10,
                    0,
                    0,
                    tzinfo=dt.timezone(dt.timedelta(hours=14)),
                ),
            },
        },
    )
    _set_timestamp(options)
    stb = pathlib.Path(temp_txt.name).stat()
    assert dt.datetime.fromtimestamp(stb.st_mtime, tz=dt.timezone.utc) == dt.datetime(
        2016, 2, 9, 10, 0, 0, tzinfo=dt.timezone.utc
    ), "timestamp with timezone"


def test_helpers() -> None:
    """Test helpers."""
    proc = exec_command([sys.executable, "-c", 'print("a" * 65537)'])
    assert len(cast("str", proc.stdout)) == 65538, (
        "exec_command returns more than 65536 bytes"
    )

    #########################

    assert (
        expand_metadata_pattern(
            template="%Da %Dt %Ds %Dk %DY %Y %Dm %m %Dd %d %H %M %S.%De",
            author="a.n.other",
            title="title",
            subject="subject",
            keywords="keywords",
            docdate=dt.datetime(
                2016,
                2,
                1,
                tzinfo=dt.timezone.utc,
            ),
            today_and_now=dt.datetime(
                1970,
                1,
                12,
                14,
                46,
                39,
                tzinfo=dt.timezone.utc,
            ),
            extension="png",
        )
        == "a.n.other title subject keywords 2016 1970 02 01 01 12 14 46 39.png"
    ), "expand_metadata_pattern"

    assert (
        expand_metadata_pattern(
            template="%Da %Dt %DY %Y %Dm %m %Dd %d %H %M %S %DH %DM %DS.%De",
            author="a.n.other",
            title="title",
            docdate=dt.datetime(
                2016,
                2,
                1,
                10,
                11,
                12,
                tzinfo=dt.timezone.utc,
            ),
            today_and_now=dt.datetime(
                1970,
                1,
                12,
                14,
                46,
                39,
                tzinfo=dt.timezone.utc,
            ),
            extension="tif",
        )
        == "a.n.other title 2016 1970 02 01 01 12 14 46 39 10 11 12.tif"
    ), "expand_metadata_pattern with doc time"

    assert (
        expand_metadata_pattern(
            template="%Da %Dt %DY %Y %Dm %m %Dd %d %H %M %S.%De",
            author="a.n.other",
            title="title",
            docdate=dt.datetime(
                1816,
                2,
                1,
                tzinfo=dt.timezone.utc,
            ),
            today_and_now=dt.datetime(
                1970,
                1,
                12,
                14,
                46,
                39,
                tzinfo=dt.timezone.utc,
            ),
            extension="djvu",
        )
        == "a.n.other title 1816 1970 02 01 01 12 14 46 39.djvu"
    ), "expand_metadata_pattern before 1900"

    assert (
        expand_metadata_pattern(
            template="%Da %Dt %DY %Y %Dm %m %Dd %d %H %M %S.%De",
            convert_whitespace=True,
            author="a.n.other",
            title="title",
            docdate=dt.datetime(
                2016,
                2,
                1,
                tzinfo=dt.timezone.utc,
            ),
            today_and_now=dt.datetime(
                1970,
                1,
                12,
                14,
                46,
                39,
                tzinfo=dt.timezone.utc,
            ),
            extension="pdf",
        )
        == "a.n.other_title_2016_1970_02_01_01_12_14_46_39.pdf"
    ), "expand_metadata_pattern with underscores"

    #########################

    assert prepare_output_metadata(
        "PDF",
        {
            "datetime": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
            "author": "a.n.other",
            "title": "title",
            "subject": "subject",
            "keywords": "keywords",
        },
    ) == {
        "moddate": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
        "creator": f"scantpaper v{VERSION}",
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
        "creationdate": dt.datetime(2016, 2, 10, 0, 0, tzinfo=dt.timezone.utc),
    }, "prepare_output_metadata"

    assert prepare_output_metadata(
        "PDF",
        {
            "datetime": dt.datetime(
                2016, 2, 10, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=1))
            ),
            "author": "a.n.other",
            "title": "title",
            "subject": "subject",
            "keywords": "keywords",
        },
    ) == {
        "moddate": dt.datetime(
            2016, 2, 10, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=1))
        ),
        "creator": f"scantpaper v{VERSION}",
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
        "creationdate": dt.datetime(
            2016, 2, 10, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=1))
        ),
    }, "prepare_output_metadata with tz"

    assert prepare_output_metadata(
        "PDF",
        {
            "datetime": dt.datetime(
                2016,
                2,
                10,
                19,
                59,
                5,
                tzinfo=dt.timezone(dt.timedelta(hours=1)),
            ),
            "author": "a.n.other",
            "title": "title",
            "subject": "subject",
            "keywords": "keywords",
        },
    ) == {
        "moddate": dt.datetime(
            2016,
            2,
            10,
            19,
            59,
            5,
            tzinfo=dt.timezone(dt.timedelta(hours=1)),
        ),
        "creator": f"scantpaper v{VERSION}",
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
        "creationdate": dt.datetime(
            2016,
            2,
            10,
            19,
            59,
            5,
            tzinfo=dt.timezone(dt.timedelta(hours=1)),
        ),
    }, "prepare_output_metadata with time"

    #########################

    settings: dict[str, object] = {
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
        "datetime offset": dt.timedelta(days=2, hours=0, minutes=59, seconds=59),
    }
    today_and_now = dt.datetime(
        2016, 2, 10, 1, 2, 3, tzinfo=dt.timezone(dt.timedelta(hours=1))
    )
    assert collate_metadata(settings, today_and_now) == {
        "datetime": dt.datetime(2016, 2, 12, tzinfo=dt.timezone.utc),
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
    }, "collate basic metadata"

    settings["use_timezone"] = True
    assert collate_metadata(settings, today_and_now) == {
        "datetime": dt.datetime(2016, 2, 12, tzinfo=dt.timezone(dt.timedelta(hours=1))),
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
    }, "collate timezone"

    settings["use_time"] = True
    assert collate_metadata(settings, today_and_now) == {
        "datetime": dt.datetime(
            2016, 2, 12, 2, 2, 2, tzinfo=dt.timezone(dt.timedelta(hours=1))
        ),
        "author": "a.n.other",
        "title": "title",
        "subject": "subject",
        "keywords": "keywords",
    }, "collate time"

    #########################

    assert _extract_metadata(
        {"format": "Portable Document Format", "datetime": "2016-08-06T02:00:00Z"}
    ) == {
        "datetime": dt.datetime(
            2016, 8, 6, 2, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=0))
        ),
    }, "_extract_metadata UTC"

    assert _extract_metadata(
        {"format": "Portable Document Format", "datetime": "2016-08-06T02:00:00+02"}
    ) == {
        "datetime": dt.datetime(
            2016, 8, 6, 2, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=2))
        ),
    }, "_extract_metadata UTC+2"

    assert _extract_metadata(
        {"format": "Portable Document Format", "datetime": "2019-01-01T02:00:00+14"}
    ) == {
        "datetime": dt.datetime(
            2019, 1, 1, 2, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=14))
        ),
    }, "_extract_metadata GMT+14"

    assert not _extract_metadata(
        {"format": "Portable Document Format", "datetime": "non-parsable date"}
    ), "_extract_metadata on error"

    assert not _extract_metadata(
        {"format": "Portable Document Format", "datetime": "non-parsable-string"}
    ), "_extract_metadata on error 2"

    #########################

    assert (
        _program_version(
            "stdout",
            r"file-(\d+\.\d+)",
            Proc(0, "file-5.22\nmagic file from", cast("str", cast("object", None))),
        )
        == "5.22"
    ), "file version"
    assert (
        _program_version(
            "stdout",
            r"Version:\sImageMagick\s([\d.-]+)",
            Proc(
                0, "Version: ImageMagick 6.9.0-3 Q16", cast("str", cast("object", None))
            ),
        )
        == "6.9.0-3"
    ), "imagemagick version"
    assert (
        _program_version(
            "stdout",
            r"Version:\\sImageMagick\\s([\\d.-]+)",
            Proc(
                0, "Version:ImageMagick 6.9.0-3 Q16", cast("str", cast("object", None))
            ),
        )
        is None
    ), "unable to parse version"
    assert (
        _program_version(
            "stdout",
            r"Version:\\sImageMagick\\s([\\d.-]+)",
            Proc(-1, "", "convert: command not found"),
        )
        is None
    ), "command not found"
    assert (
        _program_version(
            "stdout",
            r"Version:\\sImageMagick\\s([\\d.-]+)",
            Proc(-1, None, "convert: command not found"),
        )
        is None
    ), "catch undefined stdout"

    proc = exec_command(["/command/not/found"])
    assert proc.returncode == -1, "status open3 running unknown command"
    assert proc.stderr == "[Errno 2] No such file or directory: '/command/not/found'", (
        "stderr running unknown command"
    )


def test_bbox2markup() -> None:
    """Test _bbox2markup()."""
    assert _bbox2markup(300, 300, 500, [0, 0, 452, 57]) == pytest.approx(
        [0.0, 486.32, 108.48, 486.32, 0.0, 500.0, 108.48, 500.0], abs=0.01
    ), "converted bbox to markup coords"


def test_docthread_basic(
    temp_db: object,
    rose_png: str,
    temp_pdf: object,
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Tests for DocThread."""
    with tempfile.NamedTemporaryFile(suffix=".tif") as tif:
        thread = DocThread(db=temp_db.name)
        clean_up_files([tif.name])
        request = Request("get_file_info", (tif.name, None), thread.responses)
        with pytest.raises(FileNotFoundError):
            thread.do_get_file_info(request)

        subprocess.run(["touch", tif.name], check=True)
        request = Request("get_file_info", (tif.name, None), thread.responses)
        with pytest.raises(RuntimeError):
            thread.do_get_file_info(request)

        temp_pdf.write(img2pdf.convert(rose_png))
        temp_pdf.flush()
        request = Request("get_file_info", (temp_pdf.name, None), thread.responses)
        info = thread.do_get_file_info(request)
        del info["datetime"]
        assert info == {
            "format": "Portable Document Format",
            "path": temp_pdf.name,
            "page_size": [70.0, 46.0, "pts"],
            "pages": 1,
        }, "do_get_file_info + pdf"

        info = {
            "format": "Tagged Image File Format",
            "width": [70],
            "height": [46],
            "pages": 1,
        }
        subprocess.run(
            [config.CONVERT_COMMAND, "rose:", tif.name], check=True
        )  # Create test image
        request = Request("get_file_info", (tif.name, None), thread.responses)
        example = thread.do_get_file_info(request)
        del example["path"]
        assert example == info, "do_get_file_info + tiff"

        request = Request("get_file_info", (rose_png, None), thread.responses)
        info = {
            "format": "PNG",
            "path": rose_png,
            "width": [70],
            "height": [46],
            "pages": 1,
        }
        assert thread.do_get_file_info(request) == info, "do_get_file_info + png"

        request = Request(
            "import_file",
            (
                {
                    "info": info,
                    "dir": None,
                },
            ),
            thread.responses,
        )

        # spoof the write thread check
        thread._write_tid = threading.get_native_id()
        thread.do_import_file(request)
        page = thread.get_page(id=1)
        assert isinstance(page, Page), "do_import_file + png"


@requires_tool("cjb2")
def test_docthread_djvu(
    temp_db: object, temp_cjb2: object, temp_djvu: object, temp_pbm: object
) -> None:
    """Tests for djvu DocThread."""
    thread = DocThread(db=temp_db.name)
    subprocess.run([config.CONVERT_COMMAND, "rose:", temp_pbm.name], check=True)
    subprocess.run(["cjb2", temp_pbm.name, temp_cjb2.name], check=True)
    subprocess.run(
        ["djvm", "-c", temp_djvu.name, temp_cjb2.name, temp_cjb2.name], check=True
    )
    request = Request("get_file_info", (temp_djvu.name, None), thread.responses)
    assert thread.do_get_file_info(request) == {
        "format": "DJVU",
        "path": temp_djvu.name,
        "width": [70, 70],
        "height": [46, 46],
        "ppi": [300, 300],
        "pages": 2,
    }, "do_get_file_info + djvu"


def test_db(temp_db: object) -> None:
    """Test database access."""
    thread = DocThread(db=temp_db.name)

    with pytest.raises(StopIteration):
        thread.do_undo(Request("undo", (), thread.responses))

    with pytest.raises(StopIteration):
        thread.do_redo(Request("redo", (), thread.responses))

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    thread.add_page(Page(image_object=Image.new("RGB", (210, 297))))
    page = thread.get_page(id=1)
    assert page.id == 1, "add page"

    thread = DocThread(db=temp_db.name)
    page = thread.get_page(id=1)
    assert page.id == 1, "load from db"

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    thread.add_page(Page(image_object=Image.new("RGB", (210, 297))))
    request = Request(
        "delete_pages",
        ({"page_ids": [(thread.page_number_table() or [])[0][2]]},),
        thread.responses,
    )
    thread.do_delete_pages(request)
    assert cast("list[list[object]]", thread.page_number_table())[0][0] == 0, (
        "deleted page"
    )

    page = thread.get_page(id=2)
    assert isinstance(page, Page), "get_page by id"

    result = thread.do_undo(Request("undo", (), thread.responses))
    assert cast("list[list[object]]", result["snapshot"])[0][0] == 1, "undo"

    result = thread.do_redo(Request("redo", (), thread.responses))
    assert cast("list[list[object]]", result["snapshot"])[0][0] == 1, "redo"

    thread.do_set_saved(Request("set_saved", (1, True), thread.responses))
    assert not thread.pages_saved(), "not all pages saved"

    thread.do_set_saved(Request("set_saved", (2, True), thread.responses))
    assert thread.pages_saved(), "all pages saved"

    thread.do_set_text(Request("set_text", (2, "text"), thread.responses))
    assert thread.get_text(2) == "text", "g/set_text()"

    thread.do_set_annotations(Request("set_annotations", (2, "ann"), thread.responses))
    assert thread.get_annotations(2) == "ann", "g/set_annotations()"

    thread.do_set_resolution(
        Request("set_resolution", (2, 299.9, 199.9), thread.responses)
    )
    assert thread.get_resolution(2) == (299.9, 199.9), "g/set_resolution()"

    thread.do_set_mean_std_dev(
        Request("set_mean_std_dev", (2, 2.5, 3.4), thread.responses)
    )
    assert thread.get_mean_std_dev(2) == (2.5, 3.4), "g/set_mean_std_dev()"

    thread.do_set_mean_std_dev(
        Request("set_mean_std_dev", (2, [2.5], [3.4]), thread.responses)
    )
    assert thread.get_mean_std_dev(2) == (
        [2.5],
        [3.4],
    ), "g/set_mean_std_dev() as list"

    request = Request("clone_pages", ({"page_ids": [2], "dest": 1},), thread.responses)
    assert thread.do_clone_pages(request) == [1], "row_ids of cloned pages"
    page_number_rows = thread.page_number_table() or []
    assert len(page_number_rows) == 2, "cloned page in page number table"
    # The clone is a brand-new document page, so read it by the page id the
    # table reports for its row (content edits allocate fresh page row ids).
    cloned_page_id = cast("int", page_number_rows[1][2])
    assert thread.get_text(cloned_page_id) == "text", "text in cloned page"

    request = Request("clone_pages", ({"page_ids": [2], "dest": 0},), thread.responses)
    assert thread.do_clone_pages(request) == [0], "row_ids of inserted pages"
    assert len(thread.page_number_table() or []) == 3, (
        "inserted page in page number table"
    )

    request = Request("set_selection", ([2],), thread.responses)
    thread.do_set_selection(request)
    assert thread.get_selection() == [2], "g/set_selection"


def test_undo_redo_snapshot_page_numbers(temp_db: object) -> None:
    """Undo and redo snapshots carry 1-based page numbers."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for _ in range(3):
        thread.add_page(Page(image_object=Image.new("RGB", (70, 46))))

    page_ids = [row[2] for row in page_number_rows(thread)]
    request = Request("delete_pages", ({"page_ids": [page_ids[0]]},), thread.responses)
    thread.do_delete_pages(request)

    result = thread.do_undo(Request("undo", (), thread.responses))
    assert [row[0] for row in cast("list[list[object]]", result["snapshot"])] == [
        1,
        2,
        3,
    ], "undo"

    result = thread.do_redo(Request("redo", (), thread.responses))
    assert [row[0] for row in cast("list[list[object]]", result["snapshot"])] == [
        1,
        2,
    ], "redo"


def test_do_quit_closes_database_connection(temp_db: object) -> None:
    """Test that do_quit closes the worker thread's database connection."""
    thread = DocThread(db=temp_db.name)
    tid = threading.get_native_id()
    thread._con[tid] = thread._con.get(tid) or sqlite3.connect(temp_db.name)
    assert tid in thread._con, "connection present"

    request = Request("quit", (), thread.responses)
    thread.do_quit(request)

    assert tid not in thread._con, "connection closed after quit"


def test_reorder_pages(temp_db: object) -> None:
    """Reorder pages via do_reorder_pages."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for _ in range(5):
        thread.add_page(Page(image_object=Image.new("RGB", (70, 46))))

    ids = [row[2] for row in page_number_rows(thread)]

    # image row count should be unchanged by a reorder
    thread._execute("SELECT COUNT(*) FROM image")
    image_count_before = cast("tuple[object, ...]", thread._fetchone())[0]

    # move the first page to the end (after the last page)
    request = Request(
        "reorder_pages",
        ({"page_ids": [ids[0]], "dest": 5},),
        thread.responses,
    )
    thread.do_reorder_pages(request)

    after = [row[2] for row in page_number_rows(thread)]
    assert after == [*ids[1:], ids[0]], "first page moved to the end"

    thread._execute("SELECT COUNT(*) FROM image")
    image_count_after = cast("tuple[object, ...]", thread._fetchone())[0]
    assert image_count_after == image_count_before, "no image duplication on reorder"

    # a single undo restores the original order
    result = thread.do_undo(Request("undo", (), thread.responses))
    assert [row[2] for row in cast("list[list[object]]", result["snapshot"])] == ids, (
        "single undo restores order"
    )


def test_reorder_pages_block(temp_db: object) -> None:
    """Reorder a block of pages preserving relative order."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for _ in range(5):
        thread.add_page(Page(image_object=Image.new("RGB", (70, 46))))

    ids = [row[2] for row in page_number_rows(thread)]

    # move the middle two pages to the end as a block
    request = Request(
        "reorder_pages",
        ({"page_ids": [ids[1], ids[2]], "dest": 5},),
        thread.responses,
    )
    thread.do_reorder_pages(request)

    after = [row[2] for row in page_number_rows(thread)]
    assert after == [ids[0], ids[3], ids[4], ids[1], ids[2]], "block preserved order"


def test_reorder_pages_consecutive_numbering(temp_db: object) -> None:
    """Reorder keeps page numbers consecutive."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for _ in range(4):
        thread.add_page(Page(image_object=Image.new("RGB", (70, 46))))

    ids = [row[2] for row in page_number_rows(thread)]

    # move the last page to the front
    request = Request(
        "reorder_pages",
        ({"page_ids": [ids[3]], "dest": 0},),
        thread.responses,
    )
    thread.do_reorder_pages(request)

    assert [row[0] for row in page_number_rows(thread)] == [
        0,
        1,
        2,
        3,
    ], "row ids consecutive after reorder"


def test_reorder_pages_unknown_id(temp_db: object) -> None:
    """Reorder with an id no longer present returns the current order unchanged."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for _ in range(4):
        thread.add_page(Page(image_object=Image.new("RGB", (70, 46))))

    ids = [row[2] for row in page_number_rows(thread)]
    before = [row[2] for row in page_number_rows(thread)]

    # the frontend asks to reorder an id that is gone from the database
    request = Request(
        "reorder_pages",
        ({"page_ids": [999999], "dest": 0},),
        thread.responses,
    )
    thread.do_reorder_pages(request)

    after = [row[2] for row in page_number_rows(thread)]
    assert after == before, "order unchanged when all ids are unknown"
    assert after == ids, "ordering matches the pre-reorder page order"


def test_clone_pages_preserves_order_and_is_independent(temp_db: object) -> None:
    """Clone a block in the caller's order and copy its image data."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for index in range(4):
        thread.add_page(
            Page(image_object=Image.new("RGB", (70, 46), (index * 40, 0, 0)))
        )

    ids = [cast("int", row[2]) for row in page_number_rows(thread)]
    original_images = [page_image(thread, page_id) for page_id in ids]

    # label the source pages so the clone order is observable
    thread.do_set_text(Request("set_text", (ids[1], "second"), thread.responses))
    thread.do_set_text(Request("set_text", (ids[2], "third"), thread.responses))

    thread._execute("SELECT COUNT(*) FROM image")
    image_count_before = cast("int", cast("tuple[object, ...]", thread._fetchone())[0])

    # clone the pages in reverse document order to prove the input order wins
    request = Request(
        "clone_pages",
        ({"page_ids": [ids[2], ids[1]], "dest": 2},),
        thread.responses,
    )
    thread.do_clone_pages(request)

    after = [cast("int", row[2]) for row in page_number_rows(thread)]
    assert after[:2] == ids[:2], "originals before the drop point unchanged"
    assert after[4:] == ids[2:], "originals after the drop point unchanged"
    assert thread.get_text(after[2]) == "third", "first requested page cloned first"
    assert thread.get_text(after[3]) == "second", "second requested page cloned second"
    assert page_image(thread, after[2]) == original_images[2], (
        "first copy keeps its original image"
    )
    assert page_image(thread, after[3]) == original_images[1], (
        "second copy keeps its original image"
    )

    thread._execute("SELECT COUNT(*) FROM image")
    image_count_after = cast("int", cast("tuple[object, ...]", thread._fetchone())[0])
    assert image_count_after == image_count_before + 2, "copies duplicate image data"

    thread._execute("SELECT image_id FROM page WHERE id = ?", (after[2],))
    clone_image_id = cast("tuple[object, ...]", thread._fetchone())[0]
    thread._execute("SELECT image_id FROM page WHERE id = ?", (ids[2],))
    original_image_id = cast("tuple[object, ...]", thread._fetchone())[0]
    assert clone_image_id != original_image_id, "copy has its own image reference"


def test_clone_pages_single_undo_restores_original_pages(temp_db: object) -> None:
    """One undo removes a cloned block and restores the original page list."""
    thread = DocThread(db=temp_db.name)

    # spoof the write thread check
    thread._write_tid = threading.get_native_id()
    for _ in range(3):
        thread.add_page(Page(image_object=Image.new("RGB", (70, 46))))

    ids = [row[2] for row in page_number_rows(thread)]
    request = Request(
        "clone_pages",
        ({"page_ids": [ids[1]], "dest": 2},),
        thread.responses,
    )
    thread.do_clone_pages(request)
    assert len(page_number_rows(thread)) == 4, "copy inserted"

    result = thread.do_undo(Request("undo", (), thread.responses))
    after = [row[2] for row in cast("list[list[object]]", result["snapshot"])]
    assert after == ids, "single undo restores the original pages"


def test_document(rose_tif: str) -> None:
    """Tests for Document()."""
    with tempfile.TemporaryDirectory() as tempdir:
        slist = Document(dir=tempdir)
        ran_callback = False
        dialog = Scan(title="title", transient_for=Gtk.Window(), document=slist)

        def finished_callback(_result: object) -> None:
            nonlocal ran_callback
            clipboard = slist.copy_selection()

            def step2() -> None:
                nonlocal clipboard
                assert slist.data[0][2] != slist.data[1][2], "different uuid"
                assert slist.data[1][0] == 2, "new page is number 2"
                assert slist.get_selected_indices() == [1], "pasted page selected"
                dialog.page_number_start = 3
                clipboard = slist.cut_selection(finished_callback=step3)
                assert len(cast("list[list[object]]", clipboard)) == 1, (
                    "cut 1 page to clipboard"
                )

            def step3() -> None:
                assert len(slist.data) == 1, "1 page left in list"
                assert slist.get_selected_indices() == [0], (
                    "selection changed to previous page"
                )
                slist.paste_selection(
                    data=[cast("list[list[object]]", clipboard)[0]],
                    dest=0,
                    how="before",
                    finished_callback=step4,
                )  # paste page before 1

            def step4() -> None:
                assert len(slist.data) == 2, "2 pages now in list"
                assert slist.data[0][0] == 1, "cut page renumbered to page 1"
                assert slist.get_selected_indices() == [1], (
                    "pasted page not selected, as parameter not TRUE"
                )
                assert dialog.page_number_start == 3, "page-number-start after paste"
                slist.select([0, 1])
                assert slist.get_selected_indices() == [0, 1], "selected all pages"

                slist.delete_selection(finished_callback=step5)

            def step5() -> None:
                assert len(slist.data) == 0, "deleted all pages"

                def after_undo() -> None:
                    assert len(slist.data) == 2, "undo delete"

                    def after_redo() -> None:
                        assert len(slist.data) == 0, "redo delete"

                        nonlocal ran_callback
                        ran_callback = True
                        mlp.quit()

                    slist.unundo(finished_callback=after_redo)

                slist.undo(finished_callback=after_undo)

            slist.paste_selection(
                data=[cast("list[list[object]]", clipboard)[0]],
                dest=0,
                how="after",
                select_new_pages=True,
                finished_callback=step2,
            )  # copy-paste page 1->2

        slist.import_files(paths=[rose_tif], finished_callback=finished_callback)
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        mlp.run()
        assert ran_callback, "ran finished callback"


def test_delete_all_pages_undo_redo(rose_tif: str) -> None:
    """Tests for Document.delete_all_pages() with undo/redo."""
    with tempfile.TemporaryDirectory() as tempdir:
        slist = Document(dir=tempdir)
        ran_callback = False

        def after_import(_result: object) -> None:
            nonlocal ran_callback
            assert len(slist.data) == 1, "imported 1 page"

            def after_clear() -> None:
                assert len(slist.data) == 0, "all pages cleared"
                assert slist.thread.can_undo(), "clear is undoable"
                assert not slist.thread.can_redo(), "nothing to redo after clear"

                def after_undo() -> None:
                    assert len(slist.data) == 1, "undo restores cleared pages"
                    assert slist.thread.can_redo(), "redo available after undo"

                    def after_redo() -> None:
                        nonlocal ran_callback
                        assert len(slist.data) == 0, "redo clears pages again"
                        assert not slist.thread.can_redo(), "redo exhausted"
                        ran_callback = True
                        mlp.quit()

                    slist.unundo(finished_callback=after_redo)

                slist.undo(finished_callback=after_undo)

            slist.delete_all_pages(finished_callback=after_clear)

        slist.import_files(paths=[rose_tif], finished_callback=after_import)
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        mlp.run()
        assert ran_callback, "ran finished callback"


def test_issue_74_new_file_then_scan_edit_undo(rose_tif: str) -> None:
    """Issue #74 regression: undo after New File must not resurrect old pages."""
    with tempfile.TemporaryDirectory() as tempdir:
        slist = Document(dir=tempdir)
        ran_callback = False

        def step2() -> None:
            nonlocal ran_callback
            # page B has been scanned; edit it (as the crop tool would)
            b_id = slist.data[0][2]
            edited = Page(image_object=Image.new("RGB", (70, 46), color="blue"))
            slist.thread._write_tid = threading.get_native_id()
            slist.thread.replace_page(edited, b_id)

            def after_undo() -> None:
                nonlocal ran_callback
                assert len(slist.data) == 1, "only page B remains after undo"
                assert slist.data[0][2] == b_id, "page A was not resurrected"
                ran_callback = True
                mlp.quit()

            slist.undo(finished_callback=after_undo)

        def after_import_b(_result: object) -> None:
            assert len(slist.data) == 1, "1 page after New File + scan"
            GLib.idle_add(step2)

        def after_clear() -> None:
            slist.import_files(paths=[rose_tif], finished_callback=after_import_b)

        def after_import_a(_result: object) -> None:
            assert len(slist.data) == 1, "imported page A"
            slist.delete_all_pages(finished_callback=after_clear)

        slist.import_files(paths=[rose_tif], finished_callback=after_import_a)
        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
        mlp.run()
        assert ran_callback, "ran finished callback"


def test_import_files_encrypted_password_callback() -> None:
    """Test import_files with encryption."""
    with patch("scantpaper.basedocument.DocThread") as mockdocthread:
        mockdocthread.return_value.dir = "/tmp"
        doc = Document()
        doc.thread = mockdocthread.return_value

        # Setup mocks
        doc.create_pidfile = MagicMock()

        paths = ["encrypted.pdf"]

        # Scenario:
        # 1. get_file_info called (no password)
        # 2. callback called with encrypted=True
        # 3. password_callback called
        # 4. get_file_info called (with password)

        def get_file_info_side_effect(
            path: str, password: str | None, **kwargs: object
        ) -> None:
            finished_callback = cast(
                "Callable[..., object]", kwargs["finished_callback"]
            )
            response = MagicMock()
            response.info = {"encrypted": True, "path": path}
            if password == "secret":
                response.info["encrypted"] = False
                cast("ResponseInfo", response.info)["pages"] = 1
                response.info["format"] = "PDF"

            finished_callback(response)

        doc.thread.get_file_info.side_effect = get_file_info_side_effect

        password_callback = MagicMock(return_value="secret")

        doc.import_files(paths=paths, password_callback=password_callback)

        assert password_callback.called
        assert doc.thread.get_file_info.call_count == 2
        # verify second call had password
        args, _ = doc.thread.get_file_info.call_args
        assert args[1] == "secret"


def test_import_files_multiple_errors() -> None:
    """Test import_files with multiple files and errors."""
    with patch("scantpaper.basedocument.DocThread") as mockdocthread:
        mockdocthread.return_value.dir = "/tmp"
        doc = Document()
        doc.thread = mockdocthread.return_value
        doc.create_pidfile = MagicMock()

        error_callback = MagicMock()

        # Case 1: Session file mixed
        paths = ["file1", "session.db"]

        def get_file_info_side_effect(
            path: str, _password: str | None, **kwargs: object
        ) -> None:
            finished_callback = cast(
                "Callable[..., object]", kwargs["finished_callback"]
            )
            response = MagicMock()
            if path == "file1":
                response.info = {"format": "PDF", "pages": 1, "path": path}
            else:
                response.info = {"format": "session file", "pages": 1, "path": path}
            finished_callback(response)

        doc.thread.get_file_info.side_effect = get_file_info_side_effect

        doc.import_files(paths=paths, error_callback=error_callback)

        # Should verify error_callback called
        assert error_callback.called
        args, _ = error_callback.call_args
        assert "session file" in args[2]

        # Case 2: Multipage file mixed
        error_callback.reset_mock()
        doc.thread.get_file_info.reset_mock()
        paths = ["file1", "multipage.pdf"]

        def get_file_info_side_effect_2(
            path: str, _password: str | None, **kwargs: object
        ) -> None:
            finished_callback = cast(
                "Callable[..., object]", kwargs["finished_callback"]
            )
            response = MagicMock()
            if path == "file1":
                response.info = {"format": "PDF", "pages": 1, "path": path}
            else:
                response.info = {"format": "PDF", "pages": 5, "path": path}
            finished_callback(response)

        doc.thread.get_file_info.side_effect = get_file_info_side_effect_2
        doc.import_files(paths=paths, error_callback=error_callback)

        assert error_callback.called
        args, _ = error_callback.call_args
        assert "multipage file" in args[2]


def _make_page_callback_side_effect() -> Callable[..., None]:
    """Return a side_effect that fires updated_page_callback with a dummy page response."""

    def side_effect(**kwargs: object) -> None:
        callback = cast("Callable[..., object]", kwargs["updated_page_callback"])
        response = MagicMock()
        response.info = {"type": "page", "row": [1, None, "uuid1"]}
        callback(response)

    return side_effect


def test_post_process_chain() -> None:
    """Test post process chain."""
    with patch("scantpaper.basedocument.DocThread") as mockdocthread:
        mockdocthread.return_value.dir = "/tmp"
        doc = Document()
        doc.thread = mockdocthread.return_value
        doc.create_pidfile = MagicMock()
        doc.add_page = MagicMock()

        # Methods to mock on doc to verify chain
        doc.rotate = MagicMock()
        doc.unpaper = MagicMock()
        doc.user_defined = MagicMock()
        doc.ocr_pages = MagicMock()

        # 1. Rotate
        def import_page_side_effect(**kwargs: object) -> None:
            data_callback = cast("Callable[..., object]", kwargs["data_callback"])
            response = MagicMock()
            response.info = {"type": "page", "row": [1, None, "uuid1"]}
            data_callback(response)

        doc.thread.import_page.side_effect = import_page_side_effect
        doc.rotate.side_effect = _make_page_callback_side_effect()

        doc.import_scan(resolution=300, rotate=90, finished_callback=MagicMock())

        assert doc.rotate.called
        assert doc.rotate.call_args[1]["angle"] == 90

        # 2. Unpaper
        doc.rotate.reset_mock()
        mock_unpaper_obj = MagicMock()
        mock_unpaper_obj.get_cmdline.return_value = "unpaper_cmd"
        mock_unpaper_obj.get_option.return_value = "direction"
        doc.unpaper.side_effect = _make_page_callback_side_effect()

        doc.import_scan(
            resolution=300, unpaper=mock_unpaper_obj, finished_callback=MagicMock()
        )
        assert doc.unpaper.called

        # 3. UDT
        doc.unpaper.reset_mock()
        doc.user_defined.side_effect = _make_page_callback_side_effect()

        doc.import_scan(resolution=300, udt="command", finished_callback=MagicMock())
        assert doc.user_defined.called

        # 4. OCR
        doc.user_defined.reset_mock()

        def ocr_side_effect(**kwargs: object) -> None:
            callback = cast("Callable[..., object]", kwargs["finished_callback"])
            callback(None)

        doc.ocr_pages.side_effect = ocr_side_effect

        finished_callback = MagicMock()
        doc.import_scan(
            resolution=300,
            ocr=True,
            engine="tesseract",
            language="eng",
            finished_callback=finished_callback,
        )
        assert doc.ocr_pages.called
        assert finished_callback.called


def test_post_process_auto_rotate_order() -> None:
    """Auto-rotate runs after rotation and before clean-up and OCR."""
    with patch("scantpaper.basedocument.DocThread") as mockdocthread:
        mockdocthread.return_value.dir = "/tmp"
        doc = Document()
        doc.thread = mockdocthread.return_value
        doc.create_pidfile = MagicMock()
        doc.add_page = MagicMock()
        order: list[str] = []

        doc.rotate = MagicMock()
        doc.auto_rotate = MagicMock()
        doc.unpaper = MagicMock()
        doc.ocr_pages = MagicMock()

        def import_page_side_effect(**kwargs: object) -> None:
            callback = cast("Callable[..., object]", kwargs["data_callback"])
            response = MagicMock()
            response.info = {"type": "page", "row": [1, None, "uuid1"]}
            callback(response)

        def page_step(name: str) -> Callable[..., None]:
            def side_effect(**kwargs: object) -> None:
                order.append(name)
                callback = cast(
                    "Callable[..., object]", kwargs["updated_page_callback"]
                )
                response = MagicMock()
                response.info = {"type": "page", "row": [1, None, "uuid1"]}
                callback(response)

            return side_effect

        def auto_rotate_side_effect(**kwargs: object) -> None:
            order.append("auto_rotate")
            assert kwargs["pages"] == ["uuid1"]
            callback = cast("Callable[..., object]", kwargs["summary_callback"])
            not_a_summary = MagicMock()
            not_a_summary.info = {"type": "page"}
            callback(not_a_summary)
            response = MagicMock()
            response.info = {
                "type": "auto-rotate-summary",
                "rotated": 0,
                "unchanged": 1,
            }
            callback(response)

        def ocr_side_effect(**kwargs: object) -> None:
            order.append("ocr")
            callback = cast("Callable[..., object]", kwargs["finished_callback"])
            callback(None)

        doc.thread.import_page.side_effect = import_page_side_effect
        doc.rotate.side_effect = page_step("rotate")
        doc.auto_rotate.side_effect = auto_rotate_side_effect
        doc.unpaper.side_effect = page_step("unpaper")
        doc.ocr_pages.side_effect = ocr_side_effect

        mock_unpaper_obj = MagicMock()
        mock_unpaper_obj.get_cmdline.return_value = "unpaper_cmd"
        mock_unpaper_obj.get_option.return_value = "direction"
        finished_callback = MagicMock()

        doc.import_scan(
            resolution=300,
            rotate=90,
            auto_rotate=True,
            tessdata_dir="/models/tessdata",
            unpaper=mock_unpaper_obj,
            ocr=True,
            engine="tesseract",
            language="eng",
            finished_callback=finished_callback,
        )

        assert order == ["rotate", "auto_rotate", "unpaper", "ocr"]
        assert finished_callback.called


def test_split_page_data_callback_adds_page() -> None:
    """Test split_page."""
    with patch("scantpaper.basedocument.DocThread") as mockdocthread:
        mockdocthread.return_value.dir = "/tmp"
        doc = Document()
        doc.thread = mockdocthread.return_value
        doc.add_page = MagicMock()

        def split_page_side_effect(**kwargs: object) -> None:
            data_callback = cast("Callable[..., object]", kwargs["data_callback"])
            response = MagicMock()
            response.info = {"type": "page", "row": [1, None, "uuid1"]}
            data_callback(response)

        doc.thread.split_page.side_effect = split_page_side_effect

        doc.split_page(page=1)
        assert doc.thread.split_page.called
        assert doc.add_page.called


def test_get_selected_properties_mixed_resolutions(temp_db: object) -> None:
    """Test get_selected_properties with multiple pages."""
    slist = Document(db=temp_db.name)

    # spoof the write thread check
    slist.thread._write_tid = threading.get_native_id()

    # Add two pages with same resolution
    img1 = Image.new("RGB", (100, 100))
    p1 = Page(image_object=img1, resolution=(300, 300, "PixelsPerInch"))
    slist.thread.add_page(p1)

    img2 = Image.new("RGB", (100, 100))
    p2 = Page(image_object=img2, resolution=(300, 300, "PixelsPerInch"))
    slist.thread.add_page(p2)

    # Update slist.data
    slist.data = slist.thread.page_number_table()

    # Select both pages
    slist.get_selection().unselect_all()
    slist.select([0, 1])

    # This should call the loops in get_selected_properties
    xres, yres = slist.get_selected_properties()
    assert xres == 300
    assert yres == 300

    # Add a third page with different resolution
    img3 = Image.new("RGB", (100, 100))
    p3 = Page(image_object=img3, resolution=(150, 150, "PixelsPerInch"))
    slist.thread.add_page(p3)
    slist.data = slist.thread.page_number_table()

    # Select first and third pages (different resolutions)
    slist.get_selection().unselect_all()
    slist.select([0, 2])
    xres, yres = slist.get_selected_properties()
    assert xres is None
    assert yres is None

    # Select first and second pages (same resolution) again to be sure
    slist.get_selection().unselect_all()
    slist.select([0, 1])
    xres, yres = slist.get_selected_properties()
    assert xres == 300
    assert yres == 300

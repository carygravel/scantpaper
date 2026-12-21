"""Coverage tests for basedocument.py."""

from __future__ import annotations

import contextlib
import pathlib
import queue
import shutil
import signal
import tempfile
import threading
import uuid
import weakref
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock, Mock, patch

import gi
import pytest

from scantpaper.basedocument import _RowDrag
from scantpaper.basethread import ResponseType
from scantpaper.const import A4_HEIGHT_MM, A4_WIDTH_MM
from scantpaper.docthread import INSERT_AT_START
from scantpaper.document import Document
from scantpaper.loop_helpers import safe_mainloop

if TYPE_CHECKING:
    from collections.abc import Callable

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import (  # noqa: E402
    Gdk,
    GdkPixbuf,
    GLib,
    GObject,
    Gtk,
)

pytestmark = pytest.mark.integration


class _LifetimeMarker:
    """Weak-referenceable marker stored in an options dict."""


class _RecordingThread:
    """Minimal thread double that records the options it receives."""

    def __init__(self) -> None:
        self.running_pids: dict[object, object] = {}
        self.lock = threading.Lock()
        self.calls: list[dict[str, object]] = []

    def rotate(self, **kwargs: object) -> None:
        """Record one rotate request."""
        self.calls.append(kwargs)


@pytest.fixture(autouse=True)
def mock_thread(mocker: pytest.MockerFixture) -> MagicMock:
    """Automatically mock DocThread for all tests in this module."""
    mock_cls = mocker.patch("scantpaper.basedocument.DocThread")
    mock_inst = mock_cls.return_value

    # Mock queues to return None once then raise Empty to break loops in cancel()
    mock_inst.requests = MagicMock()
    mock_inst.requests.get.side_effect = [None, queue.Empty]
    mock_inst.responses = MagicMock()
    mock_inst.responses.get.side_effect = [None, queue.Empty]

    mock_inst.running_pids = {}
    mock_inst.lock = threading.Lock()
    mock_inst.dir = "/tmp"
    mock_inst._con = MagicMock()

    # Mock DocThread.send to avoid blocking on queues
    def mock_send(_process: str, *_args: object, **kwargs: object) -> uuid.UUID:
        def run_callbacks() -> bool:
            if "data_callback" in kwargs:
                response = MagicMock()
                response.info = {"type": "page"}
                cast("Callable[..., object]", kwargs["data_callback"])(response)
            if "finished_callback" in kwargs:
                cast("Callable[..., object]", kwargs["finished_callback"])(None)
            return False

        GLib.idle_add(run_callbacks)
        return uuid.uuid4()

    mock_inst.send.side_effect = mock_send

    return cast("MagicMock", (mock_inst))


def test_create_pidfile_error() -> None:
    """Test create_pidfile reports failures as a terminal Response."""
    slist = Document(dir="/non-existent-directory")
    errors: list[object] = []

    def error_callback(response: object) -> None:
        errors.append(response)

    options: dict[str, object] = {"error_callback": error_callback, "page": 1}

    pidfile = slist.create_pidfile(options, "tesseract")
    assert pidfile is None
    assert len(errors) == 1, "error reported once"
    response = errors[0]
    assert cast("Any", response).type is ResponseType.ERROR
    assert cast("Any", response).request.process == "tesseract"
    assert cast("Any", response).request.args[0]["page"] == 1
    assert "unable to write to" in cast("Any", response).status
    assert "/non-existent-directory" in cast("Any", response).status


def test_create_pidfile_error_preserves_os_error() -> None:
    """The reported error keeps the original OSError and no TypeError occurs."""
    slist = Document()
    errors: list[object] = []
    options: dict[str, object] = {
        "error_callback": errors.append,
        "page": 1,
    }

    with patch(
        "scantpaper.basedocument.tempfile.TemporaryFile",
        side_effect=OSError("disk full"),
    ):
        assert slist.create_pidfile(options, "tesseract") is None

    assert len(errors) == 1
    response = cast("Any", errors[0])
    assert response.type is ResponseType.ERROR
    assert "disk full" in response.status
    assert "unable to write to" in response.status


def test_create_pidfile_registers_in_running_pids(tmp_path: pathlib.Path) -> None:
    """Test create_pidfile registers the pidfile in running_pids."""
    slist = Document(dir=tmp_path)
    slist.thread.running_pids = {}
    pidfile = slist.create_pidfile({})
    assert pidfile is not None
    assert pidfile in slist.thread.running_pids
    assert slist.thread.running_pids[pidfile] is pidfile


def test_generated_method_keeps_callback_out_of_options(
    tmp_path: pathlib.Path,
) -> None:
    """Generated methods do not store the callback inside its own options."""
    slist = Document(dir=tmp_path)
    recorder = _RecordingThread()
    slist.thread = cast("Any", recorder)
    slist.rotate(page=1, angle=90)

    request_kwargs = recorder.calls[0]
    data_callback = request_kwargs["data_callback"]
    options = data_callback.keywords["options"]
    assert "data_callback" not in options
    assert options["pidfile"] is request_kwargs["pidfile"]

    marker = _LifetimeMarker()
    options["_lifetime_marker"] = marker
    options_ref = weakref.ref(marker)
    pidfile = request_kwargs["pidfile"]
    recorder.calls.clear()
    del request_kwargs, data_callback, options, marker
    assert options_ref() is None, "options released without cyclic GC"
    pidfile.close()


def test_cancel(mock_thread: MagicMock) -> None:
    """Test cancel method."""
    mock_thread.running_pids = {"dummy.pid": "dummy.pid"}
    slist = Document()

    # Patch slurp where it's used in basedocument
    # slurp returns content of pidfile as string
    with (
        patch("scantpaper.basedocument.slurp", return_value="12345"),
        patch("os.killpg") as mock_killpg,
        patch("os.getpgid", return_value=12345),
    ):
        cancel_callback = MagicMock()
        process_callback = MagicMock()

        slist.cancel(cancel_callback, process_callback)

        assert slist.thread.cancel is True
        process_callback.assert_called_with(12345)
        mock_killpg.assert_called_once_with(12345, signal.SIGKILL)
        assert "dummy.pid" not in slist.thread.running_pids


def test_cancel_tolerates_closed_pidfile(mock_thread: MagicMock) -> None:
    """A pidfile closed before cancellation is dropped without killing."""
    pidfile = tempfile.TemporaryFile(mode="w+t")  # noqa: SIM115
    pidfile.close()
    mock_thread.running_pids = {pidfile: pidfile}
    slist = Document()

    slist.cancel(MagicMock())

    assert pidfile not in slist.thread.running_pids
    mock_thread.send.assert_called()


def test_add_page_extra() -> None:
    """Test add_page with replace and insert-after."""
    slist = Document()

    # Initial page - using integer ID to avoid GObject Value errors
    slist.add_page(1, None, 101)
    assert len(slist.data) == 1

    # Replace
    slist.add_page(1, None, 102, replace=101)
    assert len(slist.data) == 1
    assert slist.data[0][2] == 102

    # Insert after
    slist.add_page(2, None, 103, **{"insert-after": 102})
    assert len(slist.data) == 2
    assert slist.data[1][2] == 103

    # Test error case for _find_page_by_ref
    with pytest.raises(ValueError, match="does not exist"):
        slist.add_page(3, None, 104, replace=999)


def test_delete_selection_extra_edge_cases() -> None:
    """Test delete_selection_extra edge cases."""
    slist = Document()

    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    # Mock delete_selection to actually remove the rows since we've mocked the thread
    def mock_delete_selection(**kwargs: object) -> None:
        indices = slist.get_selected_indices()
        for i in reversed(indices):
            del slist.data[i]
        if "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])()

    cast("Any", slist).delete_selection = mock_delete_selection

    slist.select(2)  # select page 3
    slist.delete_selection_extra()
    assert len(slist.data) == 2
    assert slist.get_selected_indices() == [1]  # should select page 2

    slist.select([0, 1])
    slist.delete_selection_extra()
    assert len(slist.data) == 0


def test_save_open_session() -> None:
    """Test save_session and open_session."""
    slist = Document()
    temp_dir = tempfile.mkdtemp()
    slist.dir = pathlib.Path(temp_dir)
    slist.add_page(1, None, 101)

    # Create a dummy document.db
    db_path = str(slist.dir) + ".sdb"
    with pathlib.Path(db_path).open("w", encoding="utf-8") as f:
        f.write("dummy db")

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_name = tmp.name

    try:
        slist.save_session(tmp_name)
        assert pathlib.Path(tmp_name).exists()

        slist2 = Document()
        temp_dir2 = tempfile.mkdtemp()
        slist2.dir = pathlib.Path(temp_dir2)
        error_callback = MagicMock()

        # Override send to simulate async responses synchronously
        def mock_send(process: str, *_args: object, **kwargs: object) -> MagicMock:
            if process == "open":
                if "finished_callback" in kwargs:
                    cast("Callable[..., object]", kwargs["finished_callback"])(
                        MagicMock()
                    )
            elif process == "page_number_table" and "finished_callback" in kwargs:
                cast("Callable[..., object]", kwargs["finished_callback"])(
                    MagicMock(info=[[1, None, 101]])
                )
            return MagicMock()

        slist2.thread.send = mock_send

        slist2.open_session(db=tmp_name, error_callback=error_callback)
        assert len(slist2.data) == 1
        assert slist2.data[0][2] == 101
        error_callback.assert_not_called()

    finally:
        if pathlib.Path(tmp_name).exists():
            pathlib.Path(tmp_name).unlink()
        if pathlib.Path(db_path).exists():
            pathlib.Path(db_path).unlink()
        open_session_db = str(slist2.dir) + ".sdb"
        pathlib.Path(open_session_db).unlink(missing_ok=True)
        for d in (temp_dir2, temp_dir):
            with contextlib.suppress(FileNotFoundError):
                shutil.rmtree(d)


def test_open_session_finalizes_import_flow() -> None:
    """open_session signals completion to an initiating import flow."""
    slist = Document()
    temp_dir = tempfile.mkdtemp()
    slist.dir = pathlib.Path(temp_dir)

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_name = tmp.name

    finished_callback = Mock()

    def mock_send(process: str, *_args: object, **kwargs: object) -> MagicMock:
        if process == "open" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(MagicMock())
        elif process == "page_number_table" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(
                MagicMock(info=[[1, None, 101]])
            )
        return MagicMock()

    slist.thread.send = mock_send

    try:
        slist.open_session(db=tmp_name, finished_callback=finished_callback)
        assert len(slist.data) == 1
        assert slist.data[0][2] == 101
        finished_callback.assert_called_once_with(None)
    finally:
        if pathlib.Path(tmp_name).exists():
            pathlib.Path(tmp_name).unlink()
        shutil.rmtree(temp_dir)


def test_renumber_ascending() -> None:
    """Test renumber makes page numbers consecutive 1..n."""
    slist = Document()
    # Manually set non-ascending numbers
    slist.get_model().handler_block(slist.row_changed_signal)
    slist.data = [[5, None, 101], [2, None, 102], [3, None, 103]]
    slist.get_model().handler_unblock(slist.row_changed_signal)

    slist.renumber()
    assert slist.data[0][0] == 1
    assert slist.data[1][0] == 2
    assert slist.data[2][0] == 3


def test_generated_methods(mock_thread: MagicMock) -> None:
    """Test generated methods like save_pdf and rotate."""
    slist = Document()

    # Test save_pdf (generated by _save_method_generator)
    slist.save_pdf(filename="test.pdf")
    mock_thread.save_pdf.assert_called_once()

    # Test rotate (generated by _modify_method_generator)
    slist.rotate(angle=90)
    mock_thread.rotate.assert_called_once()


def test_add_page_insert_before() -> None:
    """Test add_page inserts at the start of the document."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103, **{"insert-after": INSERT_AT_START})
    assert [row[2] for row in slist.data] == [103, 101, 102], "inserted at start"
    assert [row[0] for row in slist.data] == [1, 2, 3], "renumbered consecutively"


def test_add_page_renumbers() -> None:
    """Test add_page keeps page numbers consecutive."""
    slist = Document()

    # Empty document, out-of-order add
    slist.add_page(10, None, 101)
    slist.add_page(10, None, 102)
    assert [row[0] for row in slist.data] == [1, 2], "renumbered consecutively"

    # Insert after a given page renumbers the remainder
    slist.add_page(10, None, 103, **{"insert-after": 101})
    assert [row[2] for row in slist.data] == [101, 103, 102], "inserted after 101"
    assert [row[0] for row in slist.data] == [1, 2, 3], "renumbered consecutively"


def test_add_page_in_order_append_skips_renumber() -> None:
    """Test add_page does not renumber when an in-order page is appended."""
    slist = Document()
    slist.add_page(1, None, 101)

    with patch("scantpaper.basedocument.BaseDocument.renumber") as mock_renumber:
        slist.add_page(2, None, 102)

    mock_renumber.assert_not_called()
    assert [row[0] for row in slist.data] == [1, 2], "numbers remain consecutive"


def test_add_page_out_of_order_append_renumbers() -> None:
    """Test add_page renumbers when an out-of-order page is appended."""
    slist = Document()
    slist.add_page(10, None, 101)

    with patch("scantpaper.basedocument.BaseDocument.renumber") as mock_renumber:
        slist.add_page(10, None, 102)

    mock_renumber.assert_called_once()


def test_paste_selection_complex() -> None:
    """Test paste_selection with specific destination and position."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)

    data_to_paste = [[1, None, 101]]

    # Mock the clone_pages response
    def mock_send(
        cmd: str,
        _args: object,
        data_callback: Callable[[object], object] | None = None,
        finished_callback: Callable[..., object] | None = None,
    ) -> None:
        del finished_callback
        if cmd == "clone_pages":
            response = MagicMock()
            response.info = {"type": "page", "new_pages": [[3, None, 103]]}
            cast("Callable[[object], object]", data_callback)(response)

    slist.thread.send = mock_send

    # Paste AFTER index 0 (so at index 1)
    slist.paste_selection(data=data_to_paste, dest=0, how="after")

    assert len(slist.data) == 3
    assert slist.data[1][2] == 103


def test_get_page_index_errors() -> None:
    """Test get_page_index error handling."""
    slist = Document()
    error_callback = MagicMock()

    # Range "all" on empty document
    assert slist.get_page_index("all", error_callback) == []
    error_callback.assert_called_with(None, "Get page", "No pages to process")

    # Range "selected" with no selection
    slist.add_page(1, None, 101)
    slist.get_selection().unselect_all()
    assert slist.get_page_index("selected", error_callback) == []
    error_callback.assert_called_with(None, "Get page", "No pages selected")


def test_get_page_text_layers_all_range() -> None:
    """The all range requests every page's text layer in order."""
    slist = Document()
    for number, page_id in enumerate([101, 102, 103], start=1):
        slist.add_page(number, None, page_id)
    finished_callback = MagicMock()
    error_callback = MagicMock()
    sent: dict[str, object] = {}

    def mock_send(process: str, *args: object, **kwargs: object) -> MagicMock:
        sent["process"] = process
        sent["args"] = args
        sent["kwargs"] = kwargs
        response = MagicMock()
        response.info = ["first", None, "third"]
        cast("Callable[..., object]", kwargs["finished_callback"])(response)
        return MagicMock()

    slist.thread.send = mock_send
    slist.get_page_text_layers("all", finished_callback, error_callback)

    assert sent["process"] == "get_text_layers"
    sent_args = cast("tuple[object, ...]", sent["args"])
    assert sent_args[0] == {"page_ids": [101, 102, 103]}
    assert cast("dict[str, object]", sent["kwargs"])["error_callback"] is error_callback
    finished_callback.assert_called_once_with(["first", None, "third"])
    error_callback.assert_not_called()


def test_get_page_text_layers_selected_range() -> None:
    """The selected range requests only the selected pages."""
    slist = Document()
    for number, page_id in enumerate([101, 102, 103], start=1):
        slist.add_page(number, None, page_id)
    slist.select([0, 2])
    finished_callback = MagicMock()
    error_callback = MagicMock()
    send = MagicMock()
    slist.thread.send = send

    slist.get_page_text_layers("selected", finished_callback, error_callback)

    send.assert_called_once()
    process, request = send.call_args.args
    assert process == "get_text_layers"
    assert request == {"page_ids": [101, 103]}
    assert send.call_args.kwargs["error_callback"] is error_callback


def test_get_page_text_layers_reports_empty_ranges() -> None:
    """No pages to process or select reports through the error callback."""
    slist = Document()
    finished_callback = MagicMock()
    error_callback = MagicMock()
    send = MagicMock()
    slist.thread.send = send

    slist.get_page_text_layers("all", finished_callback, error_callback)
    error_callback.assert_called_with(None, "Get page", "No pages to process")

    slist.add_page(1, None, 101)
    slist.get_selection().unselect_all()
    slist.get_page_text_layers("selected", finished_callback, error_callback)
    error_callback.assert_called_with(None, "Get page", "No pages selected")
    assert not any(
        call.args and call.args[0] == "get_text_layers" for call in send.call_args_list
    )
    finished_callback.assert_not_called()


def test_on_row_changed_sorting() -> None:
    """Test _on_row_changed triggers renumbering and maintains selection."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)

    # Edit page 2 to become page 0 (should sort before page 1)
    slist.data[1][0] = 0
    # Manually trigger row-changed
    slist._on_row_changed(None, 1, 0, 0)

    # After sort and renumber, they should be 1 and 2
    # renumber() sets ascending if no start/step given.
    assert slist.data[0][2] == 102


def test_find_page_by_uuid_none() -> None:
    """Test find_page_by_uuid with None."""
    slist = Document()
    assert slist.find_page_by_uuid(None) is None


def test_open_session_error_missing_file() -> None:
    """Test open_session reports an unreadable session file."""
    slist = Document()
    error_callback = MagicMock()
    slist.open_session(db="some-missing.db", error_callback=error_callback)
    error_callback.assert_called_once()


def test_save_session_marks_pages_saved() -> None:
    """Saving a session marks the pages as saved."""
    slist = Document()
    slist.thread.save_as = MagicMock()
    slist.thread.mark_all_pages_saved = MagicMock()
    slist.save_session("file.sdb")
    slist.thread.save_as.assert_called_once_with("file.sdb")
    slist.thread.mark_all_pages_saved.assert_called_once()


def test_open_session_leaves_no_temp_snapshot() -> None:
    """Opening a session in place leaves no restorable temporary snapshot."""
    slist = Document()
    temp_dir = tempfile.mkdtemp()
    slist.dir = pathlib.Path(temp_dir)
    scratch = pathlib.Path(str(slist.dir) + ".sdb")
    scratch.write_text("stale snapshot", encoding="utf-8")

    with tempfile.NamedTemporaryFile(suffix=".sdb", delete=False) as tmp:
        tmp_name = tmp.name

    def mock_send(process: str, *_args: object, **kwargs: object) -> MagicMock:
        if process == "open" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(MagicMock())
        elif process == "page_number_table" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(
                MagicMock(info=[[1, None, 101]])
            )
        return MagicMock()

    slist.thread.send = mock_send

    try:
        slist.open_session(db=tmp_name, error_callback=MagicMock())
        assert len(slist.data) == 1
        assert not scratch.exists()
    finally:
        if pathlib.Path(tmp_name).exists():
            pathlib.Path(tmp_name).unlink()
        shutil.rmtree(temp_dir)


def test_restore_session_consumes_snapshot(tmp_path: pathlib.Path) -> None:
    """A successful restore removes the snapshot and its session directory."""
    slist = Document()
    session_dir = tmp_path / "scantpaper-restore"
    session_dir.mkdir()
    snapshot = tmp_path / "scantpaper-restore.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")
    sidecars = [pathlib.Path(f"{snapshot}-wal"), pathlib.Path(f"{snapshot}-shm")]
    for sidecar in sidecars:
        sidecar.write_text("sidecar", encoding="utf-8")
    lock = pathlib.Path(f"{snapshot}.lock")
    lock.write_text("lock", encoding="utf-8")

    finished_callback = Mock()
    error_callback = Mock()

    def mock_send(process: str, *_args: object, **kwargs: object) -> MagicMock:
        if process == "restore_snapshot" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(MagicMock())
        elif process == "page_number_table" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(
                MagicMock(info=[[1, None, 101]])
            )
        return MagicMock()

    slist.thread.send = mock_send
    slist.restore_session(
        db=str(snapshot),
        error_callback=error_callback,
        finished_callback=finished_callback,
    )

    assert len(slist.data) == 1
    assert slist.data[0][2] == 101
    assert not snapshot.exists()
    assert not any(sidecar.exists() for sidecar in sidecars)
    assert not lock.exists()
    assert not session_dir.exists()
    finished_callback.assert_called_once_with(None)
    error_callback.assert_not_called()


def test_restore_session_keeps_snapshot_on_error(tmp_path: pathlib.Path) -> None:
    """A restore failure leaves the snapshot available for another attempt."""
    slist = Document()
    snapshot = tmp_path / "scantpaper-failed.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")
    errors: list[str] = []

    def mock_send(process: str, *_args: object, **kwargs: object) -> MagicMock:
        if process == "restore_snapshot" and "error_callback" in kwargs:
            response = MagicMock()
            response.status = "restore failed"
            cast("Callable[..., object]", kwargs["error_callback"])(response)
        return MagicMock()

    slist.thread.send = mock_send
    slist.restore_session(
        db=str(snapshot),
        error_callback=lambda _src, _msg, status: errors.append(status),
    )

    assert errors == ["restore failed"]
    assert snapshot.exists()


def test_restore_session_table_failure_keeps_snapshot(
    tmp_path: pathlib.Path,
) -> None:
    """The snapshot is consumed only after the page table is available."""
    slist = Document()
    snapshot = tmp_path / "scantpaper-table-failed.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")
    errors: list[str] = []

    def mock_send(process: str, *_args: object, **kwargs: object) -> MagicMock:
        if process == "restore_snapshot" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(MagicMock())
        elif process == "page_number_table" and "error_callback" in kwargs:
            response = MagicMock()
            response.status = "table failed"
            cast("Callable[..., object]", kwargs["error_callback"])(response)
        return MagicMock()

    slist.thread.send = mock_send
    slist.restore_session(
        db=str(snapshot),
        error_callback=lambda _src, _msg, status: errors.append(status),
    )

    assert errors == ["table failed"]
    assert snapshot.exists()


def test_restore_session_missing_file() -> None:
    """A missing snapshot is reported without sending a restore request."""
    slist = Document()
    errors: list[str] = []
    slist.restore_session(
        db="missing.sdb",
        error_callback=lambda _src, _msg, status: errors.append(status),
    )
    assert errors
    assert "Unable to read" in errors[0]


def test_restore_session_no_db() -> None:
    """A restore without a database path reports an error."""
    slist = Document()
    errors: list[str] = []
    slist.restore_session(
        error_callback=lambda _src, _msg, status: errors.append(status),
    )
    assert errors == ["Error: session file not defined"]


def test_consume_snapshot_removes_orphan(tmp_path: pathlib.Path) -> None:
    """An orphaned snapshot is removed without requiring its directory."""
    slist = Document()
    snapshot = tmp_path / "scantpaper-orphan.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")
    slist._consume_snapshot(str(snapshot))
    assert not snapshot.exists()


def test_consume_snapshot_keeps_unrelated_directory(tmp_path: pathlib.Path) -> None:
    """A non-session directory is not removed with the snapshot."""
    slist = Document()
    unrelated = tmp_path / "user"
    unrelated.mkdir()
    snapshot = tmp_path / "user.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")
    slist._consume_snapshot(str(snapshot))
    assert not snapshot.exists()
    assert unrelated.exists()


def test_consume_snapshot_non_sdb_suffix(tmp_path: pathlib.Path) -> None:
    """A path without the .sdb suffix is removed without touching a directory."""
    slist = Document()
    snapshot = tmp_path / "not-a-session.db"
    snapshot.write_text("snapshot", encoding="utf-8")
    slist._consume_snapshot(str(snapshot))
    assert not snapshot.exists()


def test_consume_snapshot_logs_directory_error(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """A directory that cannot be removed does not hide the removed database."""
    slist = Document()
    session_dir = tmp_path / "scantpaper-errorx"
    session_dir.mkdir()
    snapshot = tmp_path / "scantpaper-errorx.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")
    mocker.patch("scantpaper.helpers.shutil.rmtree", side_effect=OSError("denied"))
    mock_logger = mocker.patch("scantpaper.helpers.logger")

    slist._consume_snapshot(str(snapshot))

    assert not snapshot.exists()
    assert session_dir.exists()
    mock_logger.exception.assert_called_once()


def test_consume_snapshot_logs_remove_error(
    mocker: pytest.MockerFixture,
) -> None:
    """A snapshot-removal error is logged without failing the restore."""
    slist = Document()
    mocker.patch(
        "scantpaper.basedocument.remove_session_snapshot",
        side_effect=OSError("denied"),
    )
    mock_logger = mocker.patch("scantpaper.basedocument.logger")

    slist._consume_snapshot("snapshot.sdb")

    mock_logger.exception.assert_called_once()


def test_auto_rotate_callback() -> None:
    """The auto-rotate wrapper keeps page rows and reports the summary."""
    slist = Document()
    captured: dict[str, object] = {}

    def mock_auto_rotate(**kwargs: object) -> None:
        captured.update(kwargs)

    slist.thread.auto_rotate = mock_auto_rotate
    slist.data_callback = MagicMock()
    summary_callback = MagicMock()

    slist.auto_rotate(pages=[1], summary_callback=summary_callback)

    data_callback = cast("Callable[[object], None]", captured["data_callback"])
    summary_response = MagicMock()
    summary_response.info = {
        "type": "auto-rotate-summary",
        "rotated": 1,
        "unchanged": 0,
    }
    data_callback(summary_response)

    summary_callback.assert_called_once_with(summary_response)
    slist.data_callback.assert_not_called()

    page_response = MagicMock()
    page_response.info = {"type": "page", "row": (1, None, 2)}
    data_callback(page_response)

    slist.data_callback.assert_called_once()
    assert slist.data_callback.call_args.args[0] is page_response
    assert slist.data_callback.call_args.kwargs["options"]["pages"] == [1]
    assert "summary_callback" not in captured

    # A summary without a summary callback is ignored without error.
    captured.clear()
    slist.auto_rotate(pages=[2])
    data_callback_without_summary = cast(
        "Callable[[object], None]", captured["data_callback"]
    )
    data_callback_without_summary(summary_response)
    slist.data_callback.assert_called_once()


def test_modify_method_callback() -> None:
    """Test the callback generated by _modify_method_generator."""
    slist = Document()
    slist.add_page = MagicMock()

    # Generic response with type='page'
    response = MagicMock()
    response.info = {"type": "page", "row": (1, None, 101)}

    # Trigger a modify method to get the callback
    # We need to capture the data_callback passed to thread.rotate or similar
    # generated methods use getattr(self.thread, _method_name)
    captured = {}

    def mock_rotate(**kwargs: object) -> None:
        captured["data_callback"] = kwargs.get("data_callback")

    slist.thread.rotate = mock_rotate
    slist.rotate(angle=90)

    assert captured["data_callback"] is not None
    captured["data_callback"](response)
    slist.add_page.assert_called_with(1, None, 101, type="page", row=(1, None, 101))

    # Test logger_callback branch
    logger_cb = MagicMock()
    slist.rotate(angle=90, logger_callback=logger_cb)
    response.info = {"type": "other"}
    captured["data_callback"](response)
    logger_cb.assert_called_with(response)


def test_data_callback_forwards_progress() -> None:
    """String progress data reaches the configured progress callback."""
    slist = Document()
    progress = MagicMock()
    response = MagicMock()
    response.info = "Importing hOCR page 1 of 2"

    slist.data_callback(response, {"progress_callback": progress})

    progress.assert_called_once_with(response)


def test_import_hocr_uses_modify_method_generator() -> None:
    """The import action forwards its options and a data callback."""
    slist = Document()
    captured: dict[str, object] = {}

    def mock_import(**kwargs: object) -> None:
        captured.update(kwargs)

    slist.thread.import_hocr = mock_import
    slist.import_hocr(path="/tmp/page.hocr", list_of_pages=[1, 2])

    assert captured["path"] == "/tmp/page.hocr"
    assert captured["list_of_pages"] == [1, 2]
    assert "data_callback" in captured, "progress data callback is supplied"
    assert "pidfile" in captured, "cancellation pidfile is supplied"


def test_open_session_error_no_db() -> None:
    """Test open_session with missing db key."""
    slist = Document()
    error_callback = MagicMock()
    slist.open_session(error_callback=error_callback)
    error_callback.assert_called_once()


def test_on_drag_prepare_requires_a_row(mocker: pytest.MockerFixture) -> None:
    """Test _on_drag_prepare returns None when no row is under the pointer."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.select(0)
    mocker.patch.object(slist, "get_row_at", return_value=None)

    assert slist._on_drag_prepare(MagicMock(), 0.0, 0.0) is None
    assert slist._internal_drag is False
    assert slist._drag_rows is None


def test_on_drag_prepare_starts_internal_drag(
    mocker: pytest.MockerFixture,
) -> None:
    """Test _on_drag_prepare provides data and flags an internal drag."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.select(0)
    mocker.patch.object(slist, "get_row_at", return_value=0)

    provider = slist._on_drag_prepare(MagicMock(), 0.0, 0.0)
    assert provider is not None
    assert slist._internal_drag is True
    assert slist._drag_rows == [0]


def test_on_drag_prepare_uses_grabbed_row_over_stale_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """A grabbed row outside the selection becomes the only drag subject."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.select(1)
    mocker.patch.object(slist, "get_row_at", return_value=0)

    assert slist._on_drag_prepare(MagicMock(), 0.0, 0.0) is not None
    assert slist._drag_rows == [0]


def test_on_drag_prepare_keeps_a_selected_multi_page_drag(
    mocker: pytest.MockerFixture,
) -> None:
    """Grabbing a row already in the selection keeps the whole selection."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.select([0, 1])
    mocker.patch.object(slist, "get_row_at", return_value=1)

    assert slist._on_drag_prepare(MagicMock(), 0.0, 0.0) is not None
    assert slist._drag_rows == [0, 1]


def test_on_drag_prepare_starts_without_a_prior_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """A drag can start on a row even when nothing is selected yet."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.get_selection().unselect_all()
    mocker.patch.object(slist, "get_row_at", return_value=0)

    assert slist._on_drag_prepare(MagicMock(), 0.0, 0.0) is not None
    assert slist._drag_rows == [0]


def test_row_drag_payload_is_not_text(mocker: pytest.MockerFixture) -> None:
    """The internal payload matches the row target but no text target."""
    slist = Document()
    slist.add_page(1, None, 101)
    mocker.patch.object(slist, "get_row_at", return_value=0)

    provider = slist._on_drag_prepare(MagicMock(), 0.0, 0.0)
    assert provider is not None
    formats = provider.ref_formats()
    text_target = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.COPY)

    assert not Gdk.ContentFormats.match(formats, text_target.get_formats()), (
        "the row payload must not be accepted as text"
    )
    assert Gdk.ContentFormats.match(formats, slist.rows_drop_target.get_formats()), (
        "the row payload must match the row target"
    )


def _test_pixbuf(width: int, height: int) -> GdkPixbuf.Pixbuf:
    """Create a solid pixbuf of the given size."""
    pixbuf = GdkPixbuf.Pixbuf.new(
        GdkPixbuf.Colorspace.RGB,
        has_alpha=True,
        bits_per_sample=8,
        width=width,
        height=height,
    )
    pixbuf.fill(0x336699FF)
    return pixbuf


def _icon_args(source: MagicMock) -> tuple[Gdk.Texture, int, int]:
    """Return the paintable and hotspot passed to set_icon."""
    source.set_icon.assert_called_once()
    icon, hot_x, hot_y = source.set_icon.call_args.args
    assert isinstance(icon, Gdk.Texture)
    return icon, hot_x, hot_y


def _drop_target(state: Gdk.ModifierType) -> MagicMock:
    """Return a drop target whose keyboard reports the given modifier state."""
    keyboard = MagicMock()
    keyboard.get_modifier_state.return_value = state
    seat = MagicMock()
    seat.get_keyboard.return_value = keyboard
    device = MagicMock()
    device.get_seat.return_value = seat
    drop = MagicMock()
    drop.get_device.return_value = device
    target = MagicMock()
    target.get_current_drop.return_value = drop
    return target


def test_on_drag_begin_uses_dragged_thumbnail() -> None:
    """Test the drag icon is the dragged page's thumbnail."""
    slist = Document()
    slist.add_page(1, _test_pixbuf(4, 3), 101)
    slist._drag_rows = [0]
    source = MagicMock()

    slist._on_drag_begin(source, MagicMock())

    icon, hot_x, hot_y = _icon_args(source)
    assert (icon.get_width(), icon.get_height()) == (4, 3)
    assert (hot_x, hot_y) == (0, 0)


def test_on_drag_begin_without_dragged_rows_uses_blank_icon() -> None:
    """Test the drag icon is blank when no drag subject is set."""
    slist = Document()
    source = MagicMock()

    slist._on_drag_begin(source, MagicMock())

    icon, hot_x, hot_y = _icon_args(source)
    assert (icon.get_width(), icon.get_height()) == (1, 1)
    assert (hot_x, hot_y) == (0, 0)


def test_on_drag_begin_without_thumbnail_uses_blank_icon() -> None:
    """Test the drag icon is blank when the dragged page has no thumbnail."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist._drag_rows = [0]
    source = MagicMock()

    slist._on_drag_begin(source, MagicMock())

    icon, hot_x, hot_y = _icon_args(source)
    assert (icon.get_width(), icon.get_height()) == (1, 1)
    assert (hot_x, hot_y) == (0, 0)


def test_on_drag_begin_multi_selection_uses_first_page() -> None:
    """Test a multi-page drag uses the first dragged page's thumbnail."""
    slist = Document()
    slist.add_page(1, _test_pixbuf(4, 3), 101)
    slist.add_page(2, _test_pixbuf(6, 5), 102)
    slist._drag_rows = [0, 1]
    source = MagicMock()

    slist._on_drag_begin(source, MagicMock())

    icon, _hot_x, _hot_y = _icon_args(source)
    assert (icon.get_width(), icon.get_height()) == (4, 3)


def test_on_rows_accept_only_internal_drags() -> None:
    """Test _on_rows_accept accepts only our own row drags."""
    slist = Document()

    slist._internal_drag = True
    assert slist._on_rows_accept(MagicMock(), MagicMock()) is True

    slist._internal_drag = False
    assert slist._on_rows_accept(MagicMock(), MagicMock()) is False


def test_on_rows_leave_clears_the_indicator(
    mocker: pytest.MockerFixture,
) -> None:
    """Leaving the list hides the insertion line."""
    slist = Document()
    clear = mocker.patch.object(slist, "clear_drop_indicator")

    slist._on_rows_leave(MagicMock())

    clear.assert_called_once()


def test_on_drop_rows_clears_the_indicator(
    mocker: pytest.MockerFixture,
) -> None:
    """A drop hides the insertion line before dispatching."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist._drag_rows = [0]
    slist.get_drop_index = MagicMock(return_value=None)
    slist.reorder_pages = MagicMock()
    clear = mocker.patch.object(slist, "clear_drop_indicator")

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 500.0)
        is True
    )
    clear.assert_called_once()


def test_on_drop_rows_reorders() -> None:
    """Test _on_drop_rows dispatches reorder_pages with the drop position."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist._drag_rows = [0]
    slist.reorder_pages = MagicMock()

    slist.get_drop_index = MagicMock(return_value=(2, True))

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 0.0)
        is True
    )
    # A drop after row 2 is index 3 in the current list; removing the moved
    # page shifts the insertion point to 2.
    slist.reorder_pages.assert_called_once_with([101], 2)


def test_on_drop_rows_drops_down_after_the_indicated_row() -> None:
    """A downward drop lands immediately after the row, not one past it."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist._drag_rows = [0]
    slist.reorder_pages = MagicMock()
    slist.get_drop_index = MagicMock(return_value=(1, True))

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 0.0)
        is True
    )
    slist.reorder_pages.assert_called_once_with([101], 1)


def test_on_drop_rows_drops_a_block_down_after_the_indicated_row() -> None:
    """A downward block drop is shifted by every moved page above the gap."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist._drag_rows = [0, 1]
    slist.reorder_pages = MagicMock()
    slist.get_drop_index = MagicMock(return_value=(2, True))

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 0.0)
        is True
    )
    slist.reorder_pages.assert_called_once_with([101, 102], 1)


def test_on_drop_rows_drops_up_without_shifting() -> None:
    """An upward drop's destination is already a post-removal index."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist._drag_rows = [2]
    slist.reorder_pages = MagicMock()
    slist.get_drop_index = MagicMock(return_value=(0, False))

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 0.0)
        is True
    )
    slist.reorder_pages.assert_called_once_with([103], 0)


def test_on_drop_rows_no_selection() -> None:
    """Test _on_drop_rows declines a drop without a drag subject."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist._drag_rows = None
    slist.reorder_pages = MagicMock()

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 0.0)
        is False
    )
    slist.reorder_pages.assert_not_called()


def test_on_drop_rows_appends_without_dest_row() -> None:
    """Test _on_drop_rows appends at the end when there is no dest row."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist._drag_rows = [0]
    slist.reorder_pages = MagicMock()
    slist.get_drop_index = MagicMock(return_value=None)

    assert (
        slist._on_drop_rows(_drop_target(Gdk.ModifierType(0)), _RowDrag(), 0.0, 500.0)
        is True
    )
    # The end-of-list index 2 shrinks to 1 once the moved page is removed.
    slist.reorder_pages.assert_called_once_with([101], 1)


def test_copy_pages_to_clones_and_selects() -> None:
    """Test copy_pages_to dispatches clone_pages at dest and selects the copies."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.get_selection().unselect_all()
    slist.select(0)

    sent: dict[str, object] = {}

    def mock_send(cmd: str, args: object, **kwargs: object) -> None:
        if cmd == "clone_pages":
            sent["cmd"] = cmd
            sent["args"] = args
            response = MagicMock(info={"type": "page", "new_pages": [[1, None, 201]]})
            cast("Callable[..., object]", kwargs["data_callback"])(response)

    slist.thread.send = mock_send

    slist.copy_pages_to([101], 1)

    assert sent == {"cmd": "clone_pages", "args": {"page_ids": [101], "dest": 1}}
    assert [row[2] for row in slist.data] == [101, 201, 102]
    assert slist.get_selected_indices() == [1]


def test_on_drop_rows_ctrl_copies_instead_of_reordering() -> None:
    """Test a Ctrl-drop clones the selection at the drop position."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist._drag_rows = [0]
    slist.reorder_pages = MagicMock()
    slist.get_drop_index = MagicMock(return_value=(1, True))

    commands: list[str] = []

    def mock_send(cmd: str, _args: object, **kwargs: object) -> None:
        commands.append(cmd)
        if cmd == "clone_pages":
            response = MagicMock(info={"type": "page", "new_pages": [[2, None, 201]]})
            cast("Callable[..., object]", kwargs["data_callback"])(response)

    slist.thread.send = mock_send

    assert (
        slist._on_drop_rows(
            _drop_target(Gdk.ModifierType.CONTROL_MASK),
            _RowDrag(),
            0.0,
            0.0,
        )
        is True
    )
    slist.reorder_pages.assert_not_called()
    assert "clone_pages" in commands
    assert [row[2] for row in slist.data] == [101, 102, 201]
    assert slist.get_selected_indices() == [2]


def test_on_drop_rows_ctrl_copies_multi_page_in_order() -> None:
    """Test a Ctrl-drop copies a block in its original order and selects it."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist._drag_rows = [0, 1]
    slist.get_drop_index = MagicMock(return_value=(2, True))

    sent_args: list[object] = []

    def mock_send(cmd: str, args: object, **kwargs: object) -> None:
        if cmd == "clone_pages":
            sent_args.append(args)
            response = MagicMock(
                info={
                    "type": "page",
                    "new_pages": [[3, None, 201], [4, None, 202]],
                }
            )
            cast("Callable[..., object]", kwargs["data_callback"])(response)

    slist.thread.send = mock_send

    assert (
        slist._on_drop_rows(
            _drop_target(Gdk.ModifierType.CONTROL_MASK),
            _RowDrag(),
            0.0,
            0.0,
        )
        is True
    )
    assert sent_args == [{"page_ids": [101, 102], "dest": 3}]
    assert [row[2] for row in slist.data] == [101, 102, 103, 201, 202]
    assert slist.get_selected_indices() == [3, 4]


def test_on_drop_rows_ctrl_keeps_clipboard_and_delete_state() -> None:
    """Test a Ctrl-drop leaves the clipboard alone and never suppresses delete."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist._drag_rows = [0]
    slist.get_drop_index = MagicMock(return_value=(0, True))

    clipboard = MagicMock()
    clipboard.data = [[1, None, 999]]
    slist.clipboard = clipboard

    commands: list[str] = []

    def mock_send(cmd: str, _args: object, **kwargs: object) -> None:
        commands.append(cmd)
        if cmd == "clone_pages":
            response = MagicMock(info={"type": "page", "new_pages": [[1, None, 201]]})
            cast("Callable[..., object]", kwargs["data_callback"])(response)

    slist.thread.send = mock_send

    assert (
        slist._on_drop_rows(
            _drop_target(Gdk.ModifierType.CONTROL_MASK),
            _RowDrag(),
            0.0,
            0.0,
        )
        is True
    )

    assert clipboard.data == [[1, None, 999]]
    assert slist._suppress_delete is False
    assert "delete_pages" not in commands


def test_control_held_reads_keyboard_state() -> None:
    """Test _control_held reflects the keyboard modifier state."""
    slist = Document()
    assert slist._control_held(_drop_target(Gdk.ModifierType.CONTROL_MASK)) is True
    assert slist._control_held(_drop_target(Gdk.ModifierType(0))) is False


def test_control_held_without_drop() -> None:
    """Test _control_held is false when there is no current drop."""
    target = MagicMock()
    target.get_current_drop.return_value = None
    assert Document()._control_held(target) is False


def test_control_held_without_device() -> None:
    """Test _control_held is false when the drop carries no device."""
    drop = MagicMock()
    drop.get_device.return_value = None
    target = MagicMock()
    target.get_current_drop.return_value = drop
    assert Document()._control_held(target) is False


def test_control_held_without_seat() -> None:
    """Test _control_held is false when the device has no seat."""
    device = MagicMock()
    device.get_seat.return_value = None
    drop = MagicMock()
    drop.get_device.return_value = device
    target = MagicMock()
    target.get_current_drop.return_value = drop
    assert Document()._control_held(target) is False


def test_control_held_without_keyboard() -> None:
    """Test _control_held is false when the seat has no keyboard."""
    seat = MagicMock()
    seat.get_keyboard.return_value = None
    device = MagicMock()
    device.get_seat.return_value = seat
    drop = MagicMock()
    drop.get_device.return_value = device
    target = MagicMock()
    target.get_current_drop.return_value = drop
    assert Document()._control_held(target) is False


def test_on_drop_files_imports_files() -> None:
    """Test _on_drop_files imports the dropped files."""
    slist = Document()
    slist.import_files = MagicMock()
    gio_file = MagicMock()
    gio_file.get_uri.return_value = "file:///tmp/test.png"
    file_list = MagicMock()
    file_list.get_files.return_value = [gio_file]

    assert slist._on_drop_files(MagicMock(), file_list, 0.0, 0.0) is True
    slist.import_files.assert_called_with(paths=["file:///tmp/test.png"])


def test_reorder_data_moves_pages() -> None:
    """Test _reorder_data reorders self.data and reselects moved pages."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    # move page 101 to the end (worker returns 0-based positions)
    slist._reorder_data([101], [(2, None, 101)])

    assert [row[2] for row in slist.data] == [102, 103, 101], "page moved to end"
    assert [row[0] for row in slist.data] == [1, 2, 3], "renumbered consecutively"
    assert slist.get_selected_indices() == [2], "moved page reselected"


def test_reorder_pages_data_callback() -> None:
    """Test reorder_pages data callback reorders data but keeps the suppress flag set."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist.thread.send = MagicMock()

    slist.reorder_pages([101], 2)
    assert slist._suppress_delete is True, "deletion suppressed during reorder"

    # invoke the data callback captured from thread.send to simulate the
    # worker thread's async response arriving before the drag has ended
    data_callback = slist.thread.send.call_args.kwargs["data_callback"]
    response = MagicMock()
    response.info = {"type": "page", "new_pages": [[2, None, 101]]}
    data_callback(response)

    assert [row[2] for row in slist.data] == [102, 103, 101], "page moved to end"
    assert slist._suppress_delete is True, (
        "suppress flag survives the worker response so a stray deletion "
        "during the drag is suppressed"
    )


def test_reorder_then_stray_deletion_not_double_deleted() -> None:
    """Test a stray deletion after a reorder is suppressed even after the reorder completes."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)
    slist.thread.send = MagicMock()

    slist.reorder_pages([101], 2)

    # the worker reorder response is delivered (fast path) before the drag ends
    data_callback = slist.thread.send.call_args.kwargs["data_callback"]
    data_callback(MagicMock(info={"type": "page", "new_pages": [[2, None, 101]]}))
    assert slist._suppress_delete is True, "still suppressed after reorder response"

    # A deletion during the drag must be suppressed, otherwise it would
    # remove the just-moved page while self.data still holds it.
    slist.select([0])
    slist.delete_selection()
    slist.delete_selection()

    # the deletions must all have been suppressed - no delete_pages request
    for call in slist.thread.send.call_args_list:
        assert call.args[0] != "delete_pages", "delete_pages must not be dispatched"
    assert [row[2] for row in slist.data] == [102, 103, 101], "reorder preserved"
    assert slist._suppress_delete is True, "flag stays set until the drag ends"

    # once the whole drag is over the suppression is lifted
    slist._on_drag_end(None, None, None)
    assert slist._suppress_delete is False, "flag cleared at drag-end"


def test_drag_end_clears_drag_state(mocker: pytest.MockerFixture) -> None:
    """Test a lingering reorder suppression and drag subject are cleared."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist._suppress_delete = True
    slist._drag_rows = [0]
    clear = mocker.patch.object(slist, "clear_drop_indicator")

    slist._on_drag_end(None, None, None)

    assert slist._suppress_delete is False, "drag-end clears the suppress flag"
    assert slist._drag_rows is None, "drag-end clears the drag subject"
    clear.assert_called_once()


def test_delete_selection_suppressed_after_reorder() -> None:
    """Test delete_selection is suppressed during a reorder drag."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.thread.send = MagicMock()

    slist._suppress_delete = True
    slist.select([0, 1])
    slist.delete_selection()

    assert len(slist.data) == 2, "delete suppressed"
    assert slist._suppress_delete is True, "flag stays set until drag-end"
    # no delete_pages request was dispatched
    for call in slist.thread.send.call_args_list:
        assert call.args[0] != "delete_pages"


def test_on_row_changed_moves_page() -> None:
    """Test _on_row_changed moves the edited page to its number's position."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    slist.select(0)
    slist.data[0][0] = 3
    assert [row[2] for row in slist.data] == [102, 103, 101], "page moved to position 3"
    assert [row[0] for row in slist.data] == [1, 2, 3], "renumbered consecutively"


def test_cut_selection() -> None:
    """Test cut_selection."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)

    # Mock delete_selection_extra since it is tested separately and complex
    slist.delete_selection_extra = MagicMock()

    slist.get_selection().unselect_all()
    slist.select(0)
    data = slist.cut_selection()
    assert data is not None
    assert len(data) == 1
    assert data[0][2] == 101
    slist.delete_selection_extra.assert_called_once()


def test_copy_selection_empty() -> None:
    """Test copy_selection with no selection."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.get_selection().unselect_all()

    assert slist.copy_selection() is None


def test_set_paper_sizes(mock_thread: MagicMock) -> None:
    """Test set_paper_sizes."""
    slist = Document()
    sizes: dict[str, object] = {"A4": (A4_WIDTH_MM, A4_HEIGHT_MM)}
    slist.set_paper_sizes(sizes)

    mock_thread.send.assert_called_with("set_paper_sizes", sizes)


def test_paste_selection_default_dest() -> None:
    """Test paste_selection with default destination (append)."""
    slist = Document()
    slist.add_page(1, None, 101)

    data_to_paste = [[1, None, 101]]

    def mock_send(
        cmd: str,
        _args: object,
        data_callback: Callable[[object], object] | None = None,
        finished_callback: Callable[..., object] | None = None,
    ) -> None:
        del finished_callback
        if cmd == "clone_pages":
            response = MagicMock()
            response.info = {"type": "page", "new_pages": [[2, None, 102]]}
            cast("Callable[[object], object]", data_callback)(response)

    slist.thread.send = mock_send

    finished_callback = MagicMock()
    slist.paste_selection(data=data_to_paste, finished_callback=finished_callback)

    assert len(slist.data) == 2
    assert slist.data[1][2] == 102
    finished_callback.assert_called_once()


def test_selection_changed_blocked(mock_thread: MagicMock) -> None:
    """Test _on_selection_changed when signals blocked."""
    slist = Document()
    slist._block_signals = True
    slist.add_page(1, None, 101)
    slist.select(0)

    # Signal handler is connected to thread.send("set_selection", ...)
    # But mock_thread is autouse.
    # We need to check if send was called with "set_selection"
    # Wait, add_page triggers selection change internally but we blocked our custom flag
    # Let's verify manually calling the handler
    slist._on_selection_changed(None)
    # Should not have sent anything
    calls = [
        c
        for c in mock_thread.send.call_args_list
        if c.args and c.args[0] == "set_selection"
    ]
    assert not calls

    slist._block_signals = False
    slist._on_selection_changed(None)
    calls = [
        c
        for c in mock_thread.send.call_args_list
        if c.args and c.args[0] == "set_selection"
    ]
    assert calls


def test_dnd_controllers_installed() -> None:
    """Test that BaseDocument installs the GTK4 drag source and drop targets."""
    slist = Document()

    controllers = list(slist.observe_controllers())
    assert any(isinstance(c, Gtk.DragSource) for c in controllers)
    drop_targets = [c for c in controllers if isinstance(c, Gtk.DropTarget)]
    assert len(drop_targets) == 2
    assert slist.rows_drop_target in drop_targets
    assert slist.files_drop_target in drop_targets


def test_delete_selection_extra_reselect() -> None:
    """Test delete_selection_extra re-selecting nearest page."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    def mock_delete_selection(**kwargs: object) -> None:
        # We MUST capture the indices before deleting anything from data.
        indices_to_del = sorted(slist.get_selected_indices(), reverse=True)
        for i in indices_to_del:
            del slist.data[i]

        if "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])()

    cast("Any", slist).delete_selection = mock_delete_selection

    # Delete the middle page (index 1, uuid 102)
    slist.get_selection().unselect_all()
    slist.select(1)
    slist.delete_selection_extra()
    assert len(slist.data) == 2
    assert slist.data[0][2] == 101
    assert slist.data[1][2] == 103
    # After deletion, _after_delete should select index 1 (uuid 103)
    assert slist.get_selected_indices() == [1]

    # Delete the last page (index 1, uuid 103)
    slist.get_selection().unselect_all()
    slist.select(1)
    slist.delete_selection_extra()
    assert len(slist.data) == 1
    assert slist.data[0][2] == 101
    # After deletion, index 1 becomes invalid, so it should select index 0
    assert slist.get_selected_indices() == [0]

    # Delete all (index 0, uuid 101)
    slist.get_selection().unselect_all()
    slist.select(0)
    slist.delete_selection_extra()
    assert len(slist.data) == 0


def test_find_page_by_uuid_index() -> None:
    """Test find_page_by_uuid returns the page index."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    assert slist.find_page_by_uuid(102) == 1, "found page index"
    assert slist.find_page_by_uuid(999) is None, "missing page returns None"


def test_remove_page_by_uuid() -> None:
    """A stale page can be removed and the remaining pages renumbered."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    assert slist.remove_page_by_uuid(102) is True
    assert slist.find_page_by_uuid(102) is None, "removed page is gone"
    assert len(slist.data) == 2
    assert slist.data[0][2] == 101
    assert slist.data[1][2] == 103
    assert slist.data[0][0] == 1, "page numbers stay consecutive"
    assert slist.data[1][0] == 2


def test_remove_page_by_uuid_missing() -> None:
    """Removing a page that is not in the list returns False and changes nothing."""
    slist = Document()
    slist.add_page(1, None, 101)
    assert slist.remove_page_by_uuid(999) is False
    assert len(slist.data) == 1
    assert slist.data[0][2] == 101


def test_remove_page_by_uuid_first_and_last() -> None:
    """Removing the first or last page renumbers the survivors consistently."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    slist.remove_page_by_uuid(101)
    assert len(slist.data) == 2
    assert [row[0] for row in slist.data] == [1, 2]
    assert [row[2] for row in slist.data] == [102, 103]

    slist.remove_page_by_uuid(103)
    assert len(slist.data) == 1
    assert [row[0] for row in slist.data] == [1]
    assert [row[2] for row in slist.data] == [102]


def test_get_page_index_selected_none() -> None:
    """Test get_page_index with 'selected' and no pages selected."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.get_selection().unselect_all()
    error_callback = MagicMock()
    assert slist.get_page_index("selected", error_callback) == []
    error_callback.assert_called_with(None, "Get page", "No pages selected")


def test_init_with_kwargs() -> None:
    """Test BaseDocument __init__ with kwargs."""
    slist = Document(custom_attr="value")
    assert vars(slist)["custom_attr"] == "value"


def test_create_pidfile_permission_error() -> None:
    """Test create_pidfile with PermissionError."""
    slist = Document()
    with patch("tempfile.TemporaryFile", side_effect=PermissionError("no permission")):
        assert slist.create_pidfile({}) is None


def test_cancel_empty_queues(mock_thread: MagicMock) -> None:
    """Test cancel method with already empty queues."""
    mock_thread.requests.get.side_effect = queue.Empty
    mock_thread.responses.get.side_effect = queue.Empty
    slist = Document()
    slist.cancel(MagicMock())
    assert slist.thread.cancel is True


def test_paste_selection_after_into_or_after() -> None:
    """Test paste_selection with INTO_OR_AFTER."""
    slist = Document()
    slist.add_page(1, None, 101)

    data_to_paste = [[1, None, 101]]

    def mock_send(
        cmd: str,
        _args: object,
        data_callback: Callable[[object], object] | None = None,
        finished_callback: Callable[..., object] | None = None,
    ) -> None:
        del finished_callback
        if cmd == "clone_pages":
            response = MagicMock()
            response.info = {"type": "page", "new_pages": [[2, None, 102]]}
            cast("Callable[[object], object]", data_callback)(response)

    slist.thread.send = mock_send

    slist.paste_selection(data=data_to_paste, dest=0, how="after")
    assert len(slist.data) == 2
    assert slist.data[1][2] == 102


def test_cancel_with_pid_1(mock_thread: MagicMock) -> None:
    """Test cancel method does not kill PID 1."""
    mock_thread.running_pids = {"pid1.pid": "pid1.pid"}
    slist = Document()

    with (
        patch("scantpaper.basedocument.slurp", return_value=1),
        patch("os.killpg") as mock_killpg,
    ):
        slist.cancel(MagicMock())
        mock_killpg.assert_not_called()


def test_cancel_with_empty_pid(mock_thread: MagicMock) -> None:
    """Test cancel method with empty pid from slurp."""
    mock_thread.running_pids = {"empty.pid": "empty.pid"}
    slist = Document()

    with (
        patch("scantpaper.basedocument.slurp", return_value=""),
        patch("os.killpg") as mock_killpg,
    ):
        slist.cancel(MagicMock())
        mock_killpg.assert_not_called()


def test_cancel_already_dead_pid(mock_thread: MagicMock) -> None:
    """Test cancel handles a pid that is already dead (ProcessLookupError)."""
    mock_thread.running_pids = {"dead.pid": "dead.pid"}
    slist = Document()

    with (
        patch("scantpaper.basedocument.slurp", return_value="99999"),
        patch("os.killpg", side_effect=ProcessLookupError),
    ):
        slist.cancel(MagicMock())

    assert "dead.pid" not in slist.thread.running_pids, "pidfile deregistered"


def test_delete_selection_callback_removes_rows() -> None:
    """Test delete_selection data_callback removes rows from model."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)

    # We need to trigger the _data_callback in delete_selection
    captured = {}

    def mock_send(
        cmd: str,
        args: object,
        data_callback: Callable[[object], object] | None = None,
        **kwargs: object,
    ) -> None:
        del args, kwargs
        if cmd == "delete_pages":
            captured["data_callback"] = data_callback

    slist.thread.send = mock_send
    slist.select([0, 1])
    slist.delete_selection()

    assert captured["data_callback"] is not None
    response = MagicMock()
    response.info = {"type": "page"}

    # Before calling, verify model has 2 rows
    assert len(slist.get_model()) == 2
    captured["data_callback"](response)
    # After calling, model should be empty because we selected 0 and 1
    assert len(slist.get_model()) == 0


def test_delete_selection_sends_page_ids_not_row_indices() -> None:
    """Test delete_selection addresses the selected pages by stable page ID."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    captured: dict[str, object] = {}

    def mock_send(
        cmd: str,
        args: object,
        data_callback: Callable[[object], object] | None = None,
        **kwargs: object,
    ) -> None:
        del data_callback, kwargs
        captured["cmd"] = cmd
        captured["args"] = args

    slist.thread.send = mock_send
    slist.select([0, 2])
    slist.delete_selection()

    assert captured["cmd"] == "delete_pages"
    assert captured["args"] == {"page_ids": [101, 103]}, (
        "page IDs stay correct when a queued request is processed after "
        "the remaining rows have been renumbered"
    )


def test_delete_all_pages_sends_page_ids_and_clears_on_response() -> None:
    """Test delete_all_pages sends all page ids and clears rows in data_callback."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)

    captured = {}

    def mock_send(
        cmd: str,
        args: object,
        data_callback: Callable[[object], object] | None = None,
        **kwargs: object,
    ) -> None:
        captured["cmd"] = cmd
        captured["args"] = args
        captured["data_callback"] = data_callback
        captured["kwargs"] = kwargs

    slist.thread.send = mock_send
    finished = Mock()
    slist.delete_all_pages(finished_callback=finished)

    assert captured["cmd"] == "delete_pages"
    assert captured["args"] == {"page_ids": [101, 102]}
    assert "finished_callback" not in captured["kwargs"], (
        "finished_callback not forwarded to the thread"
    )

    # rows are only removed once the thread responds
    assert len(slist.get_model()) == 2

    response = MagicMock()
    response.info = {"type": "page", "remove": [0, 1]}
    captured["data_callback"](response)

    assert len(slist.get_model()) == 0
    finished.assert_called_once_with()


def test_delete_all_pages_finished_called_on_other_response() -> None:
    """Test delete_all_pages calls finished_callback even for other responses."""
    slist = Document()
    slist.add_page(1, None, 101)

    captured = {}

    def mock_send(
        cmd: str,
        _args: object,
        data_callback: Callable[[object], object] | None = None,
        **kwargs: object,
    ) -> None:
        del cmd, kwargs
        captured["data_callback"] = data_callback

    slist.thread.send = mock_send
    finished = Mock()
    slist.delete_all_pages(finished_callback=finished)

    response = MagicMock()
    response.info = {"type": "other"}
    captured["data_callback"](response)

    assert len(slist.get_model()) == 1, "rows untouched"
    finished.assert_called_once_with()


def test_delete_all_pages_without_finished_callback() -> None:
    """Test delete_all_pages works without a finished_callback."""
    slist = Document()
    slist.add_page(1, None, 101)

    captured = {}

    def mock_send(
        cmd: str,
        args: object,
        data_callback: Callable[[object], object] | None = None,
        **kwargs: object,
    ) -> None:
        del cmd
        captured["args"] = args
        captured["data_callback"] = data_callback
        captured["kwargs"] = kwargs

    slist.thread.send = mock_send
    slist.delete_all_pages()

    assert captured["args"] == {"page_ids": [101]}
    assert captured["kwargs"] == {}, "no extra kwargs forwarded"

    response = MagicMock()
    response.info = {"type": "page", "remove": [0]}
    captured["data_callback"](response)

    assert len(slist.get_model()) == 0


def test_delete_selection_extra_signal() -> None:
    """Test delete_selection_extra emits the selection-changed signal."""
    slist = Document()
    slist.add_page(1, None, 101)
    mock_changed = MagicMock()
    slist.selection_changed_signal = slist.get_selection().connect(
        "selection-changed", mock_changed
    )
    slist.select([0])
    slist.delete_selection_extra()

    mlp = safe_mainloop()
    GLib.idle_add(mlp.quit)
    mlp.run()

    mock_changed.assert_called()


def test_paste_selection_insert_after() -> None:
    """Test paste_selection with Gtk.TreeViewDropPosition.AFTER."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(5, None, 105)

    data_to_paste = [[1, None, 101]]

    def mock_send(
        cmd: str,
        _args: object,
        data_callback: Callable[[object], object] | None = None,
        finished_callback: Callable[..., object] | None = None,
    ) -> None:
        del finished_callback
        if cmd == "clone_pages":
            response = MagicMock()
            response.info = {"type": "page", "new_pages": [[2, None, 102]]}
            cast("Callable[[object], object]", data_callback)(response)

    slist.thread.send = mock_send

    # dest is path string or index? code says dest = int(kwargs["dest"])
    slist.paste_selection(data=data_to_paste, dest=0, how="after")
    # 102 should be inserted at index 1
    assert slist.data[1][2] == 102
    assert slist.data[1][0] == 2  # renumbered to dest-1[0] + 1 = 1 + 1 = 2


def test_delete_renumbers() -> None:
    """Delete renumbers remaining pages consecutively."""
    slist = Document()
    slist.add_page(1, None, 101)
    slist.add_page(2, None, 102)
    slist.add_page(3, None, 103)

    slist.get_selection().unselect_all()
    slist.select(1)  # select page 2
    mlp = safe_mainloop()

    def _done(_result: object = None) -> None:
        mlp.quit()

    slist.delete_selection(finished_callback=_done)
    mlp.run()

    assert [row[0] for row in slist.data] == [1, 2], "pages renumbered"
    assert [row[2] for row in slist.data] == [101, 103], "correct pages remain"


def test_create_pidfile_ioerror() -> None:
    """Test create_pidfile with IOError."""
    slist = Document()
    # Mock tempfile.TemporaryFile to raise IOError
    with patch("tempfile.TemporaryFile", side_effect=OSError("disk full")):
        assert slist.create_pidfile({}) is None


def test_open_session_error_callback() -> None:
    """Test open_session error callback during send."""
    slist = Document()
    temp_dir = tempfile.mkdtemp()
    slist.dir = pathlib.Path(temp_dir)
    db_path = slist.dir / "test.db"
    db_path.write_text("dummy", encoding="utf-8")
    errors = []

    def mock_send(_process: str, *_args: object, **kwargs: object) -> MagicMock:
        def run_callbacks() -> bool:
            if "error_callback" in kwargs:
                response = MagicMock()
                response.status = "open failed"
                cast("Callable[..., object]", kwargs["error_callback"])(response)
            return False

        GLib.idle_add(run_callbacks)
        return MagicMock()

    slist.thread.send = mock_send
    slist.open_session(
        db=str(db_path), error_callback=lambda _src, _msg, status: errors.append(status)
    )
    mlp = safe_mainloop(500)
    GLib.timeout_add(100, mlp.quit)
    mlp.run()
    assert errors == ["open failed"]
    pathlib.Path(str(slist.dir) + ".sdb").unlink(missing_ok=True)
    shutil.rmtree(temp_dir)


def test_typeahead_search_disabled() -> None:
    """The document list inherits the typeahead-search disable from ListView."""
    slist = Document()
    assert slist.get_enable_search() is False, "document list disables typeahead search"

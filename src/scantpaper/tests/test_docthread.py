"""Tests for DocThread."""

from __future__ import annotations

import io
import logging
import pathlib
import queue
import sqlite3
import subprocess
import tempfile
import threading
from typing import TYPE_CHECKING, cast

import pytest
import tesserocr
from gi.repository import GLib
from PIL import Image

from scantpaper.basethread import Request
from scantpaper.bboxtree import Bboxtree
from scantpaper.const import APPLICATION_ID, USER_VERSION
from scantpaper.docthread import INSERT_AT_START, DocThread, _calculate_crop_tuples
from scantpaper.importthread import CancelledError
from scantpaper.page import Page
from scantpaper.tesseract import PageOrientation

if TYPE_CHECKING:
    from collections.abc import Callable


pytestmark = pytest.mark.integration


def test_do_tesseract_in_memory_pixels(mocker: pytest.MockerFixture) -> None:
    """Test do_tesseract feeds page pixels to tesseract in memory."""
    thread = DocThread(db=":memory:")

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = "hocr content"

    image = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = image
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [{"page": 1, "language": "eng", "dir": "/tmp"}]

    thread.do_tesseract(request)

    mock_api.assert_called_once_with(init=False)
    mock_api_instance.InitFull.assert_called_once_with(
        path="/usr/share/tesseract-ocr/4.00/tessdata",
        lang="eng",
        variables={},
        oem=tesserocr.OEM.DEFAULT,
    )
    expected = image.convert("L")
    mock_api_instance.SetImageBytes.assert_called_once_with(
        expected.tobytes(), expected.width, expected.height, 1, expected.width
    )
    mock_api_instance.Recognize.assert_called_once_with()
    mock_api_instance.GetHOCRText.assert_called_once_with(0)
    assert "hocr content" in mock_page.import_hocr.call_args.args[0]
    assert mock_page.ocr_flag is True


def test_do_tesseract_variables(mocker: pytest.MockerFixture) -> None:
    """Test do_tesseract applies language and variable options."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = "hocr content"
    mock_api_instance.GetVariableAsString.return_value = "/tmp/words.txt"

    image = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = image
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {
            "page": 1,
            "language": "deu+eng",
            "variables": "user_words_file=/tmp/words.txt",
            "dir": "/tmp",
        }
    ]

    thread.do_tesseract(request)

    mock_api_instance.InitFull.assert_called_once_with(
        path="/usr/share/tesseract-ocr/4.00/tessdata",
        lang="deu+eng",
        variables={"user_words_file": "/tmp/words.txt"},
        oem=tesserocr.OEM.DEFAULT,
    )
    mock_api_instance.GetVariableAsString.assert_called_once_with("user_words_file")


def test_do_tesseract_segmentation_and_engine_mode(
    mocker: pytest.MockerFixture,
) -> None:
    """Test do_tesseract applies the chosen segmentation and engine modes."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = "hocr content"

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {
            "page": 1,
            "language": "eng",
            "psm": "7",
            "engine_mode": "lstm",
            "dir": "/tmp",
        }
    ]

    thread.do_tesseract(request)

    mock_api_instance.InitFull.assert_called_once_with(
        path="/usr/share/tesseract-ocr/4.00/tessdata",
        lang="eng",
        variables={},
        oem=tesserocr.OEM.LSTM_ONLY,
    )
    mock_api_instance.SetPageSegMode.assert_called_once_with(tesserocr.PSM.SINGLE_LINE)


def test_do_tesseract_default_modes(mocker: pytest.MockerFixture) -> None:
    """Test do_tesseract keeps the automatic and default modes when unset."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = "hocr content"

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {
            "page": 1,
            "language": "eng",
            "psm": 999,
            "engine_mode": "bogus",
            "dir": "/tmp",
        }
    ]

    thread.do_tesseract(request)

    mock_api_instance.InitFull.assert_called_once_with(
        path="/usr/share/tesseract-ocr/4.00/tessdata",
        lang="eng",
        variables={},
        oem=tesserocr.OEM.DEFAULT,
    )
    mock_api_instance.SetPageSegMode.assert_called_once_with(tesserocr.PSM.AUTO)


def test_do_tesseract_logs_resolved_variables(
    mocker: pytest.MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that the resolved file-valued parameters are logged."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = "hocr content"
    mock_api_instance.GetVariableAsString.return_value = "words.txt"

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {
            "page": 1,
            "language": "eng",
            "variables": "user_words_file=words.txt",
            "dir": "/tmp",
        }
    ]

    with caplog.at_level(logging.INFO, logger="scantpaper.docthread"):
        thread.do_tesseract(request)

    assert str(pathlib.Path("words.txt").resolve()) in caplog.text


def test_do_tesseract_unknown_variable(mocker: pytest.MockerFixture) -> None:
    """Test that an unknown variable is rejected before the page is modified."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetVariableAsString.return_value = None

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    replace_page = mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {
            "page": 1,
            "language": "eng",
            "variables": "unknown_variable=x",
            "dir": "/tmp",
        }
    ]

    with pytest.raises(ValueError, match="unknown_variable"):
        thread.do_tesseract(request)

    mock_page.import_hocr.assert_not_called()
    replace_page.assert_not_called()


def test_do_tesseract_init_failure(mocker: pytest.MockerFixture) -> None:
    """Test that a failed initialisation leaves the page unmodified."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.InitFull.side_effect = RuntimeError("init failed")

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    replace_page = mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {"page": 1, "language": "eng", "engine_mode": "legacy", "dir": "/tmp"}
    ]

    with pytest.raises(RuntimeError, match="Legacy") as excinfo:
        thread.do_tesseract(request)

    assert "init failed" in str(excinfo.value)
    mock_page.import_hocr.assert_not_called()
    replace_page.assert_not_called()


def test_calculate_crop_tuples(mocker: pytest.MockerFixture) -> None:
    """Test _calculate_crop_tuples."""
    mock_image = mocker.Mock()
    mock_image.width = 100
    mock_image.height = 200

    # Test vertical split
    options: dict[str, object] = {"direction": "v", "position": 40}
    tuples = _calculate_crop_tuples(options, mock_image)
    assert tuples == (
        (0, 0, 40, 200),
        (40, 0, 100, 200),
        (40, 0, 60, 200),
    )

    # Test horizontal split
    options: dict[str, object] = {"direction": "h", "position": 50}
    tuples = _calculate_crop_tuples(options, mock_image)
    assert tuples == (
        (0, 0, 100, 50),
        (0, 50, 100, 200),
        (0, 50, 100, 150),
    )


def test_get_thumb(mocker: pytest.MockerFixture) -> None:
    """Test get_thumb."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_execute = mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_fetchone", return_value=[b"dummy_thumb"])
    mocker.patch.object(thread, "_bytes_to_pixbuf", return_value="mock_pixbuf")

    result = thread.get_thumb(1)
    mock_execute.assert_called_with(
        """SELECT thumb FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
        (1, 0),
    )
    assert result == "mock_pixbuf"


def test_get_text(mocker: pytest.MockerFixture) -> None:
    """Test get_text."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_execute = mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_fetchone", return_value=["dummy_text"])

    result = thread.get_text(1)
    mock_execute.assert_called_with(
        """SELECT text FROM page, page_order
                WHERE page.id = page_id AND initial_page_id = ? AND action_id = ?""",
        (1, 0),
    )
    assert result == "dummy_text"


def test_do_get_text_layers_preserves_request_order(
    mocker: pytest.MockerFixture,
) -> None:
    """Requested page ids keep their order and missing rows become None."""
    thread = DocThread(db=":memory:")
    mock_execute = mocker.patch.object(thread, "_execute")
    mocker.patch.object(
        thread,
        "_fetchall",
        return_value=[(3, "third"), (1, "first")],
    )
    request = Request(
        "get_text_layers",
        ({"page_ids": [1, 2, 3]},),
        thread.responses,
    )

    result = thread.do_get_text_layers(request)

    assert result == ["first", None, "third"]
    sql, params = mock_execute.call_args.args
    assert "IN (?, ?, ?)" in sql
    assert params == (thread._action_id, 1, 2, 3)


def test_do_get_text_layers_empty_request(mocker: pytest.MockerFixture) -> None:
    """An empty request does not touch the database."""
    thread = DocThread(db=":memory:")
    mock_execute = mocker.patch.object(thread, "_execute")
    request = Request("get_text_layers", ({"page_ids": []},), thread.responses)

    assert thread.do_get_text_layers(request) == []
    mock_execute.assert_not_called()


def test_open_session_file(mocker: pytest.MockerFixture) -> None:
    """Test open session file."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_connect")
    thread._con[threading.get_native_id()] = mocker.Mock()
    mock_execute = mocker.patch.object(thread, "_execute")
    mocker.patch.object(
        thread,
        "_fetchone",
        side_effect=[
            (APPLICATION_ID,),  # application_id
            (USER_VERSION,),  # user_version
            (10,),  # action_id
        ],
    )
    mocker.patch.object(thread, "_fetchall", return_value=[])

    thread.open("test.db")

    assert thread._db == "test.db"
    assert thread._action_id == 10
    assert mock_execute.call_count == 6
    mock_execute.assert_any_call("PRAGMA application_id")
    mock_execute.assert_any_call("PRAGMA user_version")
    mock_execute.assert_any_call("PRAGMA table_info(page_order)")
    mock_execute.assert_any_call(
        "DELETE FROM page WHERE id NOT IN (SELECT page_id FROM page_order)"
    )
    mock_execute.assert_any_call(
        "DELETE FROM image WHERE id NOT IN (SELECT image_id FROM page)"
    )
    mock_execute.assert_any_call(
        """SELECT MAX(action_id) FROM (
                   SELECT action_id FROM page_order
                   UNION ALL
                   SELECT action_id FROM selection
               )"""
    )


def test_open_session_file_invalid_app_id(mocker: pytest.MockerFixture) -> None:
    """Test open session file with invalid application id."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_connect")
    mocker.patch.object(thread, "_execute")
    mocker.patch.object(
        thread,
        "_fetchone",
        return_value=(12345,),  # Invalid application_id
    )

    with pytest.raises(TypeError, match="is not a scantpaper session file"):
        thread.open("test.db")


def test_open_session_file_invalid_app_id0(mocker: pytest.MockerFixture) -> None:
    """Test open session file with invalid application id."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_connect")
    mocker.patch.object(thread, "_execute")
    mocker.patch.object(
        thread,
        "_fetchone",
        return_value=(0,),  # Invalid application_id
    )

    with pytest.raises(TypeError, match="is not a scantpaper session file"):
        thread.open("test.db")


def test_restore_snapshot_copies_and_opens(tmp_path: pathlib.Path) -> None:
    """A snapshot is copied into the scratch database and opened there."""
    snapshot = tmp_path / "scantpaper-crashed.sdb"
    source = DocThread(db=str(snapshot))
    source._write_tid = threading.get_native_id()
    source.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
    source.quit()

    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))
    thread._write_tid = threading.get_native_id()
    thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "black")))
    thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "red")))
    assert (
        len(
            thread.do_page_number_table(
                Request("page_number_table", (), thread.responses)
            )
        )
        == 2
    )

    try:
        thread.do_restore_snapshot(
            Request("restore_snapshot", (str(snapshot),), thread.responses)
        )
        assert thread._db == scratch
        assert thread._temp_db == scratch
        assert thread.db_is_temporary() is True
        assert thread.pages_saved() is False
        thread.mark_all_pages_saved()
        assert thread.pages_saved() is True
        assert (
            len(
                thread.do_page_number_table(
                    Request("page_number_table", (), thread.responses)
                )
            )
            == 1
        )
        assert snapshot.exists(), "consumption belongs to the document layer"
    finally:
        thread.quit()


def test_restore_snapshot_rejects_non_session(tmp_path: pathlib.Path) -> None:
    """A non-scantpaper database is rejected before the scratch DB changes."""
    snapshot = tmp_path / "foreign.sdb"
    connection = sqlite3.connect(snapshot)
    connection.execute("PRAGMA application_id = 12345")
    connection.execute("CREATE TABLE other (id INTEGER)")
    connection.commit()
    connection.close()

    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))
    thread._write_tid = threading.get_native_id()
    thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "black")))

    try:
        with pytest.raises(TypeError, match="is not a scantpaper session file"):
            thread.do_restore_snapshot(
                Request("restore_snapshot", (str(snapshot),), thread.responses)
            )
        assert thread._db == scratch
        assert snapshot.exists()
        assert (
            len(
                thread.do_page_number_table(
                    Request("page_number_table", (), thread.responses)
                )
            )
            == 1
        )
    finally:
        thread.quit()


def test_restore_snapshot_missing_file(tmp_path: pathlib.Path) -> None:
    """A missing snapshot raises without touching the scratch database."""
    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))

    try:
        with pytest.raises(FileNotFoundError):
            thread.do_restore_snapshot(
                Request(
                    "restore_snapshot",
                    (str(tmp_path / "missing.sdb"),),
                    thread.responses,
                )
            )
        assert thread._db == scratch
    finally:
        thread.quit()


def test_restore_snapshot_clears_stale_restore_files(tmp_path: pathlib.Path) -> None:
    """Leftovers from a failed restore do not block the next attempt."""
    snapshot = tmp_path / "scantpaper-crashed.sdb"
    source = DocThread(db=str(snapshot))
    source._write_tid = threading.get_native_id()
    source.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
    source.quit()

    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))
    stale = pathlib.Path(f"{scratch}.restore")
    stale.write_bytes(b"stale")
    pathlib.Path(f"{stale}-wal").write_bytes(b"stale wal")

    try:
        thread.do_restore_snapshot(
            Request("restore_snapshot", (str(snapshot),), thread.responses)
        )
        assert not stale.exists()
        assert not pathlib.Path(f"{stale}-wal").exists()
        assert thread._db == scratch
    finally:
        thread.quit()


def test_open_session_file_opens_in_place(tmp_path: pathlib.Path) -> None:
    """The normal open path still adopts the selected file."""
    session = tmp_path / "user.sdb"
    source = DocThread(db=str(session))
    source._write_tid = threading.get_native_id()
    source.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
    source.quit()

    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))
    try:
        thread.close()
        thread.open(str(session))
        assert thread._db == str(session)
        assert thread.db_is_temporary() is False
        assert (
            len(
                thread.do_page_number_table(
                    Request("page_number_table", (), thread.responses)
                )
            )
            == 1
        )
    finally:
        thread.quit()


def test_restore_snapshot_without_temp_db(tmp_path: pathlib.Path) -> None:
    """The restore request requires a configured scratch database."""
    thread = DocThread(db=str(tmp_path / "current.sdb"))
    thread._temp_db = None
    snapshot = tmp_path / "snapshot.sdb"
    snapshot.write_text("snapshot", encoding="utf-8")

    try:
        with pytest.raises(RuntimeError, match="not configured"):
            thread.do_restore_snapshot(
                Request("restore_snapshot", (str(snapshot),), thread.responses)
            )
    finally:
        thread.quit()


def test_restore_snapshot_refuses_current_database(
    tmp_path: pathlib.Path,
) -> None:
    """A snapshot may not be restored over the current scratch database."""
    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))

    try:
        with pytest.raises(ValueError, match="Refusing to restore"):
            thread.do_restore_snapshot(
                Request("restore_snapshot", (str(scratch),), thread.responses)
            )
    finally:
        thread.quit()


def test_restore_snapshot_restores_db_after_open_failure(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """A failed open leaves the thread pointing at the previous database."""
    snapshot = tmp_path / "scantpaper-crashed.sdb"
    source = DocThread(db=str(snapshot))
    source._write_tid = threading.get_native_id()
    source.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
    source.quit()

    scratch = tmp_path / "scantpaper-current.sdb"
    thread = DocThread(db=str(scratch))
    previous = thread._db
    mocker.patch.object(thread, "open", side_effect=RuntimeError("open failed"))

    try:
        with pytest.raises(RuntimeError, match="open failed"):
            thread.do_restore_snapshot(
                Request("restore_snapshot", (str(snapshot),), thread.responses)
            )
        assert thread._db == previous
        assert snapshot.exists()
    finally:
        thread.quit()


def test_latest_action_id_empty_history(temp_db: object) -> None:
    """An empty session has no recorded action."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        assert thread._latest_action_id() == 0
    finally:
        thread.quit()


def test_latest_action_id_with_page_history(temp_db: object) -> None:
    """The latest action is the page snapshot's action."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
        assert thread._latest_action_id() == 1
    finally:
        thread.quit()


def test_latest_action_id_after_clearing_every_page(temp_db: object) -> None:
    """The clear action is newer than the last action with pages."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        _, _, page_id = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), "white"))
        )
        thread.do_delete_pages(
            Request("delete_pages", ({"page_ids": [page_id]},), thread.responses)
        )
        assert thread._latest_action_id() == 2
        assert (
            thread.do_page_number_table(
                Request("page_number_table", (), thread.responses)
            )
            == []
        )
    finally:
        thread.quit()


def _make_empty_session(path: pathlib.Path) -> None:
    """Create an empty session database at the given path."""
    thread = DocThread(db=str(path))
    thread.quit()


def _ids(
    thread: DocThread,
    query: str,
    params: tuple[object, ...] | None = None,
) -> set[int]:
    """Return the first column of every row produced by the query."""
    thread._execute(query, params)
    return {cast("int", row[0]) for row in thread._fetchall()}


def test_reopen_empty_session_adds_first_page(tmp_path: pathlib.Path) -> None:
    """A restored empty session accepts a page as its first undo step."""
    session = tmp_path / "empty.sdb"
    _make_empty_session(session)

    thread = DocThread(db=str(session))
    thread._write_tid = threading.get_native_id()
    try:
        assert thread._action_id == 0
        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
        assert thread._action_id == 1
        assert thread.can_undo() is True
        assert thread.can_redo() is False
        result = thread.do_undo(Request("undo", (), thread.responses))
        assert cast("list[list[object]]", result["snapshot"]) == []
        assert (
            thread.do_page_number_table(
                Request("page_number_table", (), thread.responses)
            )
            == []
        )
    finally:
        thread.quit()


def test_reopen_after_deleting_all_pages_stays_empty(
    temp_db: object, tmp_path: pathlib.Path
) -> None:
    """A reopen keeps the empty page set of the latest action."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    _, _, page_id = thread.add_page(
        Page(image_object=Image.new("RGB", (10, 10), "white"))
    )
    thread.do_delete_pages(
        Request("delete_pages", ({"page_ids": [page_id]},), thread.responses)
    )
    session = tmp_path / "cleared.sdb"
    thread.save_as(str(session))
    thread.quit()

    reopened = DocThread(db=str(session))
    try:
        assert reopened._action_id == 2
        assert (
            reopened.do_page_number_table(
                Request("page_number_table", (), reopened.responses)
            )
            == []
        )
        result = reopened.do_undo(Request("undo", (), reopened.responses))
        rows = cast("list[list[object]]", result["snapshot"])
        assert [row[2] for row in rows] == [page_id]
    finally:
        reopened.quit()


def test_opening_empty_session_does_not_inherit_history(
    temp_db: object, tmp_path: pathlib.Path
) -> None:
    """Opening a second session starts its own undo history."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))

    session = tmp_path / "empty.sdb"
    _make_empty_session(session)

    thread.close()
    thread.open(str(session))
    try:
        assert thread._action_id == 0
        assert (
            thread.do_page_number_table(
                Request("page_number_table", (), thread.responses)
            )
            == []
        )
        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "red")))
        assert thread._action_id == 1
        result = thread.do_undo(Request("undo", (), thread.responses))
        assert cast("list[list[object]]", result["snapshot"]) == []
    finally:
        thread.quit()


def test_reopened_empty_session_offers_no_undo_or_redo(
    tmp_path: pathlib.Path,
) -> None:
    """An empty session has no history in either direction."""
    session = tmp_path / "empty.sdb"
    _make_empty_session(session)

    thread = DocThread(db=str(session))
    try:
        assert thread.can_undo() is False
        assert thread.can_redo() is False
    finally:
        thread.quit()


def test_discarded_added_page_reclaims_page_and_image(temp_db: object) -> None:
    """A page added in a discarded redo branch takes its image with it."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
        thread.do_undo(Request("undo", (), thread.responses))

        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "red")))

        assert len(_ids(thread, "SELECT id FROM page")) == 1, (
            "discarded page row is gone"
        )
        assert len(_ids(thread, "SELECT id FROM image")) == 1, (
            "image only the discarded page used is gone"
        )
    finally:
        thread.quit()


def test_discarded_page_version_is_reclaimed(temp_db: object) -> None:
    """A page version created by a discarded edit is removed."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        _, _, page_id = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), "white"))
        )
        thread.do_set_text(Request("set_text", (page_id, "first"), thread.responses))
        thread.do_undo(Request("undo", (), thread.responses))

        thread.do_set_text(Request("set_text", (page_id, "second"), thread.responses))

        assert len(_ids(thread, "SELECT id FROM page")) == 2, (
            "only the retained version and the current version remain"
        )
        assert thread.get_text(page_id) == "second"
    finally:
        thread.quit()


def test_discarded_page_version_keeps_shared_image(temp_db: object) -> None:
    """A page version's image survives while a retained page still uses it."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        _, _, page_id = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), "white"))
        )
        thread.do_set_text(Request("set_text", (page_id, "first"), thread.responses))
        thread.do_undo(Request("undo", (), thread.responses))

        thread.do_set_text(Request("set_text", (page_id, "second"), thread.responses))

        assert len(_ids(thread, "SELECT id FROM page")) == 2
        assert len(_ids(thread, "SELECT id FROM image")) == 1, (
            "the shared image is still referenced by the retained page"
        )
        assert thread.get_page(id=page_id).get_size() == (10, 10)
    finally:
        thread.quit()


def test_discarded_action_keeps_pages_from_older_actions(temp_db: object) -> None:
    """Pages that a retained action references are not discarded."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        _, _, page_a = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), "white"))
        )
        _, _, page_b = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), "black"))
        )
        thread.do_delete_pages(
            Request("delete_pages", ({"page_ids": [page_b]},), thread.responses)
        )
        thread.do_undo(Request("undo", (), thread.responses))

        thread.do_set_text(Request("set_text", (page_a, "changed"), thread.responses))

        assert page_b in _ids(
            thread,
            "SELECT page_id FROM page_order WHERE initial_page_id = ?",
            (page_b,),
        ), "page B is still referenced by the retained action"
        assert thread.get_page(id=page_b).get_size() == (10, 10)
    finally:
        thread.quit()


def test_forward_action_does_not_sweep_unreferenced_rows(temp_db: object) -> None:
    """Normal editing leaves a pre-existing unreferenced row to the open sweep."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    try:
        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
        thread._execute(
            """INSERT INTO image (id, image, thumb, original)
               VALUES (NULL, ?, ?, 0)""",
            (b"orphan", b"thumb"),
        )
        thread._execute("SELECT last_insert_rowid()")
        orphan_image = cast("int", cast("tuple[object, ...]", thread._fetchone())[0])
        thread._execute(
            "INSERT INTO page (id, image_id) VALUES (NULL, ?)", (orphan_image,)
        )
        thread._execute("SELECT last_insert_rowid()")
        orphan_page = cast("int", cast("tuple[object, ...]", thread._fetchone())[0])
        thread._con[threading.get_native_id()].commit()

        thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "red")))

        assert orphan_page in _ids(thread, "SELECT id FROM page")
        assert orphan_image in _ids(thread, "SELECT id FROM image")
    finally:
        thread.quit()


def test_open_reclaims_unreferenced_rows(temp_db: object) -> None:
    """Opening a session removes rows that no recorded action references."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    thread.add_page(Page(image_object=Image.new("RGB", (10, 10), "white")))
    thread._execute("DELETE FROM page_order")
    thread._con[threading.get_native_id()].commit()
    thread.quit()

    reopened = DocThread(db=temp_db.name)
    try:
        assert _ids(reopened, "SELECT id FROM page") == set()
        assert _ids(reopened, "SELECT id FROM image") == set()
    finally:
        reopened.quit()


def test_open_keeps_referenced_rows(temp_db: object) -> None:
    """Opening a clean session leaves its pages and images alone."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    _, _, page_id = thread.add_page(
        Page(image_object=Image.new("RGB", (10, 10), "white"))
    )
    thread.quit()

    reopened = DocThread(db=temp_db.name)
    try:
        assert _ids(
            reopened,
            "SELECT id FROM page WHERE id = ?",
            (page_id,),
        ) == {page_id}
        assert len(_ids(reopened, "SELECT id FROM image")) == 1
    finally:
        reopened.quit()


def test_do_set_saved(mocker: pytest.MockerFixture) -> None:
    """Test do_set_saved."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_execute = mocker.patch.object(thread, "_execute")
    thread._con[threading.get_native_id()] = mocker.Mock()

    request = mocker.Mock()

    # Test single page_id, default saved=True
    request.args = [1]
    thread.do_set_saved(request)
    mock_execute.assert_called_with(
        """UPDATE page SET saved = ? WHERE id IN (
                SELECT page_id FROM page_order
                WHERE initial_page_id IN (?)
                AND action_id = ?
            )""",
        (True, 1, 0),
    )

    # Test single page_id, explicit saved=False
    request.args = [1, False]
    thread.do_set_saved(request)
    mock_execute.assert_called_with(
        """UPDATE page SET saved = ? WHERE id IN (
                SELECT page_id FROM page_order
                WHERE initial_page_id IN (?)
                AND action_id = ?
            )""",
        (False, 1, 0),
    )

    # Test multiple page_ids
    request.args = [[1, 2, 3], True]
    thread.do_set_saved(request)
    mock_execute.assert_called_with(
        """UPDATE page SET saved = ? WHERE id IN (
                SELECT page_id FROM page_order
                WHERE initial_page_id IN (?, ?, ?)
                AND action_id = ?
            )""",
        (True, 1, 2, 3, 0),
    )


def test_do_set_text(temp_db: object) -> None:
    """Round-trip set_text through undo and redo."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page = Page(image_object=Image.new("RGB", (10, 10), color="red"))
    _, _, page_id = thread.add_page(page)
    image_id = thread.get_page(id=page_id).image_id

    request = Request("set_text", (page_id, "new_text"), thread.responses)
    thread.do_set_text(request)
    assert thread.get_text(page_id) == "new_text"

    thread.do_undo(Request("undo", (), thread.responses))
    assert thread.get_text(page_id) is None, "undo restores the previous text layer"
    assert thread.get_page(id=page_id).image_id == image_id, "undo keeps image"

    thread.do_redo(Request("redo", (), thread.responses))
    assert thread.get_text(page_id) == "new_text", "redo restores the edited text layer"
    assert thread.get_page(id=page_id).image_id == image_id, "redo keeps image"


def test_parse_bboxtree(mocker: pytest.MockerFixture) -> None:
    """Test parse_bboxtree."""
    thread = DocThread(db=":memory:")
    mock_send = mocker.patch.object(thread, "send")
    thread.parse_bboxtree("json")
    mock_send.assert_called_with("parse_bboxtree", "json")


def test_do_parse_bboxtree() -> None:
    """Test do_parse_bboxtree."""
    thread = DocThread(db=":memory:")
    hocr = """
    [
        {"type": "page", "bbox": [0, 0, 100, 100], "depth": 0},
        {"type": "word", "bbox": [10, 10, 20, 20], "text": "high", "confidence": 90, "depth": 1},
        {"type": "word", "bbox": [30, 30, 40, 40], "text": "low", "confidence": 50, "depth": 1}
    ]
    """
    request = Request("parse_bboxtree", (hocr,), None)
    result = thread.do_parse_bboxtree(request)
    assert len(cast("list[object]", result["bboxes"])) == 3
    assert result["sorted_word_indices"] == [2, 1]


def test_do_set_annotations(temp_db: object) -> None:
    """Round-trip set_annotations through undo and redo."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page = Page(image_object=Image.new("RGB", (10, 10), color="red"))
    _, _, page_id = thread.add_page(page)
    image_id = thread.get_page(id=page_id).image_id

    request = Request("set_annotations", (page_id, "new_ann"), thread.responses)
    thread.do_set_annotations(request)
    assert thread.get_annotations(page_id) == "new_ann"

    thread.do_undo(Request("undo", (), thread.responses))
    assert thread.get_annotations(page_id) is None, "undo restores previous annotations"
    assert thread.get_page(id=page_id).image_id == image_id, "undo keeps image"

    thread.do_redo(Request("redo", (), thread.responses))
    assert thread.get_annotations(page_id) == "new_ann", "redo restores annotations"
    assert thread.get_page(id=page_id).image_id == image_id, "redo keeps image"


def test_do_set_resolution(temp_db: object) -> None:
    """Round-trip set_resolution through undo and redo."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page = Page(image_object=Image.new("RGB", (10, 10), color="red"))
    _, _, page_id = thread.add_page(page)
    image_id = thread.get_page(id=page_id).image_id
    initial_resolution = thread.get_resolution(page_id)
    assert initial_resolution is not None

    request = Request("set_resolution", (page_id, 300.0, 300.0), thread.responses)
    thread.do_set_resolution(request)
    assert thread.get_resolution(page_id) == (300.0, 300.0)

    thread.do_undo(Request("undo", (), thread.responses))
    assert thread.get_resolution(page_id) == initial_resolution, (
        "undo restores previous resolution"
    )
    assert thread.get_page(id=page_id).image_id == image_id, "undo keeps image"

    thread.do_redo(Request("redo", (), thread.responses))
    assert thread.get_resolution(page_id) == (300.0, 300.0), "redo restores resolution"
    assert thread.get_page(id=page_id).image_id == image_id, "redo keeps image"


def test_do_set_mean_std_dev(temp_db: object) -> None:
    """Round-trip set_mean_std_dev through undo and redo."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page = Page(image_object=Image.new("RGB", (10, 10), color="red"))
    _, _, page_id = thread.add_page(page)
    image_id = thread.get_page(id=page_id).image_id

    first = Request("set_mean_std_dev", (page_id, [100.0], [1.0]), thread.responses)
    thread.do_set_mean_std_dev(first)
    second = Request("set_mean_std_dev", (page_id, [200.0], [2.0]), thread.responses)
    thread.do_set_mean_std_dev(second)
    assert thread.get_mean_std_dev(page_id) == ([200.0], [2.0])

    thread.do_undo(Request("undo", (), thread.responses))
    assert thread.get_mean_std_dev(page_id) == ([100.0], [1.0]), (
        "undo restores the previous mean and std_dev"
    )
    assert thread.get_page(id=page_id).image_id == image_id, "undo keeps image"

    thread.do_redo(Request("redo", (), thread.responses))
    assert thread.get_mean_std_dev(page_id) == ([200.0], [2.0]), (
        "redo restores the edited mean and std_dev"
    )
    assert thread.get_page(id=page_id).image_id == image_id, "redo keeps image"


def test_content_edit_dirties_saved_page(temp_db: object) -> None:
    """A content edit marks the page unsaved; undo restores the saved state."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    _, _, page_id = thread.add_page(
        Page(image_object=Image.new("RGB", (10, 10), color="red"))
    )

    thread.do_set_saved(Request("set_saved", (page_id, True), thread.responses))
    assert thread.pages_saved(), "page saved before the edit"

    thread.do_set_text(Request("set_text", (page_id, "text"), thread.responses))
    assert not thread.pages_saved(), "content edit dirties the page"

    thread.do_undo(Request("undo", (), thread.responses))
    assert thread.pages_saved(), "undoing the edit restores the saved state"

    thread.do_redo(Request("redo", (), thread.responses))
    assert not thread.pages_saved(), "redo re-applies the dirty edit"

    thread.do_set_saved(Request("set_saved", (page_id, True), thread.responses))
    assert thread.pages_saved(), "re-saving after the edit cleans the page"


def test_version_page_noops_without_source_row(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Editing a page that no longer exists does not resurrect it."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page_ids = []
    for _ in range(2):
        _, _, page_id = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), color="red"))
        )
        page_ids.append(page_id)
    assert len(thread.page_number_table() or []) == 2

    request = Request("delete_pages", ({"page_ids": [page_ids[1]]},), thread.responses)
    thread.do_delete_pages(request)
    assert len(thread.page_number_table() or []) == 1

    logger = mocker.patch("scantpaper.docthread.logger")
    request = Request("set_text", (page_ids[1], "text"), thread.responses)
    thread.do_set_text(request)
    logger.warning.assert_called_once()

    assert len(thread.page_number_table() or []) == 1, "deleted page is not recreated"


def test_batched_set_resolution_undoes_in_one_step(temp_db: object) -> None:
    """Batched resolution changes to several pages form a single undo step."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    ids = []
    for color in ("red", "green", "blue"):
        _, _, page_id = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), color=color))
        )
        ids.append(page_id)
    initial = {pid: thread.get_resolution(pid) for pid in ids}

    thread.do_begin_batch(Request("begin_batch", (), thread.responses))
    for pid in ids:
        thread.do_set_resolution(
            Request("set_resolution", (pid, 300.0, 300.0), thread.responses)
        )
    thread.do_end_batch(Request("end_batch", (), thread.responses))
    for pid in ids:
        assert thread.get_resolution(pid) == (300.0, 300.0), "resolution set"

    thread.do_undo(Request("undo", (), thread.responses))
    for pid in ids:
        assert thread.get_resolution(pid) == initial[pid], (
            "one undo step restores every page's previous resolution"
        )

    thread.do_redo(Request("redo", (), thread.responses))
    for pid in ids:
        assert thread.get_resolution(pid) == (300.0, 300.0), (
            "one redo step re-applies every page's resolution"
        )


def test_do_delete_pages_ids(mocker: pytest.MockerFixture) -> None:
    """Test do_delete_pages with page_ids."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_take_snapshot")
    mock_execute = mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_executemany")
    mocker.patch.object(thread, "_fetchall", return_value=[])
    tid = threading.get_native_id()
    thread._con[tid] = mocker.Mock()
    thread._cur[tid] = mocker.Mock()

    request = mocker.Mock()
    request.args = [{"page_ids": [1]}]

    thread.do_delete_pages(request)

    mock_execute.assert_any_call(
        """DELETE FROM page_order
                WHERE initial_page_id IN (?)
                    AND action_id = ?""",
        (1, 0),
    )


def test_repeated_delete_by_page_id_is_idempotent(temp_db: object) -> None:
    """A repeated page-ID delete removes only the named page."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    ids = []
    for color in ("red", "green", "blue"):
        _, _, page_id = thread.add_page(
            Page(image_object=Image.new("RGB", (10, 10), color=color))
        )
        ids.append(page_id)

    for _ in range(2):
        thread.do_delete_pages(
            Request("delete_pages", ({"page_ids": [ids[0]]},), thread.responses)
        )

    rows = thread.page_number_table() or []
    assert [row[0] for row in rows] == [0, 1], "row IDs stay consecutive"
    assert [row[2] for row in rows] == ids[1:], (
        "the repeat is a no-op instead of deleting the next page by position"
    )


def test_run_unpaper_cmd_rtl(mocker: pytest.MockerFixture) -> None:
    """Test _run_unpaper_cmd with rtl direction."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_run = mocker.patch("scantpaper.docthread.exec_command_run")
    mock_run.return_value.stdout = "Processing sheet 1.pnm\n"
    mock_run.return_value.stderr = ""

    mock_temp = mocker.patch("tempfile.NamedTemporaryFile")
    mock_temp.return_value.name = "temp_file"

    request = mocker.Mock()
    request.args = [
        {
            "dir": "/tmp",
            "options": {
                "command": ["unpaper", "--output-pages", "2", "out"],
                "direction": "rtl",
            },
        }
    ]

    out, out2 = thread._run_unpaper_cmd(request)

    # With RTL, out and out2 should be swapped
    # Normally out is the first temp file created (output-pages arg -2)
    # out2 is the second temp file created (output-pages arg -1)
    # The method swaps them if direction is rtl
    assert out != out2


def test_run_unpaper_cmd_rtl_error(mocker: pytest.MockerFixture) -> None:
    """Test _run_unpaper_cmd error handling."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    # Mock Path.stat to return st_size=0 (empty file), triggering the error check
    mocker.patch.object(
        pathlib.Path,
        "stat",
        autospec=True,
        return_value=type("Stat", (), {"st_size": 0})(),
    )
    mock_temp = mocker.patch("tempfile.NamedTemporaryFile")
    mock_temp.return_value.name = "temp_file"

    request = mocker.Mock()
    request.args = [
        {
            "dir": "/tmp",
            "options": {
                "command": ["unpaper", "--output-pages", "2", "out"],
                "direction": "rtl",
            },
        }
    ]

    # Test stderr error
    mock_run = mocker.patch("scantpaper.docthread.exec_command_run")
    mock_run.return_value.stdout = ""
    mock_run.return_value.stderr = "some error"

    with pytest.raises(subprocess.CalledProcessError):
        thread._run_unpaper_cmd(request)
    request.data.assert_called_with("some error")

    # Reset command for the second call
    request.args[0]["options"]["command"] = ["unpaper", "--output-pages", "2", "out"]

    # Test stdout error (after processing replacement)
    mock_run.return_value.stdout = "Processing sheet 1.pnm\nError processing"
    mock_run.return_value.stderr = ""

    with pytest.raises(subprocess.CalledProcessError):
        thread._run_unpaper_cmd(request)
    request.data.assert_called_with("Error processing")


def test_set_text_calls_send(mocker: pytest.MockerFixture) -> None:
    """Test that `set_text()` forwards to `send()` with correct args."""
    thread = DocThread(db=":memory:")

    # Replace the send method with a mock so we can inspect the call.
    mock_send = mocker.Mock(return_value="sent")
    thread.send = mock_send

    result = thread.set_text(42, "hello world", finished_callback=lambda *_: None)

    mock_send.assert_called_once()
    # Ensure the first three positional args are domain, page_id, text
    assert mock_send.call_args[0][:3] == ("set_text", 42, "hello world")
    assert result == "sent"


def test_set_annotations_calls_send(mocker: pytest.MockerFixture) -> None:
    """Test that `set_annotations()` forwards to `send()` with correct args."""
    thread = DocThread(db=":memory:")

    mock_send = mocker.Mock(return_value="sent")
    thread.send = mock_send

    result = thread.set_annotations(42, "ann", finished_callback=lambda *_: None)

    mock_send.assert_called_once()
    assert mock_send.call_args[0][:3] == ("set_annotations", 42, "ann")
    assert result == "sent"


def test_check_cancelled() -> None:
    """Test check_cancelled."""
    thread = DocThread(db=":memory:")
    thread.cancel = False
    # should not raise
    thread.check_cancelled()

    thread.cancel = True
    with pytest.raises(CancelledError):
        thread.check_cancelled()


def test_do_analyse_empty_image(mocker: pytest.MockerFixture) -> None:
    """Test do_analyse with an empty image."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = mocker.Mock()
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")

    # Mock ImageStat.Stat to return count=[0]
    mock_stat = mocker.patch("PIL.ImageStat.Stat")
    mock_stat.return_value.count = [0]

    request = mocker.Mock()
    request.args = [{"list_of_pages": [1]}]

    thread.do_analyse(request)

    assert mock_page.mean == [0.0]
    assert mock_page.std_dev == [0.0]


def test_do_threshold_colour(mocker: pytest.MockerFixture) -> None:
    """Test do_threshold preserves colour content on white."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    page = mocker.Mock(spec=Page)
    page.id = 1
    page.dirty_time = None
    page.saved = True
    img = Image.new("RGB", (4, 3))
    pixels = cast("dict[tuple[int, int], tuple[int, int, int]]", img.load())
    rows = [
        [(255, 255, 255), (250, 250, 250), (240, 240, 240), (255, 255, 255)],
        [(255, 0, 0), (255, 255, 0), (0, 0, 255), (0, 180, 0)],
        [(255, 180, 180), (150, 200, 255), (0, 0, 0), (128, 128, 128)],
    ]
    for y in range(3):
        for x in range(4):
            pixels[x, y] = rows[y][x]
    page.image_object = img
    mocker.patch.object(thread, "get_page", return_value=page)
    mocker.patch.object(thread, "replace_page")

    request = mocker.Mock()
    request.args = [{"page": 1, "threshold": 20}]
    thread.do_threshold(request)

    out = page.image_object
    assert out.mode == "1", "output is 1-bit"
    pix = cast("dict[tuple[int, int], int]", out.load())
    assert [pix[x, 0] for x in range(4)] == [255, 255, 255, 255], "white stays white"
    assert [pix[x, 1] for x in range(4)] == [0, 0, 0, 0], "saturated colours kept"
    assert [pix[x, 2] for x in range(4)] == [0, 0, 0, 0], "light colours kept"


def test_do_threshold_percent(mocker: pytest.MockerFixture) -> None:
    """Test do_threshold value is a percentage of the range."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    page = mocker.Mock(spec=Page)
    page.id = 1
    page.dirty_time = None
    page.saved = True
    values = [0, 50, 51, 100, 203, 204, 240, 255]
    img = Image.new("L", (len(values), 1))
    img.putdata(values)
    page.image_object = img
    mocker.patch.object(thread, "get_page", return_value=page)
    mocker.patch.object(thread, "replace_page")

    request = mocker.Mock()
    request.args = [{"page": 1, "threshold": 20}]
    thread.do_threshold(request)
    assert page.image_object.mode == "1"
    pix = cast("dict[tuple[int, int], int]", page.image_object.load())
    assert [pix[x, 0] for x in range(len(values))] == [0, 0, 0, 0, 0, 255, 255, 255]

    img = Image.new("L", (len(values), 1))
    img.putdata(values)
    page.image_object = img
    request.args = [{"page": 1, "threshold": 80}]
    thread.do_threshold(request)
    assert page.image_object.mode == "1"
    pix = cast("dict[tuple[int, int], int]", page.image_object.load())
    assert [pix[x, 0] for x in range(len(values))] == [
        0,
        0,
        255,
        255,
        255,
        255,
        255,
        255,
    ]


def test_executemany_no_params(mocker: pytest.MockerFixture) -> None:
    """Test _executemany when params is None."""
    thread = DocThread(db=":memory:")
    tid = threading.get_native_id()

    # Pre-populate _con and _cur to bypass _connect's real DB connection
    # and provide a mock cursor.
    mock_cur = mocker.Mock()
    thread._con[tid] = mocker.Mock()
    thread._cur[tid] = mock_cur

    # This should call self._cur[tid].executemany(query)
    thread._executemany("dummy query")

    mock_cur.executemany.assert_called_once_with("dummy query")


def test_open_newer_version(mocker: pytest.MockerFixture) -> None:
    """Test open session file with newer version."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_connect")
    thread._con[threading.get_native_id()] = mocker.Mock()
    mocker.patch.object(thread, "_execute")
    mocker.patch.object(
        thread,
        "_fetchone",
        side_effect=[
            (APPLICATION_ID,),
            (USER_VERSION + 1,),
            (1,),
        ],
    )
    mocker.patch.object(thread, "_fetchall", return_value=[])
    mock_logger = mocker.patch("scantpaper.docthread.logger")

    thread.open("test.db")

    mock_logger.warning.assert_called()
    assert "%s was created by a newer version of scantpaper." in str(
        mock_logger.warning.call_args
    )


def test_insert_image_not_found(mocker: pytest.MockerFixture) -> None:
    """Test _insert_image with non-existent if_different_from."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_page = mocker.Mock(spec=Page)
    mock_page.to_stored_bytes.return_value = b"image"

    mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_fetchone", return_value=None)

    with pytest.raises(ValueError, match="Image id 1 not found"):
        thread._insert_image(mock_page, if_different_from=1)


def test_reuse_image_thumb_not_found(mocker: pytest.MockerFixture) -> None:
    """Test _reuse_image_thumb with an unknown image id."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_fetchone", return_value=None)

    with pytest.raises(ValueError, match="Image id 99 not found"):
        thread._reuse_image_thumb(99)


def test_add_page_insert_after_not_found(mocker: pytest.MockerFixture) -> None:
    """Test add_page with a non-existent insert_after page."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_take_snapshot")
    mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_fetchone", return_value=None)
    mocker.patch.object(thread, "_insert_image", return_value=(1, "thumb"))
    mocker.patch.object(thread, "_insert_page", return_value=1)

    mock_page = mocker.Mock(spec=Page)

    with pytest.raises(ValueError, match="Page 999 does not exist"):
        thread.add_page(mock_page, insert_after=999)


def test_do_delete_pages_no_args(mocker: pytest.MockerFixture) -> None:
    """Test do_delete_pages with no args."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch.object(thread, "_take_snapshot")

    request = mocker.Mock()
    request.args = [{}]

    with pytest.raises(ValueError, match="Specify page_ids"):
        thread.do_delete_pages(request)


def test_get_page_errors(mocker: pytest.MockerFixture) -> None:
    """Test get_page error conditions."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    # Test no args
    with pytest.raises(ValueError, match="Please specify the page id"):
        thread.get_page()

    mocker.patch.object(thread, "_execute")
    mocker.patch.object(thread, "_fetchone", return_value=None)

    # Test id not found
    with pytest.raises(ValueError, match="Page id 1 not found"):
        thread.get_page(id=1)


def test_do_crop_rejects_zero_width(mocker: pytest.MockerFixture) -> None:
    """A crop with zero width is rejected without touching the image."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = mocker.Mock()
    mocker.patch.object(thread, "get_page", return_value=mock_page)

    request = mocker.Mock()
    request.args = [{"page": 1, "x": 10, "y": 10, "w": 0, "h": 20}]

    with pytest.raises(ValueError, match="zero or negative size"):
        thread.do_crop(request)

    mock_page.image_object.crop.assert_not_called()


def test_do_crop_rejects_negative_width(mocker: pytest.MockerFixture) -> None:
    """A crop with negative width is rejected."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = mocker.Mock()
    mocker.patch.object(thread, "get_page", return_value=mock_page)

    request = mocker.Mock()
    request.args = [{"page": 1, "x": 10, "y": 10, "w": -5, "h": 20}]

    with pytest.raises(ValueError, match="zero or negative size"):
        thread.do_crop(request)

    mock_page.image_object.crop.assert_not_called()


def test_do_crop_rejects_negative_height(mocker: pytest.MockerFixture) -> None:
    """A crop with negative height is rejected."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = mocker.Mock()
    mocker.patch.object(thread, "get_page", return_value=mock_page)

    request = mocker.Mock()
    request.args = [{"page": 1, "x": 10, "y": 10, "w": 20, "h": -5}]

    with pytest.raises(ValueError, match="zero or negative size"):
        thread.do_crop(request)

    mock_page.image_object.crop.assert_not_called()


def test_do_crop_valid_succeeds(mocker: pytest.MockerFixture) -> None:
    """A valid crop still crops the page image."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    cropped = mocker.Mock()
    cropped.width = 10
    cropped.height = 10
    mock_page = mocker.Mock(spec=Page)
    mock_page.id = 1
    mock_page.image_object = mocker.Mock()
    crop_method = mock_page.image_object.crop
    crop_method.return_value = cropped
    mock_page.text_layer = None
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    mocker.patch.object(thread, "check_cancelled")

    request = mocker.Mock()
    request.args = [{"page": 1, "x": 10, "y": 10, "w": 20, "h": 20}]

    thread.do_crop(request)

    crop_method.assert_called_once_with((10, 10, 30, 30))
    thread.replace_page.assert_called_once_with(mock_page, 1)
    request.data.assert_called_once()


def test_do_tesseract_no_lang(mocker: pytest.MockerFixture) -> None:
    """Test do_tesseract with no language."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_page = mocker.Mock(spec=Page)
    mocker.patch.object(thread, "get_page", return_value=mock_page)

    request = mocker.Mock()
    request.args = [{"page": 1, "language": None}]

    with pytest.raises(ValueError, match="No tesseract language specified"):
        thread.do_tesseract(request)


def test_do_unpaper_ioerror(mocker: pytest.MockerFixture) -> None:
    """Test do_unpaper handling IOError."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mock_page = mocker.Mock(spec=Page)
    mock_page.id = 1
    mock_page.get_depth.return_value = 1
    # Raising IOError from image.save to trigger the except block
    mock_page.image_object = mocker.Mock()
    mock_page.image_object.save.side_effect = OSError("Mocked IOError")

    mocker.patch.object(thread, "get_page", return_value=mock_page)

    request = mocker.Mock()
    request.args = [{"page": 1, "dir": "/tmp", "options": {"command": []}}]

    thread.do_unpaper(request)

    request.error.assert_called()
    assert "Error creating file in /tmp: Mocked IOError" in str(request.error.call_args)


def test_pages_saved_after_replace(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Test pages_saved after replace_page and do_set_saved with initial_page_id."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    # 1. Add a page
    img = Image.new("RGB", (10, 10), color="red")
    page = Page(image_object=img)
    _, _, page_id = thread.add_page(page)

    # 2. Check if pages are saved (should be False)
    assert not thread.pages_saved()

    # 3. Replace the page (simulating an edit)
    img2 = Image.new("RGB", (10, 10), color="blue")
    page2 = Page(image_object=img2)

    _, _, initial_page_id = thread.replace_page(page2, initial_page_id=page_id)
    assert initial_page_id == page_id

    # 4. Mark as saved using initial_page_id
    request = mocker.Mock()
    request.args = [[initial_page_id], True]
    thread.do_set_saved(request)

    # 5. Check if pages are saved
    assert thread.pages_saved()


def test_db_is_temporary_and_pages_saved_short_circuit(
    temp_db: object, tmp_path: pathlib.Path
) -> None:
    """A reopened session is persistent, so its pages report as saved."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    img = Image.new("RGB", (10, 10), color="red")
    thread.add_page(Page(image_object=img))
    assert thread.db_is_temporary()
    assert not thread.pages_saved()

    session = tmp_path / "opened.sdb"
    thread.save_as(str(session))
    thread.close()
    thread.open(str(session))
    try:
        assert not thread.db_is_temporary()
        assert thread.pages_saved()
    finally:
        thread.quit()


def test_mark_all_pages_saved(temp_db: object) -> None:
    """mark_all_pages_saved marks every page as saved."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    img = Image.new("RGB", (10, 10), color="red")
    thread.add_page(Page(image_object=img))
    assert not thread.pages_saved()
    thread.mark_all_pages_saved()
    assert thread.pages_saved()
    thread.quit()


def test_db_is_temporary() -> None:
    """Test db is temporary."""
    thread = DocThread()
    thread._temp_db = None
    thread._db = None
    try:
        assert not thread.db_is_temporary()
    finally:
        thread.quit()


def test_replace_page_reuse_image(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Test replace_page with reuse_image=True keeps the stored image."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    img = Image.new("RGB", (10, 10), color="red")
    page = Page(image_object=img)
    _, _, page_id = thread.add_page(page)

    stored_page = thread.get_page(id=page_id)
    image_id = stored_page.image_id
    assert image_id is not None

    insert_image_spy = mocker.spy(thread, "_insert_image")
    reuse_thumb_spy = mocker.spy(thread, "_reuse_image_thumb")

    position, thumb, returned_id = thread.replace_page(
        stored_page, page_id, reuse_image=True
    )

    insert_image_spy.assert_not_called()
    reuse_thumb_spy.assert_called_once_with(image_id)
    assert returned_id == page_id
    assert position == 0
    assert thumb is not None

    assert thread.get_page(id=page_id).image_id == image_id


def test_replace_page_default_inserts_image(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Test replace_page default reuse_image=False calls _insert_image."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    img = Image.new("RGB", (10, 10), color="red")
    page = Page(image_object=img)
    _, _, page_id = thread.add_page(page)

    insert_image_spy = mocker.spy(thread, "_insert_image")
    img2 = Image.new("RGB", (10, 10), color="blue")
    page2 = Page(image_object=img2)

    thread.replace_page(page2, page_id)

    insert_image_spy.assert_called_once()


def test_ocr_undo_redo(temp_db: object, mocker: pytest.MockerFixture) -> None:
    """Test OCR text layer changes are undoable and redoable, image preserved."""
    hocr = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
 </head>
 <body>
  <div class='ocr_page' id='page_1' title='bbox 0 0 10 10'>
   <div class='ocr_carea' id='block_1_1' title='bbox 0 0 10 10'>
    <span class='ocr_line' id='line_1_1' title='bbox 0 0 10 10'>
     <span class='ocrx_word' id='word_1_1' title='bbox 0 0 10 10; x_wconf 95'>hello</span>
    </span>
   </div>
  </div>
 </body>
</html>
"""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    img = Image.new("RGB", (10, 10), color="red")
    page = Page(image_object=img)
    _, _, page_id = thread.add_page(page)

    image_id_before = thread.get_page(id=page_id).image_id

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/4.00/tessdata", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = hocr

    request = mocker.Mock()
    request.args = [{"page": page_id, "language": "eng", "dir": "/tmp"}]

    thread.do_tesseract(request)

    ocr_page = thread.get_page(id=page_id)
    assert '"text": "hello"' in cast("str", ocr_page.text_layer)
    assert thread.get_page(id=page_id).image_id == image_id_before, (
        "no new image inserted by OCR"
    )

    thread.do_undo(Request("undo", (), thread.responses))
    undone_page = thread.get_page(id=page_id)
    assert undone_page.text_layer is None, "undo removes OCR text layer"
    assert thread.get_page(id=page_id).image_id == image_id_before, "undo keeps image"

    thread.do_redo(Request("redo", (), thread.responses))
    redone_page = thread.get_page(id=page_id)
    assert '"text": "hello"' in cast("str", redone_page.text_layer), (
        "redo restores OCR text layer"
    )
    assert thread.get_page(id=page_id).image_id == image_id_before, "redo keeps image"


def test_issue_74_ghost_page_mechanism(temp_db: object) -> None:
    """Issue #74: a clear that bypasses the thread leaves ghosts in the undo chain."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page_a = Page(image_object=Image.new("RGB", (10, 10), color="red"))
    _, _, id_a = thread.add_page(page_a)

    # Pre-fix "New File" cleared only the frontend list without informing the
    # thread, so page A remains in the snapshot chain. Simulate that here by
    # sending nothing to the thread before scanning the next page.

    page_b = Page(image_object=Image.new("RGB", (10, 10), color="blue"))
    _, _, id_b = thread.add_page(page_b)

    # edit page B
    edited = Page(image_object=Image.new("RGB", (10, 10), color="green"))
    thread.replace_page(edited, id_b)

    result = thread.do_undo(Request("undo", (), thread.responses))
    ids = [row[2] for row in cast("list[list[object]]", result["snapshot"])]
    assert ids == [
        id_a,
        id_b,
    ], "a frontend-only clear leaves page A in the undo chain (issue #74)"


def test_undo_after_delete_all_has_no_ghost(temp_db: object) -> None:
    """Issue #74 regression: clearing all pages via the thread keeps undo coherent."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    page_a = Page(image_object=Image.new("RGB", (10, 10), color="red"))
    _, _, id_a = thread.add_page(page_a)

    # fixed "New File": the clear is routed through the thread like any other
    # deletion
    request = Request("delete_pages", ({"page_ids": [id_a]},), thread.responses)
    thread.do_delete_pages(request)

    page_b = Page(image_object=Image.new("RGB", (10, 10), color="blue"))
    _, _, id_b = thread.add_page(page_b)

    # edit page B
    edited = Page(image_object=Image.new("RGB", (10, 10), color="green"))
    thread.replace_page(edited, id_b)

    result = thread.do_undo(Request("undo", (), thread.responses))
    ids = [row[2] for row in cast("list[list[object]]", result["snapshot"])]
    assert ids == [id_b], "undo after New File restores only unedited page B"


def test_open_migration_v1_to_v2(temp_db: object) -> None:
    """Test migration from version 1 to 2."""
    db_path = temp_db.name
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    cur.execute("PRAGMA user_version = 1")
    cur.execute("CREATE TABLE image(id INTEGER PRIMARY KEY, image BLOB, thumb BLOB)")
    cur.execute("""CREATE TABLE page(
                id INTEGER PRIMARY KEY,
                image_id INTEGER NOT NULL,
                x_res FLOAT,
                y_res FLOAT,
                std_dev TEXT,
                mean TEXT,
                saved BOOL,
                text TEXT,
                annotations TEXT,
                FOREIGN KEY (image_id) REFERENCES image(id))""")
    cur.execute("""CREATE TABLE page_order(
                action_id INTEGER NOT NULL,
                row_id INTEGER NOT NULL,
                page_number INTEGER NOT NULL,
                page_id INTEGER NOT NULL,
                PRIMARY KEY (action_id, row_id))""")
    cur.execute("INSERT INTO image VALUES (1, NULL, NULL)")
    cur.execute("INSERT INTO page (id, image_id) VALUES (1, 1)")
    cur.execute("INSERT INTO page_order VALUES (0, 0, 1, 1)")
    conn.commit()
    conn.close()

    thread = DocThread(db=db_path)

    # Check if migration was successful
    thread._execute("PRAGMA user_version")
    assert cast("tuple[object, ...]", thread._fetchone())[0] == USER_VERSION

    thread._execute("SELECT initial_page_id FROM page_order WHERE page_id = 1")
    assert cast("tuple[object, ...]", thread._fetchone())[0] == 1


def test_open_migration_v2_to_v3(temp_db: object) -> None:
    """Test migration from version 2 to 3 adds the image.original column."""
    db_path = temp_db.name
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    cur.execute("PRAGMA user_version = 2")
    cur.execute("CREATE TABLE image(id INTEGER PRIMARY KEY, image BLOB, thumb BLOB)")
    cur.execute("""CREATE TABLE page(
                id INTEGER PRIMARY KEY,
                image_id INTEGER NOT NULL,
                x_res FLOAT,
                y_res FLOAT,
                std_dev TEXT,
                mean TEXT,
                saved BOOL,
                text TEXT,
                annotations TEXT,
                FOREIGN KEY (image_id) REFERENCES image(id))""")
    cur.execute("""CREATE TABLE page_order(
                action_id INTEGER NOT NULL,
                row_id INTEGER NOT NULL,
                page_id INTEGER NOT NULL,
                initial_page_id INTEGER NOT NULL,
                PRIMARY KEY (action_id, row_id))""")
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, format="JPEG")
    cur.execute("INSERT INTO image VALUES (1, ?, NULL)", (buf.getvalue(),))
    cur.execute("INSERT INTO page (id, image_id, x_res, y_res) VALUES (1, 1, 300, 300)")
    cur.execute("INSERT INTO page_order VALUES (0, 0, 1, 1)")
    conn.commit()
    conn.close()

    thread = DocThread(db=db_path)

    thread._execute("PRAGMA user_version")
    assert cast("tuple[object, ...]", thread._fetchone())[0] == USER_VERSION

    thread._execute("SELECT original FROM image WHERE id = 1")
    assert cast("tuple[object, ...]", thread._fetchone())[0] == 0, (
        "legacy rows default to generated"
    )

    # A pre-existing blob still loads, and is treated as generated.
    page = thread.get_page(id=1)
    assert page.original is False, "legacy image is not an original import"
    assert page.get_size() == (4, 4), "legacy blob readable"


def test_pixbuf_to_bytes() -> None:
    """Test _pixbuf_to_bytes."""
    thread = DocThread(db=":memory:")
    assert thread._pixbuf_to_bytes(None) == b"", (
        "Expected None pixbuf to return empty bytes"
    )


def test_init_race_condition(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that DocThread.__init__ waits for the 'create' request.

    The wait releases the worker from a callback and keeps its timeout well
    above the old 2-second limit.
    """
    db_path = tmp_path / "test_race.db"
    started = threading.Event()
    release = threading.Event()
    original_do_create = DocThread.do_create

    def delayed_do_create(self: DocThread, request: Request) -> None:
        started.set()
        assert release.wait(timeout=2), "create request was not released"
        original_do_create(self, request)

    monkeypatch.setattr(DocThread, "do_create", delayed_do_create)

    timeouts: list[int] = []
    original_timeout_add = GLib.timeout_add

    def recording_timeout_add(
        ms: int, callback: Callable[..., object], *args: object
    ) -> int:
        timeouts.append(ms)
        return cast("int", (original_timeout_add(ms, callback, *args)))

    monkeypatch.setattr(GLib, "timeout_add", recording_timeout_add)

    def release_create() -> bool:
        release.set()
        return False

    original_timeout_add(10, release_create)
    thread = DocThread(db=db_path)
    try:
        assert started.is_set(), "create request never started"
        assert max(timeouts) > 2000, (
            f"database init timeout {timeouts} still uses the old 2s limit"
        )

        # Verify that the tables were created by calling a method that uses them
        # If the race condition exists, this would raise sqlite3.OperationalError
        assert thread.can_undo() is False
    finally:
        release.set()
        thread.quit()


def test_init_timeout_logging(
    tmp_path: pathlib.Path,
    mocker: pytest.MockerFixture,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that DocThread.__init__ logs an error if initialization times out."""
    db_path = tmp_path / "test_timeout.db"

    # Mock GLib.timeout_add to use a very short timeout instead of 10s
    original_timeout_add = GLib.timeout_add

    def mock_timeout_add(
        ms: int, callback: Callable[..., object], *args: object
    ) -> int:
        del ms
        return cast("int", (original_timeout_add(1, callback, *args)))

    mocker.patch("gi.repository.GLib.timeout_add", side_effect=mock_timeout_add)
    # Mock send to do nothing so it times out
    mocker.patch.object(DocThread, "send")

    with caplog.at_level("ERROR"):
        thread = DocThread(db=db_path)

    assert f"Failed to initialize DocThread for {db_path}" in caplog.text
    thread.quit()


def test_close(mocker: pytest.MockerFixture) -> None:
    """Test closing the db."""
    thread = DocThread(db=":memory:")
    tid = threading.get_native_id()
    con = mocker.Mock()
    thread._con[tid] = con
    thread.close()
    con.close.assert_called()
    assert tid not in thread._con, "removed connection from pool on close"


def test_save_as_removes_stale_temp_file(tmp_path: pathlib.Path) -> None:
    """A leftover temp file from a crashed save does not block the next one."""
    dest = tmp_path / "session.sdb"
    stale = tmp_path / "session.sdb.tmp"
    stale.write_bytes(b"leftover from a crashed save")

    thread = DocThread(db=str(tmp_path / "live.sdb"))
    try:
        thread.save_as(str(dest))
    finally:
        thread.quit()

    assert dest.is_file()
    assert not stale.exists()


def test_save_as_overwrites_existing_session(tmp_path: pathlib.Path) -> None:
    """save_as replaces an existing, non-empty session file."""
    dest = tmp_path / "session.sdb"
    con = sqlite3.connect(dest)
    con.execute("CREATE TABLE old_session(id INTEGER PRIMARY KEY)")
    con.execute("INSERT INTO old_session VALUES (1)")
    con.commit()
    con.close()

    thread = DocThread(db=str(tmp_path / "live.sdb"))
    try:
        thread.save_as(str(dest))
    finally:
        thread.quit()

    con = sqlite3.connect(dest)
    tables = {
        row[0]
        for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    con.close()
    assert "page" in tables
    assert "old_session" not in tables


def test_save_as_failure_preserves_existing_file(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """A failed save leaves the previous destination file untouched."""
    dest = tmp_path / "session.sdb"
    dest.write_bytes(b"previous session contents")

    thread = DocThread(db=str(tmp_path / "live.sdb"))
    mocker.patch.object(pathlib.Path, "replace", side_effect=OSError("replace failed"))
    try:
        with pytest.raises(OSError, match="replace failed"):
            thread.save_as(str(dest))
    finally:
        thread.quit()

    assert dest.read_bytes() == b"previous session contents"
    assert not list(tmp_path.glob("*.tmp"))


def test_save_as_destination_path_with_quote(tmp_path: pathlib.Path) -> None:
    """save_as succeeds for a destination path containing a single quote."""
    dest = tmp_path / "it's a session.sdb"

    thread = DocThread(db=str(tmp_path / "live.sdb"))
    try:
        thread.save_as(str(dest))
    finally:
        thread.quit()

    con = sqlite3.connect(dest)
    con.execute("SELECT count(*) FROM page").fetchone()
    con.close()


def test_init_no_dir_db() -> None:
    """Test __init__ falls back to temp dir when no dir or db given."""
    thread = DocThread()
    assert thread.dir is not None
    assert thread._db is not None
    thread.quit()


def test_do_open(mocker: pytest.MockerFixture) -> None:
    """Test do_open calls open with the given path."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mock_open = mocker.patch.object(thread, "open")
    request = mocker.Mock()
    request.args = ["/tmp/test.db"]
    thread.do_open(request)
    mock_open.assert_called_with("/tmp/test.db")


def test_add_page_insert_at_start(mocker: pytest.MockerFixture) -> None:
    """Test add_page with INSERT_AT_START position."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    thread._con[threading.get_native_id()] = mocker.Mock()
    mocker.patch.object(thread, "_take_snapshot")
    mocker.patch.object(thread, "_insert_image", return_value=(1, None))
    mocker.patch.object(thread, "_insert_page", return_value=99)
    mock_shift = mocker.patch.object(thread, "_shift_row_ids")
    mock_execute = mocker.patch.object(thread, "_execute")

    page = mocker.Mock(spec=Page)
    page.resolution = (300, 300, 3)

    thread.add_page(page, insert_after=INSERT_AT_START)
    mock_shift.assert_called_with(1, 1)
    mock_execute.assert_called()


def test_page_number_table_error(mocker: pytest.MockerFixture) -> None:
    """Test page_number_table error callback."""
    thread = DocThread(db=":memory:")
    mock_send = mocker.patch.object(thread, "send")

    def send_side_effect(*_args: object, **kwargs: object) -> None:
        error_callback = cast("Callable[..., object]", kwargs["error_callback"])
        response = mocker.Mock()
        response.info = None
        GLib.idle_add(lambda: error_callback(response))

    mock_send.side_effect = send_side_effect
    result = thread.page_number_table()
    assert result is None


def test_do_import_page_insert_after(mocker: pytest.MockerFixture) -> None:
    """Test do_import_page with insert_after set."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mock_page_cls = mocker.patch("scantpaper.docthread.Page")
    mock_page_cls.return_value.get_resolution.return_value = (300, 300, 3)
    mock_add_page = mocker.patch.object(thread, "add_page", return_value=(1, None, 99))
    request = mocker.Mock()
    request.args = [{"filename": "/tmp/test.png", "insert_after": 5}]
    thread.do_import_page(request)
    mock_add_page.assert_called_with(mocker.ANY, insert_after=5)
    request.data.assert_called_once_with(
        {"type": "page", "row": (1, None, 99), "insert-after": 5}
    )


def test_close_tid_not_in_con() -> None:
    """Test close when tid is not in _con."""
    thread = DocThread(db=":memory:")
    thread.close()


def test_insert_page_no_resolution(mocker: pytest.MockerFixture) -> None:
    """Test _insert_page when page.resolution is falsy."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mock_execute = mocker.patch.object(thread, "_execute")
    tid = threading.get_native_id()
    thread._con[tid] = mocker.Mock()
    thread._cur[tid] = mocker.Mock()
    thread._cur[tid].lastrowid = 1
    mocker.patch.object(thread, "_fetchone", return_value=[1])

    page = mocker.Mock(spec=Page)
    page.resolution = None
    page.mean = None
    page.std_dev = None

    thread._insert_page(page, 1)
    execute_call = mock_execute.call_args_list[0]
    assert None in execute_call[0][1][2:4]


def test_do_rotate_not_90(mocker: pytest.MockerFixture) -> None:
    """Test do_rotate with angle not in (-90, 90)."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mocker.patch.object(thread, "check_cancelled")
    mock_replace = mocker.patch.object(
        thread, "replace_page", return_value=(1, None, 99)
    )

    page = mocker.Mock(spec=Page)
    page.id = 1
    page.resolution = (200, 300, 3)
    page.width = 100
    page.height = 200
    page.dirty_time = None
    page.saved = False
    page.text_layer = None
    img = mocker.Mock()
    img.width = 100
    img.height = 200
    img.rotate.return_value = img
    page.image_object = img
    mocker.patch.object(thread, "get_page", return_value=page)

    request = mocker.Mock()
    request.args = [{"angle": 45, "dir": "/tmp", "page": 1}]
    thread.do_rotate(request)

    assert page.width == 100
    assert page.height == 200
    mock_replace.assert_called_once()


def test_do_rotate_rotates_text_layer(mocker: pytest.MockerFixture) -> None:
    """A manual rotation transforms the page's text layer."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mocker.patch.object(thread, "check_cancelled")
    mocker.patch.object(thread, "replace_page", return_value=(1, None, 99))

    tree = Bboxtree()
    tree.from_page(100, 50)
    tree.bbox_tree.append(
        {
            "type": "word",
            "bbox": [10, 10, 30, 20],
            "depth": 1,
            "text": "x",
            "textangle": 270,
            "baseline": [0, -2],
        }
    )

    page = mocker.Mock(spec=Page)
    page.id = 1
    page.resolution = (200, 300, "PixelsPerInch")
    page.width = 100
    page.height = 50
    page.dirty_time = None
    page.saved = False
    page.text_layer = tree.json()
    page.image_object = Image.new("RGB", (100, 50), color="white")
    mocker.patch.object(thread, "get_page", return_value=page)

    thread.do_rotate(mocker.Mock(args=[{"angle": 90, "dir": "/tmp", "page": 1}]))

    assert (page.width, page.height) == (50, 100)
    assert page.resolution == (300, 200, "PixelsPerInch")
    rotated = Bboxtree(page.text_layer)
    assert rotated.bbox_tree[0]["bbox"] == [0, 0, 50, 100]
    word = rotated.bbox_tree[1]
    assert word["bbox"] == [10, 70, 20, 90]
    assert "textangle" not in word
    assert "baseline" not in word


def test_auto_rotate_wrapper_notes_callbacks(mocker: pytest.MockerFixture) -> None:
    """The auto-rotate wrapper forwards its callbacks to the worker request."""
    thread = DocThread(db=":memory:")
    send = mocker.patch.object(thread, "send", return_value="uid")
    callback = mocker.Mock()

    result = thread.auto_rotate(pages=[1], finished_callback=callback)

    assert result == "uid"
    send.assert_called_once()
    assert send.call_args.args[0] == "auto_rotate"
    assert send.call_args.kwargs["finished_callback"] is callback
    assert send.call_args.args[1]["pages"] == [1]


def test_do_auto_rotate_mixed_batch(mocker: pytest.MockerFixture) -> None:
    """Auto-rotate rotates confident pages and leaves the rest unchanged."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()
    mocker.patch.object(thread, "check_cancelled")
    mocker.patch("scantpaper.docthread.osd_available", return_value=True)
    detector = mocker.patch("scantpaper.docthread.orientation_detector")

    pages = [mocker.Mock(spec=Page) for _ in range(4)]
    for page_id, page in enumerate(pages, start=1):
        page.id = page_id
        page.image_object = mocker.Mock()
    mocker.patch.object(thread, "get_page", side_effect=pages)
    rotate = mocker.patch.object(thread, "_rotate_page")
    mocker.patch.object(
        thread, "replace_page", side_effect=lambda _page, page_id: (1, None, page_id)
    )
    mocker.patch(
        "scantpaper.docthread.detect_orientation",
        side_effect=[
            PageOrientation(90, 13.28),
            PageOrientation(0, 20.0),
            PageOrientation(0, 4.0),
            None,
        ],
    )

    request = mocker.Mock()
    request.args = [{"pages": [1, 2, 3, 4], "tessdata_dir": ""}]
    thread.do_auto_rotate(request)

    detector.assert_called_once_with("")
    detector.return_value.__enter__.assert_called_once()
    rotate.assert_called_once_with(pages[0], 90)
    assert request.data.call_count == 2
    summary = request.data.call_args_list[1].args[0]
    assert summary == {"type": "auto-rotate-summary", "rotated": 1, "unchanged": 3}


def test_do_auto_rotate_empty_batch(mocker: pytest.MockerFixture) -> None:
    """An empty batch reports a zero summary without starting tesseract."""
    thread = DocThread(db=":memory:")
    detector = mocker.patch("scantpaper.docthread.orientation_detector")
    request = mocker.Mock()
    request.args = [{"pages": [], "tessdata_dir": ""}]

    thread.do_auto_rotate(request)

    detector.assert_not_called()
    assert request.data.call_args.args[0] == {
        "type": "auto-rotate-summary",
        "rotated": 0,
        "unchanged": 0,
    }


def test_do_auto_rotate_without_osd(mocker: pytest.MockerFixture) -> None:
    """Auto-rotate reports an actionable error when osd data is absent."""
    thread = DocThread(db=":memory:")
    mocker.patch("scantpaper.docthread.osd_available", return_value=False)
    detector = mocker.patch("scantpaper.docthread.orientation_detector")
    request = mocker.Mock()
    request.args = [{"pages": [1], "tessdata_dir": ""}]

    thread.do_auto_rotate(request)

    detector.assert_not_called()
    request.error.assert_called_once_with(
        "Auto-rotate requires the tesseract osd language data"
    )


def test_do_auto_rotate_cancels_between_pages(mocker: pytest.MockerFixture) -> None:
    """Cancellation after one page stops the batch before the next page."""
    thread = DocThread(db=":memory:")
    mocker.patch.object(
        thread, "check_cancelled", side_effect=[None, None, CancelledError()]
    )
    mocker.patch("scantpaper.docthread.osd_available", return_value=True)
    detector = mocker.patch("scantpaper.docthread.orientation_detector")
    detector.return_value.__enter__.return_value = mocker.Mock()
    pages = [mocker.Mock(spec=Page) for _ in range(2)]
    for page_id, page in enumerate(pages, start=1):
        page.id = page_id
        page.image_object = mocker.Mock()
    get_page = mocker.patch.object(thread, "get_page", side_effect=pages)
    mocker.patch.object(thread, "_rotate_page")
    replace = mocker.patch.object(thread, "replace_page")
    mocker.patch(
        "scantpaper.docthread.detect_orientation",
        return_value=PageOrientation(90, 20.0),
    )
    request = mocker.Mock()
    request.args = [{"pages": [1, 2], "tessdata_dir": ""}]

    with pytest.raises(CancelledError):
        thread.do_auto_rotate(request)

    assert get_page.call_count == 1
    replace.assert_called_once()
    assert request.data.call_count == 1
    assert request.data.call_args.args[0]["type"] == "page"


def test_do_auto_rotate_initialisation_failure(
    mocker: pytest.MockerFixture,
) -> None:
    """A failure to open the OSD API is reported to the caller."""
    thread = DocThread(db=":memory:")
    mocker.patch("scantpaper.docthread.osd_available", return_value=True)
    mocker.patch(
        "scantpaper.docthread.orientation_detector",
        side_effect=RuntimeError("no osd data"),
    )
    request = mocker.Mock()
    request.args = [{"pages": [1], "tessdata_dir": ""}]

    thread.do_auto_rotate(request)

    request.error.assert_called_once_with("no osd data")


def test_auto_rotate_batch_is_single_undo_step(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Several auto-rotated pages share one undo/redo step."""
    thread = DocThread(db=temp_db.name)  # type: ignore[attr-defined]
    thread._write_tid = threading.get_native_id()
    mocker.patch("scantpaper.docthread.osd_available", return_value=True)
    detector = mocker.patch("scantpaper.docthread.orientation_detector")
    detector.return_value.__enter__.return_value = mocker.Mock()
    mocker.patch(
        "scantpaper.docthread.detect_orientation",
        return_value=PageOrientation(90, 20.0),
    )

    _, _, p1 = thread.add_page(Page(image_object=Image.new("RGB", (10, 5))))
    _, _, p2 = thread.add_page(Page(image_object=Image.new("RGB", (8, 4))))
    base = thread._action_id
    request = mocker.Mock()
    request.args = [{"pages": [p1, p2], "tessdata_dir": ""}]

    thread.do_begin_batch(mocker.Mock())
    thread.do_auto_rotate(request)
    thread.do_end_batch(mocker.Mock())

    assert thread._action_id == base + 1, "batch auto-rotate records one undo step"
    assert (thread.get_page(id=p1).width, thread.get_page(id=p1).height) == (5, 10)
    assert (thread.get_page(id=p2).width, thread.get_page(id=p2).height) == (4, 8)

    thread.do_undo(mocker.Mock())
    assert thread._action_id == base
    assert (thread.get_page(id=p1).width, thread.get_page(id=p1).height) == (10, 5)
    assert (thread.get_page(id=p2).width, thread.get_page(id=p2).height) == (8, 4)

    thread.do_redo(mocker.Mock())
    assert thread._action_id == base + 1
    assert (thread.get_page(id=p1).width, thread.get_page(id=p1).height) == (5, 10)
    assert (thread.get_page(id=p2).width, thread.get_page(id=p2).height) == (4, 8)


def test_batch_rotate_is_single_undo_step(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Several page ops in one batch share a single undo/redo step."""
    thread = DocThread(db=temp_db.name)  # type: ignore[attr-defined]
    thread._write_tid = threading.get_native_id()
    mocker.patch.object(thread, "check_cancelled")

    _, _, p1 = thread.add_page(
        Page(image_object=Image.new("RGB", (10, 5), color="red"))
    )
    _, _, p2 = thread.add_page(
        Page(image_object=Image.new("RGB", (8, 4), color="blue"))
    )
    base = thread._action_id

    thread.do_begin_batch(mocker.Mock())
    thread.do_rotate(mocker.Mock(args=[{"page": p1, "angle": 90, "dir": "/tmp"}]))
    thread.do_rotate(mocker.Mock(args=[{"page": p2, "angle": 90, "dir": "/tmp"}]))
    thread.do_end_batch(mocker.Mock())

    assert thread._action_id == base + 1, "batch rotates record a single undo step"
    assert (thread.get_page(id=p1).width, thread.get_page(id=p1).height) == (5, 10)
    assert (thread.get_page(id=p2).width, thread.get_page(id=p2).height) == (4, 8)

    thread.do_undo(mocker.Mock())
    assert thread._action_id == base, "one undo reverts the whole batch"
    assert (thread.get_page(id=p1).width, thread.get_page(id=p1).height) == (10, 5)
    assert (thread.get_page(id=p2).width, thread.get_page(id=p2).height) == (8, 4)

    thread.do_redo(mocker.Mock())
    assert thread._action_id == base + 1, "one redo re-applies the whole batch"
    assert (thread.get_page(id=p1).width, thread.get_page(id=p1).height) == (5, 10)
    assert (thread.get_page(id=p2).width, thread.get_page(id=p2).height) == (4, 8)


def test_empty_batch_records_no_undo_step(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """An empty batch (no page ops) leaves no spurious undo step."""
    thread = DocThread(db=temp_db.name)  # type: ignore[attr-defined]
    thread._write_tid = threading.get_native_id()

    _, _, _p1 = thread.add_page(
        Page(image_object=Image.new("RGB", (10, 5), color="red"))
    )
    base = thread._action_id

    thread.do_begin_batch(mocker.Mock())
    thread.do_end_batch(mocker.Mock())

    assert thread._action_id == base, "empty batch records no undo step"


def test_single_op_outside_batch_records_one_step(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """A single (non-batch) page op still records exactly one undo step."""
    thread = DocThread(db=temp_db.name)  # type: ignore[attr-defined]
    thread._write_tid = threading.get_native_id()
    mocker.patch.object(thread, "check_cancelled")

    _, _, p1 = thread.add_page(
        Page(image_object=Image.new("RGB", (10, 5), color="red"))
    )
    base = thread._action_id

    thread.do_rotate(mocker.Mock(args=[{"page": p1, "angle": 90, "dir": "/tmp"}]))

    assert thread._action_id == base + 1, "single op records one undo step"


def test_do_tesseract_explicit_tessdata_dir(mocker: pytest.MockerFixture) -> None:
    """Test do_tesseract passes the selected tessdata directory to the engine."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    resolve = mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=("/models/tessdata_best/", None),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")
    mock_api_instance = mock_api.return_value
    mock_api_instance.__enter__.return_value = mock_api_instance
    mock_api_instance.GetHOCRText.return_value = "hocr content"

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [
        {
            "page": 1,
            "language": "eng",
            "tessdata_dir": "/models/tessdata_best",
            "dir": "/tmp",
        }
    ]

    thread.do_tesseract(request)

    resolve.assert_called_once_with("/models/tessdata_best")
    mock_api_instance.InitFull.assert_called_once_with(
        path="/models/tessdata_best/",
        lang="eng",
        variables={},
        oem=tesserocr.OEM.DEFAULT,
    )


def test_do_tesseract_rejects_invalid_tessdata_dir(
    mocker: pytest.MockerFixture,
) -> None:
    """Test an invalid tessdata directory leaves the page untouched."""
    thread = DocThread(db=":memory:")
    thread._write_tid = threading.get_native_id()

    mocker.patch(
        "scantpaper.docthread.resolve_tessdata_dir",
        return_value=(
            None,
            (
                "No Tesseract language data was found in the tessdata directory: "
                "/models/empty"
            ),
        ),
    )
    mock_api = mocker.patch("tesserocr.PyTessBaseAPI")

    mock_page = mocker.Mock(spec=Page)
    mock_page.image_object = Image.new("RGB", (2, 3), color=(255, 0, 0))
    mock_page.id = 1
    mocker.patch.object(thread, "get_page", return_value=mock_page)
    replace_page = mocker.patch.object(thread, "replace_page")
    thread.cancel = False

    request = mocker.Mock()
    request.args = [{"page": 1, "language": "eng", "dir": "/tmp"}]

    thread.do_tesseract(request)

    request.error.assert_called_once()
    assert "No Tesseract language data" in request.error.call_args.args[0]
    mock_api.assert_not_called()
    mock_page.import_hocr.assert_not_called()
    replace_page.assert_not_called()


def _make_hocr(*pages: tuple[int, int, str | None]) -> str:
    """Build a minimal hOCR document with one page per tuple."""
    body = []
    for number, (width, height, text) in enumerate(pages, start=1):
        content = ""
        if text is not None:
            content = (
                f"\n   <span class='ocrx_word' id='word_{number}_1' "
                f"title='bbox 1 2 3 4'>{text}</span>\n  "
            )
        body.append(
            f"  <div class='ocr_page' id='page_{number}' "
            f"title='bbox 0 0 {width} {height}'>{content}</div>"
        )
    return (
        "<?xml version='1.0' encoding='UTF-8'?>\n"
        "<html><body>\n" + "\n".join(body) + "\n</body></html>\n"
    )


def test_import_hocr_replaces_text_and_keeps_other_page_data(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Import text into two pages, leaving images and annotations alone."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    first = Page(
        image_object=Image.new("L", (10, 20)),
        annotations='[{"type": "page", "bbox": [0, 0, 10, 20], "depth": 0}]',
    )
    first.text_layer = (
        '[{"type": "page", "bbox": [0, 0, 10, 20], "depth": 0}, '
        '{"type": "word", "bbox": [1, 2, 3, 4], "text": "old", "depth": 1}]'
    )
    _, _, first_id = thread.add_page(first)
    _, _, second_id = thread.add_page(Page(image_object=Image.new("L", (30, 40))))
    first_before = thread.get_page(id=first_id)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(_make_hocr((10, 20, "new"), (30, 40, None)))
        hocr_file.flush()

        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [first_id, second_id],
            }
        ]
        thread.do_import_hocr(request)

    request.error.assert_not_called()
    first_after = thread.get_page(id=first_id)
    assert '"text": "new"' in cast("str", first_after.text_layer)
    assert first_after.image_id == first_before.image_id, "image id unchanged"
    assert first_after.image_object.size == (10, 20), "image unchanged"
    assert first_after.annotations == first_before.annotations, "annotations kept"
    assert thread.get_page(id=second_id).text_layer is None, "empty page stays empty"
    assert [row[2] for row in thread.page_number_table() or []] == [
        first_id,
        second_id,
    ], "page order unchanged"

    thread.do_undo(Request("undo", (), thread.responses))
    assert thread.get_page(id=first_id).text_layer == first_before.text_layer
    thread.do_redo(Request("redo", (), thread.responses))
    assert '"text": "new"' in cast("str", thread.get_page(id=first_id).text_layer)


@pytest.mark.parametrize("page_size", [(11, 20), (10, 21)])
def test_import_hocr_accepts_one_pixel_difference(
    temp_db: object, mocker: pytest.MockerFixture, page_size: tuple[int, int]
) -> None:
    """A one-pixel width or height difference is treated as rounding."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    _, _, page_id = thread.add_page(Page(image_object=Image.new("L", (10, 20))))

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(_make_hocr((*page_size, "new")))
        hocr_file.flush()
        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [page_id],
            }
        ]
        thread.do_import_hocr(request)

    request.error.assert_not_called()
    assert '"text": "new"' in cast("str", thread.get_text(page_id))


@pytest.mark.parametrize(
    ("hocr", "message"),
    [
        (_make_hocr((10, 20, "one")), "contains 1 pages"),
        (_make_hocr((10, 20, "one"), (30, 40, None), (30, 40, None)), "contains 3"),
        ("<html><body></body></html>", "no hOCR pages"),
        ("not an hOCR document", "no hOCR pages"),
        (
            _make_hocr((10, 20, "one"), (32, 40, None)),
            "is 32x40, but the page is 30x40",
        ),
        (
            (
                "<html><body>"
                "<div class='ocr_page' id='page_1' title='image \"x\"'></div>"
                "<div class='ocr_page' id='page_2' title='bbox 0 0 30 40'></div>"
                "</body></html>"
            ),
            "has no page box",
        ),
    ],
)
def test_import_hocr_rejects_invalid_input_without_changes(
    temp_db: object,
    mocker: pytest.MockerFixture,
    hocr: str,
    message: str,
) -> None:
    """Reject count, parse, and geometry errors before writing any page."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()

    first = Page(image_object=Image.new("L", (10, 20)))
    first.text_layer = '[{"type": "word", "bbox": [1, 2, 3, 4], "text": "old"}]'
    _, _, first_id = thread.add_page(first)
    _, _, second_id = thread.add_page(Page(image_object=Image.new("L", (30, 40))))
    before = thread.get_text(first_id)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(hocr)
        hocr_file.flush()

        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [first_id, second_id],
            }
        ]
        thread.do_import_hocr(request)

    request.error.assert_called_once()
    assert request.error.call_args.args[0] is None
    assert message in request.error.call_args.args[1]
    assert thread.get_text(first_id) == before, "first page unchanged"
    assert thread.get_text(second_id) is None, "second page unchanged"


def test_import_hocr_reports_unreadable_file(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """Report a missing hOCR file without changing a page."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    _, _, page_id = thread.add_page(Page(image_object=Image.new("L", (10, 20))))

    request = mocker.Mock()
    request.args = [
        {
            "path": "/does/not/exist.hocr",
            "list_of_pages": [page_id],
        }
    ]
    thread.do_import_hocr(request)

    request.error.assert_called_once()
    assert request.error.call_args.args[0] is None
    assert "Error reading hOCR file" in request.error.call_args.args[1]
    assert thread.get_text(page_id) is None


def test_import_hocr_cancel_leaves_pages_unchanged(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """A cancel after validation leaves every page untouched."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    page = Page(image_object=Image.new("L", (10, 20)))
    page.text_layer = '[{"type": "word", "bbox": [1, 2, 3, 4], "text": "old"}]'
    _, _, page_id = thread.add_page(page)
    before = thread.get_text(page_id)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(_make_hocr((10, 20, "new")))
        hocr_file.flush()

        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [page_id],
            }
        ]
        thread.cancel = True
        with pytest.raises(CancelledError):
            thread.do_import_hocr(request)
        thread.cancel = False

    assert thread.get_text(page_id) == before, "cancelled import changed no text"


def test_import_hocr_rolls_back_a_failed_write(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """A write failure restores every page and removes the empty action."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    first = Page(image_object=Image.new("L", (10, 20)))
    first.text_layer = '[{"type": "word", "bbox": [1, 2, 3, 4], "text": "old"}]'
    _, _, first_id = thread.add_page(first)
    _, _, second_id = thread.add_page(Page(image_object=Image.new("L", (30, 40))))
    before = thread.get_text(first_id)
    action_before = thread._action_id

    original = thread._version_page
    calls = 0

    def fail_second(page_id: int, **overrides: object) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            msg = "write failed"
            raise RuntimeError(msg)
        original(page_id, **overrides)

    mocker.patch.object(thread, "_version_page", side_effect=fail_second)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(_make_hocr((10, 20, "new"), (30, 40, None)))
        hocr_file.flush()

        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [first_id, second_id],
            }
        ]
        with pytest.raises(RuntimeError, match="write failed"):
            thread.do_import_hocr(request)

    assert thread.get_text(first_id) == before, "first page rolled back"
    assert thread.get_text(second_id) is None, "second page rolled back"
    assert thread._action_id == action_before, "empty action discarded"


def test_import_hocr_calls_send(mocker: pytest.MockerFixture) -> None:
    """Test that import_hocr forwards to send with the expected arguments."""
    thread = DocThread(db=":memory:")
    mock_send = mocker.Mock(return_value="sent")
    thread.send = mock_send

    result = thread.import_hocr(path="/tmp/page.hocr", list_of_pages=[1, 2])

    mock_send.assert_called_once()
    assert mock_send.call_args[0][0] == "import_hocr"
    assert mock_send.call_args[0][1]["path"] == "/tmp/page.hocr"
    assert mock_send.call_args[0][1]["list_of_pages"] == [1, 2]
    assert result == "sent"


def test_import_hocr_reports_parse_error(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """A parser failure is reported without touching a page."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    _, _, page_id = thread.add_page(Page(image_object=Image.new("L", (10, 20))))
    mocker.patch(
        "scantpaper.docthread.Bboxtree.from_hocr_pages",
        side_effect=ValueError("bad hOCR"),
    )

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write("anything")
        hocr_file.flush()
        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [page_id],
            }
        ]
        thread.do_import_hocr(request)

    request.error.assert_called_once()
    assert request.error.call_args.args[0] is None
    assert "Error parsing hOCR file" in request.error.call_args.args[1]
    assert thread.get_text(page_id) is None


def test_import_hocr_rejects_no_pages(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """An import with no target pages is rejected before reading the file."""
    thread = DocThread(db=temp_db.name)
    request = mocker.Mock()
    request.args = [{"path": "/tmp/page.hocr", "list_of_pages": []}]

    thread.do_import_hocr(request)

    request.error.assert_called_once()
    assert request.error.call_args.args[0] is None
    assert "No pages selected" in request.error.call_args.args[1]


def test_import_hocr_rejection_uses_error_status(
    temp_db: object,
) -> None:
    """The validation reason is carried in the error response status."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    _, _, page_id = thread.add_page(Page(image_object=Image.new("L", (10, 20))))

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(_make_hocr((12, 20, "new")))
        hocr_file.flush()
        responses: queue.Queue[object] = queue.Queue()
        request = Request(
            "import_hocr",
            (
                {
                    "path": hocr_file.name,
                    "list_of_pages": [page_id],
                },
            ),
            responses,
        )
        thread.do_import_hocr(request)

    errors = []
    while not responses.empty():
        response = responses.get()
        if response.type.name == "ERROR":
            errors.append(response)
    assert len(errors) == 1
    assert errors[0].info is None
    assert "is 12x20, but the page is 10x20" in cast("str", errors[0].status)


def test_import_hocr_rolls_back_without_discarding_a_shared_action(
    temp_db: object, mocker: pytest.MockerFixture
) -> None:
    """A rollback inside a batch does not delete the shared action."""
    thread = DocThread(db=temp_db.name)
    thread._write_tid = threading.get_native_id()
    page = Page(image_object=Image.new("L", (10, 20)))
    page.text_layer = '[{"type": "word", "bbox": [1, 2, 3, 4], "text": "old"}]'
    _, _, page_id = thread.add_page(page)
    before = thread.get_text(page_id)
    action_before = thread._action_id
    thread._in_batch = True
    thread._batch_pending_snapshot = False
    msg = "write failed"
    mocker.patch.object(
        thread,
        "_version_page",
        side_effect=RuntimeError(msg),
    )

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".hocr", encoding="utf-8"
    ) as hocr_file:
        hocr_file.write(_make_hocr((10, 20, "new")))
        hocr_file.flush()
        request = mocker.Mock()
        request.args = [
            {
                "path": hocr_file.name,
                "list_of_pages": [page_id],
            }
        ]
        with pytest.raises(RuntimeError, match="write failed"):
            thread.do_import_hocr(request)

    thread._in_batch = False
    assert thread.get_text(page_id) == before
    assert thread._action_id == action_before, "shared action is kept"

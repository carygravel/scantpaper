"""Coverage tests for SessionMixins."""

from __future__ import annotations

import fcntl
import logging
import pathlib
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import gi
import pytest

from scantpaper.basethread import Request, Response, ResponseType
from scantpaper.canvas import Canvas
from scantpaper.const import (
    DEFAULT_FOCUS_ZOOM,
    DRAGGER_TOOL,
    EMPTY,
    SELECTORDRAGGER_TOOL,
)
from scantpaper.document import Document
from scantpaper.file_menu_mixins import FileMenuMixins
from scantpaper.imageview import Dragger, ImageView
from scantpaper.session_mixins import SessionMixins

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from typing import ClassVar

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402


@pytest.fixture
def mock_session_window(
    mocker: pytest.MockerFixture,
) -> Generator[object, None, None]:
    """Fixture to provide a configured MockWindow."""
    mock_app = mocker.Mock()

    class MockWindow(Gtk.Window, SessionMixins):
        """Test class to hold mixin."""

        slist = None
        settings: dict[str, object]
        _dependencies: ClassVar[dict[str, object]] = {}
        _ocr_engine: ClassVar[list[list[str]]] = []
        _actions: ClassVar[dict[str, object]] = {}
        session = None
        _lockfd = None
        view = None
        builder = None
        t_canvas = None
        a_canvas = None
        _windowc = None
        _windowi = None
        _windowe = None
        _current_page = None
        _text_editor = None
        _ann_editor = None
        _scan_progress = None
        post_process_progress = None
        _configfile = "/tmp/config"

        # Callbacks
        _show_message_dialog = mocker.Mock()
        save_dialog = mocker.Mock()
        email = mocker.Mock()
        print_dialog = mocker.Mock()
        select_all = mocker.Mock()
        select_odd_even = mocker.Mock()
        select_invert = mocker.Mock()
        crop_selection = mocker.Mock()
        cut_selection = mocker.Mock()
        copy_selection = mocker.Mock()
        paste_selection = mocker.Mock()
        delete_selection = mocker.Mock()
        clear_ocr = mocker.Mock()
        properties = mocker.Mock()
        rotate_90 = mocker.Mock()
        rotate_180 = mocker.Mock()
        rotate_270 = mocker.Mock()
        _pack_viewer_tools = mocker.Mock()

        def get_application(self, *_args: object, **_kwargs: object) -> object:
            """Mock."""
            return mock_app

    # Instantiate
    window = MockWindow()
    window.settings = {
        "TMPDIR": "/tmp",
        "message": {},
        "selection": None,
        "quality": 80,
        "post_save_hook": False,
        "current_psh": None,
        "user_defined_tools": [],
        "imagemagick": None,
        "graphicsmagick": None,
    }

    window.slist = mocker.MagicMock()
    window.view = mocker.Mock()
    window.builder = mocker.Mock()
    window.t_canvas = mocker.Mock()
    window.a_canvas = mocker.Mock()
    window._text_editor = mocker.Mock()
    window._ann_editor = mocker.Mock()
    window.post_process_progress = mocker.Mock()

    # Mock actions
    for action_name in ["tooltype", "save", "quit"]:
        window._actions[action_name] = mocker.Mock()

    yield window

    window.destroy()


def test_create_temp_directory_success(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _create_temp_directory success."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp/found")
    mocker.patch.object(pathlib.Path, "is_dir", return_value=True)
    mocker.patch("scantpaper.session_mixins.fcntl.lockf")

    mock_temp_dir = mocker.patch("tempfile.TemporaryDirectory")
    mock_temp_dir_instance = mock_temp_dir.return_value
    mock_temp_dir_instance.name = "/tmp/found/scantpaper-1234"

    mocker.patch.object(pathlib.Path, "open", mocker.mock_open())

    mock_session_window._find_crashed_sessions = mocker.Mock()

    mock_session_window._create_temp_directory()

    mock_temp_dir.assert_called_with(prefix="scantpaper-", dir="/tmp/found")
    assert mock_session_window.session == mock_temp_dir_instance


def test_create_temp_directory_no_tmpdir(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _create_temp_directory when get_tmp_dir returns None."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value=None)
    mocker.patch("scantpaper.session_mixins.fcntl.lockf")
    mock_temp_dir = mocker.patch("tempfile.TemporaryDirectory")
    mock_temp_dir_instance = mock_temp_dir.return_value
    mock_temp_dir_instance.name = "/tmp/scantpaper-fallback"
    mocker.patch.object(pathlib.Path, "open", mocker.mock_open())
    mock_session_window._find_crashed_sessions = mocker.Mock()

    mock_session_window._create_temp_directory()
    mock_temp_dir.assert_called_with(prefix="scantpaper-")


def test_create_temp_directory_unconfigured_tmpdir_no_warning(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """No misleading 'unable to use None' warning when TMPDIR is unset."""
    mock_session_window.settings["TMPDIR"] = None
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value=None)
    mocker.patch("scantpaper.session_mixins.fcntl.lockf")
    mock_temp_dir = mocker.patch("tempfile.TemporaryDirectory")
    mock_temp_dir_instance = mock_temp_dir.return_value
    mock_temp_dir_instance.name = "/tmp/scantpaper-fallback"
    mocker.patch.object(pathlib.Path, "open", mocker.mock_open())
    mock_session_window._find_crashed_sessions = mocker.Mock()
    mock_logger = mocker.patch("scantpaper.session_mixins.logger")

    mock_session_window._create_temp_directory()

    assert mock_session_window.settings["TMPDIR"] == "/tmp", (
        "unset TMPDIR silently adopts the resolved directory"
    )
    mock_logger.warning.assert_not_called()


def test_create_temp_directory_empty_tmpdir(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _create_temp_directory when get_tmp_dir returns EMPTY."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value=EMPTY)
    mocker.patch("scantpaper.session_mixins.fcntl.lockf")
    mock_temp_dir = mocker.patch("tempfile.TemporaryDirectory")
    mock_temp_dir_instance = mock_temp_dir.return_value
    mock_temp_dir_instance.name = "/tmp/scantpaper-fallback"
    mocker.patch.object(pathlib.Path, "open", mocker.mock_open())
    mock_session_window._find_crashed_sessions = mocker.Mock()

    mock_session_window._create_temp_directory()
    mock_temp_dir.assert_called_with(prefix="scantpaper-")


def test_create_temp_directory_fallback(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _create_temp_directory fallback when preferred dir fails."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp/bad")
    mocker.patch.object(pathlib.Path, "is_dir", return_value=True)
    mocker.patch("scantpaper.session_mixins.fcntl.lockf")

    # Simulate PermissionError on first try
    mock_temp_dir = mocker.patch("tempfile.TemporaryDirectory")
    mock_temp_dir.side_effect = [
        PermissionError,
        MagicMock(name="/tmp/fallback/scantpaper-1234"),
    ]

    mocker.patch.object(pathlib.Path, "open", mocker.mock_open())
    mock_session_window._find_crashed_sessions = mocker.Mock()

    mock_session_window._create_temp_directory()

    # Should be called twice
    assert mock_temp_dir.call_count == 2
    # First call with dir
    mock_temp_dir.assert_any_call(prefix="scantpaper-", dir="/tmp/bad")
    # Second call without dir (fallback)
    mock_temp_dir.assert_any_call(prefix="scantpaper-")


def test_create_temp_directory_non_existent_tmpdir(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _create_temp_directory when tmpdir does not exist."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp/new")
    mocker.patch.object(pathlib.Path, "is_dir", return_value=False)
    mock_mkdir = mocker.patch.object(pathlib.Path, "mkdir")
    mocker.patch("scantpaper.session_mixins.fcntl.lockf")
    mocker.patch("tempfile.TemporaryDirectory")
    mocker.patch.object(pathlib.Path, "open", mocker.mock_open())
    mock_session_window._find_crashed_sessions = mocker.Mock()

    mock_session_window._create_temp_directory()
    mock_mkdir.assert_called_once_with()


def test_check_dependencies(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _check_dependencies."""
    mocker.patch("tesserocr.tesseract_version", return_value="4.0")
    mocker.patch("tesserocr.__version__", "2.5")
    mocker.patch("scantpaper.dependencies.program_version", return_value="1.0")

    mocker.patch("tempfile.NamedTemporaryFile")

    mock_session_window.session = MagicMock()
    mock_session_window.session.name = "/tmp/session"

    mock_session_window._check_dependencies()

    assert mock_session_window._dependencies["tesseract"] == "4.0"
    assert mock_session_window._dependencies["tesserocr"] == "2.5"
    assert mock_session_window._dependencies["unpaper"] == "1.0"
    assert mock_session_window._dependencies["imagemagick"] == "1.0"
    assert mock_session_window._dependencies["qpdf"] == "1.0"


def test_check_dependencies_graphicsmagick_fallback(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _check_dependencies with GraphicsMagick fallback."""
    mocker.patch("tesserocr.tesseract_version", return_value=None)
    mocker.patch("tesserocr.__version__", "2.5")
    mocker.patch("scantpaper.dependencies.program_version", return_value=None)
    mocker.patch("scantpaper.dependencies._graphicsmagick_version", return_value="1.3")

    mock_session_window._check_dependencies()
    assert mock_session_window._dependencies["imagemagick"] == "1.3"
    mock_session_window._show_message_dialog.assert_called()


def test_zoom_methods(mock_session_window: object) -> None:
    """Test zoom methods."""
    mock_session_window.zoom_100(None, None)
    mock_session_window.view.set_zoom.assert_called_with(1.0)

    mock_session_window.zoom_to_fit(None, None)
    mock_session_window.view.zoom_to_fit.assert_called_once()

    mock_session_window.zoom_in(None, None)
    mock_session_window.view.zoom_in.assert_called_once()

    mock_session_window.zoom_out(None, None)
    mock_session_window.view.zoom_out.assert_called_once()


def test_find_crashed_sessions_default_tmpdir_none(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Discovery falls back to the system temp directory."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value=None)
    mock_gettempdir = mocker.patch(
        "scantpaper.session_mixins.tempfile.gettempdir", return_value="/fallback"
    )
    mock_glob = mocker.patch.object(pathlib.Path, "glob", return_value=[])

    assert mock_session_window._find_crashed_sessions() == []
    mock_gettempdir.assert_called_once()
    mock_glob.assert_called_once_with("scantpaper-????????.sdb")


def test_find_crashed_sessions_default_tmpdir_empty(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """An empty configured directory falls back to the system temp directory."""
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value=EMPTY)
    mock_gettempdir = mocker.patch(
        "scantpaper.session_mixins.tempfile.gettempdir", return_value="/fallback"
    )
    mocker.patch.object(pathlib.Path, "glob", return_value=[])

    assert mock_session_window._find_crashed_sessions() == []
    mock_gettempdir.assert_called_once()


def test_find_crashed_sessions_skips_locked(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A snapshot locked by a running session is skipped without blocking."""
    mock_session_window.session = mocker.Mock()
    mock_session_window.session.name = "/tmp/scantpaper-runningx"
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp")
    mocker.patch.object(
        pathlib.Path, "glob", return_value=["/tmp/scantpaper-lockedxx.sdb"]
    )
    mocker.patch.object(pathlib.Path, "is_dir", return_value=True)
    mock_lockf = mocker.patch(
        "scantpaper.session_mixins.fcntl.lockf", side_effect=OSError("locked")
    )
    mock_open = mocker.patch.object(pathlib.Path, "open", mocker.mock_open())

    assert mock_session_window._find_crashed_sessions() == []
    mock_open.assert_called_once()
    assert mock_lockf.call_args.args[1] == fcntl.LOCK_EX | fcntl.LOCK_NB


def test_find_crashed_sessions_skips_current(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """The current application's own snapshot is never listed."""
    mock_session_window.session = mocker.Mock()
    mock_session_window.session.name = "/tmp/scantpaper-currentx"
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp")
    mocker.patch.object(
        pathlib.Path, "glob", return_value=["/tmp/scantpaper-currentx.sdb"]
    )
    mock_lock = mocker.patch.object(mock_session_window, "_try_lock_snapshot")

    assert mock_session_window._find_crashed_sessions() == []
    mock_lock.assert_not_called()


def test_find_crashed_sessions_lists_recoverable(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A recoverable snapshot is returned and its lock is retained."""
    mock_session_window.session = mocker.Mock()
    mock_session_window.session.name = "/tmp/scantpaper-runningx"
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp")
    mocker.patch.object(
        pathlib.Path, "glob", return_value=["/tmp/scantpaper-crashedx.sdb"]
    )
    mock_lockfile = mocker.Mock()
    mocker.patch.object(
        mock_session_window, "_try_lock_snapshot", return_value=mock_lockfile
    )

    assert mock_session_window._find_crashed_sessions() == [
        "/tmp/scantpaper-crashedx.sdb"
    ]
    assert mock_session_window._crashed_session_locks == [mock_lockfile]

    mock_session_window._release_crashed_session_locks()
    mock_lockfile.close.assert_called_once()


def test_find_crashed_sessions_lists_orphan_and_empty(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Orphaned and empty snapshots are still offered."""
    mock_session_window.session = mocker.Mock()
    mock_session_window.session.name = "/tmp/scantpaper-runningx"
    mocker.patch("scantpaper.session_mixins.get_tmp_dir", return_value="/tmp")
    dbs = [
        pathlib.Path("/tmp/scantpaper-orphanxx.sdb"),
        pathlib.Path("/tmp/scantpaper-emptyxxx.sdb"),
    ]
    mocker.patch.object(pathlib.Path, "glob", return_value=dbs)
    mock_lockfile = mocker.Mock()
    mocker.patch.object(
        mock_session_window, "_try_lock_snapshot", return_value=mock_lockfile
    )

    assert mock_session_window._find_crashed_sessions() == sorted(str(db) for db in dbs)
    mock_session_window._release_crashed_session_locks()


def test_try_lock_snapshot_uses_session_lockfile(
    tmp_path: pathlib.Path, mock_session_window: object
) -> None:
    """An existing session directory is reserved through its lockfile."""
    session = tmp_path / "scantpaper-abcdefgh"
    session.mkdir()
    db = tmp_path / "scantpaper-abcdefgh.sdb"
    db.write_text("snapshot", encoding="utf-8")

    lockfile = mock_session_window._try_lock_snapshot(db)

    assert lockfile is not None
    assert (session / "lockfile").exists()
    lockfile.close()


def test_try_lock_snapshot_uses_sibling_lock_for_orphan(
    tmp_path: pathlib.Path, mock_session_window: object
) -> None:
    """An orphaned snapshot gets its own lock file."""
    db = tmp_path / "scantpaper-orphanxx.sdb"
    db.write_text("snapshot", encoding="utf-8")

    lockfile = mock_session_window._try_lock_snapshot(db)

    assert lockfile is not None
    assert (tmp_path / "scantpaper-orphanxx.sdb.lock").exists()
    lockfile.close()


def test_try_lock_snapshot_open_error(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """An unopenable lock file skips the snapshot."""
    db = pathlib.Path("/tmp/scantpaper-failurex.sdb")
    mocker.patch.object(pathlib.Path, "is_dir", return_value=True)
    mocker.patch.object(pathlib.Path, "open", side_effect=PermissionError("denied"))

    assert mock_session_window._try_lock_snapshot(db) is None


def test_show_crashed_sessions_restore(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Restore keeps the reservation until the restore completes."""
    mocker.patch.object(
        mock_session_window,
        "_find_crashed_sessions",
        return_value=["/tmp/scantpaper-crashedx.sdb"],
    )
    mock_restore = mocker.patch.object(mock_session_window, "_restore_crashed_session")
    mock_release = mocker.patch.object(
        mock_session_window, "_release_crashed_session_locks"
    )
    mocker.patch("scantpaper.session_mixins.Gtk.Dialog")
    mocker.patch("scantpaper.session_mixins.Gtk.Label")
    mocker.patch("scantpaper.session_mixins.pad_action_area")
    mocker.patch("scantpaper.session_mixins.pad_content_area")
    mocker.patch(
        "scantpaper.session_mixins.run_dialog", return_value=Gtk.ResponseType.OK
    )
    mock_simplelist_cls = mocker.patch("scantpaper.session_mixins.SimpleList")
    mock_simplelist = mock_simplelist_cls.return_value
    mock_simplelist.get_selected_indices.return_value = [0]

    mock_session_window._show_crashed_sessions()

    mock_restore.assert_called_once_with("/tmp/scantpaper-crashedx.sdb")
    mock_release.assert_not_called()


def test_show_crashed_sessions_discard(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Discard passes every selected snapshot to the discard action."""
    dbs = ["/tmp/scantpaper-crashedx.sdb", "/tmp/scantpaper-orphanxx.sdb"]
    mocker.patch.object(mock_session_window, "_find_crashed_sessions", return_value=dbs)
    mock_discard = mocker.patch.object(mock_session_window, "_discard_crashed_sessions")
    mock_release = mocker.patch.object(
        mock_session_window, "_release_crashed_session_locks"
    )
    mocker.patch("scantpaper.session_mixins.Gtk.Dialog")
    mocker.patch("scantpaper.session_mixins.Gtk.Label")
    mocker.patch("scantpaper.session_mixins.pad_action_area")
    mocker.patch("scantpaper.session_mixins.pad_content_area")
    mocker.patch(
        "scantpaper.session_mixins.run_dialog", return_value=Gtk.ResponseType.REJECT
    )
    mock_simplelist_cls = mocker.patch("scantpaper.session_mixins.SimpleList")
    mock_simplelist = mock_simplelist_cls.return_value
    mock_simplelist.get_selected_indices.return_value = [0, 1]

    mock_session_window._show_crashed_sessions()

    mock_discard.assert_called_once_with(dbs)
    mock_release.assert_called_once()


def test_show_crashed_sessions_cancel(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Cancel releases reservations without changing anything."""
    mocker.patch.object(
        mock_session_window,
        "_find_crashed_sessions",
        return_value=["/tmp/scantpaper-crashedx.sdb"],
    )
    mock_release = mocker.patch.object(
        mock_session_window, "_release_crashed_session_locks"
    )
    mocker.patch("scantpaper.session_mixins.Gtk.Dialog")
    mocker.patch("scantpaper.session_mixins.Gtk.Label")
    mocker.patch("scantpaper.session_mixins.pad_action_area")
    mocker.patch("scantpaper.session_mixins.pad_content_area")
    mocker.patch(
        "scantpaper.session_mixins.run_dialog", return_value=Gtk.ResponseType.CANCEL
    )
    mock_simplelist_cls = mocker.patch("scantpaper.session_mixins.SimpleList")
    mock_simplelist_cls.return_value.get_selected_indices.return_value = []

    mock_session_window._show_crashed_sessions()

    mock_release.assert_called_once()


def test_show_crashed_sessions_report_empty(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """The File menu reports when there is nothing to restore."""
    mocker.patch.object(mock_session_window, "_find_crashed_sessions", return_value=[])
    mock_show = mocker.patch.object(mock_session_window, "_show_message_dialog")

    mock_session_window._show_crashed_sessions(report_empty=True)

    mock_show.assert_called_once()
    assert mock_show.call_args.kwargs["message_type"] == "info"


def test_show_crashed_sessions_silent_when_empty(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Startup does not show a message when there is nothing to restore."""
    mocker.patch.object(mock_session_window, "_find_crashed_sessions", return_value=[])
    mock_show = mocker.patch.object(mock_session_window, "_show_message_dialog")

    mock_session_window._show_crashed_sessions()

    mock_show.assert_not_called()


def test_show_crashed_sessions_releases_on_error(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """An unexpected dialog error still releases the reservations."""
    mocker.patch.object(
        mock_session_window,
        "_find_crashed_sessions",
        return_value=["/tmp/scantpaper-crashedx.sdb"],
    )
    mock_release = mocker.patch.object(
        mock_session_window, "_release_crashed_session_locks"
    )
    mocker.patch("scantpaper.session_mixins.Gtk.Dialog")
    mocker.patch("scantpaper.session_mixins.Gtk.Label")
    mocker.patch("scantpaper.session_mixins.pad_action_area")
    mocker.patch("scantpaper.session_mixins.pad_content_area")
    mocker.patch(
        "scantpaper.session_mixins.run_dialog", side_effect=RuntimeError("boom")
    )
    mocker.patch("scantpaper.session_mixins.SimpleList")

    with pytest.raises(RuntimeError, match="boom"):
        mock_session_window._show_crashed_sessions()

    mock_release.assert_called_once()


def test_restore_crashed_session_releases_on_success(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A successful restore releases the picker reservation."""
    mock_session_window._pages_saved = mocker.Mock(return_value=True)
    lockfile = mocker.Mock()
    mock_session_window._crashed_session_locks = [lockfile]
    mock_restore = mocker.Mock()
    mock_restore.side_effect = lambda **kwargs: kwargs["finished_callback"](None)
    mock_session_window.slist.restore_session = mock_restore

    mock_session_window._restore_crashed_session("/tmp/scantpaper-crashedx.sdb")

    mock_restore.assert_called_once()
    mock_session_window.post_process_progress.pulse.assert_called_once()
    mock_session_window.post_process_progress.finish.assert_called_once_with(None)
    lockfile.close.assert_called_once()


def test_restore_crashed_session_aborts_when_unsaved(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Declining the unsaved-work warning releases the reservation."""
    mock_session_window._pages_saved = mocker.Mock(return_value=False)
    lockfile = mocker.Mock()
    mock_session_window._crashed_session_locks = [lockfile]
    mock_restore = mocker.Mock()
    mock_session_window.slist.restore_session = mock_restore

    mock_session_window._restore_crashed_session("/tmp/scantpaper-crashedx.sdb")

    mock_restore.assert_not_called()
    lockfile.close.assert_called_once()


def test_restore_crashed_session_without_progress(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A host without a progress bar still restores and releases the lock."""
    mock_session_window._pages_saved = mocker.Mock(return_value=True)
    mock_session_window.post_process_progress = None
    lockfile = mocker.Mock()
    mock_session_window._crashed_session_locks = [lockfile]
    mock_restore = mocker.Mock()
    mock_restore.side_effect = lambda **kwargs: kwargs["finished_callback"](None)
    mock_session_window.slist.restore_session = mock_restore

    mock_session_window._restore_crashed_session("/tmp/scantpaper-crashedx.sdb")

    mock_restore.assert_called_once()
    lockfile.close.assert_called_once()


def test_restore_crashed_session_exception(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """An exception from the document layer is reported to the user."""
    mock_session_window._pages_saved = mocker.Mock(return_value=True)
    lockfile = mocker.Mock()
    mock_session_window._crashed_session_locks = [lockfile]
    mock_session_window.slist.restore_session = mocker.Mock(
        side_effect=RuntimeError("boom")
    )

    mock_session_window._restore_crashed_session("/tmp/scantpaper-crashedx.sdb")

    mock_session_window._show_message_dialog.assert_called_once()
    lockfile.close.assert_called_once()


def test_restore_crashed_session_error_without_progress(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A host without a progress bar still reports a restore error."""
    mock_session_window._pages_saved = mocker.Mock(return_value=True)
    mock_session_window.post_process_progress = None
    lockfile = mocker.Mock()
    mock_session_window._crashed_session_locks = [lockfile]

    def mock_restore(**kwargs: object) -> None:
        cast("Callable[..., object]", kwargs["error_callback"])(
            None, "Restore file", "restore failed"
        )

    mock_session_window.slist.restore_session = mock_restore

    mock_session_window._restore_crashed_session("/tmp/scantpaper-crashedx.sdb")

    mock_session_window._show_message_dialog.assert_called_once()
    lockfile.close.assert_called_once()


def test_restore_crashed_session_error_dialog(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A failed restore reports the error and releases the reservation."""
    mock_session_window._pages_saved = mocker.Mock(return_value=True)
    lockfile = mocker.Mock()
    mock_session_window._crashed_session_locks = [lockfile]

    def mock_restore(**kwargs: object) -> None:
        cast("Callable[..., object]", kwargs["error_callback"])(
            None, "Restore file", "restore failed"
        )

    mock_session_window.slist.restore_session = mock_restore

    mock_session_window._restore_crashed_session("/tmp/scantpaper-crashedx.sdb")

    mock_session_window.post_process_progress.finish.assert_called_once_with(None)
    assert mock_session_window._show_message_dialog.call_args.kwargs["text"] == (
        "restore failed"
    )
    lockfile.close.assert_called_once()


def test_discard_crashed_sessions(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Discard removes every selected snapshot after confirmation."""
    mock_ask = mocker.patch.object(
        mock_session_window, "_ask_question", return_value=Gtk.ResponseType.OK
    )
    mock_remove = mocker.patch("scantpaper.session_mixins.remove_session_snapshot")

    mock_session_window._discard_crashed_sessions(
        ["/tmp/scantpaper-crashedx.sdb", "/tmp/scantpaper-orphanxx.sdb"]
    )

    mock_ask.assert_called_once()
    assert mock_ask.call_args.kwargs["text"] == "Discard 2 crashed sessions?"
    assert mock_remove.call_count == 2


def test_discard_crashed_sessions_cancelled(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Cancelling the confirmation leaves every snapshot alone."""
    mock_ask = mocker.patch.object(
        mock_session_window, "_ask_question", return_value=Gtk.ResponseType.CANCEL
    )
    mock_remove = mocker.patch("scantpaper.session_mixins.remove_session_snapshot")

    mock_session_window._discard_crashed_sessions(["/tmp/scantpaper-crashedx.sdb"])

    assert mock_ask.call_args.kwargs["text"] == "Discard 1 crashed session?"
    mock_remove.assert_not_called()


def test_discard_crashed_sessions_failure(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A deletion failure reports the failed count."""
    mocker.patch.object(
        mock_session_window, "_ask_question", return_value=Gtk.ResponseType.OK
    )
    mocker.patch(
        "scantpaper.session_mixins.remove_session_snapshot",
        side_effect=PermissionError("denied"),
    )

    mock_session_window._discard_crashed_sessions(["/tmp/scantpaper-crashedx.sdb"])

    mock_session_window._show_message_dialog.assert_called_once()
    assert (
        mock_session_window._show_message_dialog.call_args.kwargs["text"]
        == "Could not remove 1 crashed session."
    )


def test_discard_crashed_sessions_reports_a_plural_failure(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Several failed removals use the plural error form."""
    mocker.patch.object(
        mock_session_window, "_ask_question", return_value=Gtk.ResponseType.OK
    )
    mocker.patch(
        "scantpaper.session_mixins.remove_session_snapshot",
        side_effect=PermissionError("denied"),
    )

    mock_session_window._discard_crashed_sessions(
        ["/tmp/scantpaper-crashedx.sdb", "/tmp/scantpaper-orphanxx.sdb"]
    )

    mock_session_window._show_message_dialog.assert_called_once()
    assert (
        mock_session_window._show_message_dialog.call_args.kwargs["text"]
        == "Could not remove 2 crashed sessions."
    )


def test_finished_process_callback(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _finished_process_callback."""
    mock_session_window._scan_progress = mocker.Mock()

    # Simple case
    mock_session_window._finished_process_callback(None, "other_process")
    assert mock_session_window._scan_progress.set_visible.call_args.args == (False,)

    # Double sided scanning case - facing
    mock_session_window._scan_progress.reset_mock()
    mock_widget = mocker.Mock()
    mock_widget.sided = "double"
    mock_widget.side_to_scan = "facing"

    mock_session_window._ask_question = mocker.Mock(return_value=Gtk.ResponseType.OK)

    # idle_add needed because the callback runs inside it
    def immediate_idle_add(f: Callable[..., object], *args: object) -> bool:
        f(*args)
        return True

    mocker.patch("gi.repository.GLib.idle_add", side_effect=immediate_idle_add)

    mock_session_window._finished_process_callback(mock_widget, "scan_pages")

    mock_session_window._ask_question.assert_called()
    assert mock_widget.side_to_scan == "reverse"

    # Double sided scanning case - reverse
    mock_widget.side_to_scan = "reverse"
    mock_session_window._finished_process_callback(mock_widget, "scan_pages")
    assert mock_widget.side_to_scan == "facing"


def test_display_callback(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _display_callback."""
    mock_response = mocker.Mock()
    mock_response.info = {"row": [None, None, "uuid-123"]}

    mock_session_window.slist.find_page_by_uuid.return_value = 5
    mock_session_window.slist.data = {5: [None, None, "page_id"]}

    mock_session_window._display_image = mocker.Mock()

    mock_session_window._display_callback(mock_response)

    mock_session_window._display_image.assert_called_with("page_id")

    # Page not found case
    mock_session_window.slist.find_page_by_uuid.return_value = None
    mock_session_window._display_callback(mock_response)


def test_display_image(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _display_image."""
    mock_page = mocker.Mock()
    mock_page.get_pixbuf.return_value = "pixbuf"
    mock_page.get_resolution.return_value = (300, 300, "in")
    mock_page.get_size.return_value = (1000, 2000)
    mock_page.text_layer = None
    mock_page.annotations = None

    mock_session_window._windowc = mocker.Mock()
    mock_session_window._windowc.selection = "selection"

    # Mock the thumbnail pixbuf in data
    mock_thumbnail = mocker.Mock()
    mock_session_window.slist.data = [["page_num", mock_thumbnail, "page_id"]]
    mock_session_window.slist.find_page_by_uuid.return_value = 0

    # Capture the callbacks passed to send()
    captured_callbacks = {}

    def capture_send(process: object, *_args: object, **kwargs: object) -> object:
        del process
        captured_callbacks["finished_callback"] = kwargs.get("finished_callback")
        captured_callbacks["error_callback"] = kwargs.get("error_callback")
        return mocker.Mock()

    mock_session_window.slist.thread.send.side_effect = capture_send

    # Case 1: Minimal page
    mock_session_window._display_image("page_id")

    # Thumbnail should be set immediately
    mock_session_window.view.set_pixbuf.assert_called_with(
        mock_thumbnail, zoom_to_fit=True
    )

    # Simulate async response by calling the finished callback
    mock_response = mocker.Mock()
    mock_response.info = mock_page
    captured_callbacks["finished_callback"](mock_response)

    # Now the full-res pixbuf should be set
    mock_session_window.view.set_pixbuf.assert_called_with("pixbuf", zoom_to_fit=True)
    mock_session_window.view.set_resolution_ratio.assert_called_with(1.0)
    assert mock_session_window._windowc.page_width == 1000
    assert mock_session_window._windowc.page_height == 2000
    mock_session_window.view.set_selection.assert_called_with("selection")

    # Case 2: Corrupted text layer
    mock_page.text_layer = "corrupt"
    mocker.patch(
        "scantpaper.session_mixins.Bboxtree",
        return_value=mocker.Mock(valid=lambda: False),
    )
    mock_session_window._display_image("page_id")
    captured_callbacks["finished_callback"](mock_response)
    assert mock_page.text_layer is None

    # Case 3: Valid text layer
    mock_page.text_layer = "valid"
    mocker.patch(
        "scantpaper.session_mixins.Bboxtree",
        return_value=mocker.Mock(valid=lambda: True),
    )
    mock_session_window._text_editor = mocker.Mock()
    mock_session_window._display_image("page_id")
    captured_callbacks["finished_callback"](mock_response)
    mock_session_window._text_editor.create.assert_called()
    assert mock_session_window._text_editor.create.call_args[0][0] is mock_page

    # Case 4: Annotations
    mock_page.annotations = "some_ann"
    mock_session_window._ann_editor = mocker.Mock()
    mock_session_window._display_image("page_id")
    captured_callbacks["finished_callback"](mock_response)
    mock_session_window._ann_editor.create.assert_called()
    assert mock_session_window._ann_editor.create.call_args[0][0] is mock_page


def test_edit_undo_reload_rebuilds_layer_from_restored_text(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Loading a page after an undone layer edit rebuilds from the restored layer.

    The thread-side round-trip (set_text -> undo -> old layer, asserted in
    test_docthread.py) hands the window a page carrying the pre-edit layer;
    the editor must rebuild its canvas from that restored text, never the
    edited text.
    """
    restored_layer = (
        '[{"type":"page","bbox":[0,0,10,10],"depth":0},'
        '{"type":"word","bbox":[0,0,5,5],"text":"ALPHA",'
        '"confidence":80,"depth":1}]'
    )
    page = mocker.Mock()
    page.get_pixbuf.return_value = "pixbuf"
    page.get_resolution.return_value = (300, 300, "in")
    page.get_size.return_value = (10, 10)
    page.text_layer = restored_layer
    page.annotations = None

    mock_session_window._windowc = None
    mock_session_window.settings["selection"] = None
    mock_session_window.slist.data = [["page_num", None, "page_id"]]
    mock_session_window.slist.find_page_by_uuid.return_value = 0

    captured = {}

    def capture_send(process: object, *_args: object, **kwargs: object) -> object:
        del process
        captured["finished_callback"] = kwargs.get("finished_callback")
        return mocker.Mock()

    mock_session_window.slist.thread.send.side_effect = capture_send
    mocker.patch(
        "scantpaper.session_mixins.Bboxtree",
        return_value=mocker.Mock(valid=lambda: True),
    )
    mock_session_window._text_editor = mocker.Mock()
    mock_session_window._ann_editor = mocker.Mock()

    mock_session_window._display_image("page_id")
    captured["finished_callback"](mocker.Mock(info=page))

    mock_session_window._text_editor.create.assert_called_once()
    loaded_page = mock_session_window._text_editor.create.call_args[0][0]
    assert loaded_page is page
    assert "ALPHA" in cast("str", loaded_page.text_layer)
    assert "CORRECTED" not in cast("str", loaded_page.text_layer)

    # Case 5: No pageid (page not found)
    mock_session_window.slist.find_page_by_uuid.return_value = None
    mock_session_window._display_image("nonexistent_page")


def test_display_image_error(
    caplog: pytest.LogCaptureFixture,
    mocker: pytest.MockerFixture,
    mock_session_window: object,
) -> None:
    """Test _display_image error callback."""
    mock_session_window.slist.find_page_by_uuid.return_value = 0
    mock_session_window.slist.data = [["page_num", None, "page_id"]]

    captured_callbacks = {}

    def capture_send(process: object, *_args: object, **kwargs: object) -> object:
        del process
        captured_callbacks["error_callback"] = kwargs.get("error_callback")
        return mocker.Mock()

    mock_session_window.slist.thread.send.side_effect = capture_send

    mock_session_window._display_image("page_id")

    mock_response = mocker.Mock()
    mock_response.status = "Some error"
    with caplog.at_level(logging.ERROR):
        captured_callbacks["error_callback"](mock_response)

    assert "Error loading page page_id: Some error" in caplog.text


def test_display_image_error_reconciles(
    caplog: pytest.LogCaptureFixture,
    mocker: pytest.MockerFixture,
    mock_session_window: object,
) -> None:
    """On a not-found page, the stale page is removed and the view redisplayed."""
    mock_session_window.slist.find_page_by_uuid.return_value = 0
    mock_session_window.slist.data = [["page_num", None, "page_id"]]
    mock_session_window.slist.remove_page_by_uuid.return_value = True
    mock_session_window._redisplay_after_page_removed = mocker.Mock()

    captured_callbacks = {}

    def capture_send(process: object, *_args: object, **kwargs: object) -> object:
        del process
        captured_callbacks["error_callback"] = kwargs.get("error_callback")
        return mocker.Mock()

    mock_session_window.slist.thread.send.side_effect = capture_send

    mock_session_window._display_image("page_id")

    mock_response = mocker.Mock()
    mock_response.status = "Some error"
    with caplog.at_level(logging.ERROR):
        captured_callbacks["error_callback"](mock_response)

    mock_session_window.slist.remove_page_by_uuid.assert_called_with("page_id")
    # The page at the removed index is redisplayed (valid pages unaffected).
    mock_session_window._redisplay_after_page_removed.assert_called_once_with(0)


def test_display_image_error_clears_when_no_pages_remain(
    caplog: pytest.LogCaptureFixture,
    mocker: pytest.MockerFixture,
    mock_session_window: object,
) -> None:
    """When the last page is reconciled away, the view is cleared."""
    mock_session_window.slist.find_page_by_uuid.return_value = 0
    mock_session_window.slist.data = [["page_num", None, "page_id"]]

    def remove_side_effect(_uid: object) -> bool:
        mock_session_window.slist.data.clear()
        return True

    mock_session_window.slist.remove_page_by_uuid.side_effect = remove_side_effect

    captured_callbacks = {}

    def capture_send(process: object, *_args: object, **kwargs: object) -> object:
        del process
        captured_callbacks["error_callback"] = kwargs.get("error_callback")
        return mocker.Mock()

    mock_session_window.slist.thread.send.side_effect = capture_send

    mock_session_window._display_image("page_id")

    mock_response = mocker.Mock()
    mock_response.status = "Some error"
    with caplog.at_level(logging.ERROR):
        captured_callbacks["error_callback"](mock_response)

    mock_session_window.view.set_pixbuf.assert_called_with(None)


def test_display_image_error_removed_page_not_reported_again(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Once reconciled, a stale page is not loaded (and reported) again."""
    mock_session_window.slist.find_page_by_uuid.return_value = None
    mock_session_window.slist.remove_page_by_uuid.return_value = False
    mock_session_window.slist.thread.send = mocker.Mock()
    mock_session_window._display_image("page_id")
    mock_session_window.slist.thread.send.assert_not_called()


def test_redisplay_after_page_removed_shows_next_page(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """After removing a stale page, the page at its position is shown."""
    mock_session_window.slist.data = [
        ["1", None, "page-a"],
        ["2", None, "page-b"],
    ]
    mock_session_window._display_image = mocker.Mock()
    mock_session_window._redisplay_after_page_removed(1)
    mock_session_window._display_image.assert_called_with("page-b")


def test_redisplay_after_page_removed_clamps_index(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A removed last page clamps to the new last page."""
    mock_session_window.slist.data = [["1", None, "page-a"]]
    mock_session_window._display_image = mocker.Mock()
    mock_session_window._redisplay_after_page_removed(5)
    mock_session_window._display_image.assert_called_with("page-a")


def test_display_image_suppressed_no_get_page(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _display_image shows only the thumbnail while import suppresses full-res."""
    mock_session_window.slist.find_page_by_uuid.return_value = 0
    mock_thumbnail = mocker.Mock()
    mock_session_window.slist.data = [["page_num", mock_thumbnail, "page_id"]]

    sent_requests = []
    mock_session_window.slist.thread.send.side_effect = (
        lambda process, *args, **_kwargs: sent_requests.append((process, args))
    )

    mock_session_window._suppress_full_display = True
    mock_session_window._display_image("page_id")

    mock_session_window.view.set_pixbuf.assert_called_with(
        mock_thumbnail, zoom_to_fit=True
    )
    assert not sent_requests, "no get_page while import is in progress"


def test_display_image_not_suppressed_sends(mock_session_window: object) -> None:
    """Test a _display_image call sends get_page when not suppressed."""
    mock_session_window.slist.find_page_by_uuid.return_value = 0
    mock_session_window.slist.data = [["page_num", None, "page_id"]]
    mock_session_window._suppress_full_display = False

    sent_requests = []
    mock_session_window.slist.thread.send.side_effect = (
        lambda process, *args, **_kwargs: sent_requests.append((process, args))
    )

    mock_session_window._display_image("page_id")

    assert len(sent_requests) == 1
    assert sent_requests[0][0] == "get_page"


def test_import_files_session_opens_full_resolution(
    mocker: pytest.MockerFixture, tmp_path: pathlib.Path
) -> None:
    """File→Open of a saved session releases suppression and loads full-res."""
    mocker.patch("scantpaper.basedocument.DocThread")

    class ImportWindow(Gtk.Window, SessionMixins, FileMenuMixins):
        """Window combining the mixins used to drive a session import."""

    window = ImportWindow()
    window.view = mocker.Mock()
    window.t_canvas = mocker.Mock()
    window.a_canvas = mocker.Mock()
    window._text_editor = mocker.Mock()
    window._ann_editor = mocker.Mock()
    window._current_page = None
    window._windowc = None
    window.settings = {"selection": None, "TMPDIR": "/tmp"}
    window.post_process_progress = mocker.Mock()

    slist = Document(dir=tmp_path)
    window.slist = slist

    session_db = tmp_path / "session.sdb"
    session_db.write_text("saved session", encoding="utf-8")

    page = mocker.Mock()
    page.text_layer = "some text"
    page.annotations = None
    page.get_pixbuf.return_value = mocker.Mock()
    page.get_size.return_value = (100, 200)
    page.get_resolution.return_value = (100.0, 100.0, "mm")
    page_response = mocker.Mock(info=page)

    sent = []

    def fake_get_file_info(
        _path: object, _password: object = None, **kwargs: object
    ) -> None:
        cast("Callable[..., object]", kwargs["finished_callback"])(
            mocker.Mock(info={"format": "session file", "path": str(session_db)})
        )

    def fake_send(process: str, *_args: object, **kwargs: object) -> mocker.Mock:
        sent.append(process)
        if process == "open" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(mocker.Mock())
        elif process == "page_number_table" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(
                mocker.Mock(info=[[1, None, 101]])
            )
        elif process == "get_page" and "finished_callback" in kwargs:
            cast("Callable[..., object]", kwargs["finished_callback"])(page_response)
        return mocker.Mock()

    slist.thread.get_file_info = fake_get_file_info
    slist.thread.send = fake_send

    # Seed the sidebar row so on_table -> select(0) selects it, like the real UI.
    slist.get_model().append([1, None, 101])

    mocker.patch(
        "scantpaper.session_mixins.Bboxtree",
        return_value=mocker.Mock(valid=lambda: True),
    )

    window._import_files([str(session_db)])

    assert window._suppress_full_display is False
    assert window._current_page is page
    window._text_editor.create.assert_called_once()
    window._ann_editor.clear.assert_called_once()
    assert sent.count("get_page") == 1

    # Switching pages afterwards loads each page at full resolution.
    window._display_image(101)
    assert sent.count("get_page") == 2

    window.destroy()


def test_error_callback(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _error_callback."""
    mock_response = mocker.Mock()
    mock_response.request.args = [{"page": "uuid-123"}]
    mock_response.request.process = "process_name"
    mock_response.type.name = "ERROR"
    mock_response.status = "Failed"

    mock_session_window.slist.find_page_by_uuid.return_value = 0
    mock_session_window.slist.data = {0: ["page_obj"]}

    mock_session_window.post_process_progress = mocker.Mock()

    def immediate_idle_add(f: Callable[..., object], *args: object) -> bool:
        f(*args)
        return True

    mocker.patch("gi.repository.GLib.idle_add", side_effect=immediate_idle_add)

    mock_session_window._error_callback(mock_response)

    mock_session_window._show_message_dialog.assert_called()
    assert mock_session_window.post_process_progress.set_visible.call_args.args == (
        False,
    )

    # Test without page info
    mock_response.request.args = [{}]
    mock_session_window._error_callback(mock_response)


def test_ask_question(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _ask_question."""
    mocker.patch(
        "scantpaper.session_mixins.filter_message", return_value="filtered_text"
    )
    mocker.patch("scantpaper.session_mixins.response_stored", return_value=False)

    mocker.patch("scantpaper.session_mixins.Gtk.MessageDialog")
    mocker.patch(
        "scantpaper.session_mixins.run_dialog", return_value=Gtk.ResponseType.OK
    )

    # Standard call
    response = mock_session_window._ask_question(
        parent=None,
        type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.OK_CANCEL,
        text="Question?",
        default_response=Gtk.ResponseType.OK,
    )
    assert response == Gtk.ResponseType.OK

    # Test store-response and checkbox
    mock_checkbutton_cls = mocker.patch("scantpaper.session_mixins.Gtk.CheckButton")
    mock_checkbutton = mock_checkbutton_cls.new_with_label.return_value
    mock_checkbutton.get_active.return_value = True

    mock_session_window._ask_question(
        parent=None,
        type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.OK_CANCEL,
        text="Question?",
        **{"store-response": True, "stored-responses": [Gtk.ResponseType.OK]},
    )
    assert (
        mock_session_window.settings["message"]["filtered_text"]["response"]
        == Gtk.ResponseType.OK
    )

    # Test already stored response
    mocker.patch("scantpaper.session_mixins.response_stored", return_value=True)
    mock_session_window.settings["message"]["filtered_text"] = {
        "response": Gtk.ResponseType.CANCEL
    }

    response = mock_session_window._ask_question(text="Question?")
    assert response == Gtk.ResponseType.CANCEL


def test_ask_question_with_default_response(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _ask_question with default-response."""
    mocker.patch(
        "scantpaper.session_mixins.filter_message", return_value="filtered_text"
    )
    mocker.patch("scantpaper.session_mixins.response_stored", return_value=False)

    mock_dialog_cls = mocker.patch("scantpaper.session_mixins.Gtk.MessageDialog")
    mock_dialog = mock_dialog_cls.return_value
    mocker.patch(
        "scantpaper.session_mixins.run_dialog", return_value=Gtk.ResponseType.OK
    )

    kwargs = {
        "parent": None,
        "type": Gtk.MessageType.QUESTION,
        "buttons": Gtk.ButtonsType.OK_CANCEL,
        "text": "Question?",
        "default-response": Gtk.ResponseType.OK,
    }
    response = mock_session_window._ask_question(**kwargs)
    assert response == Gtk.ResponseType.OK
    mock_dialog.set_default_response.assert_called_with(Gtk.ResponseType.OK)


def test_tool_actions(mock_session_window: object) -> None:
    """Test tool action callbacks."""
    mock_session_window._on_zoom_100(None)
    mock_session_window._on_zoom_to_fit(None)
    mock_session_window._on_zoom_in(None)
    mock_session_window._on_zoom_out(None)
    mock_session_window._on_rotate_90(None)
    mock_session_window._on_rotate_180(None)
    mock_session_window._on_rotate_270(None)
    mock_session_window._on_save(None)
    mock_session_window._on_email(None)
    mock_session_window._on_print(None)
    mock_session_window._on_select_all(None)
    mock_session_window._on_select_odd(None)
    mock_session_window._on_select_even(None)
    mock_session_window._on_invert_selection(None)
    mock_session_window._on_crop(None)
    mock_session_window._on_cut(None)
    mock_session_window._on_copy(None)
    mock_session_window._on_paste(None)
    mock_session_window._on_delete(None)
    mock_session_window._on_clear_ocr(None)
    mock_session_window._on_properties(None)

    mock_session_window._on_quit(None, None)
    mock_session_window.get_application().quit.assert_called()


def test_add_text_view_layers(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _add_text_view_layers creates and wires the two editors."""
    captured = []

    class FakeEditor:
        def __init__(self, **kwargs: object) -> None:
            captured.append(kwargs)
            self.canvas = mocker.Mock()
            self.controls = mocker.Mock()

        def set_focus_zoom_handlers(
            self,
            get_focus_zoom: object,
            set_focus_zoom: object,
        ) -> None:
            self.get_focus_zoom = get_focus_zoom
            self.set_focus_zoom = set_focus_zoom

    mocker.patch("scantpaper.session_mixins.LayerEditor", FakeEditor)
    mock_session_window.view = mocker.Mock()
    mock_session_window.slist.thread = mocker.Mock()
    mock_session_window._current_page = mocker.Mock()
    mock_edit_hbox = mocker.Mock()
    mock_session_window.builder.get_object.return_value = mock_edit_hbox
    mock_session_window._pack_viewer_tools = mocker.Mock()

    mock_session_window._add_text_view_layers()

    assert len(captured) == 2
    assert mock_session_window.t_canvas is not None
    assert mock_session_window.a_canvas is not None
    mock_edit_hbox.append.assert_called()
    mock_session_window._pack_viewer_tools.assert_called()

    # Exercise the injected get_page closure and verify the shared thread.
    for kwargs in captured:
        assert kwargs["get_page"]() is mock_session_window._current_page
        assert kwargs["thread"] is mock_session_window.slist.thread


def test_add_text_view_layers_shares_the_focus_zoom(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Both editors share one clamped, persisted focus level."""
    editors: list[object] = []

    class FakeEditor:
        def __init__(self, **_kwargs: object) -> None:
            editors.append(self)
            self.canvas = mocker.Mock()
            self.controls = mocker.Mock()

        def set_focus_zoom_handlers(
            self,
            get_focus_zoom: object,
            set_focus_zoom: object,
        ) -> None:
            self.get_focus_zoom = get_focus_zoom
            self.set_focus_zoom = set_focus_zoom

    mocker.patch("scantpaper.session_mixins.LayerEditor", FakeEditor)
    mock_session_window.view = mocker.Mock()
    mock_session_window.slist.thread = mocker.Mock()
    mock_session_window.builder.get_object.return_value = mocker.Mock()
    mock_session_window.settings["focus zoom"] = 1.25

    mock_session_window._add_text_view_layers()

    assert len(editors) == 2
    text_editor, ann_editor = editors
    assert text_editor.get_focus_zoom() == 1.25
    assert ann_editor.get_focus_zoom() == 1.25

    text_editor.set_focus_zoom(0.6)

    assert mock_session_window.settings["focus zoom"] == 0.6
    text_editor.controls.set_focus_zoom.assert_called_with(0.6)
    ann_editor.controls.set_focus_zoom.assert_called_with(0.6)

    text_editor.set_focus_zoom(5.0)
    assert mock_session_window.settings["focus zoom"] == 2.0, "the top is clamped"

    text_editor.set_focus_zoom(0.01)
    assert mock_session_window.settings["focus zoom"] == 0.5, "the floor is clamped"


def test_add_text_view_layers_ignores_an_invalid_focus_zoom(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A corrupt stored level falls back to the default on read."""
    editors: list[object] = []

    class FakeEditor:
        def __init__(self, **_kwargs: object) -> None:
            editors.append(self)
            self.canvas = mocker.Mock()
            self.controls = mocker.Mock()

        def set_focus_zoom_handlers(
            self,
            get_focus_zoom: object,
            set_focus_zoom: object,
        ) -> None:
            self.get_focus_zoom = get_focus_zoom
            self.set_focus_zoom = set_focus_zoom

    mocker.patch("scantpaper.session_mixins.LayerEditor", FakeEditor)
    mock_session_window.view = mocker.Mock()
    mock_session_window.slist.thread = mocker.Mock()
    mock_session_window.builder.get_object.return_value = mocker.Mock()
    mock_session_window.settings["focus zoom"] = "garbage"

    mock_session_window._add_text_view_layers()

    assert editors[0].get_focus_zoom() == DEFAULT_FOCUS_ZOOM


def test_add_text_view_layers_binds_tool_mode(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Both canvases follow the active viewer tool."""
    mocker.patch("gi.repository.Gdk.Display.get_default")

    class FakeEditor:
        def __init__(self, **_kwargs: object) -> None:
            self.canvas = Canvas()
            self.controls = mocker.Mock()

        def set_focus_zoom_handlers(
            self,
            get_focus_zoom: object,
            set_focus_zoom: object,
        ) -> None:
            self.get_focus_zoom = get_focus_zoom
            self.set_focus_zoom = set_focus_zoom

    mocker.patch("scantpaper.session_mixins.LayerEditor", FakeEditor)
    mock_session_window.view = ImageView()
    mock_session_window.slist.thread = mocker.Mock()
    mock_session_window.builder.get_object.return_value = mocker.Mock()
    mock_session_window._pack_viewer_tools = mocker.Mock()

    mock_session_window._add_text_view_layers()

    assert mock_session_window.t_canvas.tool_mode == SELECTORDRAGGER_TOOL
    assert mock_session_window.a_canvas.tool_mode == SELECTORDRAGGER_TOOL

    mock_session_window.view.set_tool(Dragger(mock_session_window.view))

    assert mock_session_window.t_canvas.tool_mode == DRAGGER_TOOL
    assert mock_session_window.a_canvas.tool_mode == DRAGGER_TOOL


def test_edit_mode_callback(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _edit_mode_callback delegates the active layer to the window."""
    mock_action = mocker.Mock()
    mock_param = mocker.Mock()
    mock_param.get_string.return_value = "annotation"
    mock_session_window._set_active_layer = mocker.Mock()

    mock_session_window._edit_mode_callback(mock_action, mock_param)

    mock_action.set_state.assert_called_once_with(mock_param)
    mock_session_window._set_active_layer.assert_called_once_with("annotation")


class MockApp(SessionMixins):
    """mock application class for testing SessionMixins methods."""

    def __init__(self) -> None:
        """Initialise MockApp."""
        self.slist = MagicMock()
        # Mock slist.data as a list of lists [page_number, pixbuf, page_id]
        self.slist.data = [[1, None, 1]]

        # find_page_by_uuid returns index if found, else None
        def find_side_effect(_page_id: object) -> None:
            return None

        self.slist.find_page_by_uuid.side_effect = find_side_effect

        # Mock other required attributes
        self.post_process_progress = MagicMock()
        self._show_message_dialog = MagicMock()


def test_error_callback_with_corrupted_args(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that _error_callback does not crash on corrupted request args.

    E.g. page UUID replaced by an object, or key missing. It should log
    correctly.
    """
    app = MockApp()

    # 1. Simulate corrupted args where 'page' is an object instead of a UUID
    mock_request = MagicMock(spec=Request)
    mock_request.process = "user_defined"
    mock_request.args = [{"page": object()}]  # Corrupted: object instead of UUID

    response = Response(
        type=ResponseType.ERROR,
        request=mock_request,
        info=None,
        status="Some Error",
        num_completed_jobs=1,
        total_jobs=1,
        pending=False,
    )

    with caplog.at_level(logging.ERROR):
        app._error_callback(response)

    assert (
        "Error running 'error' callback for 'user_defined' process: Some Error"
        in caplog.text
    )


def test_error_callback_with_missing_page_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that _error_callback does not crash when the 'page' key is missing.

    It should log correctly.
    """
    app = MockApp()

    mock_request = MagicMock(spec=Request)
    mock_request.process = "analyse"
    mock_request.args = [{}]  # Missing 'page' key

    response = Response(
        type=ResponseType.ERROR,
        request=mock_request,
        info=None,
        status="Analyse Error",
        num_completed_jobs=1,
        total_jobs=1,
        pending=False,
    )

    with caplog.at_level(logging.ERROR):
        app._error_callback(response)

    assert (
        "Error running 'error' callback for 'analyse' process: Analyse Error"
        in caplog.text
    )


def test_error_callback_with_trace(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """Test _error_callback with a stack trace."""
    mock_response = mocker.Mock()
    mock_response.request.args = [{}]
    mock_response.request.process = "process_name"
    mock_response.type.name = "ERROR"
    mock_response.status = "Failed"

    # Mock inspect.trace()
    mock_info = mocker.Mock()
    mock_info.filename = "scantpaper/session_mixins.py"
    mock_info.lineno = 123
    mocker.patch("scantpaper.session_mixins.inspect.trace", return_value=[mock_info])

    mock_logger = mocker.patch("scantpaper.session_mixins.logger")

    # Mock idle_add to run the callback immediately
    def immediate_idle_add(f: Callable[..., object], *args: object) -> bool:
        f(*args)
        return True

    mocker.patch("gi.repository.GLib.idle_add", side_effect=immediate_idle_add)

    mock_session_window._error_callback(mock_response)

    # Check if logger.error was called with the filename and line number
    mock_logger.error.assert_any_call(
        "Filename: '%s' line: %s", "scantpaper/session_mixins.py", 123
    )


def test_on_page_loaded_reapplies_selection(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """A selection is re-applied against the full-resolution page on load."""
    mock_session_window._windowc = None
    sel = Gdk.Rectangle()
    sel.x, sel.y, sel.width, sel.height = 600, 800, 700, 900
    mock_session_window.settings["selection"] = sel

    page = mocker.Mock()
    page.get_pixbuf.return_value = mocker.Mock()
    page.get_resolution.return_value = (200, 200, "PixelsPerInch")
    page.get_size.return_value = (1500, 2000)
    page.text_layer = None
    page.annotations = None
    response = mocker.Mock()
    response.info = page

    mock_session_window._on_page_loaded(response)

    mock_session_window.view.set_selection.assert_called_once()
    reapplied = mock_session_window.view.set_selection.call_args[0][0]
    assert reapplied is sel
    assert reapplied.width > 0, "re-applied selection is not degenerate"
    assert reapplied.height > 0, "re-applied selection is not degenerate"
    assert mock_session_window.settings["selection"] is sel, (
        "settings selection is not overwritten"
    )
    mock_session_window._text_editor.clear.assert_called_once()
    mock_session_window._ann_editor.clear.assert_called_once()


def test_on_page_loaded_does_not_reapply_when_no_selection(
    mocker: pytest.MockerFixture, mock_session_window: object
) -> None:
    """No selection is re-applied when none is set."""
    mock_session_window._windowc = None
    mock_session_window.settings["selection"] = None

    page = mocker.Mock()
    page.get_pixbuf.return_value = mocker.Mock()
    page.get_resolution.return_value = (200, 200, "PixelsPerInch")
    page.get_size.return_value = (1500, 2000)
    page.text_layer = None
    page.annotations = None
    response = mocker.Mock()
    response.info = page

    mock_session_window._on_page_loaded(response)

    mock_session_window.view.set_selection.assert_not_called()


@pytest.mark.parametrize(
    ("layer_state", "ann_state"),
    [
        pytest.param(None, None, id="no-layer"),
        pytest.param("[]", "[]", id="empty-sentinel"),
        pytest.param(
            '[{"type":"page","bbox":[0,0,1500,2000],"depth":0}]',
            '[{"type":"page","bbox":[0,0,1500,2000],"depth":0}]',
            id="content",
        ),
    ],
)
def test_on_page_loaded_seeds_extent_on_both_editors(
    mocker: pytest.MockerFixture,
    mock_session_window: object,
    layer_state: str | None,
    ann_state: str | None,
) -> None:
    """Both editors learn the page extent whatever the layer state.

    Without this, a page whose layer is empty never learns its extent and
    the layer panes refuse selection drags until OCR has produced content.
    """
    mock_session_window._windowc = None
    mock_session_window.settings["selection"] = None

    page = mocker.Mock()
    page.get_pixbuf.return_value = mocker.Mock()
    page.get_resolution.return_value = (200, 200, "PixelsPerInch")
    page.get_size.return_value = (1500, 2000)
    page.text_layer = layer_state
    page.annotations = ann_state
    response = mocker.Mock()
    response.info = page

    mock_session_window._on_page_loaded(response)

    offset = mock_session_window.view.get_offset.return_value
    mock_session_window._text_editor.set_extent.assert_called_once_with(
        1500, 2000, offset
    )
    mock_session_window._ann_editor.set_extent.assert_called_once_with(
        1500, 2000, offset
    )

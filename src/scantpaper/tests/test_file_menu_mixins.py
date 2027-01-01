"""test file_menu_mixins."""

from __future__ import annotations

import datetime as dt
import pathlib
import sqlite3
import unittest.mock
from typing import TYPE_CHECKING, cast

import gi
import pytest
from typing_extensions import override

from scantpaper.dropdown import DropDown
from scantpaper.file_menu_mixins import (
    FileMenuMixins,
    add_filter,
    file_exists,
    launch_default_for_file,
)
from scantpaper.window_contract import WindowContract

if TYPE_CHECKING:
    from collections.abc import Callable
    from unittest.mock import MagicMock

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo


pytestmark = pytest.mark.integration


class MockSlist:
    """A mock class simulating a simple list for testing purposes."""

    def __init__(self) -> None:
        """Initialize mock slist."""
        self.data = [[0, 0, "uuid1"], [0, 0, "uuid2"], [0, 0, "uuid3"]]
        self.row_changed_signal = "row-changed"
        self.selection_changed_signal = "selection-changed"
        self.thread = unittest.mock.Mock()

    def handler_block(self, signal: object) -> None:
        """Block the handler for the specified signal (currently a placeholder)."""

    def handler_unblock(self, signal: object) -> None:
        """Unblock the handler for the specified signal (currently a placeholder)."""

    def unselect_all(self) -> None:
        """Deselects all currently selected items."""

    def delete_all_pages(self, **kwargs: object) -> None:
        """Mock delete_all_pages."""

    def import_files(self, **kwargs: object) -> None:
        """Mock import_files."""

    def open_session(self, *args: object, **kwargs: object) -> None:
        """Mock open_session."""

    def save_pdf(self, **kwargs: object) -> None:
        """Mock save_pdf."""

    def save_djvu(self, **kwargs: object) -> None:
        """Mock save_djvu."""

    def save_tiff(self, **kwargs: object) -> None:
        """Mock save_tiff."""

    def save_text(self, **kwargs: object) -> None:
        """Mock save_text."""

    def save_hocr(self, **kwargs: object) -> None:
        """Mock save_hocr."""

    def save_image(self, **kwargs: object) -> None:
        """Mock save_image."""

    def save_session(self, filename: object, version: object) -> None:
        """Mock save_session."""

    def get_page_text_layers(self, *_args: object, **_kwargs: object) -> None:
        """Mock get_page_text_layers."""


class MockView:
    """A mock view class."""

    def set_pixbuf(self, pixbuf: object) -> None:
        """Set the pixbuf for the view."""


class MockCanvas:
    """A mock canvas class."""

    def clear_text(self) -> None:
        """Clear the text on the canvas."""


class MockWindows:
    """A mock scan window class."""

    def reset_start_page(self) -> None:
        """Reset the start page to its default value."""

    def get_width(self) -> int:
        """Return the width of the window."""
        return 100

    def get_height(self) -> int:
        """Return the height of the window."""
        return 100

    def __bool__(self) -> bool:
        """Mock boolean."""
        return True

    @property
    def thread(self) -> unittest.mock.Mock:
        """Mock thread property."""
        return unittest.mock.Mock()


class MockApp(unittest.mock.Mock, FileMenuMixins, WindowContract):
    """A mock application class."""

    def __init__(self, **kwargs: object) -> None:
        """Initialise MockWindows."""
        super().__init__(**kwargs)
        self.slist = MockSlist()
        self.settings = cast("dict[str, object]", {"cwd": "/tmp"})
        self.view = MockView()
        self.t_canvas = MockCanvas()
        self.a_canvas = MockCanvas()
        self._windows = MockWindows()
        self.session = unittest.mock.Mock()
        self.post_process_progress = unittest.mock.Mock()
        self._dependencies = {}
        self.print_settings = None
        self._configfile = "/tmp/scantpaperrc"
        self._lockfd = 9
        self._hpaned = unittest.mock.Mock()
        self._hpaned.get_position.return_value = 100
        self._hpanei = unittest.mock.Mock()
        self._hpanei.get_position.return_value = 250
        self._vpanei = unittest.mock.Mock()
        self._vpanei.get_position.return_value = 400
        self._current_page = 1
        self._ask_question = unittest.mock.Mock()
        self._import_files = unittest.mock.Mock()
        self._error_callback = unittest.mock.Mock()
        self._windowi = None
        self._windowe = None

    @override
    def get_width(self) -> int:
        """Mock get_width."""
        return 800

    @override
    def get_height(self) -> int:
        """Mock get_height."""
        return 600

    @override
    def _show_message_dialog(self, **kwargs: object) -> None:
        """Mock _show_message_dialog."""


class TestStandaloneFunctions(unittest.TestCase):
    """Test standalone functions in file_menu_mixins."""

    @unittest.mock.patch("scantpaper.helpers.Gtk")
    def test_add_filter(self, mock_gtk: MagicMock) -> None:
        """add_filter adds correct filters and patterns."""
        mock_file_chooser = unittest.mock.Mock()
        mock_filter = unittest.mock.Mock()
        mock_gtk.FileFilter.return_value = mock_filter

        add_filter(mock_file_chooser, "Image files", ["jpg", "png"])

        mock_file_chooser.add_filter.assert_has_calls(
            [
                unittest.mock.call(mock_filter),
                unittest.mock.call(mock_filter),
            ]
        )
        mock_filter.add_pattern.assert_has_calls(
            [
                unittest.mock.call("*.[Jj][Pp][Gg]"),
                unittest.mock.call("*.[Pp][Nn][Gg]"),
                unittest.mock.call("*"),
            ]
        )
        mock_filter.set_name.assert_has_calls(
            [
                unittest.mock.call("Image files (*.jpg, *.png)"),
                unittest.mock.call("All files"),
            ]
        )

    @unittest.mock.patch.object(pathlib.Path, "is_file")
    @unittest.mock.patch("scantpaper.file_menu_mixins.GLib")
    def test_file_exists_true(
        self, mock_glib: MagicMock, mock_isfile: MagicMock
    ) -> None:
        """file_exists returns True if file exists."""
        mock_isfile.return_value = True
        chooser = unittest.mock.Mock()

        assert file_exists(chooser, "test.txt")
        chosen = chooser.set_file.call_args.args[0]
        assert chosen.get_basename() == "test.txt"
        mock_glib.idle_add.assert_called()

    @unittest.mock.patch.object(pathlib.Path, "is_file")
    def test_file_exists_false(self, mock_isfile: MagicMock) -> None:
        """file_exists returns False if file does not exist."""
        mock_isfile.return_value = False
        chooser = unittest.mock.Mock()

        assert not file_exists(chooser, "test.txt")
        chooser.set_file.assert_not_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gio")
    def test_launch_default_for_file_success(self, mock_gio: MagicMock) -> None:
        """Test successful launch."""
        mock_context = unittest.mock.Mock()
        mock_gio.AppLaunchContext.return_value = mock_context

        launch_default_for_file("test.pdf")

        mock_gio.AppInfo.launch_default_for_uri.assert_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gio")
    @unittest.mock.patch("scantpaper.file_menu_mixins.logger")
    def test_launch_default_for_file_error(
        self, mock_logger: MagicMock, mock_gio: MagicMock
    ) -> None:
        """Test launch with error."""
        mock_gio.AppInfo.launch_default_for_uri.side_effect = GLib.Error("error")

        launch_default_for_file("test.pdf")

        mock_logger.exception.assert_called()


class TestFileMenuMixins:
    """Test FileMenuMixins class and its methods."""

    @pytest.fixture(autouse=True)
    def app(self, tmp_path: pathlib.Path) -> MockApp:
        """Set up a mock application for testing."""
        app = MockApp()
        app.settings = cast(
            "dict[str, object]",
            {
                "cwd": "/tmp",
                "close_dialog_on_save": False,
                "post_save_hook": False,
                "pdf compression": "jpeg",
                "bilevel compression": "g4",
                "downsample": True,
                "downsample dpi": 150,
                "quality": 80,
                "set_timestamp": True,
                "convert whitespace to underscores": True,
                "current_psh": "tool",
                "tiff compression": "jpeg",
                "default filename": "default",
                "author": "author",
                "title": "title",
                "subject": "subject",
                "keywords": "keywords",
                "view files toggle": True,
                "ps_backend": "pdf2ps",
                "Page range": "all",
                "use_time": True,
                "datetime offset": dt.timedelta(0),
                "title-suggestions": [],
                "author-suggestions": [],
                "subject-suggestions": [],
                "keywords-suggestions": [],
                "image type": "pdf",
                "user_defined_tools": ["tool"],
                "ocr language": None,
                "clear-metadata-on-new-document": False,
            },
        )
        app._dependencies = cast(
            "dict[str, str | bool | None]",
            {
                "pdfunite": True,
                "djvu": True,
                "libtiff": True,
                "pdf2ps": True,
                "pdftops": True,
                "qpdf": True,
            },
        )
        app.session = unittest.mock.Mock()
        app.session.name = str(tmp_path)
        return app

    def test_new(self, app: MockApp) -> None:
        """new_() resets state and dispatches deletion via the thread."""
        app.slist.data = [1, 2, 3]
        app.view.set_pixbuf = unittest.mock.Mock()
        app.t_canvas.clear_text = unittest.mock.Mock()
        app.a_canvas.clear_text = unittest.mock.Mock()
        app._current_page = 1
        app._pages_saved = unittest.mock.Mock(return_value=True)
        app.slist.delete_all_pages = unittest.mock.Mock()

        app.new_(None, None)

        app._pages_saved.assert_called_once()
        app.slist.delete_all_pages.assert_called_once()
        # the page list is cleared by the thread response callback, not here
        assert app.slist.data == [1, 2, 3]
        app.view.set_pixbuf.assert_called_with(None)
        app.t_canvas.clear_text.assert_called_once()
        app.a_canvas.clear_text.assert_called_once()
        assert app._current_page is None

    def test_new_before_scan_dialog(self, app: MockApp) -> None:
        """Verify fix for #28 File/New straight after start causes Traceback."""
        app._windows = None
        app.slist.data = [1, 2, 3]
        app.slist.delete_all_pages = unittest.mock.Mock()
        app.new_(None, None)
        app.slist.delete_all_pages.assert_called_once()

    def test_new_cancel(self, app: MockApp) -> None:
        """Test new_() does not clear data if pages not saved."""
        app.slist.data = [1, 2, 3]
        app._pages_saved = unittest.mock.Mock(return_value=False)
        app.slist.delete_all_pages = unittest.mock.Mock()

        app.new_(None, None)

        app._pages_saved.assert_called_once()
        app.slist.delete_all_pages.assert_not_called()
        assert app.slist.data == [1, 2, 3]

    def test_new_empty_document(self, app: MockApp) -> None:
        """Test new_() on an empty document sends no request."""
        app.slist.data = []
        app.view.set_pixbuf = unittest.mock.Mock()
        app._pages_saved = unittest.mock.Mock(return_value=True)
        app.slist.delete_all_pages = unittest.mock.Mock()

        app.new_(None, None)

        app._pages_saved.assert_called_once()
        app.slist.delete_all_pages.assert_not_called()

    def test_new_enabled_clears_metadata_on_completion(self, app: MockApp) -> None:
        """New clears defaults when deletion empties the document."""
        app.settings["clear-metadata-on-new-document"] = True
        app.settings.update(
            {
                "title": "Old title",
                "author": "Old author",
                "subject": "Old subject",
                "keywords": "old, keywords",
                "datetime offset": dt.timedelta(days=2),
            }
        )
        app._windowi = unittest.mock.MagicMock()
        app._windowe = unittest.mock.MagicMock()
        app.slist.data = [1, 2, 3]
        app._pages_saved = unittest.mock.Mock(return_value=True)
        app.slist.delete_all_pages = unittest.mock.Mock()

        app.new_(None, None)
        assert app.settings["title"] == "Old title", "clears after completion only"
        callback = app.slist.delete_all_pages.call_args.kwargs["finished_callback"]
        app.slist.data = []
        callback()

        for name in ("title", "author", "subject", "keywords"):
            assert app.settings[name] is None
        assert app.settings["datetime offset"] == dt.timedelta(0)
        assert app.settings["title-suggestions"] == []
        app._windowi.clear_metadata.assert_called_once_with()
        app._windowe.clear_metadata.assert_called_once_with()

    def test_new_enabled_does_not_clear_when_pages_remain(self, app: MockApp) -> None:
        """A failed or partial deletion leaves metadata alone."""
        app.settings["clear-metadata-on-new-document"] = True
        app.settings["title"] = "Old title"
        app.slist.data = [1, 2, 3]
        app._pages_saved = unittest.mock.Mock(return_value=True)
        app.slist.delete_all_pages = unittest.mock.Mock()

        app.new_(None, None)
        app.slist.delete_all_pages.call_args.kwargs["finished_callback"]()

        assert app.settings["title"] == "Old title"

    def test_new_enabled_on_empty_document_clears_metadata(self, app: MockApp) -> None:
        """Explicit New on an empty document still clears metadata."""
        app.settings["clear-metadata-on-new-document"] = True
        app.settings["title"] = "Old title"
        app.slist.data = []
        app._pages_saved = unittest.mock.Mock(return_value=True)
        app.slist.delete_all_pages = unittest.mock.Mock()

        app.new_(None, None)

        assert app.settings["title"] is None
        app.slist.delete_all_pages.assert_not_called()

    def test_new_cancel_or_disabled_leaves_metadata(self, app: MockApp) -> None:
        """Cancelling the prompt or leaving the preference off preserves data."""
        app.settings["clear-metadata-on-new-document"] = True
        app.settings["title"] = "Old title"
        app.slist.data = [1, 2, 3]
        app._pages_saved = unittest.mock.Mock(return_value=False)
        app.slist.delete_all_pages = unittest.mock.Mock()
        app.new_(None, None)
        assert app.settings["title"] == "Old title"

        app.settings["clear-metadata-on-new-document"] = False
        app._pages_saved = unittest.mock.Mock(return_value=True)
        app.new_(None, None)
        callback = app.slist.delete_all_pages.call_args.kwargs["finished_callback"]
        app.slist.data = []
        callback()
        assert app.settings["title"] == "Old title"

    def test_quit_app(self, app: MockApp) -> None:
        """Test quit_app() calls application quit method."""
        app._can_quit = unittest.mock.Mock(return_value=True)
        app_mock = unittest.mock.Mock()
        app.get_application = unittest.mock.Mock(return_value=app_mock)

        app.quit_app(None, None)
        app_mock.quit.assert_called_once()

    def test_can_quit_pages_not_saved(self, app: MockApp) -> None:
        """Test _can_quit returns False if pages not saved."""
        app._pages_saved = unittest.mock.Mock(return_value=False)
        assert not app._can_quit()

    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.fcntl")
    @unittest.mock.patch("scantpaper.file_menu_mixins.config")
    def test_can_quit(
        self,
        mock_config: MagicMock,
        mock_fcntl: MagicMock,
        mock_os: MagicMock,
        mocker: pytest.MockerFixture,
        app: MockApp,
    ) -> None:
        """Test _can_quit performs cleanup and saves settings."""
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = [
            pathlib.Path("file1"),
            pathlib.Path("file2"),
        ]
        mock_unlink = mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mock_rmdir = mocker.patch.object(pathlib.Path, "rmdir", autospec=True)

        assert app._can_quit()

        assert app.settings["window_width"] == 800
        assert app.settings["window_height"] == 600
        assert app.settings["scan_window_width"] == 100
        assert app.settings["scan_window_height"] == 100
        assert "window_x" not in app.settings, "GTK4 cannot position windows"
        mock_os.chdir.assert_called_with(app.settings["cwd"])
        mock_unlink.assert_called()
        mock_rmdir.assert_called_once()
        mock_config.write_config.assert_called_with(app._configfile, app.settings)
        mock_fcntl.lockf.assert_called_with(app._lockfd, mock_fcntl.LOCK_UN)

    def test_can_quit_uses_recorded_scan_dialog_size(
        self, mocker: pytest.MockerFixture, app: MockApp
    ) -> None:
        """_can_quit persists the size the scan dialog recorded on hide."""
        mocker.patch("scantpaper.file_menu_mixins.os")
        mocker.patch("scantpaper.file_menu_mixins.fcntl")
        mocker.patch("scantpaper.file_menu_mixins.config")
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = []
        mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mocker.patch.object(pathlib.Path, "rmdir", autospec=True)
        app._windows._last_window_size = (200, 150)

        assert app._can_quit()

        assert app.settings["scan_window_width"] == 200
        assert app.settings["scan_window_height"] == 150

    def test_can_quit_keeps_size_when_scan_dialog_read_is_zero(
        self, mocker: pytest.MockerFixture, app: MockApp
    ) -> None:
        """A zero size (snapshot or live, e.g. never-shown dialog) is not saved."""
        mocker.patch("scantpaper.file_menu_mixins.os")
        mocker.patch("scantpaper.file_menu_mixins.fcntl")
        mocker.patch("scantpaper.file_menu_mixins.config")
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = []
        mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mocker.patch.object(pathlib.Path, "rmdir", autospec=True)
        mocker.patch.object(app._windows, "get_width", return_value=0)
        mocker.patch.object(app._windows, "get_height", return_value=0)
        app._windows._last_window_size = (0, 0)
        app.settings["scan_window_width"] = 500
        app.settings["scan_window_height"] = 400

        assert app._can_quit()

        assert app.settings["scan_window_width"] == 500
        assert app.settings["scan_window_height"] == 400

    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.fcntl")
    @unittest.mock.patch("scantpaper.file_menu_mixins.config")
    def test_can_quit_skips_write_on_unacknowledged_rescued_load(
        self,
        mock_config: MagicMock,
        mock_fcntl: MagicMock,
        mock_os: MagicMock,
        mocker: pytest.MockerFixture,
        app: MockApp,
    ) -> None:
        """A rescued load that has not been acknowledged is never written over."""
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = []
        mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mocker.patch.object(pathlib.Path, "rmdir", autospec=True)
        app._config_load_warnings = ["settings were rescued"]
        app._config_warnings_acknowledged = False

        assert app._can_quit()

        mock_config.write_config.assert_not_called()
        mock_os.chdir.assert_called_with(app.settings["cwd"])
        mock_fcntl.lockf.assert_called_with(app._lockfd, mock_fcntl.LOCK_UN)

    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.fcntl")
    @unittest.mock.patch("scantpaper.file_menu_mixins.config")
    def test_can_quit_writes_once_warnings_acknowledged(
        self,
        mock_config: MagicMock,
        mock_fcntl: MagicMock,
        mock_os: MagicMock,
        mocker: pytest.MockerFixture,
        app: MockApp,
    ) -> None:
        """Once the user has seen the load warnings, the write proceeds."""
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = []
        mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mocker.patch.object(pathlib.Path, "rmdir", autospec=True)
        app._config_load_warnings = ["settings were rescued"]
        app._config_warnings_acknowledged = True

        assert app._can_quit()

        mock_config.write_config.assert_called_with(app._configfile, app.settings)
        mock_os.chdir.assert_called_with(app.settings["cwd"])
        mock_fcntl.lockf.assert_called_with(app._lockfd, mock_fcntl.LOCK_UN)

    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.fcntl")
    @unittest.mock.patch("scantpaper.file_menu_mixins.config")
    def test_can_quit_persists_horizontal_split_position(
        self,
        mock_config: MagicMock,
        mock_fcntl: MagicMock,
        mock_os: MagicMock,
        mocker: pytest.MockerFixture,
        app: MockApp,
    ) -> None:
        """_can_quit saves the active horizontal split position."""
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = []
        mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mocker.patch.object(pathlib.Path, "rmdir", autospec=True)
        app.settings["viewer_tools"] = "horizontal"

        assert app._can_quit()

        assert app.settings["split panel h"] == 250
        assert (
            "split panel v" not in app.settings or app.settings["split panel v"] is None
        )
        mock_config.write_config.assert_called_with(app._configfile, app.settings)
        mock_os.chdir.assert_called_with(app.settings["cwd"])
        mock_fcntl.lockf.assert_called_with(app._lockfd, mock_fcntl.LOCK_UN)

    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.fcntl")
    @unittest.mock.patch("scantpaper.file_menu_mixins.config")
    def test_can_quit_persists_vertical_split_position(
        self,
        mock_config: MagicMock,
        mock_fcntl: MagicMock,
        mock_os: MagicMock,
        mocker: pytest.MockerFixture,
        app: MockApp,
    ) -> None:
        """_can_quit saves the active vertical split position."""
        app._pages_saved = unittest.mock.Mock(return_value=True)
        mocker.patch.object(pathlib.Path, "glob", autospec=True).return_value = []
        mocker.patch.object(pathlib.Path, "unlink", autospec=True)
        mocker.patch.object(pathlib.Path, "rmdir", autospec=True)
        app.settings["viewer_tools"] = "vertical"

        assert app._can_quit()

        assert app.settings["split panel v"] == 400
        mock_config.write_config.assert_called_with(app._configfile, app.settings)
        mock_os.chdir.assert_called_with(app.settings["cwd"])
        mock_fcntl.lockf.assert_called_with(app._lockfd, mock_fcntl.LOCK_UN)

    def test_pages_saved_true(self, app: MockApp) -> None:
        """Test _pages_saved returns True if pages are saved."""
        app.slist.thread.pages_saved.return_value = True
        assert app._pages_saved("message")

    def test_pages_saved_false_ok(self, app: MockApp) -> None:
        """Test _pages_saved returns True if user confirms save."""
        app.slist.thread.pages_saved.return_value = False
        app._ask_question.return_value = Gtk.ResponseType.OK
        assert app._pages_saved("message")
        app._ask_question.assert_called_once()

    def test_pages_saved_false_cancel(self, app: MockApp) -> None:
        """Test _pages_saved returns False if user cancels save."""
        app.slist.thread.pages_saved.return_value = False
        app._ask_question.return_value = Gtk.ResponseType.CANCEL
        assert not app._pages_saved("message")
        app._ask_question.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    def test_open_dialog_ok(
        self, mock_os: MagicMock, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test open_dialog imports files on OK response."""
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_files.return_value = [
            Gio.File.new_for_path("/path/to/file1.jpg"),
            Gio.File.new_for_path("/path/to/file2.png"),
        ]
        mock_gtk.FileChooserDialog.return_value = mock_dialog
        app._import_files = unittest.mock.Mock()

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app.open_dialog(None, None)

        mock_gtk.FileChooserDialog.assert_called_once()
        mock_dialog.get_files.assert_called_once()
        mock_dialog.destroy.assert_called_once()
        assert app.settings["cwd"] == "/path/to"
        app._import_files.assert_called_with(
            ["/path/to/file1.jpg", "/path/to/file2.png"]
        )
        assert mock_os.chdir.call_count >= 3

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_open_dialog_cancel(self, mock_gtk: MagicMock, app: MockApp) -> None:
        """Test open_dialog does not import files on cancel."""
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog
        app._import_files = unittest.mock.Mock()

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.CANCEL,
        ):
            app.open_dialog(None, None)

        mock_gtk.FileChooserDialog.assert_called_once()
        mock_dialog.destroy.assert_called_once()
        app._import_files.assert_not_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_select_pagerange_callback_ok(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _select_pagerange_callback returns correct range on OK."""
        mock_dialog = unittest.mock.Mock()
        mock_spinbuttonf = unittest.mock.Mock()
        mock_spinbuttonf.get_value.return_value = 1
        mock_spinbuttonl = unittest.mock.Mock()
        mock_spinbuttonl.get_value.return_value = 10
        mock_gtk.SpinButton.new_with_range.side_effect = [
            mock_spinbuttonf,
            mock_spinbuttonl,
        ]
        vbox = unittest.mock.Mock()
        mock_dialog.get_content_area.return_value = vbox

        with (
            unittest.mock.patch(
                "scantpaper.file_menu_mixins.Dialog", return_value=mock_dialog
            ),
            unittest.mock.patch(
                "scantpaper.file_menu_mixins.run_dialog",
                return_value=mock_gtk.ResponseType.OK,
            ),
            unittest.mock.patch(
                "scantpaper.file_menu_mixins.pad_content_area"
            ) as mock_pad,
        ):
            first, last = app._select_pagerange_callback({"pages": 10})

        assert first == 1
        assert last == 10
        mock_pad.assert_called_once_with(vbox)
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_select_pagerange_callback_cancel(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _select_pagerange_callback returns None on cancel."""
        mock_dialog = unittest.mock.Mock()

        with (
            unittest.mock.patch(
                "scantpaper.file_menu_mixins.Dialog", return_value=mock_dialog
            ),
            unittest.mock.patch(
                "scantpaper.file_menu_mixins.run_dialog",
                return_value=mock_gtk.ResponseType.CANCEL,
            ),
        ):
            first, last = app._select_pagerange_callback({"pages": 10})

        assert first is None
        assert last is None
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_import_files_password_callback_ok(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _import_files_password_callback returns password on OK."""
        mock_dialog = unittest.mock.Mock()
        mock_entry = unittest.mock.Mock()
        mock_entry.get_text.return_value = "password"
        mock_gtk.MessageDialog.return_value = mock_dialog
        vbox = unittest.mock.Mock()
        mock_dialog.get_content_area.return_value = vbox
        mock_gtk.Entry.return_value = mock_entry

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            password = app._import_files_password_callback("file.pdf")

        assert password == "password"
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_import_files_password_callback_cancel(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _import_files_password_callback returns None on cancel."""
        mock_dialog = unittest.mock.Mock()
        mock_entry = unittest.mock.Mock()
        mock_entry.get_text.return_value = "password"
        mock_gtk.MessageDialog.return_value = mock_dialog
        vbox = unittest.mock.Mock()
        mock_dialog.get_content_area.return_value = vbox
        mock_gtk.Entry.return_value = mock_entry

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.CANCEL,
        ):
            password = app._import_files_password_callback("file.pdf")

        assert password is None
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_import_files_password_callback_empty(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _import_files_password_callback returns None if empty."""
        mock_dialog = unittest.mock.Mock()
        mock_entry = unittest.mock.Mock()
        mock_entry.get_text.return_value = ""
        mock_gtk.MessageDialog.return_value = mock_dialog
        vbox = unittest.mock.Mock()
        mock_dialog.get_content_area.return_value = vbox
        mock_gtk.Entry.return_value = mock_entry

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            password = app._import_files_password_callback("file.pdf")

        assert password is None
        mock_dialog.destroy.assert_called_once()

    def test_import_files_finished_callback(self, app: MockApp) -> None:
        """Test _import_files_finished_callback calls finish."""
        app.slist.get_selected_indices = unittest.mock.Mock(return_value=[])
        app._import_files_finished_callback("response")
        app.post_process_progress.finish.assert_called_with("response")
        assert app._suppress_full_display is False

    def test_import_files_finished_callback_displays_last_page(
        self, app: MockApp
    ) -> None:
        """Test _import_files_finished_callback displays the last imported page."""
        app.slist.get_selected_indices = unittest.mock.Mock(return_value=[1])
        app._display_image = unittest.mock.Mock()
        app._import_files_finished_callback("response")
        app._display_image.assert_called_once_with(app.slist.data[1][2])
        assert app._suppress_full_display is False

    def test_import_files_sets_suppress_flag(self, app: MockApp) -> None:
        """Test _import_files suppresses full-res loading during the import."""
        app.slist.import_files = unittest.mock.Mock()
        app._select_pagerange_callback = unittest.mock.Mock(return_value=(1, 5))
        FileMenuMixins._import_files(app, ["file1.pdf", "file2.pdf"])
        assert app._suppress_full_display is True

    @unittest.mock.patch("scantpaper.file_menu_mixins.config")
    def test_import_files_metadata_callback(
        self, mock_config: MagicMock, app: MockApp
    ) -> None:
        """Test _import_files_metadata_callback updates metadata."""
        app._windowi = unittest.mock.Mock()
        app._windowe = unittest.mock.Mock()
        metadata = {"key": "value"}

        app._import_files_metadata_callback(metadata)

        app._windowi.update_from_import_metadata.assert_called_with(metadata)
        app._windowe.update_from_import_metadata.assert_called_with(metadata)
        mock_config.update_config_from_imported_metadata.assert_called_with(
            app.settings, metadata
        )

    def test_import_files_all_pages(self, app: MockApp) -> None:
        """Test _import_files with all_pages=True passes correct pagerange_callback."""
        app.slist.import_files = unittest.mock.Mock()
        filenames = ["file1.pdf", "file2.pdf"]

        FileMenuMixins._import_files(app, filenames, all_pages=True)

        app.slist.import_files.assert_called_once()
        _args, kwargs = app.slist.import_files.call_args
        assert kwargs["paths"] == filenames
        assert "pagerange_callback" in kwargs
        assert kwargs["pagerange_callback"]({"pages": 10}) == (1, 10)

    def test_import_files(self, app: MockApp) -> None:
        """Test _import_files passes correct pagerange_callback."""
        app.slist.import_files = unittest.mock.Mock()
        app._select_pagerange_callback = unittest.mock.Mock(return_value=(1, 5))
        filenames = ["file1.pdf", "file2.pdf"]

        FileMenuMixins._import_files(app, filenames)

        app.slist.import_files.assert_called_once()
        _args, kwargs = app.slist.import_files.call_args
        assert kwargs["paths"] == filenames
        assert "pagerange_callback" in kwargs
        assert kwargs["pagerange_callback"] == app._select_pagerange_callback

    def test_import_hocr_dialog_uses_page_range_and_cwd(self, app: MockApp) -> None:
        """The import dialog starts with the current page range and directory."""
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.ImportHocrDialog"
        ) as dialog_cls:
            FileMenuMixins.import_hocr_dialog(app, None, None)

        dialog_cls.assert_called_once()
        _args, kwargs = dialog_cls.call_args
        assert kwargs["page_range"] == "all"
        assert kwargs["cwd"] == "/tmp"
        assert kwargs["on_accept"] == app._import_hocr
        dialog_cls.return_value.present.assert_called_once()

    def test_import_hocr_dispatches_pages_and_refreshes_current_page(
        self, app: MockApp
    ) -> None:
        """The import sends page ids and reloads the displayed page."""
        app.slist.get_page_index = unittest.mock.Mock(return_value=[0, 1])
        app.slist.import_hocr = unittest.mock.Mock()
        app._current_page = unittest.mock.Mock(id="uuid1")
        app._display_image = unittest.mock.Mock()

        app._import_hocr("/tmp/page.hocr", "selected")

        app.slist.get_page_index.assert_called_once_with(
            "selected", app._error_callback
        )
        _args, kwargs = app.slist.import_hocr.call_args
        assert kwargs["path"] == "/tmp/page.hocr"
        assert kwargs["list_of_pages"] == ["uuid1", "uuid2"]
        assert kwargs["progress_callback"] == app.post_process_progress.update
        assert app.settings["Page range"] == "selected"
        assert app.settings["cwd"] == "/tmp"

        kwargs["finished_callback"](unittest.mock.Mock())
        app._display_image.assert_called_once_with("uuid1")

    def test_import_hocr_with_no_pages_does_nothing(self, app: MockApp) -> None:
        """No target pages means no worker request."""
        app.slist.get_page_index = unittest.mock.Mock(return_value=[])
        app.slist.import_hocr = unittest.mock.Mock()

        app._import_hocr("/tmp/page.hocr", "selected")

        app.slist.import_hocr.assert_not_called()

    def test_import_hocr_finished_without_current_page(self, app: MockApp) -> None:
        """Finishing without a displayed page does not try to refresh one."""
        app.slist.get_page_index = unittest.mock.Mock(return_value=[0])
        app.slist.import_hocr = unittest.mock.Mock()
        app._current_page = None
        app._display_image = unittest.mock.Mock()

        app._import_hocr("/tmp/page.hocr", "selected")
        _args, kwargs = app.slist.import_hocr.call_args
        kwargs["finished_callback"](unittest.mock.Mock())

        app._display_image.assert_not_called()

    def test_open_session_action_uses_crashed_picker(self, app: MockApp) -> None:
        """The File menu uses the shared crashed-session picker."""
        app._show_crashed_sessions = unittest.mock.Mock()

        app._open_session_action(None, None)

        app._show_crashed_sessions.assert_called_once_with(report_empty=True)

    def test_open_session(self, app: MockApp) -> None:
        """Test _open_session calls slist.open_session with correct args."""
        app.slist.open_session = unittest.mock.Mock()

        app._open_session("/path/to/session")

        app.slist.open_session.assert_called_with(
            db="/path/to/session",
            error_callback=app._error_callback,
        )

    def test_open_session_actual(self, app: MockApp) -> None:
        """Call _open_session via FileMenuMixins class to hit the logic."""
        app.slist.open_session = unittest.mock.Mock()
        FileMenuMixins._open_session(app, "/some/path")
        app.slist.open_session.assert_called_with(
            db="/some/path", error_callback=app._error_callback
        )

    @unittest.mock.patch("scantpaper.file_menu_mixins.dt")
    @unittest.mock.patch("scantpaper.file_menu_mixins.SaveDialog")
    def test_save_dialog(
        self, mock_save_dialog: MagicMock, mock_datetime: MagicMock, app: MockApp
    ) -> None:
        """Test save_dialog creates and shows SaveDialog."""
        app._windowi = None
        mock_dialog = unittest.mock.Mock()
        # Provide a real DropDown for the dialog so packing into a
        # ScrolledWindow (in the production code) works during tests.
        mock_dialog.comboboxpsh = DropDown()
        mock_save_dialog.return_value = mock_dialog
        mock_datetime.datetime.now.return_value = dt.datetime(
            2025, 1, 1, tzinfo=_LOCAL_TZ
        )

        # Test with windowi as None
        app.save_dialog(None, None)

        mock_save_dialog.assert_called_once()
        assert app._windowi == mock_dialog
        assert (
            mock_save_dialog.call_args.kwargs["page_text_provider"]
            == app.slist.get_page_text_layers
        )
        assert mock_save_dialog.call_args.kwargs["ocr_language"] is None
        assert (
            mock_save_dialog.call_args.kwargs["metadata_error_callback"]
            is app._error_callback
        )
        mock_dialog.add_page_range.assert_called_once()
        mock_dialog.add_image_type.assert_called_once()
        mock_dialog.add_actions.assert_called_once()
        mock_dialog.present.assert_called_once()

        # Test existing windowi
        mock_dialog.present.reset_mock()
        app.save_dialog(None, None)
        mock_dialog.present.assert_called_once()

    def test_save_button_clicked_callback_pdf(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for PDF type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.page_range = "all"
        app._windowi.image_type = "pdf"
        app._windowi.downsample = True
        app._windowi.downsample_dpi = 150
        app._windowi.pdf_compression = "jpeg"
        app._windowi.jpeg_quality = 80
        app._windowi.comboboxpsh.get_active.return_value = 0
        app._windowi.comboboxpsh.get_active_text.return_value = "tool"
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_kbutton.get_active.return_value = True
        mock_pshbutton = unittest.mock.Mock()
        mock_pshbutton.get_active.return_value = True

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["Page range"] == "all"
        assert app.settings["image type"] == "pdf"
        assert app.settings["close_dialog_on_save"]
        assert app.settings["post_save_hook"]
        assert app.settings["current_psh"] == "tool"
        assert app.settings["downsample"]
        assert app.settings["downsample dpi"] == 150
        assert app.settings["pdf compression"] == "jpeg"
        assert app.settings["quality"] == 80
        app._save_file_chooser.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_djvu(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for DjVu type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.page_range = "all"
        app._windowi.image_type = "djvu"
        app._windowi.comboboxpsh.get_active.return_value = 0
        app._windowi.comboboxpsh.get_active_text.return_value = "tool"
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_kbutton.get_active.return_value = True
        mock_pshbutton = unittest.mock.Mock()
        mock_pshbutton.get_active.return_value = True

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "djvu"
        app._windowi.update_config_dict.assert_called_with(app.settings)
        app._save_file_chooser.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_tif(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for TIFF type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.page_range = "all"
        app._windowi.image_type = "tif"
        app._windowi.tiff_compression = "jpeg"
        app._windowi.jpeg_quality = 80
        app._windowi.comboboxpsh.get_active.return_value = 0
        app._windowi.comboboxpsh.get_active_text.return_value = "tool"
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_kbutton.get_active.return_value = True
        mock_pshbutton = unittest.mock.Mock()
        mock_pshbutton.get_active.return_value = True

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "tif"
        assert app.settings["tiff compression"] == "jpeg"
        assert app.settings["quality"] == 80
        app._save_file_chooser.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_txt(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for TXT type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.image_type = "txt"
        app._windowi.comboboxpsh.get_active.return_value = -1
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "txt"
        app._save_file_chooser.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_ps(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for PS type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.image_type = "ps"
        app._windowi.ps_backend = "libtiff"
        app._windowi.comboboxpsh.get_active.return_value = -1
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "ps"
        assert app.settings["ps_backend"] == "libtiff"
        app._save_file_chooser.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_jpg(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for JPG type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.image_type = "jpg"
        app._windowi.jpeg_quality = 90
        app._windowi.comboboxpsh.get_active.return_value = -1
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_image = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "jpg"
        assert app.settings["quality"] == 90
        app._save_image.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_png(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for PNG type (no quality setting)."""
        app._windowi = unittest.mock.Mock()
        app._windowi.image_type = "png"
        app._windowi.comboboxpsh.get_active.return_value = -1
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_image = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "png"
        assert app.settings["quality"] == 80, "quality untouched for non-jpg"
        app._save_image.assert_called_with(["uuid1"])

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.expand_metadata_pattern")
    def test_save_file_chooser_pdf(
        self,
        mock_expand_metadata_pattern: MagicMock,
        mock_os: MagicMock,
        mock_gtk: MagicMock,
        app: MockApp,
    ) -> None:
        """The save file chooser dialog is correctly invoked for PDF files."""
        app._windowi = unittest.mock.Mock()
        app._windowi.meta_datetime = "datetime"
        mock_expand_metadata_pattern.return_value = "filename.pdf"
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        app._save_file_chooser(["uuid1"])

        mock_gtk.FileChooserDialog.assert_called_once()
        mock_dialog.set_current_name.assert_called_with("filename.pdf")
        mock_dialog.connect.assert_called_once()
        mock_dialog.set_visible.assert_called_once()
        assert mock_dialog.set_visible.call_args.args == (True,)
        assert mock_os.chdir.call_count >= 2

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_save_file_chooser_djvu(self, mock_gtk: MagicMock, app: MockApp) -> None:
        """The save file chooser dialog is correctly invoked for DjVu image type."""
        app.settings["image type"] = "djvu"
        app._windowi = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        app._save_file_chooser(["uuid1"])

        mock_gtk.FileChooserDialog.assert_called_once()
        mock_dialog.connect.assert_called_once()
        mock_dialog.set_visible.assert_called_once()
        assert mock_dialog.set_visible.call_args.args == (True,)

    def test_list_of_page_uuids(self, app: MockApp) -> None:
        """_list_of_page_uuids returns correct UUIDs."""
        app.slist.get_page_index = unittest.mock.Mock(return_value=[0, 2])
        app.slist.data = [[0, 0, "uuid1"], [0, 0, "uuid2"], [0, 0, "uuid3"]]
        app.settings["Page range"] = "1,3"

        uuids = app._list_of_page_uuids()

        assert uuids == ["uuid1", "uuid3"]
        app.slist.get_page_index.assert_called_with("1,3", app._error_callback)

    @unittest.mock.patch("scantpaper.file_menu_mixins.re")
    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_file_chooser_response_callback_ok_pdf(
        self, mock_gtk: MagicMock, mock_re: MagicMock, app: MockApp
    ) -> None:
        """Test _file_chooser_response_callback for PDF type."""
        app._save_pdf = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        app.settings["close_dialog_on_save"] = True
        app._windowi = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file.pdf")
        mock_re.search.return_value = True

        app._file_chooser_response_callback(
            mock_dialog, mock_gtk.ResponseType.OK, ["pdf", ["uuid1"]]
        )

        mock_dialog.get_file.assert_called_once()
        assert app.settings["cwd"] == "/path/to"
        app._save_pdf.assert_called_with("/path/to/file.pdf", ["uuid1"], "pdf")
        app._windowi.set_visible.assert_called_once()
        assert app._windowi.set_visible.call_args.args == (False,)
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.tempfile")
    def test_file_chooser_response_callback_ok_ps_libtiff(
        self, mock_tempfile: MagicMock, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _file_chooser_response_callback for PS type with libtiff backend."""
        app._save_tif = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        app.settings["ps_backend"] = "libtiff"
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file.ps")

        mock_tif = unittest.mock.Mock()
        mock_tif.filename.return_value = "temp.tif"
        mock_tempfile.TemporaryFile.return_value = mock_tif

        app._file_chooser_response_callback(
            mock_dialog, mock_gtk.ResponseType.OK, ["ps", ["uuid1"]]
        )

        app._save_tif.assert_called_with("temp.tif", ["uuid1"], "/path/to/file.ps")

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_file_chooser_response_callback_ok_ps_pdf(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _file_chooser_response_callback for PS type with PDF backend."""
        app._save_pdf = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        app.settings["ps_backend"] = "pdf"
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file.ps")

        app._file_chooser_response_callback(
            mock_dialog, mock_gtk.ResponseType.OK, ["ps", ["uuid1"]]
        )

        app._save_pdf.assert_called_with("/path/to/file.ps", ["uuid1"], "ps")

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_file_chooser_response_callback_ok_formats(
        self, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _file_chooser_response_callback for multiple formats."""
        app._file_writable = unittest.mock.Mock(return_value=True)
        mock_dialog = unittest.mock.Mock()

        for fmt in ["djvu", "tif", "txt", "hocr"]:
            mock_dialog.get_file.return_value = Gio.File.new_for_path(
                f"/path/to/file.{fmt}"
            )
            save_method = unittest.mock.Mock()
            setattr(app, f"_save_{fmt}", save_method)

            app._file_chooser_response_callback(
                mock_dialog, mock_gtk.ResponseType.OK, [fmt, ["uuid1"]]
            )
            save_method.assert_called_with(f"/path/to/file.{fmt}", ["uuid1"])

    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch.object(pathlib.Path, "is_file")
    def test_file_writable_errors(
        self, mock_isfile: MagicMock, mock_os: MagicMock, app: MockApp
    ) -> None:
        """Test _file_writable error cases."""
        app._show_message_dialog = unittest.mock.Mock()
        mock_chooser = unittest.mock.Mock()

        # Case 1: Directory not writable
        mock_os.access.return_value = False
        assert not app._file_writable(mock_chooser, "/read-only-dir/file.pdf")
        app._show_message_dialog.assert_called()

        # Case 2: File exists but not writable
        app._show_message_dialog.reset_mock()
        mock_os.access.side_effect = [True, False]  # dir writable, file not
        mock_isfile.return_value = True
        assert not app._file_writable(mock_chooser, "/tmp/readonly.pdf")
        app._show_message_dialog.assert_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.collate_metadata")
    @unittest.mock.patch("scantpaper.file_menu_mixins.dt")
    def test_save_pdf(
        self, mock_datetime: MagicMock, mock_collate_metadata: MagicMock, app: MockApp
    ) -> None:
        """Test _save_pdf calls save_pdf with correct arguments."""
        app.slist.save_pdf = unittest.mock.Mock()
        app._windowi = unittest.mock.Mock()
        app._windowi.pdf_user_password = "password"
        mock_collate_metadata.return_value = "metadata"
        mock_datetime.datetime.now.return_value = "now"
        app.settings["post_save_hook"] = True

        app._save_pdf("file.pdf", ["uuid1"], "pdf")

        app.slist.save_pdf.assert_called_with(
            path="file.pdf",
            list_of_pages=["uuid1"],
            metadata="metadata",
            options={
                "compression": "jpeg",
                "bilevel compression": "g4",
                "downsample": True,
                "downsample dpi": 150,
                "quality": 80,
                "user-password": "password",
                "set_timestamp": True,
                "convert whitespace to underscores": True,
                "post_save_hook": "tool",
            },
            queued_callback=app.post_process_progress.queued,
            started_callback=app.post_process_progress.update,
            running_callback=app.post_process_progress.update,
            data_callback=app.post_process_progress.update,
            finished_callback=unittest.mock.ANY,
            error_callback=app._error_callback,
        )

    def test_save_pdf_variants(self, app: MockApp) -> None:
        """Test _save_pdf with prepend/append/ps options."""
        app.slist.save_pdf = unittest.mock.Mock()
        app._windowi = unittest.mock.Mock()

        app._save_pdf("file.pdf", ["uuid1"], "prependpdf")
        assert app.slist.save_pdf.call_args[1]["options"]["prepend"] == "file.pdf"

        app._save_pdf("file.pdf", ["uuid1"], "appendpdf")
        assert app.slist.save_pdf.call_args[1]["options"]["append"] == "file.pdf"

        app.settings["ps_backend"] = "pdf2ps"
        app._save_pdf("file.ps", ["uuid1"], "ps")
        assert app.slist.save_pdf.call_args[1]["options"]["ps"] == "file.ps"
        assert app.slist.save_pdf.call_args[1]["options"]["pstool"] == "pdf2ps"

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    def test_save_pdf_finished_callback(
        self, mock_launch: MagicMock, app: MockApp
    ) -> None:
        """Test finished callback for _save_pdf launches file and sets saved."""
        response = unittest.mock.Mock()
        app.slist.thread.send = unittest.mock.Mock()
        app._windowi = unittest.mock.Mock()

        # The callback is defined inside _save_pdf, so we need to call it from there
        app.slist.save_pdf = (
            lambda path, list_of_pages, metadata, options, queued_callback, started_callback, running_callback, data_callback, finished_callback, error_callback: (  # noqa: ARG005 — keyword-bound mock signature; params unused but names required
                finished_callback(response)
            )
        )
        app._save_pdf("file.pdf", ["uuid1"], "pdf")

        app.post_process_progress.finish.assert_called_with(response)
        app.slist.thread.send.assert_called_with("set_saved", ["uuid1"])
        mock_launch.assert_called_with("file.pdf")

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    def test_save_pdf_finished_callback_ps(
        self, mock_launch: MagicMock, app: MockApp
    ) -> None:
        """Test finished callback for _save_pdf launches file for ps."""
        response = unittest.mock.Mock()
        app.slist.thread.send = unittest.mock.Mock()
        app._windowi = unittest.mock.Mock()

        # The callback is defined inside _save_pdf, so we need to call it from there
        app.slist.save_pdf = (
            lambda path, list_of_pages, metadata, options, queued_callback, started_callback, running_callback, data_callback, finished_callback, error_callback: (  # noqa: ARG005 — keyword-bound mock signature; params unused but names required
                finished_callback(response)
            )
        )
        app._save_pdf("file.ps", ["uuid1"], "ps")

        app.post_process_progress.finish.assert_called_with(response)
        app.slist.thread.send.assert_called_with("set_saved", ["uuid1"])
        mock_launch.assert_called_with("file.ps")

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    def test_save_djvu_finished_callback(
        self, mock_launch: MagicMock, app: MockApp
    ) -> None:
        """Test finished callback for _save_djvu launches file and sets saved."""
        response = unittest.mock.Mock()
        response.request.args = [{"path": "file.djvu"}]
        app.slist.thread.send = unittest.mock.Mock()
        app.settings["post_save_hook"] = True

        # The callback is defined inside _save_djvu, so we need to call it from there
        app.slist.save_djvu = (
            lambda path, list_of_pages, metadata, options, queued_callback, started_callback, running_callback, finished_callback, error_callback: (  # noqa: ARG005 — keyword-bound mock signature; params unused but names required
                finished_callback(response)
            )
        )
        app._save_djvu("file.djvu", ["uuid1"])

        app.post_process_progress.finish.assert_called_with(response)
        app.slist.thread.send.assert_called_with("set_saved", ["uuid1"])
        mock_launch.assert_called_with("file.djvu")

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    @unittest.mock.patch.object(pathlib.Path, "is_file")
    def test_save_image_logic(
        self,
        mock_isfile: MagicMock,
        mock_file_exists: MagicMock,
        mock_gtk: MagicMock,
        app: MockApp,
    ) -> None:
        """Test _save_image with multiple pages and overwrite check."""
        app.slist.save_image = unittest.mock.Mock()
        app._windowi = unittest.mock.Mock()
        app.settings["image type"] = "png"
        app._file_writable = unittest.mock.Mock(return_value=True)
        app._show_message_dialog = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/image")
        mock_gtk.FileChooserDialog.return_value = mock_dialog
        mock_file_exists.return_value = False

        # Multiple pages overwrite case
        mock_isfile.return_value = True
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1", "uuid2"])
        app._show_message_dialog.assert_called()

        # Single page success
        mock_isfile.return_value = False
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1"])
        app.slist.save_image.assert_called()
        app._windowi.set_visible.assert_called_once()
        assert app._windowi.set_visible.call_args.args == (False,)

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    def test_save_image_file_exists(
        self, mock_file_exists: MagicMock, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _save_image with multiple pages and overwrite check."""
        app.slist.save_image = unittest.mock.Mock()
        app.settings["image type"] = "png"
        app._show_message_dialog = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/image")
        mock_gtk.FileChooserDialog.return_value = mock_dialog
        mock_file_exists.return_value = True
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1"])
        app.slist.save_image.assert_not_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    def test_save_image_file_not_writable(
        self, mock_file_exists: MagicMock, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test _save_image with multiple pages and overwrite check."""
        app.slist.save_image = unittest.mock.Mock()
        app.settings["image type"] = "png"
        app._file_writable = unittest.mock.Mock(return_value=False)
        app._show_message_dialog = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/image.png")
        mock_gtk.FileChooserDialog.return_value = mock_dialog
        mock_file_exists.return_value = False
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1"])
        app._file_writable.assert_called_once_with(mock_dialog, "/path/to/image.png")
        app.slist.save_image.assert_not_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.PrintOperation")
    def test_print_dialog(self, mock_print_op: MagicMock, app: MockApp) -> None:
        """Test print dialog."""
        mock_op = unittest.mock.Mock()
        mock_print_op.return_value = mock_op
        mock_op.run.return_value = Gtk.PrintOperationResult.APPLY
        mock_op.get_print_settings.return_value = "new_settings"

        app.print_dialog(None, None)

        mock_op.run.assert_called()
        assert app.print_settings == "new_settings"

    @unittest.mock.patch("scantpaper.file_menu_mixins.DropDown")
    def test_update_post_save_hooks(
        self, mock_combobox: MagicMock, app: MockApp
    ) -> None:
        """Test update post save hooks."""
        mock_combobox.return_value.get_num_rows.return_value = 1
        app._windowi = unittest.mock.Mock(spec=[])  # No comboboxpsh

        app._update_post_save_hooks()

        mock_combobox.assert_called()
        assert hasattr(app._windowi, "comboboxpsh")
        app._windowi.comboboxpsh.append_text.assert_called()

    def test_update_post_save_hooks_existing(self, app: MockApp) -> None:
        """Test update post save hooks existing."""
        app._windowi = unittest.mock.Mock()
        app._windowi.comboboxpsh = unittest.mock.Mock()
        app._windowi.comboboxpsh.get_num_rows.return_value = 1

        app._update_post_save_hooks()

        app._windowi.comboboxpsh.remove.assert_called()
        app._windowi.comboboxpsh.append_text.assert_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.os.execv")
    def test_restart(self, mock_execv: MagicMock, app: MockApp) -> None:
        """Test restart."""
        app._can_quit = unittest.mock.Mock()

        app._restart()

        app._can_quit.assert_called()
        mock_execv.assert_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_save_image_multiple(self, mock_gtk: MagicMock, app: MockApp) -> None:
        """Test save image multiple."""
        app.slist.save_image = unittest.mock.Mock()
        app.settings["image type"] = "png"
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/image.png")
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1", "uuid2"])

        app.slist.save_image.assert_called()
        args = app.slist.save_image.call_args[1]
        assert "%0$2d" in args["path"]

    def test_update_post_save_hooks_filter(self, app: MockApp) -> None:
        """Test that tools with %o are filtered out."""
        app.settings["user_defined_tools"] = ["tool1", "tool2 %o"]
        app._windowi = unittest.mock.Mock()
        app._windowi.comboboxpsh = unittest.mock.Mock()
        app._windowi.comboboxpsh.get_num_rows.return_value = 0

        app._update_post_save_hooks()

        app._windowi.comboboxpsh.append_text.assert_called_once_with("tool1")

    @pytest.mark.parametrize(
        ("tools", "current_psh", "expected"),
        [
            (["tool1", "tool2"], None, "tool1"),
            (["tool1", "tool2"], "tool2", "tool2"),
            (["tool1", "tool2"], "removed", "tool1"),
            (["tool1", "tool2 %o"], "tool2 %o", "tool1"),
            (["tool1 %o", "tool2 %o"], None, None),
            (["tool1 %o"], "tool1", None),
            ([], None, None),
        ],
    )
    def test_update_post_save_hooks_selection(
        self,
        app: MockApp,
        tools: list[str],
        current_psh: str | None,
        expected: str | None,
    ) -> None:
        """Test that the displayed tool is also the active one."""
        app.settings["user_defined_tools"] = tools
        app.settings["current_psh"] = current_psh
        app._windowi = unittest.mock.Mock(spec=[])  # No comboboxpsh

        app._update_post_save_hooks()

        assert app._windowi.comboboxpsh.get_active_text() == expected
        if expected is None:
            assert app.settings["current_psh"] is None

    @pytest.mark.parametrize(
        ("hook_setting", "stored", "expected"),
        [
            (False, "tool", {}),
            (True, None, {}),
            (True, "", {}),
            (True, True, {}),
            (True, "tool", {"post_save_hook": "tool"}),
        ],
    )
    def test_post_save_hook_option(
        self,
        app: MockApp,
        hook_setting: object,
        stored: object,
        expected: dict[str, str],
    ) -> None:
        """Build the post-save option only for an enabled usable command."""
        app.settings["post_save_hook"] = hook_setting
        app.settings["current_psh"] = stored

        assert app._post_save_hook_option() == expected

    def test_save_button_clicked_callback_clears_inactive_hook_command(
        self, app: MockApp
    ) -> None:
        """An enabled hook with no active tool clears the stored command."""
        app.settings["current_psh"] = "old"
        app._windowi = unittest.mock.Mock()
        app._windowi.page_range = "all"
        app._windowi.image_type = "tif"
        app._windowi.tiff_compression = "jpeg"
        app._windowi.jpeg_quality = 80
        app._windowi.comboboxpsh.get_active_text.return_value = None
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()
        mock_pshbutton.get_active.return_value = True

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["post_save_hook"]
        assert app.settings["current_psh"] is None

    def test_save_button_clicked_callback_disabled_hook_keeps_command(
        self, app: MockApp
    ) -> None:
        """A disabled hook leaves the stored command untouched."""
        app.settings["current_psh"] = "tool"
        app._windowi = unittest.mock.Mock()
        app._windowi.page_range = "all"
        app._windowi.image_type = "tif"
        app._windowi.tiff_compression = "jpeg"
        app._windowi.jpeg_quality = 80
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()
        mock_pshbutton.get_active.return_value = False

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert not app.settings["post_save_hook"]
        assert app.settings["current_psh"] == "tool"

    def test_save_tif_omits_hook_when_no_command(self, app: MockApp) -> None:
        """An enabled hook with no stored command omits the save option."""
        app.settings["post_save_hook"] = True
        app.settings["current_psh"] = None
        app.slist.save_tiff = unittest.mock.Mock()

        app._save_tif("file.tif", ["uuid1"])

        options = app.slist.save_tiff.call_args.kwargs["options"]
        assert "post_save_hook" not in options

    def test_save_button_clicked_callback_session(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for session type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.image_type = "sdb"
        app._windowi.comboboxpsh.get_active.return_value = -1
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "sdb"
        app._save_file_chooser.assert_called_with(["uuid1"])

    def test_save_button_clicked_callback_hocr(self, app: MockApp) -> None:
        """Test _save_button_clicked_callback for hocr type."""
        app._windowi = unittest.mock.Mock()
        app._windowi.image_type = "hocr"
        app._windowi.comboboxpsh.get_active.return_value = -1
        app._list_of_page_uuids = unittest.mock.Mock(return_value=["uuid1"])
        app._save_file_chooser = unittest.mock.Mock()
        mock_kbutton = unittest.mock.Mock()
        mock_pshbutton = unittest.mock.Mock()

        app._save_button_clicked_callback(mock_kbutton, mock_pshbutton)

        assert app.settings["image type"] == "hocr"
        app._save_file_chooser.assert_called_with(["uuid1"])

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_save_file_chooser_others(self, mock_gtk: MagicMock, app: MockApp) -> None:
        """Test save file chooser for other types."""
        app._windowi = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        for image_type in ["tif", "txt", "hocr", "ps", "sdb"]:
            app.settings["image type"] = image_type
            app._save_file_chooser(["uuid1"])
            mock_gtk.FileChooserDialog.assert_called()
            mock_gtk.FileChooserDialog.reset_mock()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    def test_save_file_chooser_sdb(self, mock_gtk: MagicMock, app: MockApp) -> None:
        """Test save file chooser for sdb (scantpaper session) type."""
        app.settings["image type"] = "sdb"
        app._windowi = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        app._save_file_chooser(["uuid1"])

        # Verify the dialog is created with the correct title for sdb files
        call_kwargs = mock_gtk.FileChooserDialog.call_args[1]
        assert "scantpaper session" in call_kwargs["title"]
        mock_dialog.connect.assert_called_once()
        mock_dialog.set_visible.assert_called_once()
        assert mock_dialog.set_visible.call_args.args == (True,)

    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    def test_file_chooser_response_callback_append_extension(
        self, mock_file_exists: MagicMock, app: MockApp
    ) -> None:
        """Test appending extension if missing."""
        app._save_pdf = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file")
        mock_file_exists.return_value = False

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["pdf", ["uuid1"]]
        )

        app._save_pdf.assert_called_with("/path/to/file.pdf", ["uuid1"], "pdf")

    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    def test_file_chooser_response_callback_file_exists_abort(
        self, mock_file_exists: MagicMock, app: MockApp
    ) -> None:
        """Test abort if file exists and user cancels."""
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file.pdf")
        mock_file_exists.return_value = True

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["pdf", ["uuid1"]]
        )

        app._save_pdf = unittest.mock.Mock()
        app._save_pdf.assert_not_called()

    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    def test_file_chooser_response_callback_file_exists_suffix(
        self, mock_file_exists: MagicMock, app: MockApp
    ) -> None:
        """Test abort if file exists after adding suffix and user cancels."""
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file")
        mock_file_exists.return_value = True

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["pdf", ["uuid1"]]
        )

        app._save_pdf = unittest.mock.Mock()
        app._save_pdf.assert_not_called()

    def test_file_chooser_response_callback_session(self, app: MockApp) -> None:
        """Test saving session."""
        app.slist.save_session = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path(
            "/path/to/session.sdb"
        )

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["sdb", []]
        )

        app.slist.save_session.assert_called()

    @unittest.mock.patch.object(pathlib.Path, "is_file", return_value=True)
    def test_file_chooser_response_callback_session_existing_saves(
        self, mock_is_file: MagicMock, app: MockApp
    ) -> None:
        """An existing session destination saves without an app-level prompt.

        The GTK4 chooser's native alert confirms the overwrite before the
        response reaches this callback.
        """
        del mock_is_file
        app.slist.save_session = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path(
            "/path/to/session.sdb"
        )

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["sdb", []]
        )

        app._ask_question.assert_not_called()
        app.slist.save_session.assert_called_once_with("/path/to/session.sdb")
        mock_dialog.destroy.assert_called_once()

    @pytest.mark.parametrize(
        ("filetype", "save_method"),
        [("pdf", "_save_pdf"), ("djvu", "_save_djvu")],
    )
    @unittest.mock.patch.object(pathlib.Path, "is_file", return_value=True)
    def test_file_chooser_response_callback_pdf_djvu_existing_saves(
        self,
        mock_is_file: MagicMock,
        filetype: str,
        save_method: str,
        app: MockApp,
    ) -> None:
        """Existing PDF and DjVu destinations save without an app-level prompt.

        The GTK4 chooser's native alert confirms the overwrite first.
        """
        del mock_is_file
        setattr(app, save_method, unittest.mock.Mock())
        app._file_writable = unittest.mock.Mock(return_value=True)
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path(
            f"/path/to/file.{filetype}"
        )

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, [filetype, ["uuid1"]]
        )

        app._ask_question.assert_not_called()
        getattr(app, save_method).assert_called_once()
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.file_exists")
    def test_file_chooser_response_callback_overwrite_after_suffix_retry(
        self, mock_file_exists: MagicMock, app: MockApp
    ) -> None:
        """The suffixed retry pass saves without re-prompting.

        Confirmation of the overwrite is the GTK4 chooser's responsibility; by
        the time the retried OK response arrives, it has been given.
        """
        app._save_pdf = unittest.mock.Mock()
        app._file_writable = unittest.mock.Mock(return_value=True)
        mock_file_exists.return_value = True
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file")

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["pdf", ["uuid1"]]
        )

        # Deferred for the re-fire: no confirmation and no save yet
        app._ask_question.assert_not_called()
        app._save_pdf.assert_not_called()

        # Retry pass with the suffixed name, which exists
        mock_file_exists.return_value = False
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file.pdf")
        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["pdf", ["uuid1"]]
        )

        app._ask_question.assert_not_called()
        app._save_pdf.assert_called_once_with("/path/to/file.pdf", ["uuid1"], "pdf")
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    @unittest.mock.patch("scantpaper.file_menu_mixins.expand_metadata_pattern")
    def test_save_file_chooser_uniform_setup(
        self,
        mock_expand_metadata_pattern: MagicMock,
        mock_os: MagicMock,
        mock_gtk: MagicMock,
        app: MockApp,
    ) -> None:
        """Every output type gets the same chooser setup as every other type."""
        del mock_os
        app._windowi = unittest.mock.Mock()
        app._windowi.meta_datetime = "datetime"
        mock_expand_metadata_pattern.return_value = "filename.pdf"
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        for image_type in ["pdf", "djvu", "tif", "txt", "hocr", "ps", "sdb"]:
            app.settings["image type"] = image_type
            app._save_file_chooser(["uuid1"])

            mock_dialog.connect.assert_called_once()
            mock_dialog.set_current_folder.assert_called_once()
            mock_dialog.set_visible.assert_called_once()
            assert mock_dialog.set_visible.call_args.args == (True,)
            mock_dialog.reset_mock()

    def test_file_chooser_response_callback_session_save_error_reported(
        self, app: MockApp
    ) -> None:
        """A failing session save is reported and the chooser is dismissed."""
        app.slist.save_session = unittest.mock.Mock(
            side_effect=sqlite3.OperationalError("disk failure")
        )
        app._file_writable = unittest.mock.Mock(return_value=True)
        app._show_message_dialog = unittest.mock.Mock()
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path(
            "/path/to/session.sdb"
        )

        app._file_chooser_response_callback(
            mock_dialog, Gtk.ResponseType.OK, ["sdb", []]
        )

        app._show_message_dialog.assert_called_once()
        mock_dialog.destroy.assert_called_once()

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    def test_save_tif_finished_callback(
        self, mock_launch: MagicMock, app: MockApp
    ) -> None:
        """Test finished callback for _save_tif."""
        response = unittest.mock.Mock()
        response.request.args = [{"path": "file.tif"}]
        app.slist.thread.send = unittest.mock.Mock()
        app.settings["post_save_hook"] = True

        def mock_save_tiff(
            finished_callback: Callable[..., object], **_kwargs: object
        ) -> None:
            finished_callback(response)

        app.slist.save_tiff = mock_save_tiff

        app._save_tif("file.tif", ["uuid1"])

        app.post_process_progress.finish.assert_called_with(response)
        app.slist.thread.send.assert_called_with("set_saved", ["uuid1"])
        mock_launch.assert_called_with("file.tif")

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    def test_save_txt_finished_callback(
        self, mock_launch: MagicMock, app: MockApp
    ) -> None:
        """Test finished callback for _save_txt."""
        response = unittest.mock.Mock()
        app.slist.thread.send = unittest.mock.Mock()
        app.settings["post_save_hook"] = True

        def mock_save_text(
            finished_callback: Callable[..., object], **_kwargs: object
        ) -> None:
            finished_callback(response)

        app.slist.save_text = mock_save_text

        app._save_txt("file.txt", ["uuid1"])

        app.post_process_progress.finish.assert_called_with(response)
        mock_launch.assert_called_with("file.txt")

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    def test_save_hocr_finished_callback(
        self, mock_launch: MagicMock, app: MockApp
    ) -> None:
        """Test finished callback for _save_hocr."""
        response = unittest.mock.Mock()
        app.slist.thread.send = unittest.mock.Mock()
        app.settings["post_save_hook"] = True

        def mock_save_hocr(
            finished_callback: Callable[..., object], **_kwargs: object
        ) -> None:
            finished_callback(response)

        app.slist.save_hocr = mock_save_hocr

        app._save_hocr("file.hocr", ["uuid1"])

        app.post_process_progress.finish.assert_called_with(response)
        mock_launch.assert_called_with("file.hocr")

    @unittest.mock.patch("scantpaper.file_menu_mixins.launch_default_for_file")
    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.os")
    def test_save_image_finished_callback(
        self,
        mock_os: MagicMock,
        mock_gtk: MagicMock,
        mock_launch: MagicMock,
        app: MockApp,
    ) -> None:
        """Test finished callback for _save_image."""
        response = unittest.mock.Mock()
        response.request.args = [{"path": "file%d.jpg"}]
        app.slist.thread.send = unittest.mock.Mock()

        # Mock dialog to return success
        mock_dialog = unittest.mock.Mock()
        mock_dialog.get_file.return_value = Gio.File.new_for_path("/path/to/file.jpg")
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        mock_os.access.return_value = True

        def mock_save_image(
            finished_callback: Callable[..., object], **_kwargs: object
        ) -> None:
            finished_callback(response)

        # Single file
        app.slist.save_image = mock_save_image
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1"])
        mock_launch.assert_called_with("file%d.jpg")

        # Multiple files
        mock_launch.reset_mock()
        # The callback logic uses the length of uuids captured in closure.
        # calling _save_image(["uuid1", "uuid2"]) -> len(uuids) is 2.
        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.OK,
        ):
            app._save_image(["uuid1", "uuid2"])
        assert mock_launch.call_count == 2

    def test_list_of_page_uuids_empty(self, app: MockApp) -> None:
        """Test _list_of_page_uuids returning empty."""
        app.slist.get_page_index = unittest.mock.Mock(return_value=[])
        assert app._list_of_page_uuids() == []

    @unittest.mock.patch("scantpaper.file_menu_mixins.Gtk")
    @unittest.mock.patch("scantpaper.file_menu_mixins.os.chdir")
    def test_open_dialog_invalid_cwd(
        self, mock_chdir: MagicMock, mock_gtk: MagicMock, app: MockApp
    ) -> None:
        """Test open_dialog when cwd does not exist."""
        app.settings["cwd"] = "/non/existent/path"
        mock_chdir.side_effect = [FileNotFoundError, None, None]
        mock_dialog = unittest.mock.Mock()
        mock_gtk.FileChooserDialog.return_value = mock_dialog

        with unittest.mock.patch(
            "scantpaper.file_menu_mixins.run_dialog",
            return_value=mock_gtk.ResponseType.CANCEL,
        ):
            app.open_dialog(None, None)

        assert app.settings["cwd"] == str(pathlib.Path("~").expanduser())
        assert mock_chdir.call_count >= 2

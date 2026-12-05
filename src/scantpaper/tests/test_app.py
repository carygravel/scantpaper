"""Tests for app.py."""

from __future__ import annotations

import contextlib
import gzip
import importlib
import logging
import pathlib
import runpy
import sys
from typing import cast
from unittest.mock import MagicMock, patch

import gi
import pytest

# Import the module under test
from scantpaper import app as app_module
from scantpaper.app import PROG_NAME, Application, _parse_arguments, main

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402


@pytest.fixture
def mock_deps(mocker: pytest.MockerFixture) -> None:
    """Mock external dependencies."""
    mocker.patch("scantpaper.app.Gtk")

    # Mock Gio but ensure flags are valid
    mock_gio = mocker.patch("scantpaper.app.Gio")
    # GApplicationFlags.HANDLES_OPEN is a flag, usually an int or enum.
    # We can just use an int.
    mock_gio.ApplicationFlags.HANDLES_OPEN = 1

    mocker.patch("scantpaper.app.ApplicationWindow")
    mocker.patch("scantpaper.app.gettext")
    mocker.patch("scantpaper.app.locale")

    # Mock logging with real levels
    mock_logging = mocker.patch("scantpaper.app.logging")
    mock_logging.DEBUG = logging.DEBUG
    mock_logging.INFO = logging.INFO
    mock_logging.WARNING = logging.WARNING
    mock_logging.ERROR = logging.ERROR
    mock_logging.CRITICAL = logging.CRITICAL

    mocker.patch("scantpaper.app.shutil")
    mocker.patch("scantpaper.app.atexit")


@pytest.mark.usefixtures("mock_deps")
def test_application_do_activate(mocker: pytest.MockerFixture) -> None:
    """Test Application.do_activate."""
    app = Application()
    app.window = None

    # Mock ApplicationWindow constructor
    mock_window_cls = mocker.patch("scantpaper.app.ApplicationWindow")
    mock_window = mock_window_cls.return_value

    app.do_activate()

    mock_window_cls.assert_called_with(application=app)
    mock_window.present.assert_called_once()
    assert app.window == mock_window

    # Test subsequent activation (window already exists)
    mock_window.reset_mock()
    mock_window_cls.reset_mock()

    app.do_activate()

    mock_window_cls.assert_not_called()
    mock_window.present.assert_called_once()


@pytest.mark.usefixtures("mock_deps")
def test_setup_accelerators_registers_escape() -> None:
    """Escape is registered for clearing the image selection."""
    app = Application()
    app._setup_accelerators()
    assert app.get_accels_for_action("win.clear-image-selection") == ["Escape"]


@pytest.mark.usefixtures("mock_deps")
def test_setup_accelerators_defers_editing_shortcuts() -> None:
    """Editing and zoom shortcuts are handled by the window, not globally."""
    app = Application()
    app._setup_accelerators()
    for action in (
        "win.undo",
        "win.redo",
        "win.cut",
        "win.copy",
        "win.paste",
        "win.select-all",
        "win.zoom-in",
        "win.zoom-out",
    ):
        assert app.get_accels_for_action(action) == []


@pytest.mark.usefixtures("mock_deps")
def test_setup_accelerators_keeps_universal_shortcuts() -> None:
    """Universal application shortcuts stay in the global accelerator table."""
    app = Application()
    app._setup_accelerators()
    assert app.get_accels_for_action("win.new") == ["<Control>n"]
    assert app.get_accels_for_action("win.select-odd") == ["<Control>1"]


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_default(mocker: pytest.MockerFixture) -> None:
    """Test _parse_arguments with default arguments."""
    with patch("sys.argv", ["prog"]):
        mock_basicconfig = mocker.patch.object(app_module.logging, "basicConfig")
        args = _parse_arguments()

        assert args.log_level == logging.WARNING
        assert args.config_file is None
        mock_basicconfig.assert_called_with(level=logging.WARNING)


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_config_file_absolute(tmp_path: pathlib.Path) -> None:
    """Test _parse_arguments with an absolute config file path."""
    config_file = tmp_path / "scantpaperrc"
    with patch("sys.argv", ["prog", "--config-file", str(config_file)]):
        args = _parse_arguments()

    assert args.config_file == str(config_file.resolve())


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_config_file_expands_tilde(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A tilde in the config file path is expanded against HOME."""
    home = tmp_path / "home"
    (home / "test-config").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))

    with patch("sys.argv", ["prog", "--config-file", "~/test-config/scantpaperrc"]):
        args = _parse_arguments()

    assert args.config_file == str((home / "test-config" / "scantpaperrc").resolve())


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_config_file_resolves_relative(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A relative config file path is resolved against the working directory."""
    (tmp_path / "test").mkdir()
    monkeypatch.chdir(tmp_path)

    with patch("sys.argv", ["prog", "--config-file", "test/scantpaperrc"]):
        args = _parse_arguments()

    assert args.config_file == str((tmp_path / "test" / "scantpaperrc").resolve())


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_config_file_rejects_directory(
    capsys: pytest.CaptureFixture[str], tmp_path: pathlib.Path
) -> None:
    """A directory cannot be used as the config file."""
    with (
        patch("sys.argv", ["prog", "--config-file", str(tmp_path)]),
        pytest.raises(SystemExit) as excinfo,
    ):
        _parse_arguments()

    assert excinfo.value.code == 2
    error = capsys.readouterr().err
    assert str(tmp_path) in error
    assert "directory" in error


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_config_file_rejects_missing_parent(
    capsys: pytest.CaptureFixture[str], tmp_path: pathlib.Path
) -> None:
    """A missing parent directory is reported instead of being created."""
    config_file = tmp_path / "missing" / "scantpaperrc"
    with (
        patch("sys.argv", ["prog", "--config-file", str(config_file)]),
        pytest.raises(SystemExit) as excinfo,
    ):
        _parse_arguments()

    assert excinfo.value.code == 2
    error = capsys.readouterr().err
    assert str(config_file) in error
    assert "parent" in error
    assert not config_file.parent.exists()


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_debug() -> None:
    """Test _parse_arguments with --debug."""
    with patch("sys.argv", ["prog", "--debug"]):
        args = _parse_arguments()
        assert args.log_level == logging.DEBUG


def test_compress_log(tmp_path: pathlib.Path, mocker: pytest.MockerFixture) -> None:
    """Compress the log to gzip after shutting down logging."""
    log_path = tmp_path / "log"
    log_path.write_text("first line\nlast line\n")
    events: list[str] = []
    real_open = pathlib.Path.open

    def record_open(path: pathlib.Path, mode: str = "r") -> object:
        events.append("open")
        return real_open(path, mode)

    mocker.patch.object(
        app_module.logging,
        "shutdown",
        side_effect=lambda: events.append("shutdown"),
    )
    mocker.patch.object(pathlib.Path, "open", autospec=True, side_effect=record_open)

    app_module._compress_log(log_path)

    assert events[0] == "shutdown"
    assert events[1] == "open"
    assert not log_path.exists()
    archive_path = tmp_path / "log.gz"
    with gzip.open(archive_path, "rb") as archive:
        assert archive.read() == b"first line\nlast line\n"


def test_compress_log_write_failure(
    tmp_path: pathlib.Path,
    mocker: pytest.MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Keep the plain log and remove the partial archive on a write failure."""
    log_path = tmp_path / "log"
    log_path.write_text("log text\n")
    mocker.patch.object(app_module.logging, "shutdown")
    mocker.patch.object(
        app_module.shutil, "copyfileobj", side_effect=OSError("disk full")
    )

    app_module._compress_log(log_path)

    assert log_path.exists()
    assert not (tmp_path / "log.gz").exists()
    assert f"Failed to compress log {log_path}" in capsys.readouterr().err


def test_compress_log_read_failure(
    tmp_path: pathlib.Path,
    mocker: pytest.MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Keep the plain log when it cannot be read."""
    log_path = tmp_path / "log"
    log_path.write_text("log text\n")
    mocker.patch.object(app_module.logging, "shutdown")
    mocker.patch.object(pathlib.Path, "open", side_effect=OSError("unreadable"))

    app_module._compress_log(log_path)

    assert log_path.exists()
    assert not (tmp_path / "log.gz").exists()
    assert f"Failed to compress log {log_path}" in capsys.readouterr().err


def test_compress_log_unlink_failure(
    tmp_path: pathlib.Path,
    mocker: pytest.MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Keep both files when the plain log cannot be removed."""
    log_path = tmp_path / "log"
    log_path.write_text("log text\n")
    mocker.patch.object(app_module.logging, "shutdown")
    mocker.patch.object(pathlib.Path, "unlink", side_effect=OSError("denied"))

    app_module._compress_log(log_path)

    assert log_path.exists()
    assert (tmp_path / "log.gz").exists()
    assert f"Failed to remove log {log_path}" in capsys.readouterr().err


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_log_file(mocker: pytest.MockerFixture) -> None:
    """Test _parse_arguments with --log."""
    with patch("sys.argv", ["prog", "--log", "test.log"]):
        mock_basicconfig = mocker.patch.object(app_module.logging, "basicConfig")
        _parse_arguments()

        # Check basic config
        mock_basicconfig.assert_called()
        call_args = mock_basicconfig.call_args[1]
        assert "filename" in call_args
        assert call_args["filename"].endswith("test.log")
        assert call_args["level"] == logging.DEBUG  # Default when log file is set

        # Check atexit registration
        app_module.atexit.register.assert_called_once_with(
            app_module._compress_log, pathlib.Path("test.log").resolve()
        )


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_locale(mocker: pytest.MockerFixture) -> None:
    """Test _parse_arguments with --locale."""
    mock_bindtextdomain = mocker.patch.object(app_module.gettext, "bindtextdomain")
    # Test specific locale path (starts with /)
    with patch("sys.argv", ["prog", "--locale", "/usr/share/locale"]):
        mocker.patch(
            "scantpaper.app.re.search", return_value=True
        )  # Mocking re.search to simulate match

        _parse_arguments()

        mock_bindtextdomain.assert_called_with(PROG_NAME, "/usr/share/locale")

    # Test relative locale (no /)
    with patch("sys.argv", ["prog", "--locale", "local_locale"]):
        mocker.patch("scantpaper.app.re.search", return_value=False)
        with patch.object(
            pathlib.Path, "cwd", return_value=pathlib.Path("/current/dir")
        ):
            _parse_arguments()

            mock_bindtextdomain.assert_called_with(
                PROG_NAME, "/current/dir/local_locale"
            )


@pytest.mark.usefixtures("mock_deps")
def test_parse_arguments_multiple_instances() -> None:
    """Test _parse_arguments with multiple instances of --device, --import, and --import-all."""
    test_args = [
        "prog",
        "--device",
        "dev1",
        "dev2",
        "--device",
        "dev3",
        "--import",
        "file1.pdf",
        "--import",
        "file2.pdf",
        "file3.pdf",
        "--import-all",
        "dir1",
        "--import-all",
        "dir2",
        "dir3",
    ]
    with patch("sys.argv", test_args):
        args = _parse_arguments()

        assert args.device == ["dev1", "dev2", "dev3"]
        assert args.import_files == ["file1.pdf", "file2.pdf", "file3.pdf"]
        assert args.import_all == ["dir1", "dir2", "dir3"]


@pytest.mark.usefixtures("mock_deps")
def test_main(mocker: pytest.MockerFixture) -> None:
    """Test main function."""
    mock_app_cls = mocker.patch("scantpaper.app.Application")
    mock_app = mock_app_cls.return_value

    with patch("sys.argv", ["prog"]):
        main()

        mock_app_cls.assert_called()
        mock_app.run.assert_called()


def test_application_init_real_icon_theme() -> None:
    """Application.__init__ prepends the icon path to the real icon theme."""
    Application()

    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    search_path = theme.get_search_path() or []
    in_package = str((pathlib.Path(app_module.__file__).parent / "icons").resolve())
    assert search_path[0] == in_package, "application icons come first"


@pytest.mark.usefixtures("mock_deps")
def test_application_init_iconpath_fallback(mocker: pytest.MockerFixture) -> None:
    """Test Application.__init__ with iconpath fallback."""
    mock_is_dir = mocker.patch.object(pathlib.Path, "is_dir", return_value=False)
    mock_display = mocker.patch.object(
        app_module.Gdk.Display, "get_default", return_value=MagicMock()
    )
    mock_icon_theme = mocker.patch.object(app_module.Gtk, "IconTheme")
    mock_theme = mock_icon_theme.get_for_display.return_value
    mock_theme.get_search_path.return_value = ["/usr/share"]
    # It should have prepended the fallback path to the search path
    Application()
    mock_is_dir.assert_called()
    mock_icon_theme.get_for_display.assert_called_once_with(mock_display.return_value)
    mock_theme.set_search_path.assert_called_with(
        ["/usr/share/scantpaper/icons", "/usr/share"]
    )


@pytest.mark.usefixtures("mock_deps")
def test_application_init_iconpath_in_package(mocker: pytest.MockerFixture) -> None:
    """Test Application.__init__ resolves icons from inside the package."""
    mocker.patch.object(pathlib.Path, "is_dir", return_value=True)
    mocker.patch.object(app_module.Gdk.Display, "get_default", return_value=MagicMock())
    mock_icon_theme = mocker.patch.object(app_module.Gtk, "IconTheme")
    mock_icon_theme.get_for_display().get_search_path.return_value = []
    Application()
    in_package = str((pathlib.Path(app_module.__file__).parent / "icons").resolve())
    mock_icon_theme.get_for_display().set_search_path.assert_called_with([in_package])


@pytest.mark.usefixtures("mock_deps")
def test_application_init_no_display(mocker: pytest.MockerFixture) -> None:
    """Test Application.__init__ without a display skips the icon theme."""
    mocker.patch.object(app_module.Gdk.Display, "get_default", return_value=None)
    mock_icon_theme = mocker.patch.object(app_module.Gtk, "IconTheme")

    Application()

    mock_icon_theme.get_for_display.assert_not_called()


@pytest.mark.usefixtures("mock_deps")
def test_application_do_startup(mocker: pytest.MockerFixture) -> None:
    """Test Application.do_startup."""
    app = Application()
    mock_do_startup = mocker.patch.object(app_module.Gtk.Application, "do_startup")
    app.do_startup()
    mock_do_startup.assert_called_with(app)


@pytest.mark.usefixtures("mock_deps")
def test_pyinstaller_path(mocker: pytest.MockerFixture) -> None:
    """Test icons are resolved from _MEIPASS when running as a PyInstaller bundle."""
    # Simulate the pyinstaller branch, where BASE_DIR is _MEIPASS
    mocker.patch.object(app_module, "BASE_DIR", "/fake/meipass")
    mocker.patch.object(pathlib.Path, "is_dir", return_value=True)
    mocker.patch.object(app_module.Gdk.Display, "get_default", return_value=MagicMock())
    mock_icon_theme = mocker.patch.object(app_module.Gtk, "IconTheme")
    mock_icon_theme.get_for_display().get_search_path.return_value = []
    Application()
    mock_icon_theme.get_for_display().set_search_path.assert_called_with(
        ["/fake/meipass/icons"]
    )


def test_script_entry_point() -> None:
    """Test that the script entry point calls main() when run as __main__."""
    with (
        patch("sys.argv", ["scantpaper", "--version"]),
        contextlib.suppress(SystemExit),
    ):
        runpy.run_module("scantpaper.app", run_name="__main__")


def test_parse_arguments_version(
    capsys: pytest.CaptureFixture[str], mocker: pytest.MockerFixture
) -> None:
    """Print the resolved version and exit."""
    mocker.patch.object(app_module, "VERSION", "4.0.4")
    with patch("sys.argv", ["scantpaper", "--version"]), pytest.raises(SystemExit):
        _parse_arguments()
    assert capsys.readouterr().out.strip() == f"{PROG_NAME} 4.0.4"


def test_parse_arguments_version_fallback(
    capsys: pytest.CaptureFixture[str], mocker: pytest.MockerFixture
) -> None:
    """Print the unknown-version fallback without raising."""
    mocker.patch.object(app_module, "VERSION", "unknown")
    with patch("sys.argv", ["scantpaper", "--version"]), pytest.raises(SystemExit):
        _parse_arguments()
    assert capsys.readouterr().out.strip() == f"{PROG_NAME} unknown"


def test_base_dir_frozen(mocker: pytest.MockerFixture) -> None:
    """BASE_DIR resolves to _MEIPASS when running as a frozen bundle."""
    original = app_module.BASE_DIR
    try:
        mocker.patch.object(sys, "frozen", value=True, create=True)
        mocker.patch.object(sys, "_MEIPASS", "/fake/meipass", create=True)
        importlib.reload(app_module)
        assert app_module.BASE_DIR == "/fake/meipass"
    finally:
        app_module.BASE_DIR = original


def test_handle_exception(mocker: pytest.MockerFixture) -> None:
    """Test _handle_exception."""
    mock_logger = mocker.patch("scantpaper.app.logging.getLogger")
    mock_critical = mock_logger.return_value.critical

    # Test standard exception
    exc_type, exc_value, exc_traceback = ValueError, ValueError("test"), None
    app_module._handle_exception(exc_type, exc_value, exc_traceback)
    mock_critical.assert_called_once()
    assert "Uncaught exception" in mock_critical.call_args[0][0]
    assert mock_critical.call_args[1]["exc_info"] == (
        exc_type,
        exc_value,
        exc_traceback,
    )

    # Test KeyboardInterrupt (should call original excepthook)
    mock_critical.reset_mock()
    with patch("sys.__excepthook__") as mock_orig_hook:
        exc_type = KeyboardInterrupt
        app_module._handle_exception(
            exc_type, cast("BaseException", cast("object", None)), None
        )
        mock_orig_hook.assert_called_once()
        mock_critical.assert_not_called()

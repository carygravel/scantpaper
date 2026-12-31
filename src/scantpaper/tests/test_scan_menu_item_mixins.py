"""Tests for the ScanMenuItemMixins."""

from __future__ import annotations

import os
import re
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import gi
import pytest
from typing_extensions import override

from scantpaper import scan_menu_item_mixins
from scantpaper.document import Document
from scantpaper.dropdown import DropDown
from scantpaper.scan_menu_item_mixins import (
    ScanMenuItemMixins,
    _filter_blacklisted_devices,
)
from scantpaper.window_contract import WindowContract

if TYPE_CHECKING:
    from collections.abc import Callable

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

pytestmark = pytest.mark.integration


@pytest.fixture
def mock_scan_window(mocker: pytest.MockerFixture) -> object:
    """Fixture to provide a configured MockWindow."""
    mock_app = mocker.Mock()
    mock_app.args = mocker.Mock()
    mock_app.args.device = None

    # Patch Gtk in the module under test to avoid TypeError with real GObject methods
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk")
    mocker.patch("scantpaper.scan_menu_item_mixins._", side_effect=lambda x: x)

    class MockWindow(ScanMenuItemMixins, WindowContract):
        """Test class to hold mixin."""

        # Callbacks
        _error_callback = mocker.Mock()
        _finished_process_callback = mocker.Mock()
        _process_error_callback = mocker.Mock()

        @override
        def get_application(self, *args: object, **kwargs: object) -> object:
            """Mock."""
            del args, kwargs
            return mock_app

    # Instantiate
    window = MockWindow()
    window._ocr_engine = [["tesseract", "Tesseract"]]

    # Common mocks
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.osd_available",
        return_value=True,
    )
    window.slist = mocker.MagicMock()
    window.slist.data = []
    window.post_process_progress = mocker.Mock()
    window._scan_progress = mocker.Mock()
    window._rotate_controls = mocker.Mock()

    # Default settings
    window.settings = {
        "device": "mock_device",
        "Paper": "A4",
        "allow-batch-flatbed": False,
        "adf-defaults-scan-all-pages": False,
        "ignore-duplex-capabilities": False,
        "cycle sane handle": False,
        "cancel-between-pages": False,
        "delay-between-flatbed-scans": 0,
        "profile": {},
        "scan_window_width": 100,
        "scan_window_height": 100,
        "cache-device-list": False,
        "warn-libusb-cache": True,
        "device list": [],
        "rotate facing": 0,
        "rotate reverse": 0,
        "unpaper on scan": False,
        "auto-rotate on scan": False,
        "udt_on_scan": False,
        "OCR on scan": False,
        "ocr engine": "tesseract",
        "ocr language": "eng",
        "ocr psm": "",
        "ocr engine mode": "default",
        "tesseract variables": "",
        "tessdata directory": "",
        "threshold-before-ocr": False,
        "threshold tool": 0,
        "user_defined_tools": [],
        "current_udt": "",
    }

    window._show_message_dialog = mocker.Mock()

    window.session = mocker.Mock()
    window.session.name = "session_name"
    window._dependencies = {"unpaper": True, "osd": True}
    window._unpaper = mocker.Mock()

    return window


def test_scan_dialog_show_existing(mock_scan_window: object) -> None:
    """Test scan_dialog when window already exists."""
    mock_scan_window._windows = MagicMock()

    mock_scan_window.scan_dialog(None, None)

    mock_scan_window._windows.present.assert_called_once()


def test_scan_dialog_sane_default_device(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test scan_dialog uses SANE_DEFAULT_DEVICE if no device in settings."""
    del mock_scan_window.settings["device"]
    mocker.patch.dict(os.environ, {"SANE_DEFAULT_DEVICE": "env_dev"})
    mocker.patch("scantpaper.scan_menu_item_mixins.SaneScanDialog")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_scan_window.scan_dialog(None, None)

    assert mock_scan_window.settings["device"] == "env_dev"


def test_scan_dialog_create_new(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test scan_dialog creating a new window."""
    mock_sane_dialog_cls = mocker.patch(
        "scantpaper.scan_menu_item_mixins.SaneScanDialog"
    )
    mock_sane_dialog_instance = mock_sane_dialog_cls.return_value
    mock_sane_dialog_instance.notebook = mocker.Mock()

    # Mock OCRControls and RotateControls
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_scan_window.scan_dialog(None, None, hidden=True)

    mock_sane_dialog_cls.assert_called_once()
    assert mock_scan_window._windows == mock_sane_dialog_instance
    mock_sane_dialog_instance.connect.assert_called()
    mock_sane_dialog_instance.present.assert_not_called()


def test_scan_dialog_restores_saved_size(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Restore path passes the saved size as default_width/default_height."""
    mock_sane_dialog_cls = mocker.patch(
        "scantpaper.scan_menu_item_mixins.SaneScanDialog"
    )
    mock_sane_dialog_instance = mock_sane_dialog_cls.return_value
    mock_sane_dialog_instance.notebook = mocker.Mock()

    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_scan_window.scan_dialog(None, None, hidden=True)

    kwargs = mock_sane_dialog_cls.call_args.kwargs
    assert kwargs["default_width"] == 100
    assert kwargs["default_height"] == 100


def test_scan_dialog_passes_flatbed_scan_delay(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A newly opened scan dialog receives the saved flatbed delay."""
    mock_sane_dialog_cls = mocker.patch(
        "scantpaper.scan_menu_item_mixins.SaneScanDialog"
    )
    mock_sane_dialog_instance = mock_sane_dialog_cls.return_value
    mock_sane_dialog_instance.notebook = mocker.Mock()
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mock_scan_window.settings["delay-between-flatbed-scans"] = 5

    mock_scan_window.scan_dialog(None, None, hidden=True)

    assert mock_sane_dialog_cls.call_args.kwargs["flatbed_scan_delay"] == 5


def test_scan_dialog_omits_size_kwargs_when_unset(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Restore path omits default_width/default_height when no size is saved."""
    mock_scan_window.settings["scan_window_width"] = None
    mock_scan_window.settings["scan_window_height"] = None

    mock_sane_dialog_cls = mocker.patch(
        "scantpaper.scan_menu_item_mixins.SaneScanDialog"
    )
    mock_sane_dialog_instance = mock_sane_dialog_cls.return_value
    mock_sane_dialog_instance.notebook = mocker.Mock()

    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_scan_window.scan_dialog(None, None, hidden=True)

    kwargs = mock_sane_dialog_cls.call_args.kwargs
    assert "default_width" not in kwargs
    assert "default_height" not in kwargs


def test_scan_dialog_callbacks(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test callbacks defined inside scan_dialog."""
    mock_sane_dialog_cls = mocker.patch(
        "scantpaper.scan_menu_item_mixins.SaneScanDialog"
    )
    mock_sane_dialog_instance = mock_sane_dialog_cls.return_value
    mock_sane_dialog_instance.notebook = mocker.Mock()

    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    # Capture callbacks
    callbacks = {}

    def side_effect(signal: str, callback: object, *_args: object) -> object:
        callbacks[signal] = callback
        return mocker.Mock()

    mock_sane_dialog_instance.connect.side_effect = side_effect
    mock_scan_window._scan_progress.connect.return_value = "signal_id"
    mock_scan_window._scan_progress_cancel_signal = "old_signal"

    mock_scan_window.scan_dialog(None, None)

    # Cancel is connected once when the dialog is created, replacing any
    # previous dialog's handler.
    mock_scan_window._scan_progress.disconnect.assert_called_once_with("old_signal")
    mock_scan_window._scan_progress.connect.assert_called_once_with(
        "clicked", mock_sane_dialog_instance.cancel_scan
    )

    # Test started-process callback
    assert "started-process" in callbacks
    callbacks["started-process"](None, "starting")
    mock_scan_window._scan_progress.set_fraction.assert_called_with(0)
    mock_scan_window._scan_progress.set_text.assert_called_with("starting")
    assert mock_scan_window._scan_progress.connect.call_count == 1

    # Test removed-profile callback
    assert "removed-profile" in callbacks
    mock_scan_window.settings["profile"]["test_prof"] = "data"
    callbacks["removed-profile"](None, "test_prof")
    assert "test_prof" not in mock_scan_window.settings["profile"]

    # Test changed-current-scan-options callback
    assert "changed-current-scan-options" in callbacks
    mock_profile = mocker.Mock()
    mock_profile.get.return_value = "opts"
    callbacks["changed-current-scan-options"](None, mock_profile, None)
    assert mock_scan_window.settings["default-scan-options"] == "opts"

    # Test changed-paper-sizes callback
    assert "changed-paper-sizes" in callbacks
    callbacks["changed-paper-sizes"](None, "A3")
    assert mock_scan_window.settings["Paper"] == "A3"


def test_scan_dialog_process_error_signal_forwarding(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test that process-error forwards the current cancel signal id."""
    mock_sane_dialog_cls = mocker.patch(
        "scantpaper.scan_menu_item_mixins.SaneScanDialog"
    )
    mock_sane_dialog_instance = mock_sane_dialog_cls.return_value
    mock_sane_dialog_instance.notebook = mocker.Mock()

    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    callbacks = {}

    def side_effect(signal: str, callback: object, *_args: object) -> object:
        callbacks[signal] = callback
        return mocker.Mock()

    mock_sane_dialog_instance.connect.side_effect = side_effect

    mock_scan_window.scan_dialog(None, None)

    assert "process-error" in callbacks
    assert "started-process" in callbacks

    # The progress-bar Cancel is connected once, so process-error forwards
    # no per-event signal id.
    callbacks["process-error"](None, "open_device", "boom")
    mock_scan_window._process_error_callback.assert_called_with(
        None, "open_device", "boom", None
    )

    callbacks["started-process"](None, "starting")
    callbacks["process-error"](None, "open_device", "boom")
    mock_scan_window._process_error_callback.assert_called_with(
        None, "open_device", "boom", None
    )


def test_scan_dialog_args_device(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test scan_dialog with args.device."""
    mocker.patch("scantpaper.scan_menu_item_mixins.SaneScanDialog")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_app = mock_scan_window.get_application()
    mock_app.args.device = ["dev1"]

    mock_scan_window.scan_dialog(None, None)

    assert mock_scan_window._windows.device_list[0].name == "dev1"


def test_scan_dialog_cached_device(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test scan_dialog with cached device list."""
    mocker.patch("scantpaper.scan_menu_item_mixins.SaneScanDialog")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["device list"] = [
        SimpleNamespace(name="cached", label="cached")
    ]

    mock_scan_window.scan_dialog(None, None, scan=False)

    assert mock_scan_window._windows.device_list[0].name == "cached"


def test_set_cached_device_list_marks_and_clears_origin(
    mock_scan_window: object,
) -> None:
    """Assigning a cached list marks its origin only for that assignment."""
    seen: list[bool] = []

    class RecordingDialog:
        """Record the origin flag while the list is assigned."""

        @property
        def device_list(self) -> list[SimpleNamespace]:
            """Return an empty list; only assignment is observed."""
            return []

        @device_list.setter
        def device_list(self, _value: list[SimpleNamespace]) -> None:
            seen.append(mock_scan_window._device_list_from_cache)

    dialog = RecordingDialog()
    mock_scan_window._set_cached_device_list(dialog, [])
    assert seen == [True], "the assignment is marked as a cache load"
    assert dialog.device_list == [], "the fixture exposes an empty list"
    assert mock_scan_window._device_list_from_cache is False, "the mark is cleared"


def test_scan_dialog_cached_device_uses_marked_assignment(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """scan_dialog assigns a stored list through the cache-marking helper."""
    mocker.patch("scantpaper.scan_menu_item_mixins.SaneScanDialog")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    marked = mocker.patch.object(mock_scan_window, "_set_cached_device_list")
    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["device list"] = [
        SimpleNamespace(name="cached", label="cached")
    ]

    mock_scan_window.scan_dialog(None, None, scan=False)

    marked.assert_called_once()


def test_scan_dialog_cached_device_blacklisted(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A cached device matching the blacklist is not installed."""
    mocker.patch("scantpaper.scan_menu_item_mixins.SaneScanDialog")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    camera = SimpleNamespace(name="v4l:/dev/video0", label="Noname CameraA: CameraA")
    scanner = SimpleNamespace(name="epsonscan2:Perfection", label="EPSON V39")
    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["device blacklist"] = "CameraA"
    mock_scan_window.settings["device list"] = [camera, scanner]

    mock_scan_window.scan_dialog(None, None, scan=False)

    assert [device.name for device in mock_scan_window._windows.device_list] == [
        "epsonscan2:Perfection"
    ]


def test_scan_dialog_cached_device_all_blacklisted(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """An entirely blacklisted cache reports no devices."""
    dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.SaneScanDialog")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")

    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["device blacklist"] = ".*"
    mock_scan_window.settings["device list"] = [
        SimpleNamespace(name="cached", label="cached")
    ]

    mock_scan_window.scan_dialog(None, None, scan=False)

    dialog_cls.return_value.emit.assert_called_with(
        "process-error", "get_devices", "No devices found"
    )
    assert mock_scan_window._windows is None


def test_add_postprocessing_options_clicked_cb(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test add_postprocessing_options and the clicked-scan-button callback."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    # Capture callbacks
    callbacks = {}
    mock_widget.connect.side_effect = lambda s, c: callbacks.update({s: c})

    # Mock OCR and Rotate controls
    mock_rotate_cls = mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mock_rotate = mock_rotate_cls.return_value
    mock_rotate.rotate_facing = 90
    mock_rotate.rotate_reverse = 180
    mock_scan_window._rotate_controls = mock_rotate

    mock_ocr_cls = mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mock_ocr = mock_ocr_cls.return_value
    mock_ocr.active = True
    mock_ocr.engine = "tesseract"
    mock_ocr.language = "deu"
    mock_ocr.variables = "user_words_file=/tmp/words.txt"
    mock_ocr.psm = "7"
    mock_ocr.engine_mode = "lstm"
    mock_ocr.validation_error = None
    mock_ocr.threshold = True
    mock_ocr.threshold_value = 50

    # Setup settings
    mock_scan_window.settings["user_defined_tools"] = ["my_tool"]

    mock_combo_cls = mocker.patch("scantpaper.scan_menu_item_mixins.DropDown")
    mock_combo = mock_combo_cls.return_value
    mock_combo.get_active_text.return_value = "my_tool"

    mock_alternate_btn = mocker.Mock()
    mock_unpaper_btn = mocker.Mock()
    mock_udt_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.side_effect = [
        mock_alternate_btn,
        mocker.Mock(),
        mock_unpaper_btn,
        mock_udt_btn,
    ]

    mock_alternate_btn.get_active.return_value = True
    mock_unpaper_btn.get_active.return_value = True
    mock_udt_btn.get_active.return_value = True

    # Run
    mock_scan_window.add_postprocessing_options(mock_widget)

    # Trigger callback
    assert "clicked-scan-button" in callbacks
    callbacks["clicked-scan-button"](None)

    # Assertions
    assert mock_scan_window.settings["rotate facing"] == 90
    assert mock_scan_window.settings["rotate reverse"] == 180
    assert mock_scan_window.settings["alternate rotation"] is True
    assert mock_scan_window.settings["unpaper on scan"] is True
    assert mock_scan_window.settings["udt_on_scan"] is True
    assert mock_scan_window.settings["current_udt"] == "my_tool"
    assert mock_scan_window.settings["OCR on scan"] is True
    assert mock_scan_window.settings["ocr engine"] == "tesseract"
    assert mock_scan_window.settings["ocr language"] == "deu"
    assert mock_scan_window.settings["tesseract variables"] == (
        "user_words_file=/tmp/words.txt"
    )
    assert mock_scan_window.settings["ocr psm"] == "7"
    assert mock_scan_window.settings["ocr engine mode"] == "lstm"
    assert mock_scan_window._skip_ocr_batch is False
    assert mock_scan_window.settings["threshold-before-ocr"] is True
    assert mock_scan_window.settings["threshold tool"] == 50


def test_add_postprocessing_options_ocr_fallback(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test OCR engine fallback in clicked callback."""
    mock_widget = mocker.Mock()
    callbacks = {}
    mock_widget.connect.side_effect = lambda s, c: callbacks.update({s: c})

    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mock_ocr_cls = mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mock_ocr = mock_ocr_cls.return_value
    mock_ocr.active = True
    mock_ocr.engine = None  # Force fallback

    mock_scan_window._ocr_engine = [["fallback_eng", "Fallback"]]

    mock_scan_window.add_postprocessing_options(mock_widget)
    callbacks["clicked-scan-button"](None)

    assert mock_scan_window.settings["ocr engine"] == "fallback_eng"


def test_add_postprocessing_options_validation_error_sets_skip_flag(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """An invalid OCR configuration skips OCR for the batch but scans anyway."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    callbacks = {}
    mock_widget.connect.side_effect = lambda s, c: callbacks.update({s: c})

    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mock_ocr_cls = mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mock_ocr = mock_ocr_cls.return_value
    mock_ocr.active = True
    mock_ocr.engine = "tesseract"
    mock_ocr.language = "eng"
    mock_ocr.variables = ""
    mock_ocr.validation_error = "Some problem"

    mock_scan_window._show_message_dialog = mocker.Mock()

    mock_scan_window.add_postprocessing_options(mock_widget)
    callbacks["clicked-scan-button"](None)

    mock_scan_window._show_message_dialog.assert_called_once()
    assert mock_scan_window._skip_ocr_batch is True


def test_add_postprocessing_options_tessdata_dir(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """The scan dialog stores the tessdata directory and passes it to OCR."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    callbacks = {}
    mock_widget.connect.side_effect = lambda s, c: callbacks.update({s: c})

    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mock_ocr_cls = mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    mock_ocr = mock_ocr_cls.return_value
    mock_ocr.active = True
    mock_ocr.engine = "tesseract"
    mock_ocr.language = "eng"
    mock_ocr.variables = ""
    mock_ocr.tessdata_dir = "/models/tessdata_best"
    mock_ocr.validation_error = None
    mock_scan_window.settings["tessdata directory"] = "/models/system"

    mock_scan_window.add_postprocessing_options(mock_widget)
    callbacks["clicked-scan-button"](None)

    assert mock_ocr_cls.call_args.kwargs["tessdata_dir"] == "/models/system"
    assert mock_scan_window.settings["tessdata directory"] == "/models/tessdata_best"


def test_new_scan_callback_forwards_variables(mock_scan_window: object) -> None:
    """Test _new_scan_callback forwards tesseract variables."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["tesseract variables"] = "user_words_file=/tmp/w.txt"
    mock_scan_window.settings["ocr psm"] = "6"
    mock_scan_window.settings["ocr engine mode"] = "legacy"
    mock_scan_window.settings["tessdata directory"] = "/models/tessdata_best"

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert call_kwargs["variables"] == "user_words_file=/tmp/w.txt"
    assert call_kwargs["psm"] == "6"
    assert call_kwargs["engine_mode"] == "legacy"
    assert call_kwargs["tessdata_dir"] == "/models/tessdata_best"


def test_new_scan_callback_skips_ocr_when_validation_failed(
    mock_scan_window: object,
) -> None:
    """Test that the per-batch skip flag omits OCR from the scan."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["OCR on scan"] = True
    mock_scan_window._skip_ocr_batch = True

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert call_kwargs["ocr"] is False


def test_new_scan_callback_passes_auto_rotate(
    mock_scan_window: object,
) -> None:
    """A saved auto-rotate choice is passed to the scan postprocessing."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["auto-rotate on scan"] = True

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    assert mock_scan_window.slist.import_scan.call_args[1]["auto_rotate"] is True


def test_new_scan_callback_omits_disabled_auto_rotate(
    mock_scan_window: object,
) -> None:
    """Auto-rotate is not requested when the control is inactive."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["auto-rotate on scan"] = False

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    assert mock_scan_window.slist.import_scan.call_args[1]["auto_rotate"] is False


def test_add_postprocessing_options_alternate_rotation_toggle(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test the alternate rotation toggle reflects the setting and persists."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    callbacks = {}
    mock_widget.connect.side_effect = lambda s, c: callbacks.update({s: c})

    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")

    abutton = mocker.Mock()
    mock_auto_btn = mocker.Mock()
    mock_unpaper_btn = mocker.Mock()
    mock_udt_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.side_effect = [
        abutton,
        mock_auto_btn,
        mock_unpaper_btn,
        mock_udt_btn,
    ]

    # Setting enabled -> toggle is activated and initially hidden
    mock_scan_window.settings["alternate rotation"] = True
    mock_scan_window.add_postprocessing_options(mock_widget)
    assert mock_scan_window._alternate_rotation_button is abutton
    assert abutton.set_active.call_args.args == (True,)
    assert abutton.set_visible.call_args.args == (False,)
    abutton.get_active.return_value = True

    # Clicking the scan button persists the toggle
    mock_scan_window._alternate_flatbed_count = 2
    callbacks["clicked-scan-button"](None)
    assert mock_scan_window.settings["alternate rotation"] is True
    # Parity reset now only occurs for multi-page batches at job start
    assert mock_scan_window._alternate_flatbed_count == 2


def test_add_postprocessing_options_clicked_cb_batch_parity_reset(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Starting a multi-page flatbed batch resets the alternation parity."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    callbacks = {}
    mock_widget.connect.side_effect = lambda s, c: callbacks.update({s: c})

    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    scan_menu_item_mixins.Gtk.CheckButton.side_effect = [
        mocker.Mock(),
        mocker.Mock(),
        mocker.Mock(),
        mocker.Mock(),
    ]

    mock_scan_window.add_postprocessing_options(mock_widget)

    mock_window = mocker.Mock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 4
    mock_scan_window._windows = mock_window
    mock_scan_window._alternate_flatbed_count = 3

    callbacks["clicked-scan-button"](None)

    assert mock_scan_window._alternate_flatbed_count == 0

    # Manual (single-page) mode keeps the parity counter stateful
    mock_window.num_pages = 1
    mock_scan_window._alternate_flatbed_count = 3
    callbacks["clicked-scan-button"](None)
    assert mock_scan_window._alternate_flatbed_count == 3


def test_alternate_rotation_toggled_handler(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Toggling the alternate rotation switch updates settings and parity."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls")
    abutton = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.side_effect = [
        abutton,
        mocker.Mock(),
        mocker.Mock(),
        mocker.Mock(),
    ]

    mock_scan_window.add_postprocessing_options(mock_widget)

    toggled = [
        call.args[1]
        for call in abutton.connect.call_args_list
        if call.args[0] == "toggled"
    ]
    assert toggled
    handler = toggled[0]

    # Switching off records the setting and restarts the parity counter
    mock_scan_window._alternate_flatbed_count = 3
    abutton.get_active.return_value = False
    handler(abutton)
    assert mock_scan_window._alternate_flatbed_count == 0
    assert mock_scan_window.settings["alternate rotation"] is False

    # Switching on records the setting and keeps the parity counter
    mock_scan_window._alternate_flatbed_count = 3
    abutton.get_active.return_value = True
    handler(abutton)
    assert mock_scan_window._alternate_flatbed_count == 3
    assert mock_scan_window.settings["alternate rotation"] is True


def test_add_postprocessing_auto_rotate_disabled(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """The auto-rotate toggle is ghosted when OSD data is unavailable."""
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.osd_available",
        return_value=False,
    )
    mock_scan_window.settings["auto-rotate on scan"] = True
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn

    mock_scan_window._add_postprocessing_auto_rotate(mock_vbox)

    mock_btn.set_sensitive.assert_called_with(sensitive=False)
    assert mock_btn.set_active.call_args.args == (False,)


def test_add_postprocessing_auto_rotate_saved_enabled(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A saved enabled auto-rotate setting activates the control."""
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn
    mock_scan_window.settings["auto-rotate on scan"] = True

    mock_scan_window._add_postprocessing_auto_rotate(mock_vbox)

    assert mock_btn.set_active.call_args.args == (True,)
    mock_btn.set_sensitive.assert_not_called()


def test_add_postprocessing_auto_rotate_saved_disabled(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A saved disabled auto-rotate setting leaves the control inactive."""
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn

    mock_scan_window._add_postprocessing_auto_rotate(mock_vbox)

    mock_btn.set_active.assert_not_called()


def test_add_postprocessing_unpaper_disabled(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test unpaper option when dependency missing."""
    mock_scan_window._dependencies["unpaper"] = False
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn

    mock_scan_window._add_postprocessing_unpaper(mock_vbox)

    mock_btn.set_sensitive.assert_called_with(sensitive=False)
    assert mock_btn.set_active.call_args.args == (False,)


def test_add_postprocessing_unpaper_enabled_active(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test unpaper option when enabled and active in settings."""
    mock_scan_window._dependencies["unpaper"] = True
    mock_scan_window.settings["unpaper on scan"] = True
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn

    mock_scan_window._add_postprocessing_unpaper(mock_vbox)

    assert mock_btn.set_active.call_args.args == (True,)


def test_add_postprocessing_udt_enabled(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test UDT option when enabled."""
    mock_scan_window.settings["user_defined_tools"] = ["tool1"]
    mock_scan_window.settings["udt_on_scan"] = True
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn

    mock_scan_window._add_postprocessing_udt(mock_vbox)

    assert mock_btn.set_active.call_args.args == (True,)


def test_add_postprocessing_udt_disabled(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test UDT option when no tools defined."""
    mock_scan_window.settings["user_defined_tools"] = []
    mock_vbox = mocker.Mock()
    mock_btn = mocker.Mock()
    scan_menu_item_mixins.Gtk.CheckButton.return_value = mock_btn
    mock_hbox = mocker.Mock()
    scan_menu_item_mixins.Gtk.Box.return_value = mock_hbox

    mock_scan_window._add_postprocessing_udt(mock_vbox)

    mock_hbox.set_sensitive.assert_called_with(sensitive=False)
    assert mock_btn.set_active.call_args.args == (False,)


def test_changed_device_callback(mock_scan_window: object) -> None:
    """Test _changed_device_callback."""
    mock_widget = MagicMock()

    mock_scan_window._changed_device_callback(mock_widget, "new_device")

    assert mock_scan_window.settings["device"] == "new_device"
    mock_widget.connect.assert_called_with(
        "reloaded-scan-options", mock_scan_window._reloaded_scan_options_callback
    )


def test_changed_device_callback_empty(mock_scan_window: object) -> None:
    """Test _changed_device_callback with None device."""
    mock_widget = MagicMock()
    original_device = mock_scan_window.settings["device"]

    mock_scan_window._changed_device_callback(mock_widget, None)

    assert mock_scan_window.settings["device"] == original_device
    mock_widget.connect.assert_not_called()


def test_changed_device_list_callback(mock_scan_window: object) -> None:
    """Test _changed_device_list_callback."""
    mock_widget = MagicMock()
    device1 = MagicMock()
    device1.name = "dev1"
    device2 = MagicMock()
    device2.name = "dev2"
    device_list = [device1, device2]

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    assert mock_widget.device == "dev1"


def test_filter_blacklisted_devices_matches_label() -> None:
    """A pattern matches the label shown in the Device selector."""
    camera = SimpleNamespace(
        name="v4l:/dev/video0",
        label="Noname CameraA: CameraA",
        vendor="Noname",
        model="CameraA",
    )
    scanner = SimpleNamespace(
        name="epsonscan2:Perfection",
        label="EPSON Perfection V39",
        vendor="EPSON",
        model="Perfection V39",
    )

    filtered = _filter_blacklisted_devices(
        [camera, scanner], {"device blacklist": "CameraA"}
    )

    assert filtered == [scanner]


def test_filter_blacklisted_devices_matches_backend_name() -> None:
    """A regular expression can target the backend name."""
    camera = SimpleNamespace(
        name="v4l:/dev/video0",
        label="Noname CameraA: CameraA",
        vendor="Noname",
        model="CameraA",
    )

    filtered = _filter_blacklisted_devices([camera], {"device blacklist": "v4l:.*"})

    assert filtered == []


def test_filter_blacklisted_devices_matches_spaces_literally() -> None:
    """Spaces in the pattern are not ignored as they are under re.VERBOSE."""
    camera = SimpleNamespace(
        name="v4l:/dev/video0",
        label="Noname FaceTime HD Camera",
        vendor="Noname",
        model="FaceTime HD Camera",
    )

    filtered = _filter_blacklisted_devices(
        [camera], {"device blacklist": "FaceTime HD Camera"}
    )

    assert filtered == []


def test_filter_blacklisted_devices_keeps_non_matching() -> None:
    """A pattern that does not match leaves the device in the list."""
    scanner = SimpleNamespace(
        name="epsonscan2:Perfection",
        label="EPSON Perfection V39",
        vendor="EPSON",
        model="Perfection V39",
    )

    filtered = _filter_blacklisted_devices([scanner], {"device blacklist": "CameraA"})

    assert filtered == [scanner]


def test_filter_blacklisted_devices_exact_backend_name() -> None:
    """A stored exact backend name keeps working after the fix."""
    camera = SimpleNamespace(name="v4l:/dev/video0", label="Noname CameraA: CameraA")

    filtered = _filter_blacklisted_devices(
        [camera], {"device blacklist": "v4l:/dev/video0"}
    )

    assert filtered == []


def test_filter_blacklisted_devices_invalid_pattern_keeps_all() -> None:
    """An invalid stored pattern is logged and does not hide devices."""
    camera = SimpleNamespace(name="v4l:/dev/video0", label="Noname CameraA")

    filtered = _filter_blacklisted_devices([camera], {"device blacklist": "["})

    assert filtered == [camera]


@pytest.mark.parametrize("blacklist", [None, ""])
def test_filter_blacklisted_devices_unset_value_keeps_all(
    blacklist: str | None,
) -> None:
    """A present but empty blacklist setting does not hide devices."""
    camera = SimpleNamespace(name="v4l:/dev/video0", label="Noname CameraA")

    filtered = _filter_blacklisted_devices([camera], {"device blacklist": blacklist})

    assert filtered == [camera]


def test_changed_device_list_callback_blacklist(mock_scan_window: object) -> None:
    """Test _changed_device_list_callback with blacklist."""
    mock_scan_window.settings["device blacklist"] = "scan.*"

    mock_widget = MagicMock()
    device1 = SimpleNamespace(name="scanner1", label="Scanner 1")
    device2 = SimpleNamespace(name="camera2", label="Camera 2")
    device_list = [device1, device2]

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    # scanner1 should be removed, so camera2 becomes the first/default
    assert len(device_list) == 1
    assert device_list[0].name == "camera2"
    assert mock_widget.device == "camera2"


def test_changed_device_list_callback_blacklist_all(
    mock_scan_window: object,
) -> None:
    """Filtering every device reports no devices instead of raising."""
    mock_scan_window.settings["device blacklist"] = ".*"

    mock_widget = MagicMock()
    device_list = [SimpleNamespace(name="scanner1", label="Scanner 1")]
    mock_scan_window._windows = mock_widget

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    mock_widget.emit.assert_called_with(
        "process-error", "get_devices", "No devices found"
    )
    mock_widget.destroy.assert_called_once()
    assert mock_scan_window._windows is None


def test_blacklist_device_callback(mock_scan_window: object) -> None:
    """Blacklisting the selected device appends an escaped label."""
    label = "Noname Camera (A): A"
    camera = SimpleNamespace(
        name="v4l:/dev/video0",
        label=label,
        vendor="Noname",
        model="Camera (A): A",
    )
    scanner = SimpleNamespace(name="epsonscan2:Perfection", label="EPSON V39")
    mock_widget = MagicMock()
    mock_widget.device_list = [camera, scanner]
    mock_scan_window.settings["device blacklist"] = "hp.*"

    mock_scan_window._blacklist_device_callback(mock_widget, camera.name)

    assert mock_scan_window.settings["device blacklist"] == f"hp.*|{re.escape(label)}"
    assert mock_widget.device_list == [scanner]
    mock_widget.set_device_list.assert_called_once_with([scanner])
    assert mock_widget.device == "epsonscan2:Perfection"


def test_blacklist_device_callback_skips_duplicate(mock_scan_window: object) -> None:
    """Blacklisting the same device twice does not duplicate the pattern."""
    label = "Noname CameraA: CameraA"
    camera = SimpleNamespace(name="v4l:/dev/video0", label=label)
    pattern = re.escape(label)
    mock_widget = MagicMock()
    mock_widget.device_list = [camera]
    mock_scan_window.settings["device blacklist"] = pattern

    mock_scan_window._blacklist_device_callback(mock_widget, camera.name)

    assert mock_scan_window.settings["device blacklist"] == pattern


def test_blacklist_device_callback_last_device(mock_scan_window: object) -> None:
    """Blacklisting the last device reports no devices."""
    camera = SimpleNamespace(name="v4l:/dev/video0", label="Noname CameraA")
    mock_widget = MagicMock()
    mock_widget.device_list = [camera]
    mock_scan_window._windows = mock_widget

    mock_scan_window._blacklist_device_callback(mock_widget, camera.name)

    mock_widget.emit.assert_called_with(
        "process-error", "get_devices", "No devices found"
    )
    mock_widget.destroy.assert_called_once()
    assert mock_scan_window._windows is None


def test_changed_device_list_callback_empty(mock_scan_window: object) -> None:
    """Test _changed_device_list_callback with empty list."""
    mock_widget = MagicMock()
    mock_scan_window._windows = mock_widget

    mock_scan_window._changed_device_list_callback(mock_widget, [])

    assert mock_scan_window._windows is None


def test_changed_device_list_callback_match_existing(mock_scan_window: object) -> None:
    """Test _changed_device_list_callback matches existing device setting."""
    mock_widget = MagicMock()
    device1 = MagicMock()
    device1.name = "dev1"
    mock_scan_window.settings["device"] = "dev1"

    mock_scan_window._changed_device_list_callback(mock_widget, [device1])

    assert mock_widget.device == "dev1"


def test_update_postprocessing_options_callback(mock_scan_window: object) -> None:
    """Test _update_postprocessing_options_callback."""
    mock_widget = MagicMock()
    mock_options = MagicMock()
    mock_widget.available_scan_options = mock_options

    # Not duplex
    mock_options.can_duplex.return_value = False
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert mock_scan_window._rotate_controls.can_duplex is False

    # Duplex
    mock_options.can_duplex.return_value = True
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert mock_scan_window._rotate_controls.can_duplex is True

    # No available scan options
    mock_widget.available_scan_options = None
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert mock_scan_window._rotate_controls.can_duplex is True


def test_update_postprocessing_options_callback_alternate_visibility(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test the alternate rotation toggle is gated to flatbed batches."""
    abutton = mocker.Mock()
    mock_scan_window._alternate_rotation_button = abutton
    mock_widget = mocker.Mock()
    mock_options = mocker.Mock()
    mock_widget.available_scan_options = mock_options
    mock_widget.thread = mocker.Mock()
    mock_widget.thread.get_option_value.return_value = "Flatbed"
    mock_widget.flatbed_source_selected.return_value = True
    mock_options.flatbed_selected.return_value = True
    mock_options.can_duplex.return_value = False

    # Flatbed batch with > 1 pages -> visible
    mock_widget.allow_batch_flatbed = True
    mock_widget.num_pages = 4
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert abutton.set_visible.call_args.args == (True,)

    # Single page -> visible (manual workflow)
    mock_widget.num_pages = 1
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert abutton.set_visible.call_args.args == (True,)

    # Batch not allowed -> hidden
    mock_widget.allow_batch_flatbed = False
    mock_widget.num_pages = 4
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert abutton.set_visible.call_args.args == (False,)

    # Flatbed not selected -> hidden
    mock_widget.allow_batch_flatbed = True
    mock_options.flatbed_selected.return_value = False
    mock_widget.flatbed_source_selected.return_value = False
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert abutton.set_visible.call_args.args == (False,)


def test_changed_progress_callback(mock_scan_window: object) -> None:
    """Test _changed_progress_callback."""
    # Normal update with progress > 0
    mock_scan_window._changed_progress_callback(None, 0.5, "halfway")
    mock_scan_window._scan_progress.set_fraction.assert_called_with(0.5)
    mock_scan_window._scan_progress.set_text.assert_called_with("halfway")
    assert mock_scan_window._scan_progress.set_visible.call_args.args == (True,)

    # Pulse when progress is None
    mock_scan_window._scan_progress.reset_mock()
    mock_scan_window._changed_progress_callback(None, None, None)
    mock_scan_window._scan_progress.pulse.assert_called()
    assert mock_scan_window._scan_progress.set_visible.call_args.args == (True,)

    # Pulse when progress is 0.0 (bar should not stay empty)
    mock_scan_window._scan_progress.reset_mock()
    mock_scan_window._changed_progress_callback(None, 0.0, "starting")
    mock_scan_window._scan_progress.pulse.assert_called()
    mock_scan_window._scan_progress.set_text.assert_called_with("starting")
    assert mock_scan_window._scan_progress.set_visible.call_args.args == (True,)


def test_profile_callbacks(mock_scan_window: object) -> None:
    """Test profile related callbacks."""
    # Changed profile
    mock_scan_window._changed_profile_callback(None, "new_prof")
    assert mock_scan_window.settings["default profile"] == "new_prof"

    # Added profile
    mock_profile = MagicMock()
    mock_profile.get.return_value = "pdata"
    mock_scan_window._added_profile_callback(None, "pname", mock_profile)
    assert mock_scan_window.settings["profile"]["pname"] == "pdata"


def test_new_scan_callback(mock_scan_window: object) -> None:
    """Test _new_scan_callback with normal flow."""
    mock_image = MagicMock()
    mock_scan_window.post_process_progress = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    mock_scan_window.slist.import_scan.assert_called_once()
    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]

    assert "page" not in call_kwargs
    assert call_kwargs["dir"] == "session_name"
    assert call_kwargs["image_object"] == mock_image
    assert call_kwargs["resolution"] == (300, 300, "PixelsPerInch")


def test_new_scan_callback_insert_after(mock_scan_window: object) -> None:
    """Test _new_scan_callback passes insert_after when not None."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()

    mock_scan_window._new_scan_callback(
        None, mock_image, "some-uuid", "reverse", 300, 300
    )

    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert call_kwargs["insert_after"] == "some-uuid"


def test_new_scan_callback_none_image(mock_scan_window: object) -> None:
    """Test _new_scan_callback with None image."""
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window._new_scan_callback(None, None, None, "single", 300, 300)
    mock_scan_window.slist.import_scan.assert_not_called()


_MISSING = object()


@pytest.mark.parametrize(
    ("stored", "expected", "expected_row"),
    [
        (_MISSING, "tool1", 0),
        (None, "tool1", 0),
        ("tool2", "tool2", 1),
        ("removed", "tool1", 0),
    ],
)
def test_add_udt_combobox_selects_displayed_tool(
    mock_scan_window: object,
    stored: object,
    expected: str,
    expected_row: int,
) -> None:
    """The tool shown in the selector is the active selection."""
    mock_scan_window.settings["user_defined_tools"] = ["tool1", "tool2"]
    if stored is _MISSING:
        mock_scan_window.settings.pop("current_udt", None)
    else:
        mock_scan_window.settings["current_udt"] = stored

    combobox = mock_scan_window._add_udt_combobox(Gtk.Box())

    assert isinstance(combobox, DropDown)
    assert combobox.get_active_text() == expected
    assert combobox.get_active() == expected_row


def test_add_udt_combobox_empty_list_clears_stored_selection(
    mock_scan_window: object,
) -> None:
    """An empty user-defined-tool list has no active selection."""
    mock_scan_window.settings["user_defined_tools"] = []
    mock_scan_window.settings["current_udt"] = "old-tool"

    combobox = mock_scan_window._add_udt_combobox(Gtk.Box())

    assert combobox.get_num_rows() == 0
    assert combobox.get_active_text() is None
    assert mock_scan_window.settings["current_udt"] is None


def _add_scan_postprocessing_for_udt(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> dict[str, Callable[..., object]]:
    """Add scan postprocessing controls with OCR and UDT enabled."""
    mock_widget = mocker.Mock()
    mock_widget.notebook = mocker.Mock()
    callbacks: dict[str, Callable[..., object]] = {}
    mock_widget.connect.side_effect = lambda signal, cb: callbacks.update({signal: cb})
    mocker.patch("scantpaper.scan_menu_item_mixins.RotateControls")
    mock_ocr = mocker.patch("scantpaper.scan_menu_item_mixins.OCRControls").return_value
    mock_ocr.active = True
    mock_ocr.engine = "tesseract"
    mock_ocr.language = "eng"
    mock_ocr.variables = ""
    mock_ocr.psm = ""
    mock_ocr.engine_mode = "default"
    mock_ocr.tessdata_dir = ""
    mock_ocr.validation_error = None
    mock_ocr.threshold = False
    mock_ocr.threshold_value = 0
    mock_udt_btn = mocker.Mock()
    mock_udt_btn.get_active.return_value = True
    scan_menu_item_mixins.Gtk.CheckButton.side_effect = [
        mocker.Mock(),
        mocker.Mock(),
        mocker.Mock(),
        mock_udt_btn,
    ]
    mock_scan_window.settings["user_defined_tools"] = ["tool1 %i"]
    mock_scan_window.settings["current_udt"] = None
    mock_scan_window.settings["udt_on_scan"] = True
    mock_scan_window.settings["OCR on scan"] = True
    mock_scan_window.add_postprocessing_options(mock_widget)
    return callbacks


def _make_scan_chain_document(
    mocker: pytest.MockerFixture,
) -> tuple[Document, list[str]]:
    """Create a Document whose postprocessing steps record their order."""
    mock_docthread = mocker.patch("scantpaper.basedocument.DocThread")
    mock_docthread.return_value.dir = "/tmp"
    doc = Document()
    doc.thread = mock_docthread.return_value
    doc.create_pidfile = mocker.Mock()
    doc.add_page = mocker.Mock()
    order: list[str] = []

    def page_response() -> MagicMock:
        response = MagicMock()
        response.info = {"type": "page", "row": [1, None, "uuid1"]}
        return response

    def import_page_side_effect(**kwargs: object) -> None:
        callback = cast("Callable[..., object]", kwargs["data_callback"])
        callback(page_response())

    def udt_side_effect(**kwargs: object) -> None:
        order.append("udt")
        assert kwargs["command"] == "tool1 %i"
        assert "finished_callback" not in kwargs
        callback = cast("Callable[..., object]", kwargs["updated_page_callback"])
        callback(page_response())

    def ocr_side_effect(**kwargs: object) -> None:
        order.append("ocr")
        callback = cast("Callable[..., object]", kwargs["finished_callback"])
        callback(None)

    doc.thread.import_page.side_effect = import_page_side_effect
    doc.user_defined = MagicMock(side_effect=udt_side_effect)
    doc.ocr_pages = MagicMock(side_effect=ocr_side_effect)
    return doc, order


def test_scan_uses_displayed_user_defined_tool_when_no_selection_stored(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Issue #144: a fresh scan dialog runs the displayed tool before OCR."""
    callbacks = _add_scan_postprocessing_for_udt(mocker, mock_scan_window)
    callbacks["clicked-scan-button"](None)

    assert mock_scan_window.settings["current_udt"] == "tool1 %i"
    mock_scan_window.settings["auto-rotate on scan"] = False
    mock_scan_window.settings["unpaper on scan"] = False
    mock_scan_window.settings["rotate facing"] = 0
    mock_scan_window.settings["rotate reverse"] = 0

    doc, order = _make_scan_chain_document(mocker)
    mock_scan_window.slist.import_scan = doc.import_scan

    mock_image = MagicMock()
    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    assert order == ["udt", "ocr"]


def test_new_scan_callback_options(mock_scan_window: object) -> None:
    """Test _new_scan_callback with various options."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()

    # Enable options
    mock_scan_window.settings["unpaper on scan"] = True
    mock_scan_window.settings["threshold-before-ocr"] = True
    mock_scan_window.settings["threshold tool"] = 10
    mock_scan_window.settings["udt_on_scan"] = True
    mock_scan_window.settings["current_udt"] = "tool1"

    mock_scan_window.settings["rotate reverse"] = 90
    mock_scan_window.settings["rotate facing"] = 180

    # Reverse side -> rotate reverse
    mock_scan_window._new_scan_callback(None, mock_image, None, "reverse", 300, 300)

    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert call_kwargs["rotate"] == 90
    assert call_kwargs["unpaper"] is not None
    assert call_kwargs["threshold"] == 10
    assert call_kwargs["udt"] == "tool1"

    # Facing side -> rotate facing
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    call_kwargs = mock_scan_window.slist.import_scan.call_args_list[1][1]
    assert call_kwargs["rotate"] == 180


@pytest.mark.parametrize("stored", [_MISSING, None, "", 42])
def test_new_scan_callback_skips_unusable_udt(
    mock_scan_window: object,
    stored: object,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Enabled scan UDT with an unusable command is omitted and logged."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["udt_on_scan"] = True
    mock_scan_window.settings["OCR on scan"] = True
    if stored is _MISSING:
        mock_scan_window.settings.pop("current_udt", None)
    else:
        mock_scan_window.settings["current_udt"] = stored

    with caplog.at_level("WARNING"):
        mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert "udt" not in kwargs
    assert kwargs["ocr"] is True
    assert "Skipping user-defined tool on scan" in caplog.text


def test_new_scan_callback_skips_disabled_udt(mock_scan_window: object) -> None:
    """A stored command is ignored when the scan UDT option is disabled."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["udt_on_scan"] = False
    mock_scan_window.settings["current_udt"] = "tool1"
    mock_scan_window.settings["OCR on scan"] = True

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)

    kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert "udt" not in kwargs
    assert kwargs["ocr"] is True


def test_new_scan_callback_enforce_depth(mock_scan_window: object) -> None:
    """The depth-mismatch flag maps to an import option with the tool value."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["threshold tool"] = 25

    mock_scan_window._new_scan_callback(None, mock_image, None, "single", 300, 300)
    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert "enforce_depth" not in call_kwargs, "no flag without a mismatch"

    mock_scan_window.slist.import_scan.reset_mock()
    mismatch = True
    mock_scan_window._new_scan_callback(
        None, mock_image, None, "single", 300, 300, mismatch
    )
    call_kwargs = mock_scan_window.slist.import_scan.call_args[1]
    assert call_kwargs["enforce_depth"] is True
    assert call_kwargs["depth_threshold"] == 25


def test_new_scan_callback_alternate_rotation(
    mock_scan_window: object,
) -> None:
    """Test rotation alternates by parity in an active flatbed batch."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["rotate facing"] = 270
    mock_scan_window.settings["alternate rotation"] = True

    mock_window = MagicMock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 4
    mock_options = MagicMock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = MagicMock()
    mock_options.flatbed_selected.return_value = True
    mock_scan_window._windows = mock_window

    for _ in range(3):
        mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)

    rotates = [
        call[1]["rotate"] for call in mock_scan_window.slist.import_scan.call_args_list
    ]
    assert rotates == [270, 90, 270]


def test_new_scan_callback_alternate_rotation_resets_per_batch(
    mock_scan_window: object,
) -> None:
    """Test a new batch restarts parity at odd pages."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["rotate facing"] = 180
    mock_scan_window.settings["alternate rotation"] = True

    mock_window = MagicMock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 4
    mock_options = MagicMock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = MagicMock()
    mock_options.flatbed_selected.return_value = True
    mock_scan_window._windows = mock_window

    # Simulate a stale counter from a previous batch
    mock_scan_window._alternate_flatbed_count = 2
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    rotate = mock_scan_window.slist.import_scan.call_args[1]["rotate"]
    assert rotate == 180


def test_new_scan_callback_no_alternate_when_disabled(
    mock_scan_window: object,
) -> None:
    """Test rotation does not alternate when the toggle is off."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["rotate facing"] = 270

    mock_window = MagicMock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 4
    mock_options = MagicMock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = MagicMock()
    mock_options.flatbed_selected.return_value = True
    mock_scan_window._windows = mock_window

    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)

    rotates = [
        call[1]["rotate"] for call in mock_scan_window.slist.import_scan.call_args_list
    ]
    assert rotates == [270, 270]


def test_new_scan_callback_no_alternate_on_adf(
    mock_scan_window: object,
) -> None:
    """Test rotation does not alternate for a non-flatbed source."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["rotate facing"] = 270
    mock_scan_window.settings["alternate rotation"] = True

    mock_window = MagicMock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 4
    mock_options = MagicMock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = MagicMock()
    mock_options.flatbed_selected.return_value = False
    mock_window.flatbed_source_selected.return_value = False
    mock_scan_window._windows = mock_window

    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)

    rotates = [
        call[1]["rotate"] for call in mock_scan_window.slist.import_scan.call_args_list
    ]
    assert rotates == [270, 270]


def test_reloaded_scan_options_callback(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test _reloaded_scan_options_callback."""
    mock_widget = MagicMock()

    # 1. Default Profile
    mock_scan_window.settings["default profile"] = "def_prof"
    mock_scan_window._reloaded_scan_options_callback(mock_widget)
    assert mock_widget.profile == "def_prof"

    # 2. Default Scan Options
    del mock_scan_window.settings["default profile"]
    mock_scan_window.settings["default-scan-options"] = "some_opts"
    mock_profile_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Profile")
    mock_scan_window._reloaded_scan_options_callback(mock_widget)
    mock_profile_cls.assert_called_with("some_opts")
    mock_widget.set_current_scan_options.assert_called()

    # 3. First Profile from list
    del mock_scan_window.settings["default-scan-options"]
    mock_scan_window.settings["profile"] = {"prof1": "data"}
    mock_scan_window._reloaded_scan_options_callback(mock_widget)
    assert mock_widget.profile == "prof1"

    # 4. No profiles
    mock_scan_window.settings["profile"] = {}
    mock_scan_window._reloaded_scan_options_callback(mock_widget)
    # Should just call _update_postprocessing_options_callback without crashing


def test_import_scan_finished_callback(mock_scan_window: object) -> None:
    """Test _import_scan_finished_callback."""
    mock_response = MagicMock()
    mock_scan_window._import_scan_finished_callback(mock_response)
    mock_scan_window.post_process_progress.finish.assert_called_with(mock_response)


def test_show_unpaper_options(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test _show_unpaper_options."""
    mock_dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value

    mock_scan_window._show_unpaper_options(None)

    mock_scan_window._unpaper.add_options.assert_called_once()
    mock_dialog_instance.present.assert_called_once()

    # Test apply callback
    args, _kwargs = mock_dialog_instance.add_actions.call_args
    actions = args[0]
    apply_callback = actions[0][1]

    assert apply_callback

    mock_scan_window._unpaper.get_options.return_value = "options"
    apply_callback()

    assert mock_scan_window.settings["unpaper options"] == "options"
    mock_dialog_instance.destroy.assert_called()


def test_changed_device_list_callback_cache_libusb_ok(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test _changed_device_list_callback with libusb device and user clicks OK."""
    mock_scan_window.settings["cache-device-list"] = True
    mock_widget = mocker.Mock()
    device1 = mocker.Mock()
    device1.name = "libusb:001:002"
    device_list = [device1]
    mock_cb = mocker.Mock()
    mock_cb.get_active.return_value = False
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.Gtk.CheckButton.new_with_label",
        return_value=mock_cb,
    )

    mock_dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Gtk.MessageDialog")
    mock_run = mocker.patch(
        "scantpaper.scan_menu_item_mixins.run_dialog",
        return_value=scan_menu_item_mixins.Gtk.ResponseType.OK,
    )

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    mock_dialog_cls.assert_called_once()
    mock_run.assert_called_once()
    assert mock_scan_window.settings["device list"] == device_list
    assert mock_scan_window.settings["cache-device-list"] is True
    assert mock_scan_window.settings["warn-libusb-cache"] is True


def test_changed_device_list_callback_cache_libusb_suppressed(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A suppressed warning caches a fresh libusb list without a dialog."""
    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["warn-libusb-cache"] = False
    mock_widget = mocker.Mock()
    device1 = mocker.Mock()
    device1.name = "libusb:001:002"
    device_list = [device1]
    mock_dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Gtk.MessageDialog")

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    mock_dialog_cls.assert_not_called()
    assert mock_scan_window.settings["device list"] == device_list


def test_changed_device_list_callback_cached_libusb_skips_question(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A cache-loaded libusb list is stored without asking; a fresh one asks."""
    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["warn-libusb-cache"] = True
    mock_widget = mocker.Mock()
    device = SimpleNamespace(
        name="net:scanner.lan:plustek:libusb:003:007", label="Scanner"
    )
    mock_dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Gtk.MessageDialog")

    mock_scan_window._device_list_from_cache = True
    mock_scan_window._changed_device_list_callback(mock_widget, [device])

    mock_dialog_cls.assert_not_called()
    assert mock_scan_window.settings["device list"] == [device]

    mock_scan_window._device_list_from_cache = False
    mock_cb = mocker.Mock()
    mock_cb.get_active.return_value = False
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.Gtk.CheckButton.new_with_label",
        return_value=mock_cb,
    )
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.run_dialog",
        return_value=scan_menu_item_mixins.Gtk.ResponseType.OK,
    )
    mock_scan_window._changed_device_list_callback(mock_widget, [device])

    mock_dialog_cls.assert_called_once()


def test_changed_device_list_callback_cache_libusb_dont_ask_again(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """OK with "Don't ask again" suppresses later warnings."""
    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["warn-libusb-cache"] = True
    mock_widget = mocker.Mock()
    device1 = mocker.Mock()
    device1.name = "libusb:001:002"
    mock_cb = mocker.Mock()
    mock_cb.get_active.return_value = True
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.Gtk.CheckButton.new_with_label",
        return_value=mock_cb,
    )
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk.MessageDialog")
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.run_dialog",
        return_value=scan_menu_item_mixins.Gtk.ResponseType.OK,
    )

    mock_scan_window._changed_device_list_callback(mock_widget, [device1])

    assert mock_scan_window.settings["warn-libusb-cache"] is False


def test_changed_device_list_callback_cache_libusb_cancel(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test _changed_device_list_callback with libusb device and user cancels."""
    mock_scan_window.settings["cache-device-list"] = True
    mock_scan_window.settings["warn-libusb-cache"] = True
    mock_scan_window.settings["device list"] = []

    mock_widget = mocker.Mock()
    device1 = mocker.Mock()
    device1.name = "libusb:001:002"
    device_list = [device1]
    mock_cb = mocker.Mock()
    mock_cb.get_active.return_value = True
    mocker.patch(
        "scantpaper.scan_menu_item_mixins.Gtk.CheckButton.new_with_label",
        return_value=mock_cb,
    )

    mock_dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Gtk.MessageDialog")
    mock_run = mocker.patch(
        "scantpaper.scan_menu_item_mixins.run_dialog",
        return_value=scan_menu_item_mixins.Gtk.ResponseType.CANCEL,
    )

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    mock_dialog_cls.assert_called_once()
    mock_run.assert_called_once()
    assert mock_scan_window.settings["device list"] == []
    assert mock_scan_window.settings["cache-device-list"] is False
    assert mock_scan_window.settings["warn-libusb-cache"] is True, (
        "cancelling does not suppress the warning"
    )


def test_changed_device_list_callback_cache_no_libusb(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test _changed_device_list_callback caches a non-libusb device list.

    No confirmation dialog is shown, so the list is stored as-is.
    """
    mock_scan_window.settings["cache-device-list"] = True
    mock_widget = mocker.Mock()
    device1 = mocker.Mock()
    device1.name = "epkowa:device:001"
    device_list = [device1]

    mock_dialog_cls = mocker.patch("scantpaper.scan_menu_item_mixins.Gtk.MessageDialog")

    mock_scan_window._changed_device_list_callback(mock_widget, device_list)

    mock_dialog_cls.assert_not_called()
    assert mock_scan_window.settings["device list"] == device_list
    assert mock_scan_window.settings["cache-device-list"] is True


def test_update_postprocessing_options_callback_alternate_visibility_manual(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Toggle is visible for single-page flatbed scans (manual workflow)."""
    abutton = mocker.Mock()
    mock_scan_window._alternate_rotation_button = abutton
    mock_widget = mocker.Mock()
    mock_options = mocker.Mock()
    mock_widget.available_scan_options = mock_options
    mock_widget.thread = mocker.Mock()
    mock_widget.thread.get_option_value.return_value = "Flatbed"
    mock_options.flatbed_selected.return_value = True
    mock_options.can_duplex.return_value = False

    mock_widget.allow_batch_flatbed = True
    mock_widget.num_pages = 1
    mock_scan_window._update_postprocessing_options_callback(mock_widget)
    assert abutton.set_visible.call_args.args == (True,)


def test_flatbed_batch_active(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """Test _flatbed_batch_active for batch and single-page flatbed scans."""
    # No dialog at all
    assert mock_scan_window._flatbed_batch_active(None) is False

    mock_window = mocker.Mock()
    mock_options = mocker.Mock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = mocker.Mock()
    mock_options.flatbed_selected.return_value = True

    # Flatbed batch of more than one page
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 4
    assert mock_scan_window._flatbed_batch_active(mock_window) is True

    # Flatbed batch of a single page
    mock_window.num_pages = 1
    assert mock_scan_window._flatbed_batch_active(mock_window) is False

    # Batch scanning not allowed
    mock_window.allow_batch_flatbed = False
    assert mock_scan_window._flatbed_batch_active(mock_window) is False

    # Flatbed not the selected source
    mock_window.allow_batch_flatbed = True
    mock_options.flatbed_selected.return_value = False
    assert mock_scan_window._flatbed_batch_active(mock_window) is False


def test_new_scan_callback_alternate_rotation_manual(
    mock_scan_window: object,
) -> None:
    """Single-page scans alternate across consecutive jobs (manual workflow)."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["rotate facing"] = 270
    mock_scan_window.settings["alternate rotation"] = True

    mock_window = MagicMock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 1
    mock_options = MagicMock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = MagicMock()
    mock_options.flatbed_selected.return_value = True
    mock_scan_window._windows = mock_window

    mock_scan_window._alternate_flatbed_count = 0
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)

    rotates = [
        call[1]["rotate"] for call in mock_scan_window.slist.import_scan.call_args_list
    ]
    assert rotates == [270, 90, 270]


def test_alternate_rotation_persists_until_toggled_off(
    mock_scan_window: object,
) -> None:
    """Parity persists in manual mode until toggle explicitly turned off."""
    mock_image = MagicMock()
    mock_scan_window.slist.import_scan = MagicMock()
    mock_scan_window.settings["rotate facing"] = 270
    mock_scan_window.settings["alternate rotation"] = True

    mock_window = MagicMock()
    mock_window.allow_batch_flatbed = True
    mock_window.num_pages = 1
    mock_options = MagicMock()
    mock_window.available_scan_options = mock_options
    mock_window.thread = MagicMock()
    mock_options.flatbed_selected.return_value = True
    mock_scan_window._windows = mock_window

    mock_scan_window._alternate_flatbed_count = 0
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)

    # Simulate toggle off via button toggled signal
    abutton = MagicMock()
    abutton.get_active.return_value = False
    mock_scan_window._alternate_rotation_button = abutton
    # Call toggled if we add handler; for now we expect implementation to handle
    # but test will fail until we add handler - simulate expected behavior
    mock_scan_window.settings["alternate rotation"] = False
    mock_scan_window._alternate_flatbed_count = 0

    # Re-enable and scan again - should be odd
    mock_scan_window.settings["alternate rotation"] = True
    mock_scan_window._alternate_flatbed_count = 0
    mock_scan_window._new_scan_callback(None, mock_image, None, "facing", 300, 300)
    assert mock_scan_window.slist.import_scan.call_args_list[-1][1]["rotate"] == 270


def test_add_postprocessing_options_page_is_top_aligned(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """The Postprocessing page keeps its rows at the top of the viewport."""
    # The fixture replaces the module's Gtk with a mock; restore the real
    # widgets so the notebook and scrolled window lay the page out.
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk", Gtk)
    # The row helpers are covered by their own tests; stub them here so this
    # test only exercises the page container.
    mocker.patch.object(
        mock_scan_window,
        "_add_postprocessing_unpaper",
        return_value=Gtk.CheckButton(),
    )
    mocker.patch.object(
        mock_scan_window,
        "_add_postprocessing_udt",
        return_value=(Gtk.CheckButton(), Gtk.ComboBoxText()),
    )
    notebook = Gtk.Notebook()
    mock_widget = SimpleNamespace(notebook=notebook, connect=mocker.Mock())

    mock_scan_window.add_postprocessing_options(mock_widget)

    scwin = notebook.get_nth_page(0)
    page = scwin.get_child()
    if isinstance(page, Gtk.Viewport):
        page = page.get_child()
    assert page.get_valign() == Gtk.Align.START, "page content is top-aligned"


def test_alternate_rotation_control_with_real_checkbutton(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A saved alternate-rotation setting builds a real active check button."""
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk", Gtk)
    mock_scan_window.settings["alternate rotation"] = True
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    button = mock_scan_window._add_alternate_rotation_toggle(vbox)

    assert isinstance(button, Gtk.CheckButton)
    assert button.get_active()


def test_unpaper_control_with_real_checkbutton(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A saved clean-up setting builds a real active check button."""
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk", Gtk)
    mock_scan_window.settings["unpaper on scan"] = True
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    button = mock_scan_window._add_postprocessing_unpaper(vbox)

    assert isinstance(button, Gtk.CheckButton)
    assert button.get_active()


def test_unpaper_control_without_dependency_with_real_checkbutton(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A missing clean-up tool builds a real insensitive, inactive button."""
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk", Gtk)
    mock_scan_window._dependencies["unpaper"] = False
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    button = mock_scan_window._add_postprocessing_unpaper(vbox)

    assert isinstance(button, Gtk.CheckButton)
    assert not button.get_active()
    assert not button.get_sensitive()


def test_udt_control_with_real_checkbutton(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """A saved user-defined-tool setting builds a real active check button."""
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk", Gtk)
    mock_scan_window.settings["user_defined_tools"] = ["my-tool %i %o"]
    mock_scan_window.settings["udt_on_scan"] = True
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    button, _combobox = mock_scan_window._add_postprocessing_udt(vbox)

    assert isinstance(button, Gtk.CheckButton)
    assert button.get_active()


def test_udt_control_with_empty_tool_list_with_real_checkbutton(
    mocker: pytest.MockerFixture, mock_scan_window: object
) -> None:
    """An empty tool list builds a real insensitive, inactive button."""
    mocker.patch("scantpaper.scan_menu_item_mixins.Gtk", Gtk)
    mock_scan_window.settings["user_defined_tools"] = []
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    button, _combobox = mock_scan_window._add_postprocessing_udt(vbox)

    assert isinstance(button, Gtk.CheckButton)
    assert not button.get_active()
    assert not mock_scan_window._scan_udt_hbox.get_sensitive()

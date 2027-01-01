"""Tests for the EditMenuMixins."""

from __future__ import annotations

import datetime as dt
from types import MethodType, SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, call

import gi
import pytest

from scantpaper.clipboard import Clipboard
from scantpaper.dropdown import DropDown
from scantpaper.edit_menu_mixins import EditMenuMixins
from scantpaper.file_menu_mixins import FileMenuMixins
from scantpaper.window_contract import WindowContract

if TYPE_CHECKING:
    from collections.abc import Generator

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo


pytestmark = pytest.mark.integration


@pytest.fixture
def mock_edit_window(
    mocker: pytest.MockerFixture,
) -> Generator[object, None, None]:
    """Fixture to provide a configured MockWindow."""
    mocker.Mock()

    class MockWindow(Gtk.Window, EditMenuMixins, WindowContract):
        """Test class to hold mixin."""

        # Callbacks and methods used by mixins
        _update_uimanager = mocker.Mock()
        _show_message_dialog = mocker.Mock()
        _ask_question = mocker.Mock(return_value=Gtk.ResponseType.OK)
        _restart = mocker.Mock()
        _update_post_save_hooks = mocker.Mock()
        _error_callback = mocker.Mock()

    # Instantiate
    window = MockWindow()

    # Common mocks
    window.slist = mocker.MagicMock()
    window.clipboard = Clipboard()
    window.post_process_progress = mocker.Mock()
    window.t_canvas = mocker.Mock()
    window._actions = {
        "undo": mocker.Mock(),
        "redo": mocker.Mock(),
    }

    # Default settings
    window.settings = cast(
        "dict[str, object]",
        {
            "device blacklist": "",
            "cycle sane handle": False,
            "cancel-between-pages": False,
            "allow-batch-flatbed": False,
            "delay-between-flatbed-scans": 0,
            "ignore-duplex-capabilities": False,
            "use_time": False,
            "user_defined_tools": [],
            "current_udt": "",
            "TMPDIR": "/tmp",
            "Blank threshold": 0.5,
            "Dark threshold": 0.5,
            "clear-metadata-on-new-document": False,
        },
    )

    yield window

    window.destroy()


def test_undo(mock_edit_window: object) -> None:
    """Test undo."""
    mock_edit_window.undo(None, None)
    mock_edit_window._actions["undo"].set_enabled.assert_called_with(enabled=False)
    mock_edit_window.slist.undo.assert_called_once()
    call_kwargs = mock_edit_window.slist.undo.call_args[1]
    assert "finished_callback" in call_kwargs
    # finished_callback should be _update_uimanager
    call_kwargs["finished_callback"]()
    mock_edit_window._update_uimanager.assert_called_once()


def test_unundo(mock_edit_window: object) -> None:
    """Test unundo."""
    mock_edit_window.unundo(None, None)
    mock_edit_window._actions["redo"].set_enabled.assert_called_with(enabled=False)
    mock_edit_window.slist.unundo.assert_called_once()
    call_kwargs = mock_edit_window.slist.unundo.call_args[1]
    assert "finished_callback" in call_kwargs
    call_kwargs["finished_callback"]()
    mock_edit_window._update_uimanager.assert_called_once()


def test_cut_selection(mock_edit_window: object) -> None:
    """Test cut_selection."""
    mock_edit_window.slist.cut_selection.return_value = "clipboard_data"
    mock_edit_window.cut_selection(None, None)
    mock_edit_window.slist.cut_selection.assert_called_once()
    assert mock_edit_window.clipboard.data == "clipboard_data"
    mock_edit_window._update_uimanager.assert_called_once()


def test_copy_selection(mock_edit_window: object) -> None:
    """Test copy_selection."""
    mock_edit_window.slist.copy_selection.return_value = "clipboard_data"
    mock_edit_window.copy_selection(None, None)
    mock_edit_window.slist.copy_selection.assert_called_once()
    assert mock_edit_window.clipboard.data == "clipboard_data"
    mock_edit_window._update_uimanager.assert_called_once()


def test_paste_selection_empty(mock_edit_window: object) -> None:
    """Test paste_selection with empty clipboard."""
    mock_edit_window.clipboard.data = None
    mock_edit_window.paste_selection(None, None)
    mock_edit_window.slist.paste_selection.assert_not_called()


def test_paste_selection_with_pages(mock_edit_window: object) -> None:
    """Test paste_selection with selected pages."""
    mock_edit_window.clipboard.data = "data"
    mock_edit_window.slist.get_selected_indices.return_value = [0, 1]

    mock_edit_window.paste_selection(None, None)

    mock_edit_window.slist.paste_selection.assert_called_once_with(
        data="data", dest=1, how="after", select_new_pages=True
    )
    mock_edit_window._update_uimanager.assert_called_once()


def test_paste_selection_no_pages(mock_edit_window: object) -> None:
    """Test paste_selection without selected pages."""
    mock_edit_window.clipboard.data = "data"
    mock_edit_window.slist.get_selected_indices.return_value = []

    mock_edit_window.paste_selection(None, None)

    mock_edit_window.slist.paste_selection.assert_called_once_with(
        data="data", select_new_pages=True
    )
    mock_edit_window._update_uimanager.assert_called_once()


def test_delete_selection(mock_edit_window: object) -> None:
    """Test delete_selection."""
    mock_edit_window.delete_selection(None, None)

    mock_edit_window.slist.delete_selection_extra.assert_called_once()
    mock_edit_window._update_uimanager.assert_called_once()


def _seed_metadata(settings: dict[str, object]) -> None:
    """Give a window metadata defaults from a previous save."""
    settings.update(
        {
            "clear-metadata-on-new-document": True,
            "title": "Old title",
            "author": "Old author",
            "subject": "Old subject",
            "keywords": "old, keywords",
            "datetime offset": dt.timedelta(days=2),
            "title-suggestions": ["Old title"],
        }
    )


def test_delete_last_page_clears_metadata(mock_edit_window: object) -> None:
    """Deleting the last page clears defaults but keeps suggestions."""
    window = mock_edit_window
    _seed_metadata(window.settings)
    window._windowi = MagicMock()
    window._windowe = MagicMock()
    window.slist.data = [1]

    window.delete_selection(None, None)
    assert window.settings["title"] == "Old title", "waits for completion"
    callback = window.slist.delete_selection_extra.call_args.kwargs["finished_callback"]
    window.slist.data = []
    callback()

    for name in ("title", "author", "subject", "keywords"):
        assert window.settings[name] is None
    assert window.settings["datetime offset"] == dt.timedelta(0)
    assert window.settings["title-suggestions"] == ["Old title"]
    window._windowi.clear_metadata.assert_called_once_with()
    window._windowe.clear_metadata.assert_called_once_with()

    window.undo(None, None)
    assert window.settings["title"] is None, "undo does not restore metadata"
    window.slist.begin_undo_batch.assert_not_called()


def test_cut_last_page_clears_metadata(mock_edit_window: object) -> None:
    """Cutting the last page clears metadata on completion."""
    window = mock_edit_window
    _seed_metadata(window.settings)
    window.slist.cut_selection.return_value = "clipboard_data"
    window.slist.data = [1]

    window.cut_selection(None, None)
    callback = window.slist.cut_selection.call_args.kwargs["finished_callback"]
    window.slist.data = []
    callback()

    for name in ("title", "author", "subject", "keywords"):
        assert window.settings[name] is None


def test_partial_or_disabled_deletion_keeps_metadata(
    mock_edit_window: object,
) -> None:
    """A partial deletion or a disabled preference leaves metadata alone."""
    window = mock_edit_window
    _seed_metadata(window.settings)
    window.slist.data = [1, 2]

    window.delete_selection(None, None)
    callback = window.slist.delete_selection_extra.call_args.kwargs["finished_callback"]
    window.slist.data = [2]
    callback()
    assert window.settings["title"] == "Old title"

    window.settings["clear-metadata-on-new-document"] = False
    window.slist.data = [2]
    window.delete_selection(None, None)
    callback = window.slist.delete_selection_extra.call_args.kwargs["finished_callback"]
    window.slist.data = []
    callback()
    assert window.settings["title"] == "Old title"


def test_delete_on_empty_document_does_not_clear_metadata(
    mock_edit_window: object,
) -> None:
    """Delete with no pages to remove is not a new-document trigger."""
    window = mock_edit_window
    _seed_metadata(window.settings)
    window.slist.data = []

    window.delete_selection(None, None)
    callback = window.slist.delete_selection_extra.call_args.kwargs["finished_callback"]
    callback()

    assert window.settings["title"] == "Old title"


def test_undo_and_redo_do_not_clear_metadata(mock_edit_window: object) -> None:
    """Undo or redo leaving the page list empty does not reset metadata."""
    window = mock_edit_window
    _seed_metadata(window.settings)
    window.slist.data = []

    window.undo(None, None)
    window.unundo(None, None)

    assert window.settings["title"] == "Old title"


def test_select_all(mock_edit_window: object) -> None:
    """Test select_all."""
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    mock_edit_window.select_all(None, None)

    mock_selection.select_all.assert_called_once()


def test_select_odd_even(mock_edit_window: object) -> None:
    """Test select_odd_even."""
    # Data structure: [index, ?, page]
    # Use 1-based page numbers for logic check: 1=Odd, 2=Even, 3=Odd
    mock_edit_window.slist.data = [[1, None, None], [2, None, None], [3, None, None]]
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    # Test Odd (0) -> select indices 0, 2
    mock_edit_window.select_odd_even(0)
    mock_selection.unselect_all.assert_called_once()
    mock_edit_window.slist.select.assert_called_with([0, 2])

    mock_selection.reset_mock()
    mock_edit_window.slist.select.reset_mock()

    # Test Even (1) -> select index 1
    mock_edit_window.select_odd_even(1)
    mock_selection.unselect_all.assert_called_once()
    mock_edit_window.slist.select.assert_called_with([1])


def test_select_invert(mock_edit_window: object) -> None:
    """Test select_invert."""
    mock_edit_window.slist.data = [[0], [1], [2]]
    mock_edit_window.slist.get_selected_indices.return_value = [0]
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    mock_edit_window.select_invert(None, None)

    mock_selection.unselect_all.assert_called_once()
    mock_edit_window.slist.select.assert_called_once_with([1, 2])


def test_select_modified_since_ocr(mock_edit_window: object) -> None:
    """Test select_modified_since_ocr."""
    page1 = MagicMock()
    page1.ocr_flag = True
    page1.ocr_time = dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ)
    page1.dirty_time = dt.datetime(2023, 1, 2, tzinfo=_LOCAL_TZ)  # Dirty after OCR

    page2 = MagicMock()
    page2.ocr_flag = True
    page2.ocr_time = dt.datetime(2023, 1, 2, tzinfo=_LOCAL_TZ)
    page2.dirty_time = dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ)  # Clean

    page3 = MagicMock()
    page3.ocr_flag = False  # No OCR

    mock_edit_window.slist.data = [[0, 0, page1], [1, 0, page2], [2, 0, page3]]
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    mock_edit_window.select_modified_since_ocr(None, None)

    mock_selection.unselect_all.assert_called_once()
    mock_edit_window.slist.select.assert_called_once_with([0])


def test_select_no_ocr(mock_edit_window: object) -> None:
    """Test select_no_ocr."""
    page1 = MagicMock()
    page1.text_layer = "text"

    page2 = MagicMock()
    page2.text_layer = None

    mock_edit_window.slist.data = [[0, 0, page1], [1, 0, page2]]
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    mock_edit_window.select_no_ocr(None, None)

    mock_selection.unselect_all.assert_called_once()
    mock_edit_window.slist.select.assert_called_once_with([1])


def test_clear_ocr(mock_edit_window: object) -> None:
    """Test clear_ocr."""
    mock_edit_window.slist.get_selected_indices.return_value = [0]
    mock_edit_window.slist.data = [[0, 0, 101]]

    mock_edit_window.clear_ocr(None, None)

    mock_edit_window.t_canvas.clear_text.assert_called_once()
    mock_edit_window.slist.thread.send.assert_called_once_with("set_text", 101, "[]")
    assert mock_edit_window.slist.begin_undo_batch.call_count == 1
    assert mock_edit_window.slist.end_undo_batch.call_count == 1
    calls = [call[0] for call in mock_edit_window.slist.method_calls]
    assert calls.index("begin_undo_batch") < calls.index("thread.send")
    assert calls.index("thread.send") < calls.index("end_undo_batch")


def test_clear_ocr_multiple_pages(mock_edit_window: object) -> None:
    """Test clear_ocr over several selected pages forms a single undo step."""
    mock_edit_window.slist.get_selected_indices.return_value = [0, 1]
    mock_edit_window.slist.data = [[0, 0, 101], [0, 0, 102]]

    mock_edit_window.clear_ocr(None, None)

    mock_edit_window.slist.thread.send.assert_has_calls(
        [call("set_text", 101, "[]"), call("set_text", 102, "[]")]
    )
    assert mock_edit_window.slist.begin_undo_batch.call_count == 1
    assert mock_edit_window.slist.end_undo_batch.call_count == 1
    calls = [call[0] for call in mock_edit_window.slist.method_calls]
    assert calls.index("begin_undo_batch") < calls.index("thread.send")
    assert calls.index("thread.send") < calls.index("end_undo_batch")


def test_clear_ocr_no_selection(mock_edit_window: object) -> None:
    """Test clear_ocr with no pages selected is a no-op."""
    mock_edit_window.slist.get_selected_indices.return_value = []
    mock_edit_window.slist.data = [[0, 0, 101]]

    mock_edit_window.clear_ocr(None, None)

    mock_edit_window.t_canvas.clear_text.assert_called_once()
    mock_edit_window.slist.thread.send.assert_not_called()
    mock_edit_window.slist.begin_undo_batch.assert_not_called()
    mock_edit_window.slist.end_undo_batch.assert_not_called()


def test_select_blank(mock_edit_window: object) -> None:
    """Test select_blank callback."""
    # Mock the analyse method
    mock_edit_window.analyse = MagicMock()

    # Call the select_blank method
    mock_edit_window.select_blank(None, None)

    # Assert that analyse was called with the correct arguments
    mock_edit_window.analyse.assert_called_once_with(
        select_blank=True, select_dark=False
    )


def test_select_odd(mock_edit_window: object) -> None:
    """Test _select_odd callback."""
    # Mock the select_odd_even method
    mock_edit_window.select_odd_even = MagicMock()

    # Call the _select_odd method
    mock_edit_window._select_odd(None, None)

    # Assert that select_odd_even was called with the correct argument for odd pages
    mock_edit_window.select_odd_even.assert_called_once_with(0)


def test_select_even(mock_edit_window: object) -> None:
    """Test _select_even callback."""
    # Mock the select_odd_even method
    mock_edit_window.select_odd_even = MagicMock()

    # Call the _select_even method
    mock_edit_window._select_even(None, None)

    # Assert that select_odd_even was called with the correct argument for even pages
    mock_edit_window.select_odd_even.assert_called_once_with(1)


def test_select_dark(mock_edit_window: object) -> None:
    """Test select_blank callback."""
    # Mock the analyse method
    mock_edit_window.analyse = MagicMock()

    # Call the select_blank method
    mock_edit_window.select_dark(None, None)

    # Assert that analyse was called with the correct arguments
    mock_edit_window.analyse.assert_called_once_with(
        select_blank=False, select_dark=True
    )


def test_properties_dialog(
    mocker: pytest.MockerFixture, mock_edit_window: object
) -> None:
    """Test properties dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.edit_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    # Mock Gtk widgets used in the method
    mocker.patch("gi.repository.Gtk.Box")
    mocker.patch("gi.repository.Gtk.Label")
    mock_spin_button = mocker.patch("gi.repository.Gtk.SpinButton")
    mock_x_spin = MagicMock()
    mock_y_spin = MagicMock()
    mock_spin_button.new_with_range.side_effect = [mock_x_spin, mock_y_spin]
    mock_x_spin.get_value.return_value = 150
    mock_y_spin.get_value.return_value = 150

    mock_edit_window.slist.get_selected_properties.return_value = (150, 150)
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    mock_edit_window.properties(None, None)

    mock_dialog_cls.assert_called_once()
    mock_x_spin.set_value.assert_called_with(150)
    mock_y_spin.set_value.assert_called_with(150)

    # The DPI spin buttons must use the fractional entry pattern.
    assert mock_x_spin.set_numeric.call_args[0] == (False,)
    assert mock_y_spin.set_numeric.call_args[0] == (False,)
    mock_x_spin.set_digits.assert_called()
    mock_y_spin.set_digits.assert_called()
    mock_x_spin.add_controller.assert_called()
    mock_y_spin.add_controller.assert_called()

    # Test apply callback
    args, _kwargs = mock_dialog_instance.add_actions.call_args
    actions = args[0]
    apply_callback = actions[0][1]

    assert apply_callback

    mock_x_spin.get_value.return_value = 300
    mock_y_spin.get_value.return_value = 300
    mock_edit_window.slist.get_selected_indices.return_value = [0]
    page = MagicMock()
    mock_edit_window.slist.data = [[0, 0, page]]

    apply_callback()

    assert mock_dialog_instance.set_visible.call_args.args == (False,)
    mock_edit_window.slist.thread.send.assert_called_with(
        "set_resolution", page, 300, 300
    )
    assert mock_edit_window.slist.begin_undo_batch.call_count == 1
    assert mock_edit_window.slist.end_undo_batch.call_count == 1
    calls = [call[0] for call in mock_edit_window.slist.method_calls]
    assert calls.index("begin_undo_batch") < calls.index("thread.send")
    assert calls.index("thread.send") < calls.index("end_undo_batch")


def test_properties_window_present(mock_edit_window: object) -> None:
    """Test that properties() calls self._windowp.present() if the window already exists."""
    # Mock the existing properties window
    mock_windowp = MagicMock()
    mock_edit_window._windowp = mock_windowp

    # Call the properties() method
    mock_edit_window.properties(None, None)

    # Assert that present() was called on the existing window
    mock_windowp.present.assert_called_once()


def test_properties_selection_changed_callback(
    mocker: pytest.MockerFixture, mock_edit_window: object
) -> None:
    """Test that selection_changed_callback updates the properties window."""
    mock_dialog_cls = mocker.patch("scantpaper.edit_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    # Mock Gtk widgets used in the method
    mocker.patch("gi.repository.Gtk.Box")
    mocker.patch("gi.repository.Gtk.Label")
    mock_spin_button = mocker.patch("gi.repository.Gtk.SpinButton")
    mock_x_spin = MagicMock()
    mock_y_spin = MagicMock()
    mock_spin_button.new_with_range.side_effect = [mock_x_spin, mock_y_spin]
    mock_x_spin.get_value.return_value = 150
    mock_y_spin.get_value.return_value = 150

    mock_edit_window.slist.get_selected_properties.return_value = (150, 150)
    mock_selection = MagicMock()
    mock_edit_window.slist.get_selection.return_value = mock_selection

    mock_edit_window.properties(None, None)

    mock_dialog_cls.assert_called_once()
    mock_x_spin.set_value.assert_called_with(150)

    # Retrieve the callback passed to slist.connect
    connect_call_args = mock_edit_window.slist.get_selection().connect.call_args
    assert connect_call_args is not None, "No connect call was made to slist"
    callback = connect_call_args[0][1]  # Retrieve the callback from the connect call
    mock_edit_window.slist.get_selected_properties.return_value = (200, 200)

    # Call the callback directly
    callback(mock_selection)

    # Assert that the properties window was updated with the selected properties
    mock_x_spin.set_value.assert_called_with(200)
    mock_y_spin.set_value.assert_called_with(200)


def test_preferences_dialog(
    mocker: pytest.MockerFixture, mock_edit_window: object
) -> None:
    """Test preferences dialog."""
    mock_pref_cls = mocker.patch("scantpaper.edit_menu_mixins.PreferencesDialog")
    mock_pref_instance = mock_pref_cls.return_value

    mock_edit_window.preferences(None, None)

    mock_pref_cls.assert_called_with(
        transient_for=mock_edit_window, settings=mock_edit_window.settings
    )
    mock_pref_instance.present.assert_called_once()
    mock_pref_instance.connect.assert_called_with(
        "changed-preferences", mock_edit_window._changed_preferences
    )


def test_preferences_dialog_already_open(
    mock_edit_window: object, mocker: pytest.MockerFixture
) -> None:
    """Test preferences dialog when already open."""
    mock_edit_window._windowr = mocker.Mock()
    mock_edit_window.preferences(None, None)
    mock_edit_window._windowr.present.assert_called_once()


def test_changed_preferences_valid_regex(mock_edit_window: object) -> None:
    """Test _changed_preferences with valid regex in device blacklist."""
    new_settings = mock_edit_window.settings.copy()
    new_settings["device blacklist"] = "hp.*"

    mock_edit_window._changed_preferences(None, new_settings)

    mock_edit_window._show_message_dialog.assert_not_called()
    assert mock_edit_window.settings["device blacklist"] == "hp.*"


def test_changed_preferences(mock_edit_window: object) -> None:
    """Test _changed_preferences."""
    new_settings = mock_edit_window.settings.copy()
    new_settings["TMPDIR"] = "/new/tmp"

    mock_edit_window._changed_preferences(None, new_settings)

    mock_edit_window._ask_question.assert_called_once()
    mock_edit_window._restart.assert_called_once()
    assert mock_edit_window.settings["TMPDIR"] == "/new/tmp"


def test_changed_preferences_invalid_regex(mock_edit_window: object) -> None:
    """Test _changed_preferences with invalid regex in device blacklist."""
    new_settings = mock_edit_window.settings.copy()
    new_settings["device blacklist"] = "["  # Invalid regex

    mock_edit_window._changed_preferences(None, new_settings)

    mock_edit_window._show_message_dialog.assert_called_once()
    assert (
        new_settings["device blacklist"]
        == mock_edit_window.settings["device blacklist"]
    )


def test_changed_preferences_updates_windows(
    mock_edit_window: object, mocker: pytest.MockerFixture
) -> None:
    """Test _changed_preferences updates _windows and _windowi."""
    mock_edit_window._windows = mocker.Mock()
    mock_edit_window._windowi = mocker.Mock()

    # Settings that differ from defaults
    new_settings = mock_edit_window.settings.copy()
    new_settings["cycle sane handle"] = True
    new_settings["use_time"] = True

    mock_edit_window._changed_preferences(None, new_settings)

    assert mock_edit_window._windows.cycle_sane_handle is True
    assert mock_edit_window._windows.flatbed_scan_delay == 0
    assert mock_edit_window._windowi.include_time is True
    assert mock_edit_window.settings["cycle sane handle"] is True


def test_changed_preferences_updates_open_scan_dialog_delay(
    mock_edit_window: object, mocker: pytest.MockerFixture
) -> None:
    """Applying a new delay updates an already-open scan dialog."""
    mock_edit_window._windows = mocker.Mock()
    new_settings = mock_edit_window.settings.copy()
    new_settings["delay-between-flatbed-scans"] = 7

    mock_edit_window._changed_preferences(None, new_settings)

    assert mock_edit_window._windows.flatbed_scan_delay == 7


def test_select_blank_pages(mock_edit_window: object) -> None:
    """Test select_blank_pages."""
    mock_edit_window.settings["Blank threshold"] = 10

    page1 = MagicMock()
    page1.std_dev = [5, 5, 5]  # Average 5 <= 10

    page2 = MagicMock()
    page2.std_dev = [15, 15, 15]  # Average 15 > 10

    mock_edit_window.slist.data = [[0, 0, page1], [1, 0, page2]]

    mock_edit_window.select_blank_pages()

    mock_edit_window.slist.select.assert_called_with([0, 0, page1])
    mock_edit_window.slist.unselect.assert_called_with([1, 0, page2])


def test_select_dark_pages(mock_edit_window: object) -> None:
    """Test select_dark_pages."""
    mock_edit_window.settings["Dark threshold"] = 10

    page1 = MagicMock()
    page1.mean = [5, 5, 5]
    page1.std_dev = [1, 1, 1]  # length 3
    # Average 15/3 = 5 <= 10

    page2 = MagicMock()
    page2.mean = [30, 30, 30]
    page2.std_dev = [1, 1, 1]
    # Average 90/3 = 30 > 10

    mock_edit_window.slist.data = [[0, 0, page1], [1, 0, page2]]

    mock_edit_window.select_dark_pages()

    mock_edit_window.slist.select.assert_called_with([0, 0, page1])
    mock_edit_window.slist.unselect.assert_called_with([1, 0, page2])


def test_analyse(mock_edit_window: object) -> None:
    """Test analyse."""
    page1 = MagicMock()
    page1.uuid = "uuid1"
    page1.analyse_time = dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ)
    page1.dirty_time = dt.datetime(2023, 1, 2, tzinfo=_LOCAL_TZ)  # Needs analysis

    page2 = MagicMock()
    page2.uuid = "uuid2"
    page2.analyse_time = dt.datetime(2023, 1, 2, tzinfo=_LOCAL_TZ)
    page2.dirty_time = dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ)  # Fresh

    mock_edit_window.slist.data = [[0, 0, page1], [1, 0, page2]]

    # Test analyse with select_blank=True
    mock_edit_window.analyse(select_blank=True, select_dark=False)

    mock_edit_window.slist.analyse.assert_called_once()
    call_kwargs = mock_edit_window.slist.analyse.call_args[1]
    assert call_kwargs["list_of_pages"] == ["uuid1"]

    # Test finished callback for select_blank_pages
    finished_callback = call_kwargs["finished_callback"]
    mock_edit_window.select_blank_pages = MagicMock()

    finished_callback("response")

    mock_edit_window.post_process_progress.finish.assert_called_with("response")
    mock_edit_window.select_blank_pages.assert_called_once()

    # Reset mocks for the next test
    mock_edit_window.slist.analyse.reset_mock()
    mock_edit_window.post_process_progress.finish.reset_mock()

    # Test analyse with select_dark=True
    mock_edit_window.analyse(select_blank=False, select_dark=True)

    # Retrieve the new call arguments
    call_kwargs = mock_edit_window.slist.analyse.call_args[1]

    # Test finished callback for select_dark_pages
    finished_callback = call_kwargs["finished_callback"]
    mock_edit_window.select_dark_pages = MagicMock()

    finished_callback("response")

    mock_edit_window.post_process_progress.finish.assert_called_with("response")
    mock_edit_window.select_dark_pages.assert_called_once()


def test_analyse_cached(mock_edit_window: object) -> None:
    """Test analyse when no pages need analysis."""
    page1 = MagicMock()
    page1.analyse_time = dt.datetime(2023, 1, 2, tzinfo=_LOCAL_TZ)
    page1.dirty_time = dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ)

    mock_edit_window.slist.data = [[0, 0, page1]]
    mock_edit_window.select_blank_pages = MagicMock()
    mock_edit_window.select_dark_pages = MagicMock()

    mock_edit_window.analyse(select_blank=True, select_dark=True)
    mock_edit_window.slist.analyse.assert_not_called()
    mock_edit_window.select_blank_pages.assert_called_once()
    mock_edit_window.select_dark_pages.assert_called_once()


def test_update_list_user_defined_tools(mock_edit_window: object) -> None:
    """Test _update_list_user_defined_tools."""
    mock_combobox = MagicMock()
    # Simulate existing rows
    mock_combobox.get_num_rows.side_effect = [2, 1, 0, 0]  # Decreases as removed

    mock_edit_window.settings["user_defined_tools"] = ["tool1", "tool2"]
    mock_edit_window.settings["current_udt"] = "tool1"

    mock_edit_window._update_list_user_defined_tools([mock_combobox])

    # Check removal of old items
    assert mock_combobox.remove.call_count == 2
    mock_combobox.remove.assert_called_with(0)

    # Check addition of new items
    mock_combobox.append_text.assert_any_call("tool1")
    mock_combobox.append_text.assert_any_call("tool2")

    # Check setting active
    mock_combobox.set_active_by_text.assert_called_with("tool1")

    # Check hooks update
    mock_edit_window._update_post_save_hooks.assert_called_once()


@pytest.mark.parametrize(
    ("tools", "stored", "expected"),
    [
        (["tool1", "tool2"], None, "tool1"),
        (["tool1", "tool2"], "removed", "tool1"),
        (["tool1", "tool2"], "tool2", "tool2"),
        ([], "old-tool", None),
    ],
)
def test_update_list_user_defined_tools_selects_displayed_tool(
    mock_edit_window: object,
    tools: list[str],
    stored: str | None,
    expected: str | None,
) -> None:
    """Refreshing the selectors makes the displayed tool active."""
    scan_combobox = DropDown()
    scan_combobox.append_text("old-tool")
    scan_combobox.set_active(0)
    tools_combobox = DropDown()
    tools_combobox.append_text("old-tool")
    tools_combobox.set_active(0)
    mock_edit_window.settings["user_defined_tools"] = tools
    mock_edit_window.settings["current_udt"] = stored

    mock_edit_window._update_list_user_defined_tools(
        [scan_combobox, tools_combobox, None]
    )

    assert scan_combobox.get_active_text() == expected
    assert tools_combobox.get_active_text() == expected
    if expected is None:
        assert mock_edit_window.settings["current_udt"] is None


def test_update_list_user_defined_tools_clears_ineligible_hook(
    mock_edit_window: object,
) -> None:
    """Editing tools to all contain %o clears the stored post-save command."""
    mock_edit_window.settings["post_save_hook"] = True
    mock_edit_window.settings["current_psh"] = "tool1"
    mock_edit_window.settings["user_defined_tools"] = ["tool1 %o"]
    mock_edit_window.settings["current_udt"] = "tool1 %o"
    mock_edit_window._windowi = SimpleNamespace(comboboxpsh=DropDown())
    mock_edit_window._update_post_save_hooks = MethodType(
        FileMenuMixins._update_post_save_hooks, mock_edit_window
    )
    mock_combobox = MagicMock()
    mock_combobox.get_num_rows.return_value = 0

    mock_edit_window._update_list_user_defined_tools([mock_combobox])

    assert mock_edit_window.settings["current_psh"] is None
    assert mock_edit_window._windowi.comboboxpsh.get_num_rows() == 0


def test_changed_preferences_updates_tools_before_self_settings(
    mock_edit_window: object,
) -> None:
    """Test that _changed_preferences updates combobox with new tool list."""
    mock_combobox = MagicMock()
    mock_combobox.get_num_rows.side_effect = [1, 0]
    mock_edit_window._scan_udt_cmbx = mock_combobox

    mock_edit_window.settings["user_defined_tools"] = ["old_tool"]
    mock_edit_window.settings["current_udt"] = "old_tool"

    new_settings = dict(mock_edit_window.settings)
    new_settings["user_defined_tools"] = ["old_tool", "new_tool"]
    new_settings["current_udt"] = "new_tool"

    mock_edit_window._changed_preferences(None, new_settings)

    mock_combobox.append_text.assert_any_call("new_tool")


def test_update_list_user_defined_tools_enables_scan_udt_with_tools(
    mock_edit_window: object,
) -> None:
    """Test _update_list_user_defined_tools enables scan UDT UI when tools exist."""
    mock_hbox = MagicMock()
    mock_button = MagicMock()
    mock_edit_window._scan_udt_hbox = mock_hbox
    mock_edit_window._scan_udt_button = mock_button

    mock_combobox = MagicMock()
    mock_combobox.get_num_rows.return_value = 0

    mock_edit_window.settings["user_defined_tools"] = ["tool1"]
    mock_edit_window.settings["current_udt"] = "tool1"

    mock_edit_window._update_list_user_defined_tools([mock_combobox])

    mock_hbox.set_sensitive.assert_called_once_with(sensitive=True)
    mock_button.set_active.assert_not_called()


def test_update_list_user_defined_tools_disables_scan_udt_without_tools(
    mock_edit_window: object,
) -> None:
    """Test _update_list_user_defined_tools disables scan UDT UI when no tools."""
    mock_hbox = MagicMock()
    mock_button = MagicMock()
    mock_edit_window._scan_udt_hbox = mock_hbox
    mock_edit_window._scan_udt_button = mock_button

    mock_combobox = MagicMock()
    mock_combobox.get_num_rows.return_value = 0

    mock_edit_window.settings["user_defined_tools"] = []
    mock_edit_window.settings["current_udt"] = ""

    mock_edit_window._update_list_user_defined_tools([mock_combobox])

    mock_hbox.set_sensitive.assert_called_once_with(sensitive=False)
    assert mock_button.set_active.call_args.args == (False,)


def test_update_list_user_defined_tools_with_real_checkbutton(
    mock_edit_window: object,
) -> None:
    """Removing the last tool leaves a real check button inactive."""
    hbox = Gtk.Box()
    button = Gtk.CheckButton(label="tool")
    hbox.append(button)
    button.set_active(True)
    mock_edit_window._scan_udt_hbox = hbox
    mock_edit_window._scan_udt_button = button
    mock_combobox = MagicMock()
    mock_combobox.get_num_rows.return_value = 0
    mock_edit_window.settings["user_defined_tools"] = []
    mock_edit_window.settings["current_udt"] = ""

    mock_edit_window._update_list_user_defined_tools([mock_combobox])

    assert not button.get_active()
    assert not hbox.get_sensitive()

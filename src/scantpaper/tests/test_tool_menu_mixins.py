"""Test tool_menu_mixins.py."""

from __future__ import annotations

import datetime as dt
from types import MethodType, SimpleNamespace
from typing import TYPE_CHECKING, cast

import gi
import pytest
from typing_extensions import override

from scantpaper.const import _90_DEGREES, _180_DEGREES, DIALOG_ROW_SPACING
from scantpaper.helpers import Proc
from scantpaper.scan_menu_item_mixins import ScanMenuItemMixins
from scantpaper.tools_menu_mixins import ToolsMenuMixins, _translator_sort_key
from scantpaper.window_contract import WindowContract

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from unittest.mock import MagicMock


gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    GObject,
    Gtk,
)

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo


pytestmark = pytest.mark.integration


@pytest.fixture
def mock_tool_window(
    mocker: pytest.MockerFixture,
) -> Generator[object, None, None]:
    """Fixture to provide a configured MockWindow."""
    mock_app = mocker.Mock()

    class MockWindow(Gtk.Window, ToolsMenuMixins, WindowContract):
        """Test class to hold mixin."""

        @override
        def get_application(self, *_args: object, **_kwargs: object) -> object:
            """Mock."""
            return mock_app

        @override
        def _show_message_dialog(self, **kwargs: object) -> None:
            """Mock."""

        @override
        def _update_uimanager(self) -> None:
            """Mock."""

    # Instantiate
    window = MockWindow()

    # Common mocks
    mocker.patch(
        "scantpaper.tools_menu_mixins.osd_available",
        return_value=True,
    )
    window.settings = {}
    window._dependencies = {}
    window._ocr_engine = []
    window.slist = mocker.MagicMock()
    window.post_process_progress = mocker.Mock()
    window.view = mocker.Mock()
    window._display_callback = mocker.Mock()
    window._error_callback = mocker.Mock()

    yield window

    window.destroy()


def _trigger_apply(mock_dialog_instance: object) -> None:
    """Find and trigger the apply/ok action."""
    args, _ = mock_dialog_instance.add_actions.call_args
    # add_actions maps the buttons positionally: confirm first
    apply_cb = args[0][0][1]
    apply_cb()


def test_wait_until_polls_until_predicate_is_true(
    wait_until: Callable[..., None],
) -> None:
    """The shared wait keeps polling while the predicate is false."""
    calls = []

    def predicate() -> bool:
        calls.append(True)
        return len(calls) > 1

    wait_until(predicate)

    assert len(calls) >= 2


def _open_ocr_dialog_for_height_test(
    mocker: pytest.MockerFixture,
    mock_tool_window: object,
    *,
    surface: object | None,
    expander: Gtk.Expander | None,
) -> MagicMock:
    """Open a mocked OCR dialog for the height-restoration tests."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_dialog_instance.get_content_area.return_value = mocker.Mock()
    mock_dialog_instance.get_surface.return_value = surface

    mock_ocr_controls_cls = mocker.patch("scantpaper.tools_menu_mixins.OCRControls")
    mock_ocr_controls_instance = mock_ocr_controls_cls.return_value
    mock_ocr_controls_instance.advanced_expander = expander

    mock_tool_window.settings = {
        "ocr engine": "tesseract",
        "ocr language": "eng",
        "OCR on scan": False,
        "threshold-before-ocr": False,
        "threshold tool": 0,
    }
    mock_tool_window._ocr_engine = ["tesseract"]
    mock_tool_window.ocr_dialog(None, None)
    return cast("MagicMock", mock_dialog_instance)


def test_rotate_90(mock_tool_window: object) -> None:
    """Test rotate_90."""
    mock_tool_window.slist.get_selected_indices.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]

    mock_tool_window.rotate_90(None, None)

    mock_tool_window.slist.rotate.assert_called_once()
    call_kwargs = mock_tool_window.slist.rotate.call_args[1]
    assert call_kwargs["angle"] == -_90_DEGREES
    assert call_kwargs["page"] == "pageobject"


def test_rotate_180(mock_tool_window: object) -> None:
    """Test rotate_180."""
    mock_tool_window.slist.get_selected_indices.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]

    mock_tool_window.rotate_180(None, None)

    mock_tool_window.slist.rotate.assert_called_once()
    call_kwargs = mock_tool_window.slist.rotate.call_args[1]
    assert call_kwargs["angle"] == _180_DEGREES
    assert call_kwargs["page"] == "pageobject"


def test_rotate_270(mock_tool_window: object) -> None:
    """Test rotate_270."""
    mock_tool_window.slist.get_selected_indices.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]

    mock_tool_window.rotate_270(None, None)

    mock_tool_window.slist.rotate.assert_called_once()
    call_kwargs = mock_tool_window.slist.rotate.call_args[1]
    assert call_kwargs["angle"] == _90_DEGREES
    assert call_kwargs["page"] == "pageobject"


def test_auto_rotate(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """The auto-rotate action runs the selection as one undoable batch."""
    mock_tool_window.settings = {"tessdata directory": "/tessdata/"}
    mock_tool_window.slist.get_selected_indices.return_value = [0, 1]
    mock_tool_window.slist.indices2pages.return_value = ["p1", "p2"]
    show = mocker.patch.object(mock_tool_window, "_show_message_dialog")

    mock_tool_window.auto_rotate(None, None)

    mock_tool_window.slist.begin_undo_batch.assert_called_once()
    mock_tool_window.slist.end_undo_batch.assert_called_once()
    call_kwargs = mock_tool_window.slist.auto_rotate.call_args[1]
    assert call_kwargs["pages"] == ["p1", "p2"]
    assert call_kwargs["tessdata_dir"] == "/tessdata/"

    summary_callback = call_kwargs["summary_callback"]
    finished_callback = call_kwargs["finished_callback"]
    summary_callback(SimpleNamespace(info="not a summary"))
    response = SimpleNamespace(
        info={"type": "auto-rotate-summary", "rotated": 1, "unchanged": 1}
    )
    summary_callback(response)
    finished_callback(response)

    mock_tool_window.post_process_progress.finish.assert_called_once_with(response)
    text = show.call_args.kwargs["text"]
    assert "1 rotated" in text
    assert "1 left unchanged" in text


def test_auto_rotate_without_selection(mock_tool_window: object) -> None:
    """No page selection means no request and no undo batch."""
    mock_tool_window.slist.get_selected_indices.return_value = []
    mock_tool_window.slist.indices2pages.return_value = []

    mock_tool_window.auto_rotate(None, None)

    mock_tool_window.slist.begin_undo_batch.assert_not_called()
    mock_tool_window.slist.auto_rotate.assert_not_called()


def test_auto_rotate_ends_undo_batch_on_error(mock_tool_window: object) -> None:
    """The undo batch is closed even when the request cannot be queued."""
    mock_tool_window.slist.get_selected_indices.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["p1"]
    mock_tool_window.slist.auto_rotate.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        mock_tool_window.auto_rotate(None, None)

    mock_tool_window.slist.end_undo_batch.assert_called_once()


def test_threshold_dialog(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the threshold dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {"threshold tool": 50}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_tool_window.threshold(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.threshold.assert_called_once()
    call_kwargs = mock_tool_window.slist.threshold.call_args[1]
    assert call_kwargs["threshold"] == 50
    assert call_kwargs["page"] == "uuid"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_threshold_dialog_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the threshold dialog with no pages selected."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_tool_window.settings = {"threshold tool": 50}
    mock_tool_window.slist.get_page_index.return_value = []

    mock_tool_window.threshold(None, None)

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.threshold.assert_not_called()


def test_reduce_colours_dialog(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the reduce_colours dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {"quantize colours": 4}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_tool_window.reduce_colours(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.begin_undo_batch.assert_called_once()
    mock_tool_window.slist.reduce_colours.assert_called_once()
    call_kwargs = mock_tool_window.slist.reduce_colours.call_args[1]
    assert call_kwargs["colours"] == 4
    assert call_kwargs["page"] == "uuid"
    mock_tool_window.slist.end_undo_batch.assert_called_once()

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_reduce_colours_dialog_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the reduce_colours dialog with no pages selected."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_tool_window.settings = {"quantize colours": 4}
    mock_tool_window.slist.get_page_index.return_value = []

    mock_tool_window.reduce_colours(None, None)

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.reduce_colours.assert_not_called()


def test_reduce_colours_dialog_colours_label(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the reduce_colours dialog exposes a spaced colour limit row."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox
    mock_tool_window.settings = {"quantize colours": 4}

    mock_tool_window.reduce_colours(None, None)

    hbox = next(
        call.args[0]
        for call in mock_vbox.append.call_args_list
        if isinstance(call.args[0], Gtk.Box)
    )
    labels = [
        child.get_text()
        for child in list(hbox.observe_children())
        if isinstance(child, Gtk.Label)
    ]
    assert "Colours" in labels
    assert hbox.get_spacing() == DIALOG_ROW_SPACING, "row widgets are spaced"


def test_threshold_dialog_ink_strength_label(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the threshold dialog labels the slider as ink strength."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {"threshold tool": 20}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_tool_window.threshold(None, None)

    hboxt = next(
        call.args[0]
        for call in mock_vbox.append.call_args_list
        if isinstance(call.args[0], Gtk.Box)
    )
    labels = [
        child.get_text()
        for child in list(hboxt.observe_children())
        if isinstance(child, Gtk.Label)
    ]
    assert "Ink strength" in labels
    assert hboxt.get_spacing() == DIALOG_ROW_SPACING, "row widgets are spaced"


def test_brightness_contrast_dialog(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the brightness_contrast dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {"brightness tool": 20, "contrast tool": 30}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_tool_window.brightness_contrast(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.brightness_contrast.assert_called_once()
    call_kwargs = mock_tool_window.slist.brightness_contrast.call_args[1]
    assert call_kwargs["brightness"] == 20
    assert call_kwargs["contrast"] == 30
    assert call_kwargs["page"] == "uuid"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_brightness_contrast_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test brightness_contrast with no pages."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_tool_window.settings = {"brightness tool": 20, "contrast tool": 30}
    mock_tool_window.slist.get_page_index.return_value = []

    mock_tool_window.brightness_contrast(None, None)
    _trigger_apply(mock_dialog_cls.return_value)

    mock_tool_window.slist.brightness_contrast.assert_not_called()


def test_negate_dialog(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the negate dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {"Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_tool_window.negate(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.negate.assert_called_once()
    call_kwargs = mock_tool_window.slist.negate.call_args[1]
    assert call_kwargs["page"] == "uuid"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_negate_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test negate with no pages."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_tool_window.settings = {"Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = []

    mock_tool_window.negate(None, None)
    _trigger_apply(mock_dialog_cls.return_value)

    mock_tool_window.slist.negate.assert_not_called()


def test_unsharp(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the unsharp dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {
        "unsharp radius": 5.0,
        "unsharp percentage": 100,
        "unsharp threshold": 10,
        "Page range": "selected",
    }
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_tool_window.unsharp(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.unsharp.assert_called_once()
    call_kwargs = mock_tool_window.slist.unsharp.call_args[1]
    assert call_kwargs["radius"] == 5.0
    assert call_kwargs["percent"] == 100
    assert call_kwargs["threshold"] == 10
    assert call_kwargs["page"] == "uuid"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_unsharp_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test unsharp with no pages."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_tool_window.settings = {
        "unsharp radius": 5,
        "unsharp percentage": 50,
        "unsharp threshold": 10,
        "Page range": "selected",
    }
    mock_tool_window.slist.get_page_index.return_value = []

    mock_tool_window.unsharp(None, None)
    _trigger_apply(mock_dialog_cls.return_value)

    mock_tool_window.slist.unsharp.assert_not_called()


def test_crop_dialog(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the crop dialog."""
    mock_crop_cls = mocker.patch("scantpaper.tools_menu_mixins.Crop")
    mock_crop_instance = mock_crop_cls.return_value
    mock_crop_instance.page_range = "selected"

    mock_page = mocker.Mock()
    mock_page.get_size.return_value = (100, 50)
    mock_tool_window._current_page = mock_page

    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.data = [[0, 0, "uuid"]]

    mock_selection = mocker.Mock()
    mock_selection.x = 10
    mock_selection.y = 10
    mock_selection.width = 50
    mock_selection.height = 50
    mock_tool_window.settings = {
        "selection": mock_selection,
        "image_control_tool": "selectordragger",
    }

    mock_tool_window.crop_dialog(None, None)

    mock_crop_cls.assert_called()

    _trigger_apply(mock_crop_instance)

    mock_tool_window.slist.crop.assert_called_once()
    call_kwargs = mock_tool_window.slist.crop.call_args[1]
    assert call_kwargs["x"] == 10
    assert call_kwargs["y"] == 10
    assert call_kwargs["w"] == 50
    assert call_kwargs["h"] == 50
    assert call_kwargs["page"] == "uuid"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_crop_dialog_existing(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the crop dialog when already open."""
    mock_tool_window._windowc = mocker.Mock()
    mock_tool_window.crop_dialog(None, None)
    mock_tool_window._windowc.present.assert_called_once()


def test_crop_dialog_tool_activation(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test that crop dialog activates the combined tool if necessary."""
    mocker.patch("scantpaper.tools_menu_mixins.Crop")
    mock_page = mocker.Mock()
    mock_page.get_size.return_value = (100, 50)
    mock_tool_window._current_page = mock_page
    mock_tool_window.activate_action = mocker.Mock()

    # Case 1: Tool is already selector
    mock_tool_window.settings = {"image_control_tool": "selector", "selection": None}
    mock_tool_window.crop_dialog(None, None)
    mock_tool_window.activate_action.assert_not_called()

    # Case 2: Tool is selectordragger
    mock_tool_window._windowc = None  # reset
    mock_tool_window.settings = {
        "image_control_tool": "selectordragger",
        "selection": None,
    }
    mock_tool_window.crop_dialog(None, None)
    mock_tool_window.activate_action.assert_not_called()

    # Case 3: Tool is dragger
    mock_tool_window._windowc = None  # reset
    mock_tool_window.settings = {"image_control_tool": "dragger", "selection": None}
    mock_tool_window.crop_dialog(None, None)
    mock_tool_window.activate_action.assert_called_with("tooltype", mocker.ANY)
    # verify it's selectordragger
    args, _ = mock_tool_window.activate_action.call_args
    assert args[1].get_string() == "selectordragger"


def test_crop_selection_no_selection(mock_tool_window: object) -> None:
    """Test crop_selection with no selection in settings."""
    mock_tool_window.settings = {"selection": None, "image_control_tool": "selector"}
    mock_tool_window.crop_selection(None, None)
    mock_tool_window.slist.crop.assert_not_called()


def test_crop_selection_no_pages(mock_tool_window: object) -> None:
    """Test crop_selection with no pages selected."""
    mock_tool_window.settings = {
        "selection": "something",
        "image_control_tool": "selector",
    }
    mock_tool_window.slist.get_selected_indices.return_value = []
    mock_tool_window.crop_selection(None, None)
    mock_tool_window.slist.crop.assert_not_called()


def test_crop_dialog_selection_change(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test that crop dialog binds selection to view."""
    mock_crop_cls = mocker.patch("scantpaper.tools_menu_mixins.Crop")
    mock_crop_instance = mock_crop_cls.return_value
    mock_crop_instance.page_range = "selected"

    mock_page = mocker.Mock()
    mock_page.get_size.return_value = (100, 50)
    mock_tool_window._current_page = mock_page

    mock_tool_window.view = mocker.Mock()
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.settings = {"selection": None, "image_control_tool": "selector"}

    mock_tool_window.crop_dialog(None, None)

    mock_tool_window.view.bind_property.assert_called_with(
        "selection",
        mock_crop_instance,
        "selection",
        GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
    )


def test_split_dialog(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the split dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value

    mock_page = mocker.Mock()
    mock_page.get_size.return_value = (100, 50)
    mock_tool_window._current_page = mock_page

    mock_tool_window.view = mocker.Mock()
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.settings = {}

    mock_tool_window.split_dialog(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.split_page.assert_called_once()

    # Execute finished callback
    call_kwargs = mock_tool_window.slist.split_page.call_args[1]
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_split_dialog_interaction(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test split dialog interaction including horizontal split."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog = mock_dialog_cls.return_value
    mock_dialog.get_content_area.return_value = mocker.Mock()  # vbox

    # Patch Gtk.Box to avoid TypeError when packing mock widgets
    mocker.patch("scantpaper.tools_menu_mixins.Gtk.Box")

    # Mock DropDown which is imported in tools_menu_mixins
    mock_combo_cls = mocker.patch("scantpaper.tools_menu_mixins.DropDown")
    mock_combo = mock_combo_cls.return_value

    # Mock SpinButton
    mock_spin_cls = mocker.patch("gi.repository.Gtk.SpinButton.new_with_range")
    mock_spin = mock_spin_cls.return_value
    mock_spin.get_value.return_value = 50

    mock_page = mocker.Mock()
    mock_page.get_size.return_value = (100, 100)
    mock_tool_window._current_page = mock_page
    mock_tool_window.view = mocker.Mock()
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.settings = {}

    # 1. Open dialog
    mock_tool_window.split_dialog(None, None)

    # Extract callbacks
    # DropDown changed
    combo_changed_cb = mock_combo.connect.call_args_list[0][0][1]

    # 2. Test Horizontal change
    # direction data is [["v", ...], ["h", ...]]
    # mock get_active to return 1 (horizontal)
    mock_combo.get_active.return_value = 1
    combo_changed_cb(None)

    # Verify _update_view_position called for H
    # We can check set_selection on view
    args, _ = mock_tool_window.view.set_selection.call_args
    selection = args[0]
    assert selection.width == 100
    # selection.height should be 50 (spin value)

    # 3. Test Apply callback with H
    args, _ = mock_dialog.add_actions.call_args
    actions = args[0]
    apply_cb = actions[0][1]
    apply_cb()

    mock_tool_window.slist.split_page.assert_called_with(
        direction="h",
        position=50,
        page=mocker.ANY,
        queued_callback=mocker.ANY,
        started_callback=mocker.ANY,
        running_callback=mocker.ANY,
        finished_callback=mocker.ANY,
        error_callback=mocker.ANY,
        display_callback=mocker.ANY,
    )

    # 4. Test Cancel callback
    cancel_cb = actions[1][1]
    cancel_cb()
    mock_dialog.destroy.assert_called()
    mock_tool_window.view.disconnect.assert_called()


def test_split_no_pages(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test split with no pages."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mocker.patch("scantpaper.tools_menu_mixins.DropDown")
    mocker.patch("scantpaper.tools_menu_mixins.Gtk.Box")

    mock_tool_window._current_page = mocker.Mock()
    mock_tool_window._current_page.get_size.return_value = (100, 100)
    mock_tool_window.view = mocker.Mock()

    mock_tool_window.slist.get_page_index.return_value = []

    mock_tool_window.split_dialog(None, None)
    _trigger_apply(mock_dialog_cls.return_value)

    mock_tool_window.slist.split_page.assert_not_called()


def test_split_selection_changed(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test split dialog selection changed on view."""
    mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_combo_cls = mocker.patch("scantpaper.tools_menu_mixins.DropDown")
    mock_combo = mock_combo_cls.return_value
    mock_combo.get_active.return_value = 0
    mocker.patch("scantpaper.tools_menu_mixins.Gtk.Box")
    mock_spin = mocker.patch("gi.repository.Gtk.SpinButton.new_with_range").return_value

    mock_tool_window._current_page = mocker.Mock()
    mock_tool_window._current_page.get_size.return_value = (100, 100)
    mock_tool_window.view = mocker.Mock()
    mock_tool_window.split_dialog(None, None)

    args, _ = mock_tool_window.view.connect.call_args
    assert args[0] == "selection-changed"
    callback = args[1]

    selection = mocker.Mock()
    selection.x = 10
    selection.width = 20
    selection.y = 5
    selection.height = 10

    # direction "v" (default)
    callback(None, selection)
    mock_spin.set_value.assert_called_with(30)  # 10 + 20


def test_split_selection_changed_h(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test split dialog selection changed on view."""
    mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_combo_cls = mocker.patch("scantpaper.tools_menu_mixins.DropDown")
    mock_combo = mock_combo_cls.return_value
    mock_combo.get_active.return_value = 1
    mocker.patch("scantpaper.tools_menu_mixins.Gtk.Box")
    mock_spin = mocker.patch("gi.repository.Gtk.SpinButton.new_with_range").return_value

    mock_tool_window._current_page = mocker.Mock()
    mock_tool_window._current_page.get_size.return_value = (100, 100)
    mock_tool_window.view = mocker.Mock()
    mock_tool_window.split_dialog(None, None)

    args, _ = mock_tool_window.view.connect.call_args
    assert args[0] == "selection-changed"
    callback = args[1]

    selection = mocker.Mock()
    selection.x = 10
    selection.width = 20
    selection.y = 5
    selection.height = 10

    # direction "h"
    callback(None, selection)
    mock_spin.set_value.assert_called_with(15)  # 10 + 5


def test_unpaper_dialog(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the unpaper dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]

    mock_unpaper = mocker.Mock()
    mock_unpaper.get_options.return_value = {}
    mock_unpaper.get_cmdline.return_value = ["unpaper"]
    mock_unpaper.get_option.return_value = "direction"
    mock_tool_window._unpaper = mock_unpaper

    mock_tool_window.unpaper_dialog(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.unpaper.assert_called_once()
    call_kwargs = mock_tool_window.slist.unpaper.call_args[1]
    assert call_kwargs["options"]["command"] == ["unpaper"]
    assert call_kwargs["options"]["direction"] == "direction"
    assert call_kwargs["page"] == "pageobject"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_unpaper_dialog_existing(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test unpaper_dialog when already open."""
    mock_tool_window._windowu = mocker.Mock()
    mock_tool_window.unpaper_dialog(None, None)
    mock_tool_window._windowu.present.assert_called_once()


def test_ocr_dialog(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the ocr dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_ocr_controls_cls = mocker.patch("scantpaper.tools_menu_mixins.OCRControls")
    mock_ocr_controls_instance = mock_ocr_controls_cls.return_value
    mock_ocr_controls_instance.engine = "tesseract"
    mock_ocr_controls_instance.language = "eng"
    mock_ocr_controls_instance.variables = "user_words_file=/tmp/words.txt"
    mock_ocr_controls_instance.psm = "7"
    mock_ocr_controls_instance.engine_mode = "lstm"
    mock_ocr_controls_instance.tessdata_dir = "/models/tessdata_best"
    mock_ocr_controls_instance.validation_error = None
    mock_ocr_controls_instance.threshold = True
    mock_ocr_controls_instance.threshold_value = 50

    mock_tool_window.settings = {
        "ocr engine": "tesseract",
        "ocr language": "eng",
        "tessdata directory": "/models/system",
        "OCR on scan": False,
        "threshold-before-ocr": False,
        "threshold tool": 0,
    }
    mock_tool_window._ocr_engine = ["tesseract"]
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]

    mock_tool_window._ocr_finished_callback = mocker.Mock()
    mock_tool_window._ocr_display_callback = mocker.Mock()

    mock_tool_window.ocr_dialog(None, None)

    mock_dialog_cls.assert_called()
    mock_ocr_controls_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    assert mock_tool_window.settings["tesseract variables"] == (
        "user_words_file=/tmp/words.txt"
    )
    assert mock_tool_window.settings["ocr psm"] == "7"
    assert mock_tool_window.settings["ocr engine mode"] == "lstm"
    assert mock_tool_window.settings["tessdata directory"] == "/models/tessdata_best"
    assert mock_ocr_controls_cls.call_args.kwargs["tessdata_dir"] == "/models/system"
    mock_tool_window.slist.ocr_pages.assert_called_once()
    call_kwargs = mock_tool_window.slist.ocr_pages.call_args[1]
    assert call_kwargs["engine"] == "tesseract"
    assert call_kwargs["language"] == "eng"
    assert call_kwargs["variables"] == "user_words_file=/tmp/words.txt"
    assert call_kwargs["psm"] == "7"
    assert call_kwargs["engine_mode"] == "lstm"
    assert call_kwargs["tessdata_dir"] == "/models/tessdata_best"
    assert call_kwargs["threshold"] == 50
    assert call_kwargs["pages"] == ["pageobject"]


def test_ocr_dialog_restores_height_when_advanced_options_collapse(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Collapsing the advanced options restores the pre-expand height."""
    surface = mocker.Mock()
    surface.get_width.return_value = 600
    surface.get_height.return_value = 620
    expander = Gtk.Expander()
    dialog = _open_ocr_dialog_for_height_test(
        mocker, mock_tool_window, surface=surface, expander=expander
    )

    expander.set_expanded(True)
    dialog.set_default_size.assert_not_called()

    expander.set_expanded(False)
    dialog.set_default_size.assert_called_once_with(600, 620)


def test_ocr_dialog_without_surface_skips_height_restore(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """A missing surface does not raise or resize the dialog."""
    expander = Gtk.Expander()
    dialog = _open_ocr_dialog_for_height_test(
        mocker, mock_tool_window, surface=None, expander=expander
    )

    expander.set_expanded(True)
    expander.set_expanded(False)

    dialog.set_default_size.assert_not_called()


def test_ocr_dialog_without_advanced_expander_does_not_restore_height(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Controls without an advanced expander do not try to resize."""
    surface = mocker.Mock()
    dialog = _open_ocr_dialog_for_height_test(
        mocker, mock_tool_window, surface=surface, expander=None
    )

    dialog.set_default_size.assert_not_called()


def test_ocr_dialog_collapse_without_prior_expand_does_not_resize(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """A collapse with no recorded height leaves the dialog alone."""
    surface = mocker.Mock()
    surface.get_width.return_value = 600
    surface.get_height.return_value = 620
    expander = Gtk.Expander()
    expander.set_expanded(True)
    dialog = _open_ocr_dialog_for_height_test(
        mocker, mock_tool_window, surface=surface, expander=expander
    )

    expander.set_expanded(False)

    dialog.set_default_size.assert_not_called()


def test_ocr_dialog_window_restores_height_after_collapse(
    mocker: pytest.MockerFixture,
    mock_tool_window: object,
    wait_until: Callable[..., None],
) -> None:
    """Collapsing the real expander restores the window height."""
    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/5/tessdata/", None),
    )
    mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        return_value=["eng"],
    )
    mocker.patch(
        "scantpaper.postprocess_controls.languages",
        return_value={"eng": "English"},
    )
    mock_tool_window.settings = {
        "ocr engine": "tesseract",
        "ocr language": "eng",
        "OCR on scan": False,
        "threshold-before-ocr": False,
        "threshold tool": 0,
    }
    mock_tool_window._ocr_engine = [["tesseract", "Tesseract", "desc"]]
    mock_tool_window.present()
    mock_tool_window.ocr_dialog(None, None)

    dialog = mock_tool_window._windowo
    content = dialog.get_content_area()
    frame = content.get_first_child()
    controls = content.get_last_child()
    expander = controls.advanced_expander
    assert expander is not None

    natural_frame_height = frame.measure(Gtk.Orientation.VERTICAL, -1)[1]
    wait_until(
        lambda: (
            dialog.get_surface() is not None
            and dialog.get_surface().get_height() > 0
            and frame.get_allocation().height == natural_frame_height
        ),
    )
    surface = dialog.get_surface()
    assert surface is not None
    initial_height = surface.get_height()
    initial_frame_height = natural_frame_height

    expander.set_expanded(True)
    wait_until(
        lambda: dialog.get_surface().get_height() > initial_height,
    )
    expander.set_expanded(False)
    wait_until(
        lambda: dialog.get_surface().get_height() == initial_height,
    )

    assert frame.get_allocation().height == initial_frame_height
    dialog.destroy()


def test_ocr_dialog_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the ocr dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_ocr_controls_cls = mocker.patch("scantpaper.tools_menu_mixins.OCRControls")
    mock_ocr_controls_instance = mock_ocr_controls_cls.return_value
    mock_ocr_controls_instance.engine = "tesseract"
    mock_ocr_controls_instance.language = "eng"
    mock_ocr_controls_instance.variables = ""
    mock_ocr_controls_instance.validation_error = None
    mock_ocr_controls_instance.threshold = True
    mock_ocr_controls_instance.threshold_value = 50

    mock_tool_window.settings = {
        "ocr engine": "tesseract",
        "ocr language": "eng",
        "OCR on scan": False,
        "threshold-before-ocr": False,
        "threshold tool": 0,
    }
    mock_tool_window._ocr_engine = ["tesseract"]
    mock_tool_window.slist.get_page_index.return_value = []
    mock_tool_window.slist.indices2pages.return_value = (x for x in ())

    mock_tool_window._ocr_finished_callback = mocker.Mock()
    mock_tool_window._ocr_display_callback = mocker.Mock()

    mock_tool_window.ocr_dialog(None, None)

    mock_dialog_cls.assert_called()
    mock_ocr_controls_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.ocr_pages.assert_not_called()


def test_ocr_dialog_existing(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test ocr_dialog when already open."""
    mock_tool_window._windowo = mocker.Mock()
    mock_tool_window.ocr_dialog(None, None)
    mock_tool_window._windowo.present.assert_called_once()


def test_ocr_dialog_validation_error_blocks_dispatch(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the OCR dialog shows an error and does not dispatch on invalid input."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_dialog_instance.get_content_area.return_value = mocker.Mock()

    mock_ocr_controls_cls = mocker.patch("scantpaper.tools_menu_mixins.OCRControls")
    mock_ocr_controls_instance = mock_ocr_controls_cls.return_value
    mock_ocr_controls_instance.validation_error = "Some problem"

    mock_tool_window.settings = {
        "ocr engine": "tesseract",
        "ocr language": "eng",
        "OCR on scan": False,
        "threshold-before-ocr": False,
        "threshold tool": 0,
    }
    mock_tool_window._ocr_engine = ["tesseract"]
    mock_tool_window._show_message_dialog = mocker.Mock()

    mock_tool_window.ocr_dialog(None, None)
    _trigger_apply(mock_dialog_instance)

    mock_tool_window._show_message_dialog.assert_called_once()
    call_kwargs = mock_tool_window._show_message_dialog.call_args[1]
    assert call_kwargs["text"] == "Some problem"
    mock_tool_window.slist.ocr_pages.assert_not_called()


def test_user_defined_dialog(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the user_defined_dialog."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_vbox = mocker.Mock()
    mock_dialog_instance.get_content_area.return_value = mock_vbox

    mock_tool_window.settings = {"current_udt": "", "Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]

    mock_combobox = mocker.Mock()
    mock_combobox.get_active_text.return_value = "my-tool"
    mock_tool_window._pref_udt_cmbx = mock_combobox

    # We can inject the method
    mock_tool_window._add_udt_combobox = lambda _hbox: mock_tool_window._pref_udt_cmbx

    mock_tool_window.user_defined_dialog(None, None)

    mock_dialog_cls.assert_called()

    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.user_defined.assert_called_once()
    call_kwargs = mock_tool_window.slist.user_defined.call_args[1]
    assert call_kwargs["command"] == "my-tool"
    assert call_kwargs["page"] == "pageobject"

    # Execute finished callback
    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_user_defined_dialog_uses_displayed_tool(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """The Tools dialog stores and applies the displayed tool."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_dialog_instance.get_content_area.return_value = mocker.Mock()

    mock_tool_window.settings = {
        "current_udt": None,
        "user_defined_tools": ["tool1 %i", "tool2 %i"],
        "Page range": "selected",
    }
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["pageobject"]
    mock_tool_window._add_udt_combobox = MethodType(
        ScanMenuItemMixins._add_udt_combobox, mock_tool_window
    )

    mock_tool_window.user_defined_dialog(None, None)
    _trigger_apply(mock_dialog_instance)

    assert mock_tool_window.settings["current_udt"] == "tool1 %i"
    call_kwargs = mock_tool_window.slist.user_defined.call_args[1]
    assert call_kwargs["command"] == "tool1 %i"
    assert call_kwargs["page"] == "pageobject"


def test_user_defined_no_pages(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test user_defined with no pages."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_tool_window.settings = {"Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = []
    # mock combobox creation
    mock_tool_window._add_udt_combobox = lambda _x: mocker.Mock()

    mock_tool_window.user_defined_dialog(None, None)
    _trigger_apply(mock_dialog_cls.return_value)

    mock_tool_window.slist.user_defined.assert_not_called()


def test_user_defined_dialog_batch(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test the user_defined_dialog in batch mode."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_dialog_instance.get_content_area.return_value = mocker.Mock()

    mock_tool_window.settings = {"current_udt": "", "Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = [0, 1]
    mock_tool_window.slist.indices2pages.return_value = ["page1", "page2"]

    mock_combobox = mocker.Mock()
    mock_combobox.get_active_text.return_value = "my-tool"
    mock_tool_window._pref_udt_cmbx = mock_combobox
    mock_tool_window._add_udt_combobox = lambda _hbox: mock_combobox

    mock_checkbutton = mocker.Mock()
    mock_checkbutton.get_active.return_value = True
    mocker.patch(
        "scantpaper.tools_menu_mixins.Gtk.CheckButton", return_value=mock_checkbutton
    )

    mock_tool_window.user_defined_dialog(None, None)
    _trigger_apply(mock_dialog_instance)

    call_kwargs = mock_tool_window.slist.user_defined.call_args[1]
    assert call_kwargs["pages"] == ["page1", "page2"]
    assert call_kwargs["command"] == "my-tool"
    assert call_kwargs["message_callback"] == mock_tool_window._udt_message_callback
    mock_tool_window.slist.begin_undo_batch.assert_called_once()
    mock_tool_window.slist.end_undo_batch.assert_called_once()

    finished_callback = call_kwargs["finished_callback"]
    finished_callback("response")
    mock_tool_window.post_process_progress.finish.assert_called_with("response")


def test_user_defined_dialog_batch_no_tool(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Batch mode with no tool selected does nothing."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_dialog_instance.get_content_area.return_value = mocker.Mock()

    mock_tool_window.settings = {"current_udt": "", "Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["page1"]

    mock_combobox = mocker.Mock()
    mock_combobox.get_active_text.return_value = None
    mock_tool_window._pref_udt_cmbx = mock_combobox
    mock_tool_window._add_udt_combobox = lambda _hbox: mock_combobox

    mock_checkbutton = mocker.Mock()
    mock_checkbutton.get_active.return_value = True
    mocker.patch(
        "scantpaper.tools_menu_mixins.Gtk.CheckButton", return_value=mock_checkbutton
    )

    mock_tool_window.user_defined_dialog(None, None)
    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.user_defined.assert_not_called()
    mock_tool_window.slist.begin_undo_batch.assert_not_called()
    mock_tool_window.slist.end_undo_batch.assert_not_called()


def test_udt_message_callback(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """The batch message callback shows an info dialog with the message."""
    mock_tool_window._show_message_dialog = mocker.Mock()

    valid = mocker.Mock()
    valid.info = {"info": "No pages were modified"}
    mock_tool_window._udt_message_callback(valid)
    mock_tool_window._show_message_dialog.assert_called_once()
    assert mock_tool_window._show_message_dialog.call_args[1]["text"] == (
        "No pages were modified"
    )

    mock_tool_window._show_message_dialog.reset_mock()
    invalid = mocker.Mock()
    invalid.info = "not a dict"
    mock_tool_window._udt_message_callback(invalid)
    mock_tool_window._show_message_dialog.assert_not_called()


def test_user_defined_dialog_batch_rejects_per_page_only(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Batch mode refuses a tool using %o or %r."""
    mock_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.Dialog")
    mock_dialog_instance = mock_dialog_cls.return_value
    mock_dialog_instance.get_content_area.return_value = mocker.Mock()

    mock_tool_window.settings = {"current_udt": "", "Page range": "selected"}
    mock_tool_window.slist.get_page_index.return_value = [0]
    mock_tool_window.slist.indices2pages.return_value = ["page1"]
    mock_tool_window._show_message_dialog = mocker.Mock()

    mock_combobox = mocker.Mock()
    mock_combobox.get_active_text.return_value = "convert %i %o"
    mock_tool_window._pref_udt_cmbx = mock_combobox
    mock_tool_window._add_udt_combobox = lambda _hbox: mock_combobox

    mock_checkbutton = mocker.Mock()
    mock_checkbutton.get_active.return_value = True
    mocker.patch(
        "scantpaper.tools_menu_mixins.Gtk.CheckButton", return_value=mock_checkbutton
    )

    mock_tool_window.user_defined_dialog(None, None)
    _trigger_apply(mock_dialog_instance)

    mock_tool_window.slist.user_defined.assert_not_called()
    mock_tool_window.slist.begin_undo_batch.assert_not_called()
    mock_tool_window.slist.end_undo_batch.assert_not_called()
    mock_tool_window._show_message_dialog.assert_called_once()


def test_email_dialog(mocker: pytest.MockerFixture, mock_tool_window: object) -> None:
    """Test the email dialog."""
    mock_save_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.SaveDialog")
    mock_save_dialog_instance = mock_save_dialog_cls.return_value
    mock_save_dialog_instance.pdf_user_password = "password"
    mock_save_dialog_instance.page_range = "all"
    mock_save_dialog_instance.downsample = False
    mock_save_dialog_instance.downsample_dpi = 300
    mock_save_dialog_instance.pdf_compression = "auto"
    mock_save_dialog_instance.jpeg_quality = 75
    mock_save_dialog_instance.meta_datetime = "now"

    mocker.patch(
        "scantpaper.tools_menu_mixins.expand_metadata_pattern", return_value="doc"
    )
    mocker.patch("scantpaper.tools_menu_mixins.collate_metadata", return_value={})

    mock_tool_window.settings = {
        "Page range": "all",
        "ocr language": "eng",
        "use_time": True,
        "datetime offset": dt.timedelta(0),
        "title": "Title",
        "title-suggestions": [],
        "author": "Author",
        "author-suggestions": [],
        "subject": "Subject",
        "subject-suggestions": [],
        "keywords": "Keywords",
        "keywords-suggestions": [],
        "quality": 75,
        "downsample dpi": 300,
        "downsample": False,
        "pdf compression": "auto",
        "bilevel compression": "g4",
        "default filename": "doc",
        "convert whitespace to underscores": True,
    }

    mock_tool_window.session = mocker.Mock()
    mock_tool_window.session.name = "session_name"
    mock_tool_window._list_of_page_uuids = mocker.Mock(return_value=["uuid1", "uuid2"])

    mock_tool_window.email(None, None)

    mock_save_dialog_cls.assert_called()
    assert (
        mock_save_dialog_cls.call_args.kwargs["page_text_provider"]
        == mock_tool_window.slist.get_page_text_layers
    )
    assert mock_save_dialog_cls.call_args.kwargs["ocr_language"] == "eng"
    assert (
        mock_save_dialog_cls.call_args.kwargs["metadata_error_callback"]
        is mock_tool_window._error_callback
    )

    _trigger_apply(mock_save_dialog_instance)

    mock_tool_window.slist.save_pdf.assert_called_once()
    call_kwargs = mock_tool_window.slist.save_pdf.call_args[1]
    assert call_kwargs["path"] == "session_name/doc.pdf"
    assert call_kwargs["list_of_pages"] == ["uuid1", "uuid2"]
    assert call_kwargs["options"]["user-password"] == "password"


def test_email_dialog_existing(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test email dialog when already open."""
    mock_tool_window._windowe = mocker.Mock()
    mock_tool_window.email(None, None)
    mock_tool_window._windowe.present.assert_called_once()


def test_email_execution_flow(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test email execution including success and failure callback."""
    mock_save_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.SaveDialog")
    mock_save_dialog = mock_save_dialog_cls.return_value
    mock_save_dialog.meta_datetime = dt.datetime.now(_LOCAL_TZ)
    # Mock attributes accessed in callback
    mock_save_dialog.downsample = False
    mock_save_dialog.downsample_dpi = 300
    mock_save_dialog.pdf_compression = "auto"
    mock_save_dialog.jpeg_quality = 75
    mock_save_dialog.pdf_user_password = ""

    mocker.patch(
        "scantpaper.tools_menu_mixins.expand_metadata_pattern", return_value="doc"
    )
    mocker.patch("scantpaper.tools_menu_mixins.collate_metadata", return_value={})
    mock_exec = mocker.patch(
        "scantpaper.tools_menu_mixins.exec_command", return_value=Proc(0, "", "")
    )
    mock_launch = mocker.patch("scantpaper.tools_menu_mixins.launch_default_for_file")
    mock_tool_window._show_message_dialog = mocker.Mock()

    mock_tool_window.settings = {
        "Page range": "all",
        "ocr language": "eng",
        "use_time": True,
        "datetime offset": dt.timedelta(0),
        "title": "",
        "title-suggestions": [],
        "author": "",
        "author-suggestions": [],
        "subject": "",
        "subject-suggestions": [],
        "keywords": "",
        "keywords-suggestions": [],
        "quality": 75,
        "downsample dpi": 300,
        "downsample": False,
        "pdf compression": "auto",
        "bilevel compression": "g4",
        "default filename": "doc",
        "convert whitespace to underscores": True,
        "view files toggle": True,
    }
    mock_tool_window.session = mocker.Mock()
    mock_tool_window.session.name = "sess"
    mock_tool_window._list_of_page_uuids = mocker.Mock(return_value=["uuid"])
    mock_tool_window.slist.thread = mocker.Mock()

    # 1. Call email
    mock_tool_window.email(None, None)

    # 2. Trigger OK
    _trigger_apply(mock_save_dialog)

    # 3. Extract save_pdf finished_callback
    call_kwargs = mock_tool_window.slist.save_pdf.call_args[1]
    finished_callback = call_kwargs["finished_callback"]

    # 4. Call finished callback (Success case)
    finished_callback("response")

    # 5. Assertions
    mock_launch.assert_called_with("sess/doc.pdf")
    mock_exec.assert_called()
    mock_tool_window._show_message_dialog.assert_not_called()

    # Reset for failure test
    mock_exec.return_value = Proc(1, "", "error message")
    finished_callback("response")
    mock_tool_window._show_message_dialog.assert_called()


def test_email_default_filename(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test email default filename fallback."""
    mock_save_dialog_cls = mocker.patch("scantpaper.tools_menu_mixins.SaveDialog")
    mock_save_dialog = mock_save_dialog_cls.return_value
    mock_save_dialog.meta_datetime = dt.datetime.now(_LOCAL_TZ)
    mock_save_dialog.downsample = False
    mock_save_dialog.downsample_dpi = 300
    mock_save_dialog.pdf_compression = "auto"
    mock_save_dialog.jpeg_quality = 75
    mock_save_dialog.pdf_user_password = ""

    # Force empty filename from expand_metadata_pattern
    mocker.patch(
        "scantpaper.tools_menu_mixins.expand_metadata_pattern", return_value="   "
    )
    mocker.patch("scantpaper.tools_menu_mixins.collate_metadata", return_value={})
    mocker.patch(
        "scantpaper.tools_menu_mixins.exec_command", return_value=Proc(0, "", "")
    )
    mocker.patch("scantpaper.tools_menu_mixins.launch_default_for_file")

    mock_tool_window.settings = {
        "Page range": "all",
        "ocr language": "eng",
        "use_time": True,
        "datetime offset": dt.timedelta(0),
        "title": "",
        "title-suggestions": [],
        "author": "",
        "author-suggestions": [],
        "subject": "",
        "subject-suggestions": [],
        "keywords": "",
        "keywords-suggestions": [],
        "quality": 75,
        "downsample dpi": 300,
        "downsample": False,
        "pdf compression": "auto",
        "bilevel compression": "g4",
        "default filename": "doc",
        "convert whitespace to underscores": True,
        "view files toggle": False,
    }
    mock_tool_window.session = mocker.Mock()
    mock_tool_window.session.name = "sess"
    mock_tool_window._list_of_page_uuids = mocker.Mock(return_value=["uuid"])
    mock_tool_window.slist.thread = mocker.Mock()

    mock_tool_window.email(None, None)
    _trigger_apply(mock_save_dialog_cls.return_value)

    # Check that filename became "document"
    call_kwargs = mock_tool_window.slist.save_pdf.call_args[1]
    assert call_kwargs["path"] == "sess/document.pdf"


def test_about_dialog_runs(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """Test that ToolsMenuMixins.about presents the about dialog."""
    mock_about_dialog = mocker.patch("gi.repository.Gtk.AboutDialog")

    mock_tool_window.get_application().iconpath = "."

    mock_tool_window.about(None, None)

    mock_about_dialog.assert_called_once()
    instance = mock_about_dialog.return_value
    instance.present.assert_called_once()

    instance.set_program_name.assert_called()
    instance.set_version.assert_called()
    instance.set_website.assert_called()
    instance.set_logo_icon_name.assert_called()


def test_about_dialog_translators_include_silvara_and_are_sorted(
    mocker: pytest.MockerFixture, mock_tool_window: object
) -> None:
    """The about dialog credits Silvara in alphabetical order."""
    mock_about_dialog = mocker.patch("gi.repository.Gtk.AboutDialog")

    mock_tool_window.get_application().iconpath = "."

    mock_tool_window.about(None, None)

    translator_credits = (
        mock_about_dialog.return_value.set_translator_credits.call_args[0][0]
    )
    names = translator_credits.splitlines()
    assert "Silvara" in names
    assert names == sorted(names, key=_translator_sort_key)


def test_rotate_multi_page_wraps_in_undo_batch(
    mock_tool_window: object,
) -> None:
    """Rotating several pages wraps the loop in a single undo batch."""
    mock_tool_window.slist.get_selected_indices.return_value = [0, 1]
    mock_tool_window.slist.indices2pages.return_value = ["page1", "page2"]

    mock_tool_window.rotate_90(None, None)

    assert mock_tool_window.slist.rotate.call_count == 2
    assert mock_tool_window.slist.begin_undo_batch.call_count == 1
    assert mock_tool_window.slist.end_undo_batch.call_count == 1
    calls = [call[0] for call in mock_tool_window.slist.method_calls]
    assert calls.index("begin_undo_batch") < calls.index("rotate")
    assert calls.index("rotate") < calls.index("end_undo_batch")


def test_rotate_ends_undo_batch_even_on_error(
    mock_tool_window: object,
) -> None:
    """The undo batch is always closed, even if a rotation fails."""
    mock_tool_window.slist.get_selected_indices.return_value = [0, 1]
    mock_tool_window.slist.indices2pages.return_value = ["page1", "page2"]
    mock_tool_window.slist.rotate.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError):
        mock_tool_window.rotate_90(None, None)

    assert mock_tool_window.slist.end_undo_batch.call_count == 1


def test_crop_selection_wraps_in_undo_batch(
    mock_tool_window: object,
) -> None:
    """Cropping several pages wraps the loop in a single undo batch."""
    mock_tool_window.settings["selection"] = SimpleNamespace(
        x=1, y=2, width=3, height=4
    )
    mock_tool_window.slist.data = [["a", "b", "page1"], ["a", "b", "page2"]]
    mock_tool_window.slist.get_selected_indices.return_value = [0, 1]

    mock_tool_window.crop_selection(None, None)

    assert mock_tool_window.slist.crop.call_count == 2
    assert mock_tool_window.slist.begin_undo_batch.call_count == 1
    assert mock_tool_window.slist.end_undo_batch.call_count == 1
    calls = [call[0] for call in mock_tool_window.slist.method_calls]
    assert calls.index("begin_undo_batch") < calls.index("crop")
    assert calls.index("crop") < calls.index("end_undo_batch")

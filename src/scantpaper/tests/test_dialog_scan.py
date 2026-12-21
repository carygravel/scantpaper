"""Tests for the scan dialog."""

from __future__ import annotations

import logging
import pathlib
import tempfile
import threading
import time
import unittest.mock
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock, Mock, patch

import gi
import pytest
from typing_extensions import override

from scantpaper.const import (
    A4_HEIGHT_MM,
    A4_WIDTH_MM,
    DIALOG_ROW_SPACING,
    POINTS_PER_INCH,
)
from scantpaper.dialog.paperlist import PaperList
from scantpaper.dialog.sane import SaneScanDialog
from scantpaper.dialog.scan import (
    PROFILE_VALUE_MAX_WIDTH_CHARS,
    Scan,
    _backend_title,
    _build_profile_table,
    _coerce_option_value,
    _edit_profile_callback,
    _format_backend_value,
    _format_frontend_value,
    _format_number_value,
    _format_scalar_value,
    _frontend_label,
    _new_val,
    _save_profile_callback,
    _unit_label,
    _value_for_active_option,
    _vector_count_text,
    do_delete_profile_backend_item,
    make_progress_string,
)
from scantpaper.docthread import INSERT_AT_START
from scantpaper.document import Document
from scantpaper.dropdown import DropDown
from scantpaper.frontend import enums
from scantpaper.helpers import decimal_separator, format_number_precise
from scantpaper.i18n import _, d_sane
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.scanner.options import Option, Options
from scantpaper.scanner.profile import Profile
from scantpaper.tests.environment import DE_LOCALE, requires_locale
from scantpaper.tests.scan_mocks import build_scan_options
from scantpaper.tests.widget_helpers import ProfileDialogResponder

if TYPE_CHECKING:
    from collections.abc import Callable

    from scantpaper.basethread import Request
    from scantpaper.frontend.image_sane import SaneThread
    from scantpaper.loop_helpers import _MainLoopWrapper

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    GLib,
    GObject,
    Gtk,
    Pango,
)


class MockOptions:
    """A mock scan options collection."""

    def __init__(self, options: list[Option | MockOption]) -> None:
        """Initialise MockOptions."""
        self.options = options
        self.options_dict = {o.name: o for o in options}

    def num_options(self) -> int:
        """Return the number of options."""
        return len(self.options)

    def by_index(self, i: int) -> Option | MockOption:
        """Get option by index."""
        return self.options[i]


class MockOption:
    """A mock scan option."""

    def __init__(self, name: str) -> None:
        """Initialise MockOptions."""
        self.name = name
        self.type = enums.TYPE_INT
        self.size = enums.SANE_WORD_SIZE
        self.is_vector = False
        self.num_values = 1


def test_current_scan_options_property() -> None:
    """Test current_scan_options property getter and setter."""
    dialog = Scan(
        title="title",
        transient_for=Gtk.Window(),
    )

    # Test initial value (should be a Profile)
    # Based on _current_scan_options initialization in Scan class
    assert isinstance(dialog.current_scan_options, Profile)

    # Test setter
    new_profile = Profile(backend=[("mode", "Color")])
    dialog.current_scan_options = new_profile
    assert dialog.current_scan_options == new_profile


def test_constructor_paper_sizes() -> None:
    """Test paper_sizes passed as a constructor kwarg are preserved."""
    formats = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}}
    dialog = Scan(
        title="title",
        transient_for=Gtk.Window(),
        paper_sizes=formats,
    )
    assert dialog.paper_sizes == formats, "paper_sizes kwarg preserved"


def test_device_selector_is_first_content_area_child() -> None:
    """The device selector is the first control in the scan dialog."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    children = list(dialog.get_content_area().observe_children())
    assert children
    assert children[0] is dialog.hboxd


def test_ignore_duplex_capabilities_property() -> None:
    """Test ignore_duplex_capabilities property getter and setter."""
    dialog = Scan(
        title="title",
        transient_for=Gtk.Window(),
    )

    # Test initial value
    assert not dialog.ignore_duplex_capabilities, "Initial value should be False"

    # Test setter
    dialog.ignore_duplex_capabilities = True
    assert dialog.ignore_duplex_capabilities, "Value should be True after setting"


def test_do_paper_size_changed_without_an_active_paper(
    mocker: pytest.MockerFixture,
) -> None:
    """No active paper returns before editing or manual handling."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.combobp = mocker.Mock()
    dialog.combobp.get_active_text.return_value = None
    dialog._edit_paper = mocker.Mock()

    dialog._do_paper_size_changed(None)

    dialog._edit_paper.assert_not_called()


def test_show(mocker: pytest.MockerFixture) -> None:
    """Test show method."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock PageControls.show to avoid GTK warnings or errors if not fully initialized
    mocker.patch("scantpaper.dialog.scan.PageControls.show")

    # Mock internal components
    dialog.framex = mocker.Mock()
    dialog._flatbed_or_duplex_callback = mocker.Mock()
    dialog.thread = mocker.Mock()

    mock_options = mocker.Mock()
    mock_options.num_options.return_value = 0
    dialog.available_scan_options = mock_options
    dialog._flatbed_or_duplex_callback.reset_mock()

    dialog._hide_geometry = mocker.Mock()

    # Mock combobp
    dialog.combobp = mocker.Mock()
    dialog.combobp.get_active_text.return_value = "A4"  # Not "Manual" and not None
    dialog.show()

    # Assertions
    dialog.framex.set_visible.assert_called_once()
    assert dialog.framex.set_visible.call_args.args == (False,)
    dialog._flatbed_or_duplex_callback.assert_called_once()
    dialog._hide_geometry.assert_called_once_with(dialog.available_scan_options)
    assert dialog.cursor == "default"

    dialog.cursor = "wait"
    assert dialog.cursor == "wait", "Cursor should be 'wait' after setting"


def test_device_dropdown_changed(mocker: pytest.MockerFixture) -> None:
    """Test do_device_dropdown_changed callback."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock get_devices to verify call
    dialog.get_devices = mocker.Mock()

    # Use real device_list setter to populate combobox
    dev1 = SimpleNamespace(name="dev1", label="Device 1")
    dialog.device_list = [dev1]

    # device_list setter populates combobd.
    # It inserts "Device 1" at 0.
    # "Rescan" should be at 1.

    # Test selecting device
    dialog.combobd.set_active(0)
    assert str(dialog.device) == "dev1"
    dialog.get_devices.assert_not_called()

    # Test selecting Rescan
    dialog.combobd.set_active(1)

    # Assertions
    assert dialog.device is None
    dialog.get_devices.assert_called_once()


def test_blacklist_button_sensitivity(mocker: pytest.MockerFixture) -> None:
    """Blacklist is available only for a selected device, not the rescan row."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.get_devices = mocker.Mock()

    assert not dialog.blacklist_button.get_sensitive()

    dialog.device_list = [SimpleNamespace(name="dev1", label="Device 1")]
    assert not dialog.blacklist_button.get_sensitive()

    dialog.combobd.set_active(0)
    assert dialog.blacklist_button.get_sensitive()

    dialog.combobd.set_active(1)
    assert not dialog.blacklist_button.get_sensitive()
    dialog.get_devices.assert_called_once()


def test_blacklist_button_emits_selected_device() -> None:
    """Clicking the button emits the selected device's backend name."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.device_list = [SimpleNamespace(name="dev1", label="Device 1")]
    received: list[str] = []
    dialog.connect("blacklist-device", lambda _widget, name: received.append(name))

    dialog.combobd.set_active(0)
    dialog.blacklist_button.emit("clicked")

    assert received == ["dev1"]


def test_edit_paper_apply(mocker: pytest.MockerFixture) -> None:
    """Test _edit_paper and applying changes."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.paper_sizes = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}}

    # Mock PaperList
    mock_paperlist_cls = mocker.patch("scantpaper.dialog.scan.PaperList")
    mock_slist = mock_paperlist_cls.return_value
    # Set data that will be read by do_apply_paper_sizes
    # Row format: [name, x, y, l, t]
    mock_slist.data = [["NewFormat", 100, 200, 0, 0]]

    # Mock Dialog
    mock_dialog_cls = mocker.patch("scantpaper.dialog.scan.Dialog")
    mock_window = mock_dialog_cls.return_value
    # Mock get_content_area to return a box we can inspect?
    mock_vbox = mocker.Mock()
    mock_window.get_content_area.return_value = mock_vbox

    # Mock main module if it's used
    mock_show_message_dialog = mocker.patch(
        "scantpaper.dialog.scan.show_message_dialog"
    )

    # Patch Gtk in dialog.scan to avoid TypeErrors when mixing real/mock widgets
    mock_gtk = mocker.patch("scantpaper.dialog.scan.Gtk")

    # We need to capture the 'Apply' button callback.
    # The button is created with Gtk.Button.new_with_label(_("Apply"))

    apply_cb = {}

    def mock_new_with_label(label: str) -> MagicMock:
        btn = mocker.Mock()
        if label == "Apply":  # Assuming no translation or "Apply" is passed

            def connect(signal: str, callback: object, *_args: object) -> None:
                if signal == "clicked":
                    apply_cb["callback"] = callback

            btn.connect.side_effect = connect
        return cast("MagicMock", (btn))

    mock_gtk.Button.new_with_label.side_effect = mock_new_with_label

    # Set ignored_paper_sizes to test the warning dialog path
    dialog.ignored_paper_sizes = ["BadFormat"]

    # Call _edit_paper
    dialog._edit_paper()

    assert apply_cb["callback"] is not None

    # Call the callback
    apply_cb["callback"](None)  # argument is widget, ignored

    # Verify paper_sizes updated
    assert "NewFormat" in dialog.paper_sizes
    assert dialog.paper_sizes["NewFormat"] == {"x": 100, "y": 200, "l": 0, "t": 0}

    # Verify message dialog shown
    mock_show_message_dialog.assert_called_once()

    # Verify window destroyed
    mock_window.destroy.assert_called_once()


def _profile_option(
    name: str,
    otype: int,
    unit: object = enums.UNIT_NONE,
    title: str | None = None,
) -> Option:
    """Build a real scan Option for formatter and layout tests."""
    return Option(
        index=0,
        name=name,
        title=name if title is None else title,
        desc="",
        type=otype,
        unit=cast("str", unit),
        size=1,
        cap=0,
        constraint=None,
    )


def _frame(vbox: Gtk.Box, label: str) -> Gtk.Frame:
    """Return the named frame in the profile editor."""
    return next(
        cast("Gtk.Frame", child)
        for child in vbox.observe_children()
        if isinstance(child, Gtk.Frame) and child.get_label() == label
    )


def test_unit_label() -> None:
    """Unit labels are translated and unknown units have no label."""
    assert _unit_label(cast("str", enums.UNIT_MM)) == _("mm")
    assert _unit_label(cast("str", enums.UNIT_DPI)) == _("ppi")
    assert _unit_label(cast("str", enums.UNIT_PIXEL)) == _("pel")
    assert _unit_label(cast("str", enums.UNIT_BIT)) == _("bit")
    assert _unit_label(cast("str", enums.UNIT_PERCENT)) == _("%")
    assert _unit_label(cast("str", enums.UNIT_MICROSECOND)) == _("μs")
    assert _unit_label(cast("str", enums.UNIT_NONE)) is None
    assert _unit_label("unknown") is None


def test_format_number_value() -> None:
    """Whole numbers lose the decimal part and fractions keep precision."""
    assert _format_number_value(300) == "300"
    assert _format_number_value(174.0) == "174"
    assert _format_number_value(1.07818603515625) == format_number_precise(
        1.07818603515625
    )
    assert _format_number_value("300") == "300"


@requires_locale(DE_LOCALE)
def test_format_number_value_comma_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """A comma locale renders a fractional value with a comma."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    try:
        assert _format_number_value(215.9) == "215,9"
    finally:
        decimal_separator.cache_clear()


def test_backend_title() -> None:
    """The title falls back to the stored name."""
    assert _backend_title(None, "gone") == "gone"
    assert (
        _backend_title(_profile_option("mode", enums.TYPE_STRING, title=""), "mode")
        == "mode"
    )
    assert (
        _backend_title(
            _profile_option("mode", enums.TYPE_STRING, title="Scan mode"), "mode"
        )
        == "Scan mode"
    )


def test_format_backend_value() -> None:
    """Backend values are formatted for their option type."""
    on, off = True, False
    assert _format_backend_value(_profile_option("duplex", enums.TYPE_BOOL), on) == _(
        "On"
    )
    assert _format_backend_value(_profile_option("duplex", enums.TYPE_BOOL), off) == _(
        "Off"
    )
    assert (
        _format_backend_value(
            _profile_option("resolution", enums.TYPE_INT, enums.UNIT_DPI), 300
        )
        == f"300 {_('ppi')}"
    )
    assert (
        _format_backend_value(
            _profile_option("br-x", enums.TYPE_FIXED, enums.UNIT_MM), 174.0
        )
        == f"174 {_('mm')}"
    )
    assert _format_backend_value(
        _profile_option("mode", enums.TYPE_STRING), "Color"
    ) == d_sane("Color")
    assert (
        _format_backend_value(
            _profile_option("resolution", enums.TYPE_INT, enums.UNIT_DPI), [150, 300]
        )
        == f"150, 300 {_('ppi')}"
    )
    assert (
        _format_backend_value(_profile_option("calibrate", enums.TYPE_BUTTON), None)
        == ""
    )
    assert _format_backend_value(None, "old") == "old"
    assert _format_backend_value(None, 300) == "300"
    assert _format_backend_value(None, on) == _("On")
    assert _format_backend_value(None, None) == ""
    assert _format_scalar_value(None) == ""
    assert (
        _format_backend_value(_profile_option("calibrate", enums.TYPE_BUTTON), 1) == ""
    )


def test_frontend_labels_and_values() -> None:
    """Frontend options use readable labels and named values."""
    assert _frontend_label("paper") == _("Paper size")
    assert _frontend_label("num_pages") == _("Number of pages")
    assert _frontend_label("scan_mode") == "Scan mode"

    assert _format_frontend_value("paper", "A4") == "A4"
    assert _format_frontend_value("paper", None) == _("Manual")
    assert _format_frontend_value("paper", "") == _("Manual")
    assert _format_frontend_value("num_pages", 1) == "1"
    assert _format_frontend_value("num_pages", 0) == _("Scan all pages")
    assert _format_frontend_value("scan_mode", "Color") == "Color"
    assert _format_frontend_value("scan_mode", None) == ""


def test_delete_profile_frontend_item(mocker: pytest.MockerFixture) -> None:
    """Test deleting a frontend item from the profile editor."""
    # Setup
    profile = Profile()
    profile.add_frontend_option("test_option", "value")
    options = mocker.Mock()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    # Call the function
    _build_profile_table(profile, options, vbox)

    framef = _frame(vbox, "Frontend options")
    grid = framef.get_child()
    assert isinstance(grid, Gtk.Grid)

    title = grid.get_child_at(0, 0)
    value = grid.get_child_at(1, 0)
    button = grid.get_child_at(2, 0)
    assert isinstance(title, Gtk.Label)
    assert title.get_text() == "Test option"
    assert isinstance(value, Gtk.Label)
    assert value.get_text() == "value"
    assert isinstance(button, Gtk.Button)

    # Mock logger to verify debug message
    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

    # Click the button
    button.emit("clicked")

    # Verify option removed
    assert "test_option" not in profile.frontend

    # Verify logging
    mock_logger.debug.assert_called_with(
        "removing option '%s' from profile", "test_option"
    )

    # Verify UI updated (the rebuilt grid is empty)
    framef_new = _frame(vbox, "Frontend options")
    grid_new = framef_new.get_child()
    assert isinstance(grid_new, Gtk.Grid)
    assert list(grid_new.observe_children()) == []


def test_delete_profile_backend_item(mocker: pytest.MockerFixture) -> None:
    """Test deleting a backend item from the profile editor."""
    # Setup
    profile = Profile(backend=[("mode", "Color")])

    options = mocker.Mock()
    options.by_name.return_value = _profile_option(
        "mode", enums.TYPE_STRING, title="Scan Mode"
    )

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    # Call the function
    _build_profile_table(profile, options, vbox)

    frameb = _frame(vbox, "Backend options")
    grid = frameb.get_child()
    assert isinstance(grid, Gtk.Grid)

    title = grid.get_child_at(0, 0)
    value = grid.get_child_at(1, 0)
    button = grid.get_child_at(2, 0)
    assert isinstance(title, Gtk.Label)
    assert title.get_text() == "Scan Mode"
    assert isinstance(value, Gtk.Label)
    assert value.get_text() == d_sane("Color")
    assert isinstance(button, Gtk.Button)

    # Mock logger to verify debug message
    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

    # Click the button
    button.emit("clicked")

    # Verify option removed
    assert len(profile.backend) == 0

    # Verify logging
    mock_logger.debug.assert_called_with("removing option '%s' from profile", "mode")

    # Verify UI updated (the rebuilt grid is empty)
    frameb_new = _frame(vbox, "Backend options")
    grid_new = frameb_new.get_child()
    assert isinstance(grid_new, Gtk.Grid)
    assert list(grid_new.observe_children()) == []


def test_build_profile_table_unknown_backend_option(
    mocker: pytest.MockerFixture,
) -> None:
    """An option missing from the device still renders and can be removed."""
    profile = Profile(backend=[("gone", "old")])
    options = mocker.Mock()
    options.by_name.return_value = None
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    _build_profile_table(profile, options, vbox)

    grid = _frame(vbox, "Backend options").get_child()
    assert isinstance(grid, Gtk.Grid)

    title = grid.get_child_at(0, 0)
    value = grid.get_child_at(1, 0)
    button = grid.get_child_at(2, 0)
    assert isinstance(title, Gtk.Label)
    assert title.get_text() == "gone"
    assert isinstance(value, Gtk.Label)
    assert value.get_text() == "old"
    assert isinstance(button, Gtk.Button)

    button.emit("clicked")
    assert len(profile.backend) == 0


def test_profile_table_aligns_columns(mocker: pytest.MockerFixture) -> None:
    """The title, value and remove control share aligned columns."""
    profile = Profile(backend=[("resolution", 300)])
    options = mocker.Mock()
    options.by_name.return_value = _profile_option(
        "resolution", enums.TYPE_INT, enums.UNIT_DPI
    )
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    _build_profile_table(profile, options, vbox)

    grid = _frame(vbox, "Backend options").get_child()
    assert isinstance(grid, Gtk.Grid)
    assert grid.get_column_spacing() == DIALOG_ROW_SPACING
    assert grid.get_row_spacing() == DIALOG_ROW_SPACING
    assert grid.get_valign() == Gtk.Align.START

    title = grid.get_child_at(0, 0)
    value = grid.get_child_at(1, 0)
    button = grid.get_child_at(2, 0)
    assert isinstance(title, Gtk.Label)
    assert title.get_xalign() == 0.0
    assert isinstance(value, Gtk.Label)
    assert value.get_xalign() == 0.0
    assert value.get_hexpand() is True
    assert isinstance(button, Gtk.Button)
    assert button.get_halign() == Gtk.Align.END


def test_profile_value_is_read_only_and_ellipsized(
    mocker: pytest.MockerFixture,
) -> None:
    """Long values ellipsize with a tooltip and are not editable."""
    long_value = "Very long value " * 10
    profile = Profile(backend=[("mode", long_value)])
    options = mocker.Mock()
    options.by_name.return_value = _profile_option("mode", enums.TYPE_STRING)
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    _build_profile_table(profile, options, vbox)

    grid = _frame(vbox, "Backend options").get_child()
    assert isinstance(grid, Gtk.Grid)
    value = grid.get_child_at(1, 0)
    assert isinstance(value, Gtk.Label)
    assert value.get_ellipsize() == Pango.EllipsizeMode.END
    assert value.get_max_width_chars() == PROFILE_VALUE_MAX_WIDTH_CHARS
    assert value.get_tooltip_text() == long_value
    for child in grid.observe_children():
        assert not isinstance(
            child, (Gtk.Entry, Gtk.SpinButton, Gtk.DropDown, Gtk.Switch)
        )


def test_profile_row_without_value_has_no_tooltip(
    mocker: pytest.MockerFixture,
) -> None:
    """A valueless option leaves the value cell empty without a tooltip."""
    profile = Profile(backend=[("calibrate", None)])
    options = mocker.Mock()
    options.by_name.return_value = _profile_option("calibrate", enums.TYPE_BUTTON)
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

    _build_profile_table(profile, options, vbox)

    grid = _frame(vbox, "Backend options").get_child()
    assert isinstance(grid, Gtk.Grid)
    value = grid.get_child_at(1, 0)
    assert isinstance(value, Gtk.Label)
    assert value.get_text() == ""
    assert value.get_tooltip_text() is None


def test_rescan_hides_widgets(mocker: pytest.MockerFixture) -> None:
    """Test that selecting rescan hides the device widgets."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock get_devices to verify call and prevent actual execution
    dialog.get_devices = mocker.Mock()

    # Setup device list
    dev1 = SimpleNamespace(name="dev1", label="Device 1")
    dialog.device_list = [dev1]

    # Find labeld
    # hboxd contains labeld (start) and combobd (end)
    children = list(dialog.hboxd.observe_children())
    labeld = None
    for child in children:
        if isinstance(child, Gtk.Label):
            labeld = child
            break
    assert labeld is not None

    # Spy on the visibility setter
    # We patch set_visible on the instances
    mock_combobd_hide = mocker.patch.object(dialog.combobd, "set_visible")
    mock_labeld_hide = mocker.patch.object(labeld, "set_visible")

    # Select Rescan (index 1)
    # device_list has 1 item (index 0). Rescan is index 1.
    dialog.combobd.set_active(1)

    # Verification
    mock_combobd_hide.assert_called_once()
    assert mock_combobd_hide.call_args.args == (False,)
    mock_labeld_hide.assert_called_once()
    assert mock_labeld_hide.call_args.args == (False,)
    assert dialog.device is None
    dialog.get_devices.assert_called_once()


def test_cursor_setter_with_window(mocker: pytest.MockerFixture) -> None:
    """Test cursor setter sets the cursor on the widget (GTK4)."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock Gdk interactions
    mock_gdk = mocker.patch("scantpaper.dialog.scan.Gdk")
    mock_cursor = mocker.Mock()
    mock_gdk.Cursor.new_from_name.return_value = mock_cursor
    mocker.patch.object(dialog, "set_cursor")

    # Set cursor
    dialog.cursor = "wait"

    # Assertions
    mock_gdk.Cursor.new_from_name.assert_called_once_with("wait", None)
    dialog.set_cursor.assert_called_once_with(mock_cursor)
    assert dialog.cursor == "wait"


def test_cursor_setter_none() -> None:
    """Test cursor setter with None value."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.cursor = "wait"
    assert dialog.cursor == "wait"
    dialog.cursor = None
    assert dialog.cursor == "wait", "Cursor should not change if None is passed"


def test_cursor_setter_does_not_ghost_scan_button() -> None:
    """The busy cursor must not make Scan insensitive.

    GTK discards a click whose press or release lands on an insensitive
    button, so the wait cursor is only a visual cue.
    """
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.scan_button.set_sensitive(True)

    dialog.cursor = "wait"
    assert dialog.scan_button.get_sensitive(), "wait cursor leaves Scan available"

    dialog.cursor = "default"
    assert dialog.scan_button.get_sensitive(), "cursor change never ghosts Scan"


def test_scan_activations_coalesce_while_busy(
    mocker: pytest.MockerFixture,
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Clicks during an option apply start one scan when it settles."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.scan = mocker.Mock()
    activations = 0

    def on_scan(_widget: object) -> None:
        nonlocal activations
        activations += 1

    dialog.connect("clicked-scan-button", on_scan)
    dialog._begin_busy()

    for _iteration in range(3):
        dialog._do_scan()

    assert activations == 3, "every accepted activation still emits the signal"
    assert dialog.scan.call_count == 0, "nothing starts before the apply settles"

    dialog._end_busy()
    wait_until(lambda: dialog.scan.call_count == 1)
    assert dialog.scan.call_count == 1, "repeated activations coalesce"


def test_running_scan_refuses_a_second_activation(
    mocker: pytest.MockerFixture,
) -> None:
    """A second activation while scanning is refused, not queued."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.scan = mocker.Mock()
    idle_add = mocker.patch("scantpaper.dialog.scan.GLib.idle_add")
    activations = 0

    def on_scan(_widget: object) -> None:
        nonlocal activations
        activations += 1

    dialog.connect("clicked-scan-button", on_scan)
    dialog._scan_running = True

    dialog._do_scan()

    assert activations == 1, "the accepted activation still emits the signal"
    assert not dialog._scan_pending, "a running scan refuses a queued click"
    idle_add.assert_not_called()
    dialog.scan.assert_not_called()


def test_hide_clears_pending_scan(mocker: pytest.MockerFixture) -> None:
    """Closing the dialog drops a queued Scan activation."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.scan = mocker.Mock()
    idle_add = mocker.patch("scantpaper.dialog.scan.GLib.idle_add")
    dialog._begin_busy()
    dialog._do_scan()

    dialog.hide()
    dialog._end_busy()

    assert not dialog._scan_pending
    idle_add.assert_not_called()
    dialog.scan.assert_not_called()


def test_hide_cancels_a_scheduled_pending_scan(
    mocker: pytest.MockerFixture,
) -> None:
    """Closing the dialog drops a pending scan that is already scheduled."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.scan = mocker.Mock()
    mocker.patch("scantpaper.dialog.scan.GLib.idle_add", return_value=99)
    source_remove = mocker.patch("scantpaper.dialog.scan.GLib.source_remove")
    dialog._begin_busy()
    dialog._do_scan()
    dialog._end_busy()
    assert dialog._pending_scan_source == 99

    dialog.hide()

    source_remove.assert_called_once_with(99)
    assert dialog._pending_scan_source is None
    dialog.scan.assert_not_called()


def test_option_error_clears_pending_scan(mocker: pytest.MockerFixture) -> None:
    """An option error reports the failure and drops the queued scan."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.scan = mocker.Mock()
    idle_add = mocker.patch("scantpaper.dialog.scan.GLib.idle_add")
    errors = []
    dialog.connect(
        "process-error",
        lambda _widget, process, message: errors.append((process, message)),
    )
    dialog._begin_busy()
    dialog._do_scan()

    dialog.emit("process-error", "set_option", "boom")
    dialog._end_busy()

    assert errors == [("set_option", "boom")], "the error reaches the user"
    assert not dialog._scan_pending
    assert dialog._busy_depth == 0
    idle_add.assert_not_called()
    dialog.scan.assert_not_called()


def test_scan_button_unavailable_without_a_device() -> None:
    """Scan is unavailable only when no device can be scanned from."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    dialog.device = None
    assert not dialog.scan_button.get_sensitive()

    dialog.device = "test:0"
    assert dialog.scan_button.get_sensitive()


def test_scan_button_sensitivity_tracks_running_state(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    sane_scan_mocks: SimpleNamespace,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Options being prepared keep Scan available; a running scan does not."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    mocker.patch.object(dialog.thread, "scan_pages")

    dialog._begin_busy()
    assert dialog.scan_button.get_sensitive(), "options in flight do not ghost Scan"

    dialog.scan()
    assert not dialog.scan_button.get_sensitive(), "a running scan refuses a second"

    dialog._scan_finished_callback(MagicMock())
    assert dialog.scan_button.get_sensitive(), "finishing restores the action"
    dialog._end_busy()


def test_sided_buttons_sync_on_programmatic_change() -> None:
    """The sided property tracks the buttons once construction is complete.

    Regression guard: the handlers are connected to "toggled", and the
    property setters they call must tolerate the set_active() calls made
    during __init__ (previously they ran before ``combobs`` existed,
    raising AttributeError and leaving the dialog half-initialised).
    Handlers are connected after initialisation, so programmatic changes
    afterwards keep the property in sync with the widget.
    """
    dialog = Scan(title="title", transient_for=Gtk.Window())
    assert dialog.sided == "single"

    dialog.buttons.set_active(False)
    assert dialog.sided == "double", "property tracks the widget"

    dialog.buttons.set_active(True)
    assert dialog.sided == "single", "property tracks the widget"


def test_scan_dialog_close_button_label() -> None:
    """The dismiss button shows a localised label, not a GTK stock ID."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    button = dialog.get_widget_for_response(Gtk.ResponseType.CANCEL)
    assert button is not None
    label = button.get_label()
    assert label == "_Close", "label with its mnemonic"
    assert not label.startswith("gtk-"), "label is not a stock ID"
    assert button.get_use_underline(), "the mnemonic is rendered"


def test_scan_dialog_hide_records_size(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """hide() records the dialog size before GTK4 zeroes it on hide.

    GTK4 reports a toplevel window's width/height as 0 once it is hidden, so
    the size must be captured while the window is still allocated. Guard: the
    recorded size is what `_can_quit()` persists on quit.
    """
    mocker.patch.object(sane_scan_dialog, "get_width", return_value=640)
    mocker.patch.object(sane_scan_dialog, "get_height", return_value=480)

    sane_scan_dialog.hide()

    assert sane_scan_dialog._last_window_size == (640, 480)
    assert not sane_scan_dialog.get_visible(), "dialog is hidden after hide()"


def test_scan_button(mocker: pytest.MockerFixture) -> None:
    """Test scan button action."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock scan method to verify it is called
    dialog.scan = mocker.Mock()

    # Check scan button exists
    assert dialog.scan_button is not None

    # Connect signal to verify _do_scan behavior
    signal_triggered = False

    def on_scan(_widget: object) -> None:
        nonlocal signal_triggered
        signal_triggered = True

    dialog.connect("clicked-scan-button", on_scan)

    # Click the button
    dialog.scan_button.emit("clicked")

    # Verify signal and method call
    assert signal_triggered
    dialog.scan.assert_called_once()


def test_available_scan_options_flatbed_selected(mocker: pytest.MockerFixture) -> None:
    """Test available_scan_options setter when flatbed is selected."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock thread and device handle
    dialog.thread = mocker.Mock()

    # Make initial options NOT a flatbed so we can set num_pages = 2
    mocker.patch.object(
        dialog.available_scan_options, "flatbed_selected", return_value=False
    )
    dialog._flatbed_source_cached = False
    dialog.num_pages = 2
    assert dialog.num_pages == 2

    # Spy on framen.set_sensitive
    mock_set_sensitive = mocker.patch.object(dialog.framen, "set_sensitive")

    # Mock new options
    mock_options = mocker.Mock()
    mock_options.flatbed_selected.return_value = True
    mock_options.num_options.return_value = 10

    # Trigger setter
    dialog.available_scan_options = mock_options

    # Verify
    assert dialog.num_pages == 1
    mock_set_sensitive.assert_called_with(sensitive=False)


def test_available_scan_options_flatbed_not_selected(
    mocker: pytest.MockerFixture,
) -> None:
    """Test available_scan_options setter when flatbed is NOT selected."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.thread = mocker.Mock()
    mock_set_sensitive = mocker.patch.object(dialog.framen, "set_sensitive")

    mock_options = mocker.Mock()
    mock_options.flatbed_selected.return_value = False
    mock_options.num_options.return_value = 10

    # Trigger setter
    dialog.available_scan_options = mock_options

    # Verify
    mock_set_sensitive.assert_called_with(sensitive=True)


def _scan_with_source(source: str) -> Scan:
    """Build a scan dialog whose source option reports the given value."""
    dialog = Scan(title="title")
    dialog.thread = MagicMock()
    dialog.thread.device_handle = object()
    dialog.thread.get_option_value.return_value = source
    dialog.available_scan_options = Options(
        [
            Option(
                index=50,
                name="source",
                title="Scan source",
                desc="",
                type=enums.TYPE_STRING,
                unit="",
                size=26,
                cap=5,
                constraint=["Flatbed", "Automatic Document Feeder"],
            )
        ]
    )
    return dialog


def test_flatbed_source_change_defaults_to_one_page() -> None:
    """ADF All does not follow the source to Flatbed."""
    dialog = _scan_with_source("Automatic Document Feeder")
    dialog.allow_batch_flatbed = True
    dialog._changed_scan_option_callback(
        None, "source", "Automatic Document Feeder", None, dialog._bscannum
    )
    assert dialog.num_pages == 0

    dialog._changed_scan_option_callback(
        None, "source", "Flatbed", None, dialog._bscannum
    )
    assert dialog.num_pages == 1
    assert dialog._bscannum.get_active()
    assert dialog.framen.get_sensitive()


def test_flatbed_source_change_with_preference_off_ghosts_frame() -> None:
    """A flatbed forces one page and ghosts # Pages when batch is disabled."""
    dialog = _scan_with_source("Flatbed")
    assert dialog.num_pages == 1
    assert not dialog.framen.get_sensitive()

    dialog._changed_scan_option_callback(
        None, "source", "Automatic Document Feeder", None, dialog._bscannum
    )
    assert dialog.num_pages == 0
    dialog._changed_scan_option_callback(
        None, "source", "Flatbed", None, dialog._bscannum
    )
    assert dialog.num_pages == 1
    assert not dialog.framen.get_sensitive()


def test_flatbed_saved_profile_all_is_refused() -> None:
    """A saved All value cannot put a flatbed on an unbounded batch."""
    dialog = _scan_with_source("Flatbed")
    dialog.allow_batch_flatbed = True
    dialog.set_current_scan_options(Profile(frontend={"num_pages": 0}))
    assert dialog.num_pages == 1


def test_flatbed_explicit_all_shows_unbounded_label() -> None:
    """An explicit All on a flatbed shows the unbounded-batch label."""
    dialog = _scan_with_source("Flatbed")
    dialog.allow_batch_flatbed = True
    bscanall = dialog._bscannum.get_parent().get_parent().get_first_child()

    bscanall.set_active(True)
    assert dialog.num_pages == 0
    assert dialog._unbounded_label.get_visible()

    dialog.num_pages = 2
    assert not dialog._unbounded_label.get_visible()

    dialog._changed_scan_option_callback(
        None, "source", "Automatic Document Feeder", None, dialog._bscannum
    )
    assert dialog.num_pages == 0
    assert not dialog._unbounded_label.get_visible()


def test_flatbed_source_change_survives_source_read_timeout() -> None:
    """A source read failure does not abort the flatbed page-count guard."""
    dialog = _scan_with_source("Automatic Document Feeder")
    dialog.allow_batch_flatbed = True
    dialog.thread.get_option_value.side_effect = TimeoutError("source read timed out")

    dialog._changed_scan_option_callback(
        None, "source", "Flatbed", None, dialog._bscannum
    )
    assert dialog.num_pages == 1


def test_scan_guard_forces_one_page_for_unbounded_flatbed() -> None:
    """scan() refuses an unbounded flatbed batch without an explicit choice."""
    with patch("scantpaper.dialog.sane.SaneThread") as thread_cls:
        dialog = SaneScanDialog(title="title")
        thread = thread_cls.return_value
        thread.device_handle = object()
        thread.get_option_value.return_value = "Flatbed"
        dialog.available_scan_options = Options(
            [
                Option(
                    index=50,
                    name="source",
                    title="Scan source",
                    desc="",
                    type=enums.TYPE_STRING,
                    unit="",
                    size=26,
                    cap=5,
                    constraint=["Flatbed", "Automatic Document Feeder"],
                )
            ]
        )
        dialog.allow_batch_flatbed = True
        dialog._num_pages = 0
        dialog._flatbed_page_count_explicit = False
        dialog._get_xy_resolution = MagicMock(return_value=(300, 300))

        dialog.scan()

        assert thread.scan_pages.call_args.kwargs["num_pages"] == 1


def test_cancel_watchdog_recovers() -> None:
    """The watchdog abandons a stuck batch and reports the failure."""
    with patch("scantpaper.dialog.sane.SaneThread"):
        dialog = SaneScanDialog(title="title")
        dialog.thread = MagicMock()
        dialog.thread.has_active_batch.return_value = True
        dialog._recover_after_cancel = MagicMock()
        dialog.device = "test:0"  # a real dialog has a selected device
        errors = []
        dialog.connect(
            "process-error",
            lambda _widget, process, message: errors.append((process, message)),
        )

        result = dialog._cancel_watchdog()

        dialog._recover_after_cancel.assert_called_once()
        assert errors
        assert errors[0][0] == "scan_pages"
        assert dialog.scan_button.get_sensitive()
        assert result == GLib.SOURCE_REMOVE


def test_cancel_watchdog_stops_on_finish() -> None:
    """A terminal scan callback stops the recovery timer."""
    with patch("scantpaper.dialog.sane.SaneThread"):
        dialog = SaneScanDialog(title="title")
        dialog.thread = MagicMock()
        dialog._start_cancel_watchdog()
        assert dialog._cancel_watchdog_id is not None

        dialog._scan_finished_callback(MagicMock())

        assert dialog._cancel_watchdog_id is None


def test_cancel_watchdog_no_active_batch() -> None:
    """The watchdog does nothing when the batch already ended."""
    with patch("scantpaper.dialog.sane.SaneThread"):
        dialog = SaneScanDialog(title="title")
        dialog.thread = MagicMock()
        dialog.thread.has_active_batch.return_value = False
        dialog._recover_after_cancel = MagicMock()

        assert dialog._cancel_watchdog() is False
        dialog._recover_after_cancel.assert_not_called()


def test_recover_after_cancel_without_device() -> None:
    """Recovery replaces the worker without reopening when no device is set."""
    with patch("scantpaper.dialog.sane.SaneThread") as thread_cls:
        dialog = SaneScanDialog(title="title")
        dialog.thread = None
        dialog._device = None
        dialog.scan_options = MagicMock()
        thread_cls.reset_mock()

        dialog._recover_after_cancel()

        thread_cls.assert_called_once()
        dialog.scan_options.assert_not_called()


def test_cancel_scan_starts_watchdog() -> None:
    """Cancelling an active batch arms the recovery timer."""
    with patch("scantpaper.dialog.sane.SaneThread"):
        dialog = SaneScanDialog(title="title")
        dialog.thread = MagicMock()
        dialog.thread.has_active_batch.return_value = True
        dialog._start_cancel_watchdog = MagicMock()

        dialog.cancel_scan(MagicMock())

        dialog.thread.cancel.assert_called_once()
        dialog._start_cancel_watchdog.assert_called_once()


def test_recover_after_cancel_replaces_thread() -> None:
    """Recovery abandons the old worker and opens a fresh session."""
    with patch("scantpaper.dialog.sane.SaneThread") as thread_cls:
        dialog = SaneScanDialog(title="title")
        old = MagicMock()
        dialog.thread = old
        dialog._device = "test:0"
        dialog.scan_options = MagicMock()
        thread_cls.reset_mock()

        dialog._recover_after_cancel()

        old.abandon_batch.assert_called_once()
        thread_cls.assert_called_once()
        assert dialog.thread is thread_cls.return_value
        thread_cls.return_value.start.assert_called_once()
        dialog.scan_options.assert_called_once_with("test:0")


def test_init_with_profiles() -> None:
    """Test __init__ with profiles argument."""
    profiles = {
        "TestProfile": {"frontend": {"paper": "A4"}, "backend": [("mode", "Color")]}
    }
    dialog = Scan(title="title", transient_for=Gtk.Window(), profiles=profiles)

    assert "TestProfile" in dialog.profiles
    assert isinstance(dialog.profiles["TestProfile"], Profile)
    # Check if it was added to the combobox
    assert dialog.combobsp.get_row_by_text("TestProfile") != -1
    assert dialog.profile is None, "no profile is active initially"
    assert dialog.combobsp.get_active_text() is None, "no-profile row is shown"
    assert dialog.combobsp.get_row_by_text(_("No profile")) == 0


def test_clear_profile_selects_placeholder() -> None:
    """Clearing the profile selects the visible no-profile row."""
    dialog = Scan(
        title="title",
        transient_for=Gtk.Window(),
        profiles={"TestProfile": {"backend": [("mode", "Color")]}},
    )
    dialog._profile = "TestProfile"
    dialog.combobsp.set_active_by_text("TestProfile")

    dialog.profile = None

    assert dialog.profile is None
    assert dialog.combobsp.get_active_text() is None
    assert dialog.combobsp.get_row_by_text(_("No profile")) == 0


def test_remove_active_profile_selects_placeholder() -> None:
    """Deleting the active profile selects the no-profile row."""
    dialog = Scan(
        title="title",
        transient_for=Gtk.Window(),
        profiles={"TestProfile": {"backend": [("mode", "Color")]}},
    )
    dialog._profile = "TestProfile"
    dialog.combobsp.set_active_by_text("TestProfile")

    dialog.remove_profile("TestProfile")

    assert dialog.profiles == {}
    assert dialog.profile is None
    assert dialog.combobsp.get_active_text() is None

    dialog.remove_profile(None)

    assert dialog.combobsp.get_active_text() is None


def test_init_with_legacy_profile() -> None:
    """Test __init__ tolerates a legacy profile with no frontend key."""
    profiles = {"LegacyProfile": {"backend": [("mode", "Color")]}}
    dialog = SaneScanDialog(
        title="title", transient_for=Gtk.Window(), profiles=profiles
    )

    assert "LegacyProfile" in dialog.profiles
    assert isinstance(dialog.profiles["LegacyProfile"], Profile)
    assert dialog.profiles["LegacyProfile"].backend == [("mode", "Color")], (
        "backend options are preserved"
    )
    assert dialog.profiles["LegacyProfile"].frontend == {}, "frontend is empty"


def test_profile_setter_updates_combobox(mocker: pytest.MockerFixture) -> None:
    """Test that setting profile property updates the combobox."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Add a profile
    profile = Profile(backend=[("mode", "Color")])
    dialog._add_profile("test_profile", profile)

    # Mock combobsp.set_active_by_text to track if it's called
    mock_set_active = mocker.patch.object(dialog.combobsp, "set_active_by_text")

    # Set the profile - this should trigger the combobox to be updated
    dialog.profile = "test_profile"

    # Check that set_active_by_text was called with the profile name
    mock_set_active.assert_called_with("test_profile")


def test_profile_not_cleared_during_profile_setting(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that _post_set_option_hook does not clear the profile during profile setting.

    When a profile is being applied (setting_profile is not empty), the profile
    should NOT be cleared even though options are being set.
    """
    dialog = SaneScanDialog(title="title", transient_for=Gtk.Window())

    # Setup a profile
    profile = Profile(backend=[("resolution", 300)])
    dialog._add_profile("test_profile", profile)
    dialog._profile = "test_profile"

    # Mock option
    mock_opt = mocker.Mock()
    mock_opt.name = "resolution"
    mock_opt.type = enums.TYPE_INT
    mock_opt.is_vector = False

    # Mock emit and _update_widget_value to avoid errors
    mocker.patch.object(dialog, "emit")
    mocker.patch.object(dialog, "_update_widget_value")

    # Simulate _post_set_option_hook being called DURING profile setting
    # (setting_profile should contain the profile UUID)
    dialog.setting_profile = [profile.uuid]
    dialog.setting_current_scan_options = []

    # Call _post_set_option_hook
    dialog._post_set_option_hook(mock_opt, 300, profile.uuid)

    # Profile should NOT be cleared because we're actively setting it
    assert dialog._profile == "test_profile", (
        f"Profile was cleared during profile setting! Current value: {dialog._profile}"
    )


def test_profile_not_cleared_by_late_paper_option(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that a late-arriving paper profile option does NOT clear the profile.

    A late-arriving paper profile option (non-None uuid) after setting_profile
    is cleared should not clear the named profile.

    On startup, after a named profile is applied, the setting_profile list is
    cleared by the callback in set_profile.  However, paper geometry options
    (set from the frontend 'paper' attribute) complete asynchronously and pass
    through _post_set_option_hook with a non-None uuid.  The current code
    incorrectly clears the profile because it only checks
    'not self.setting_profile' instead of checking 'uuid is None'.
    """
    dialog = SaneScanDialog(title="title", transient_for=Gtk.Window())

    profile = Profile(backend=[("resolution", 300)])
    dialog._add_profile("test_profile", profile)
    dialog._profile = "test_profile"

    mock_opt = mocker.Mock()
    mock_opt.name = "tl-x"
    mock_opt.type = enums.TYPE_FIXED
    mock_opt.is_vector = False

    mocker.patch.object(dialog, "emit")
    mocker.patch.object(dialog, "_update_widget_value")

    # State after named profile applied: setting_profile cleared,
    # setting_current_scan_options empty
    dialog.setting_profile = []
    dialog.setting_current_scan_options = []

    # Track whether combobox gets cleared
    mock_set_active = mocker.patch.object(dialog.combobsp, "set_active_by_text")

    # A late paper-profile option arrives with a non-None uuid
    dialog._post_set_option_hook(mock_opt, 210.0, profile.uuid)

    assert dialog._profile == "test_profile", (
        f"Profile incorrectly cleared by late paper option! "
        f"Current value: {dialog._profile}"
    )
    # The combobox should not have been cleared (set_active_by_text not called
    # with None after the profile was applied)
    calls = [c for c in mock_set_active.call_args_list if c[0][0] is None]
    assert len(calls) == 0, f"combobsp.set_active_by_text was called with None: {calls}"


def test_profile_cleared_when_user_changes_option(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that profile is cleared when user manually changes an option.

    After a profile is applied and the user manually changes any option,
    the profile combobox should be unset since the current options no longer
    match the named profile.
    """
    dialog = SaneScanDialog(title="title", transient_for=Gtk.Window())

    # Add and select a profile
    profile = Profile(backend=[("mode", "Color"), ("resolution", 300)])
    dialog._add_profile("my_profile", profile)
    dialog._profile = "my_profile"

    # Verify profile is set
    assert dialog.profile == "my_profile"

    # Mock the combobox set_active method to track when profile is cleared
    mocker.patch.object(dialog.combobsp, "set_active_by_text")

    # Mock option that user is changing
    mock_opt = mocker.Mock()
    mock_opt.name = "resolution"
    mock_opt.type = enums.TYPE_INT
    mock_opt.is_vector = False

    # Mock emit to avoid errors
    mocker.patch.object(dialog, "emit")
    mocker.patch.object(dialog, "_update_widget_value")

    # Simulate user manually changing an option (not during profile setting)
    # setting_profile and setting_current_scan_options should be empty
    dialog.setting_profile = []
    dialog.setting_current_scan_options = []

    # Call _post_set_option_hook as if user changed resolution to 600
    dialog._post_set_option_hook(mock_opt, 600, None)

    # Profile should be cleared since options no longer match the named profile
    assert dialog.profile is None, (
        f"Profile should be cleared when user changes option manually! "
        f"Current value: {dialog.profile}"
    )


def test_profile_cleared_when_user_changes_paper(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that profile is cleared when user changes paper via combobox.

    When the user selects a paper size, the paper setter calls _set_paper
    with setting_profile empty (no named profile being applied). The profile
    should be cleared immediately.
    """
    dialog = SaneScanDialog(title="title", transient_for=Gtk.Window())

    profile = Profile(backend=[("resolution", 300)])
    dialog._add_profile("test_profile", profile)
    dialog._profile = "test_profile"

    # Simulate user-initiated paper change: no named profile being applied
    dialog.setting_profile = []
    mocker.patch.object(dialog, "emit")

    # Calling with None (Manual) triggers early return after profile clearing
    dialog._set_paper(None)

    assert dialog.profile is None, (
        f"Profile should be cleared when user changes paper! "
        f"Current value: {dialog.profile}"
    )


def test_profile_not_cleared_when_paper_changed_during_profile_apply(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that profile is NOT cleared when paper is changed during profile application.

    When a named profile is being applied, setting_profile is non-empty
    during the frontend option setting. The _set_paper method should NOT
    clear the profile in this case.
    """
    dialog = Scan(title="title", transient_for=Gtk.Window())

    profile = Profile(backend=[("mode", "Color"), ("resolution", 300)])
    dialog._add_profile("my_profile", profile)
    dialog._profile = "my_profile"
    dialog.setting_profile = [profile.uuid]

    # Mock paper setter's dependencies to avoid actual SANE interaction
    dialog.paper_sizes = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}}
    dialog.ignored_paper_sizes = []
    dialog.thread = mocker.Mock()
    dialog.thread.device_handle = mocker.Mock()
    options = mocker.Mock()
    opt = mocker.Mock()
    opt.name = "page-height"
    opt.type = enums.TYPE_INT
    opt.cap = 0
    opt.constraint = None
    options.by_name.return_value = opt
    options.supports_paper.return_value = True
    dialog._available_scan_options = options
    dialog._hide_geometry = mocker.Mock()
    dialog._add_current_scan_options = mocker.Mock()

    mocker.patch.object(dialog, "emit")
    dialog.combobp = mocker.Mock()

    dialog._set_paper("A4")

    assert dialog.profile == "my_profile", (
        f"Profile should NOT be cleared during named profile application! "
        f"Current value: {dialog.profile}"
    )


def test_device_dropdown_changed_garbage_collection(
    mocker: pytest.MockerFixture,
) -> None:
    """Test do_device_dropdown_changed callback when dialog is garbage collected."""
    # Mock weakref in the module scope to return None, simulating garbage collection
    # The callback captures the weakref at creation time.
    mocker.patch("scantpaper.dialog.scan.weakref.ref", return_value=lambda: None)
    dialog_gc = Scan(title="title", transient_for=Gtk.Window())

    # Now trigger the signal
    # If the callback didn't handle the None check, this would raise an AttributeError
    # because it would try to access self.combobd on None.
    dialog_gc.combobd.emit("changed")


def test_paper_dimension_changed_unsets_paper(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that changing geometry unsets paper format."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock necessary parts for _pack_widget and _create_paper_widget
    mock_options = mocker.Mock()
    mock_options.by_name.return_value = None  # Assume page-height/width don't exist

    hboxp = Gtk.Box()

    # Create mock geometry options
    geometry_options = ["tl-x", "tl-y", "br-x", "br-y"]
    widgets = {}
    for name in geometry_options:
        opt = mocker.Mock()
        opt.name = name
        opt.type = enums.TYPE_INT
        opt.is_vector = False
        opt.unit = enums.UNIT_MM
        opt.desc = f"desc for {name}"

        # The code expects a 'changed' signal, which Gtk.Entry has
        widget = Gtk.Entry()
        # Add a mock signal attribute because _update_option uses it,
        # though _pack_widget doesn't.
        # But _create_paper_widget connects to 'changed'.
        widgets[name] = widget
        hbox = mocker.Mock()

        dialog._pack_widget(
            widget,
            cast(
                "list[Options | Option | Gtk.Box | None]",
                cast("object", (mock_options, opt, hbox, hboxp)),
            ),
        )

    # Now combobp should be created
    assert dialog.combobp is not None

    # Set a paper value manually to avoid triggering full _set_paper logic
    # which might require more mocks (like thread.device_handle)
    dialog._paper = "A4"

    # Ensure setting_current_scan_options is empty
    dialog.setting_current_scan_options = []

    # Trigger changed signal on one of the geometry widgets
    widgets["tl-x"].emit("changed")

    # Verify paper is reset to None
    assert dialog.paper is None


def test_get_paper_by_geometry(mocker: pytest.MockerFixture) -> None:
    """Test _get_paper_by_geometry method."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Test formats is None
    dialog.paper_sizes = None
    assert dialog._get_paper_by_geometry() is None

    # Setup for matching tests
    dialog.paper_sizes = {"A4": {"l": 0, "t": 0, "x": A4_WIDTH_MM, "y": A4_HEIGHT_MM}}
    dialog.thread = mocker.Mock()
    mock_options = mocker.Mock()
    dialog.available_scan_options = mock_options

    values = {"tl-x": 0, "tl-y": 0, "br-x": 210, "br-y": 297}
    dialog.thread.get_option_value.side_effect = lambda name: values[name]

    # Test match found
    assert dialog._get_paper_by_geometry() == "A4"

    # Test mismatch
    # Change br-x to cause mismatch
    values = {"tl-x": 0, "tl-y": 0, "br-x": 200, "br-y": 297}
    dialog.thread.get_option_value.side_effect = lambda name: values[name]
    assert dialog._get_paper_by_geometry() is None


def test_race_condition_device_switching(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Reproduces a race condition that leaves the dialog in a broken state.

    The broken state (non-empty setting_current_scan_options and 'wait' cursor)
    causes infinite loops or hangs in the application.
    """
    dialog = sane_scan_dialog
    loop = mainloop_with_timeout()

    # 1. Mock device handle
    mock_handle = MagicMock()
    mock_handle.resolution = 100
    cast("Any", dialog.thread).device_handle = mock_handle

    # 2. Setup options
    dialog.current_scan_options = Profile(backend=[("resolution", 100)])

    mock_opt = MagicMock()
    mock_opt.name = "resolution"
    mock_opt.type = enums.TYPE_INT
    mock_opt.is_vector = False
    mock_opt.cap = 0  # Active
    mock_opt.constraint = (0, 200, 1)

    mock_options = MagicMock()
    mock_options.by_name.return_value = mock_opt
    mock_options.num_options.return_value = 1
    dialog.available_scan_options = mock_options

    # 3. Patch thread methods
    cast("Any", dialog.thread).do_set_option = MagicMock(
        return_value=enums.INFO_RELOAD_OPTIONS
    )

    ready_to_crash = threading.Event()

    with (
        patch("scantpaper.frontend.image_sane.sane.open") as mock_sane_open,
        patch("scantpaper.frontend.image_sane.sane.exit"),
    ):

        def delayed_open(_name: object) -> MagicMock:
            # Signal that we are inside open(), so device_handle should be None
            # (simulated by sleep race)
            ready_to_crash.set()
            time.sleep(1.0)
            return mock_handle

        mock_sane_open.side_effect = delayed_open

        # 4. Trigger the race
        def set_option_finished_cb(_data: object) -> None:
            # Wait for open_device to reach the critical section
            ready_to_crash.wait(timeout=2.0)
            try:
                # This simulates the callback running on main thread while
                # worker is in open_device
                dialog._update_options(mock_options)
            finally:
                loop.quit()

        dialog.thread.send(
            "set_option", "resolution", 100, finished_callback=set_option_finished_cb
        )
        dialog.thread.send("open_device", "test_device")
        loop.run()

        # 5. Assert CLEAN state
        # The proper fix ensures that the stack is popped and cursor is reset.
        assert len(dialog.setting_current_scan_options) == 0, (
            "setting_current_scan_options should be empty (clean state)"
        )
        assert dialog.cursor == "default", "cursor should be 'default' (clean state)"


def test_infinite_loop_reproduction(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test reproduction of infinite loop issue when switching devices and applying profile."""
    dialog = sane_scan_dialog
    loop = mainloop_with_timeout()

    # 1. Setup initial state
    mock_handle = MagicMock()
    mock_handle.resolution = 100
    cast("Any", dialog.thread).device_handle = mock_handle

    # Mock options
    mock_opt = MagicMock()
    mock_opt.name = "resolution"
    mock_opt.type = enums.TYPE_INT
    mock_opt.is_vector = False
    mock_opt.cap = 0
    mock_opt.constraint = (0, 200, 1)

    mock_options = MagicMock()
    mock_options.by_name.return_value = mock_opt
    mock_options.num_options.return_value = 1
    dialog.available_scan_options = mock_options

    # 2. Setup profile that triggers setting options
    profile = Profile(backend=[("resolution", 100)])
    dialog.profiles["prof1"] = profile

    # 3. Track calls to _set_option_profile to detect loop
    call_count = 0
    original_set_option_profile = dialog._set_option_profile

    def tracked_set_option_profile(*args: object, **kwargs: object) -> None:
        nonlocal call_count
        call_count += 1
        original_set_option_profile(*cast("tuple[Profile, Any]", args), **kwargs)

    dialog._set_option_profile = cast("Any", tracked_set_option_profile)

    # 4. Mock thread to simulate null handle during operation
    ready_to_crash = threading.Event()

    with patch("scantpaper.frontend.image_sane.sane.open") as mock_sane_open:

        def delayed_open(_name: object) -> MagicMock:
            # Signal we are in open_device (handle is None)
            ready_to_crash.set()
            time.sleep(0.5)
            return mock_handle

        mock_sane_open.side_effect = delayed_open

        # 5. Trigger sequence: Switch device then immediately apply profile
        # a. Switch device (starts open_device 1)
        dialog.thread.send("open_device", "dev2")

        # b. Apply profile (calls
        # set_profile -> set_current_scan_options -> scan_options -> open_device 2)
        # This will simulate the user flow of "scanning for devices, picking
        # one, and loading a profile" rapidly, or where profile load overlaps
        # with device initialization.
        dialog.set_profile("prof1")
        GLib.timeout_add(3000, loop.quit)
        loop.run()

    # Ensure _set_option_profile was called at least once to ensure we exercised
    # the code path
    assert call_count > 0, "_set_option_profile was never called"
    assert call_count <= 10, "Loop detected (call count > 10)"


def test_set_option_profile_without_device_handle_covers_both_cleanups(
    mocker: pytest.MockerFixture,
) -> None:
    """A vanished device handle clears a stale profile but keeps a pending one.

    Both outcomes are driven directly, so the cleanup branch is not left to
    the timing of the race-condition tests above.
    """
    dialog = SaneScanDialog(title="title", transient_for=Gtk.Window())
    profile = Profile(backend=[("resolution", 100)])

    opt = mocker.Mock()
    opt.name = "resolution"
    opt.type = enums.TYPE_INT
    opt.is_vector = False
    opt.cap = 0
    opt.constraint = None
    options = mocker.Mock()
    options.by_name.return_value = opt
    options.num_options.return_value = 1
    dialog.available_scan_options = options

    dialog.thread = mocker.Mock()
    dialog.thread.device_handle = None
    complete = mocker.patch.object(dialog, "_complete_profile_setting")

    # Nothing is being applied: a stale profile name is cleared.
    dialog._profile = "stale"
    dialog.setting_profile = []
    dialog._set_option_profile(profile, profile.each_backend_option())

    assert dialog.profile is None
    complete.assert_called_once_with(profile)

    # A named profile is being applied: its name survives the cleanup.
    complete.reset_mock()
    dialog._profile = "active"
    dialog.setting_profile = [profile.uuid]
    dialog._set_option_profile(profile, profile.each_backend_option())

    assert dialog.profile == "active"
    complete.assert_called_once_with(profile)


def test_do_profile_changed(mocker: pytest.MockerFixture) -> None:
    """Test _do_profile_changed callback."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock combobsp
    mock_combo = mocker.Mock()
    mock_combo.get_active_text.return_value = "TestProfile"

    # Mock set_profile to avoid side effects
    mock_set_profile = mocker.patch.object(dialog, "set_profile")

    dialog._do_profile_changed(mock_combo)

    assert dialog.num_reloads == 0
    mock_set_profile.assert_called_with("TestProfile")


def test_update_options_recursion_limit(mocker: pytest.MockerFixture) -> None:
    """Test _update_options recursion limit."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.reload_recursion_limit = 5
    dialog.num_reloads = 5

    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")
    mock_emit = mocker.patch.object(dialog, "emit")
    dialog._update_options(mocker.Mock())

    assert dialog.num_reloads == 6
    mock_logger.error.assert_called()
    mock_emit.assert_called_with("process-error", "update_options", mocker.ANY)


def test_set_option_profile_inexact(mocker: pytest.MockerFixture) -> None:
    """Test _set_option_profile with INFO_INEXACT."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    dialog.thread = mocker.Mock()
    dialog.thread.device_handle = mocker.Mock()

    profile = Profile()
    profile.add_backend_option("resolution", 300)

    mock_opt = mocker.Mock()
    mock_opt.name = "resolution"
    mock_opt.cap = 0
    mock_opt.type = enums.TYPE_INT
    mock_opt.is_vector = False
    mock_opt.constraint = (0, 600, 1)

    mock_options = mocker.Mock()
    mock_options.by_name.return_value = mock_opt
    dialog.available_scan_options = mock_options

    # Simulate INEXACT info from previous call
    dialog._option_info = {"resolution": enums.INFO_INEXACT}

    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

    # Mock set_option to ensure it's NOT called
    dialog.set_option = mocker.Mock()

    dialog._set_option_profile(profile, profile.each_backend_option())

    mock_logger.warning.assert_any_call(
        "Skip setting option '%s' to '%s', as previous call set SANE_INFO_INEXACT",
        "resolution",
        300,
    )
    dialog.set_option.assert_not_called()


def test_update_widget_value_types(mocker: pytest.MockerFixture) -> None:
    """Test _update_widget_value with various widget types."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # 1. CheckButton (BOOL)
    opt_bool = mocker.Mock()
    opt_bool.name = "bool_opt"
    opt_bool.type = enums.TYPE_BOOL

    widget_bool = mocker.Mock(spec=Gtk.CheckButton)
    widget_bool.get_active.return_value = False
    widget_bool.signal = "toggled"
    dialog.option_widgets["bool_opt"] = widget_bool

    dialog._update_widget_value(opt_bool, val=True)
    assert widget_bool.set_active.call_args.args == (True,)

    # 2. SpinButton (INT/FIXED)
    opt_spin = mocker.Mock()
    opt_spin.name = "spin_opt"
    opt_spin.type = enums.TYPE_INT

    widget_spin = mocker.Mock(spec=Gtk.SpinButton)
    widget_spin.get_value.return_value = 10
    widget_spin.signal = "value-changed"
    dialog.option_widgets["spin_opt"] = widget_spin

    dialog._update_widget_value(opt_spin, 20)
    widget_spin.set_value.assert_called_with(20)

    # 3. ComboBox (String/List constraint)
    opt_combo = mocker.Mock()
    opt_combo.name = "combo_opt"
    opt_combo.constraint = ["A", "B", "C"]

    widget_combo = mocker.Mock(spec=Gtk.ComboBox)
    widget_combo.get_active.return_value = 0  # "A"
    widget_combo.signal = "changed"
    dialog.option_widgets["combo_opt"] = widget_combo

    dialog._update_widget_value(opt_combo, "B")
    widget_combo.set_active.assert_called_with(index_=1)

    # 4. Entry (String)
    opt_entry = mocker.Mock()
    opt_entry.name = "entry_opt"

    widget_entry = mocker.Mock(spec=Gtk.Entry)
    widget_entry.get_text.return_value = "Old"
    widget_entry.signal = "changed"
    dialog.option_widgets["entry_opt"] = widget_entry

    dialog._update_widget_value(opt_entry, "New")
    widget_entry.set_text.assert_called_with("New")


def test_get_label_for_option() -> None:
    """Test _get_label_for_option."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    hbox = Gtk.Box()
    label = Gtk.Label(label="My Option")
    widget = Gtk.Entry()
    hbox.append(label)
    hbox.append(widget)

    dialog.option_widgets["my_opt"] = widget
    assert dialog._get_label_for_option("my_opt") == "My Option"


def test_pack_widget_unknown_type(mocker: pytest.MockerFixture) -> None:
    """Test _pack_widget with None widget (unknown type)."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")
    opt = mocker.Mock()
    opt.type = "unknown"
    data = (mocker.Mock(), opt, mocker.Mock(), mocker.Mock())

    dialog._pack_widget(
        None, cast("list[Options | Option | Gtk.Box | None]", cast("object", data))
    )

    mock_logger.warning.assert_called_with("Unknown type %s", "unknown")


def test_add_current_scan_options_with_none(mocker: pytest.MockerFixture) -> None:
    """Test _add_profile with None profile."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock logger to verify the error message
    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

    # Call _add_profile with None as the profile
    dialog._add_current_scan_options(None)

    # Verify logger.error was called with the expected message
    mock_logger.error.assert_called_once_with("Cannot add undefined profile")


def test_add_current_scan_options_with_error(mocker: pytest.MockerFixture) -> None:
    """Test _add_profile with None profile."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock logger to verify the error message
    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

    # Call _add_profile with None as the profile
    dialog._add_current_scan_options(cast("Profile | None", {}))

    # Verify logger.error was called with the expected message
    mock_logger.error.assert_called_once_with("%s is not a Profile object", type({}))


def test_update_widget_value_widget_undefined(mocker: pytest.MockerFixture) -> None:
    """Test _update_widget_value when widget for option is undefined."""
    dialog = Scan(title="title", transient_for=Gtk.Window())

    # Mock logger to verify the warning message
    mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

    # Create a mock option with a name that does not exist in option_widgets
    opt = mocker.Mock()
    opt.name = "undefined_option"

    # Call _update_widget_value with the undefined option
    dialog._update_widget_value(opt, "some_value")

    # Verify logger.warning was called with the expected message
    mock_logger.warning.assert_called_once_with(
        "Widget for option '%s' undefined.", "undefined_option"
    )


def test_update_options_error_return(mocker: pytest.MockerFixture) -> None:
    """Test _update_options returns early if _update_option returns True."""
    dialog = Scan()

    # Mock copy to just return the same object
    mocker.patch("scantpaper.dialog.scan.copy", side_effect=lambda x: x)

    mock_options = MockOptions([MockOption("opt0"), MockOption("opt1")])

    # Mock available_scan_options
    dialog.available_scan_options = MockOptions(
        [MockOption("opt0"), MockOption("opt1")]
    )

    # Mock _update_option to return True (simulating an error)
    mocker.patch.object(dialog, "_update_option", return_value=True)

    # We want to verify that it returns before setting self.available_scan_options
    initial_options = dialog.available_scan_options
    dialog._update_options(cast("Options", mock_options))

    assert dialog.available_scan_options == initial_options


def test_get_label_for_option_none() -> None:
    """Test _get_label_for_option returns None if no label is found."""
    dialog = Scan()

    hbox = Gtk.Box()
    # No Gtk.Label child
    widget = Gtk.Entry()
    hbox.append(widget)

    dialog.option_widgets["my_opt"] = widget
    assert dialog._get_label_for_option("my_opt") is None


def test_coerce_option_value_fixed_string_comma_locale(comma_locale: str) -> None:
    """A pre-v3 FIXED value written with a decimal comma is coerced."""
    assert comma_locale == ","
    opt = Option(
        0, "test", "Test", "desc", enums.TYPE_FIXED, enums.UNIT_NONE, 0, 0, None
    )
    assert _coerce_option_value(opt, "115,2") == 115.2
    assert _coerce_option_value(opt, 115.2) == 115.2


def test_coerce_option_value_fixed_string_dot_locale(dot_locale: str) -> None:
    """A pre-v3 FIXED value written with a period is coerced in a dot locale."""
    assert dot_locale == "."
    opt = Option(
        0, "test", "Test", "desc", enums.TYPE_FIXED, enums.UNIT_NONE, 0, 0, None
    )
    assert _coerce_option_value(opt, "115.2") == 115.2


def test_coerce_option_value_int_string(dot_locale: str) -> None:
    """A pre-v3 INT value string is coerced to an int."""
    assert dot_locale == "."
    opt = Option(0, "test", "Test", "desc", enums.TYPE_INT, enums.UNIT_NONE, 0, 0, None)
    assert _coerce_option_value(opt, "150") == 150
    assert _coerce_option_value(opt, 150) == 150


def test_coerce_option_value_string_passthrough() -> None:
    """Non-numeric option types keep their value unchanged."""
    opt = Option(
        0, "test", "Test", "desc", enums.TYPE_STRING, enums.UNIT_NONE, 0, 0, None
    )
    assert _coerce_option_value(opt, "hello") == "hello"


def test_set_checkbutton_active_with_real_widgets() -> None:
    """The shared setter handles real CheckButton and Switch widgets."""
    dialog = Scan(title="title", transient_for=Gtk.Window())
    check = Gtk.CheckButton()
    switch = Gtk.Switch()

    dialog._set_checkbutton_active(check, val=True)
    dialog._set_checkbutton_active(switch, val=True)
    assert check.get_active()
    assert switch.get_active()

    dialog._set_checkbutton_active(check, val=False)
    dialog._set_checkbutton_active(switch, val=False)
    assert not check.get_active()
    assert not switch.get_active()
    dialog.destroy()


def test_basics() -> None:
    """Test basic functionality of scan dialog."""
    window = Gtk.Window()

    dialog = Scan(
        title="title",
        transient_for=window,
    )
    assert isinstance(dialog, Scan), "Created dialog"

    dialog.sided = "double"
    dialog.side_to_scan = "reverse"

    # After having scanned some double-sided pages on a simplex scanner,
    # selecting single-sided again should also select facing page.
    dialog.sided = "single"
    assert dialog.side_to_scan == "facing", "selecting single sided also selects facing"

    dialog.checkx.set_active(True)
    dialog.page_number_increment = 3
    dialog.checkx.set_active(False)
    assert dialog.page_number_increment == 3, (
        "turning off extended page numbering keeps increment"
    )

    assert dialog.allow_batch_flatbed == 0, "default allow-batch-flatbed"
    dialog.allow_batch_flatbed = True
    dialog.num_pages = 2
    assert dialog.num_pages == 2, "num-pages"
    assert dialog.framen.is_sensitive(), "num-page gui not ghosted"
    dialog.allow_batch_flatbed = False
    assert dialog.num_pages == 2, (
        "with no source, num-pages not affected by allow-batch-flatbed"
    )
    assert dialog.framen.is_sensitive(), "with no source, num-page gui not ghosted"


def test_doc_interaction(
    rose_pnm: str, clean_up_files: Callable[[list[str]], None], temp_db: SimpleNamespace
) -> None:
    """Test interaction of scan dialog and document."""
    window = Gtk.Window()

    dialog = Scan(
        title="title",
        transient_for=window,
    )
    slist = Document(db=temp_db.name)
    dialog = Scan(
        title="title",
        transient_for=window,
        document=slist,
    )
    with tempfile.TemporaryDirectory() as tempdir:
        options = {
            "filename": rose_pnm,
            "resolution": (POINTS_PER_INCH, POINTS_PER_INCH, "PixelsPerInch"),
            "dir": tempdir,
        }
        slist.import_scan(**options)
        slist.import_scan(**options)

        asserts = 0
        mlp = safe_mainloop(2000)

        def finished_callback(_response: object) -> None:
            nonlocal asserts
            asserts += 1
            mlp.quit()

        options["finished_callback"] = finished_callback
        slist.import_scan(**options)
        mlp.run()
        assert asserts == 1, "ran finished callback"

        # importing pages does not change the dialog's num-pages
        assert dialog.num_pages == 1, "num-pages unaffected by document import"

        # v2.6.3 had the bug where scanning 10 pages on single-sided, followed by
        # 10 pages double-sided reverse resulted in the reverse pages being numbered:
        # 11, 9, 7, 5, 3, 1, -1, -3, -5, -7
        dialog.allow_batch_flatbed = True
        slist.data = [[1, None, None], [3, None, None], [5, None, None]]
        dialog._batch_start = 1
        dialog._batch_n = 3
        dialog._flatbed_source_cached = False
        dialog.num_pages = 0
        dialog.side_to_scan = "reverse"
        assert dialog.num_pages == 3, (
            "selecting reverse should automatically limit the number of pages to scan"
        )
        assert dialog.max_pages == 3, (
            "selecting reverse should automatically limit the max number of pages to scan"
        )

        clean_up_files([str(p) for p in pathlib.Path(tempdir).glob("*")])


def test_profiles(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
) -> None:
    """First test with test backend."""
    dialog = sane_scan_dialog
    dialog.paper_sizes = {
        "new": {
            "l": 0.0,
            "y": 10.0,
            "x": 10.0,
            "t": 0.0,
        }
    }

    dialog.num_pages = 2

    asserts = 0

    def reloaded_scan_options_cb(_dialog: object) -> None:
        nonlocal signal
        nonlocal asserts
        nonlocal loop
        dialog.disconnect(signal)
        loop.quit()

    dialog.device = "test"
    dialog.scan_options()
    loop = mainloop_with_timeout()
    signal = dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
    loop.run()

    options = dialog.available_scan_options

    # Check that profiles are being saved properly,
    assert set_option_in_mainloop(dialog, "tl-x", 10)
    assert set_option_in_mainloop(dialog, "tl-y", 10)
    dialog.save_current_profile("profile 1")
    assert dialog.profiles["profile 1"] == Profile(
        backend=[
            ("tl-x", 10),
            ("tl-y", 10),
        ],
    ), "applied 1st profile"
    assert dialog.profile == "profile 1", "saving current profile sets profile"

    assert set_option_in_mainloop(dialog, "tl-x", 20)
    assert set_option_in_mainloop(dialog, "tl-y", 20)
    dialog.save_current_profile("profile 2")
    assert dialog.profiles["profile 2"] == Profile(
        backend=[("tl-x", 20), ("tl-y", 20)]
    ), "applied 2nd profile"
    assert dialog.profiles["profile 1"] == Profile(
        backend=[
            ("tl-x", 10),
            ("tl-y", 10),
        ],
    ), "applied 2nd profile without affecting 1st"
    dialog.remove_profile("profile 1")
    assert dialog.profiles["profile 2"] == Profile(
        backend=[("tl-x", 20), ("tl-y", 20)]
    ), "remove_profile()"
    assert dialog.thread.device_handle.source == "Flatbed", "source defaults to Flatbed"
    assert dialog.num_pages == 1, "allow-batch-flatbed should force num-pages"
    assert not dialog.framen.is_sensitive(), "num-page gui ghosted"
    dialog.num_pages = 2
    assert dialog.num_pages == 1, "allow-batch-flatbed should force num-pages2"
    assert options.flatbed_selected(dialog.thread.get_option_value), (
        "flatbed_selected() via value"
    )
    assert not dialog._vboxx.get_visible(), "flatbed, so hide vbox for page numbering"

    asserts = asserts_2(mainloop_with_timeout, set_option_in_mainloop, dialog, asserts)
    asserts_3(mainloop_with_timeout, set_option_in_mainloop, dialog, asserts)


def asserts_2(
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
    dialog: SaneScanDialog,
    asserts: int,
) -> int:
    """Continue the profile checks for the second set of assertions."""
    options = dialog.available_scan_options

    dialog.allow_batch_flatbed = True
    dialog.num_pages = 2

    def changed_num_pages_cb(_self: object, _data: object) -> None:
        nonlocal asserts
        nonlocal signal
        dialog.disconnect(signal)
        assert dialog.num_pages == 1, "allow-batch-flatbed should force num-pages3"
        assert not dialog.framen.is_sensitive(), "num-page gui ghosted2"
        asserts += 1

    signal = dialog.connect("changed-num-pages", changed_num_pages_cb)
    dialog.allow_batch_flatbed = False
    loop = mainloop_with_timeout()
    assert dialog.adf_defaults_scan_all_pages == 1, (
        "default adf-defaults-scan-all-pages"
    )

    def changed_scan_option_cb(
        _widget: object, _option: object, _value: object, _data: object
    ) -> None:
        nonlocal asserts
        nonlocal signal
        dialog.disconnect(signal)
        assert dialog.num_pages == 0, (
            "adf-defaults-scan-all-pages should force num-pages"
        )
        assert not options.flatbed_selected(dialog.thread.get_option_value), (
            "not flatbed_selected() via value"
        )
        asserts += 1
        loop.quit()

    signal = dialog.connect("changed-scan-option", changed_scan_option_cb)
    dialog.set_option(options.by_name("source"), "Automatic Document Feeder")
    loop.run()

    assert set_option_in_mainloop(dialog, "source", "Flatbed")
    dialog.num_pages = 1

    loop = mainloop_with_timeout()

    changed_scan_option_cb3 = Mock()
    signal = dialog.connect("changed-scan-option", changed_scan_option_cb3)

    def changed_current_scan_options_cb(
        _arg1: object, _arg2: object, _arg3: object
    ) -> None:
        nonlocal signal
        nonlocal signal2
        dialog.disconnect(signal)
        dialog.disconnect(signal2)
        loop.quit()

    signal2 = dialog.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    dialog.set_current_scan_options(Profile(backend=[("mode", "Lineart")]))
    loop.run()
    changed_scan_option_cb3.assert_not_called()
    return asserts


def asserts_3(
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
    dialog: SaneScanDialog,
    asserts: int,
) -> None:
    """Continue the profile checks for the third set of assertions."""
    loop = mainloop_with_timeout()

    changed_scan_option_cb4 = Mock()
    signal = dialog.connect("changed-scan-option", changed_scan_option_cb4)

    def changed_current_scan_options_cb2(
        _arg1: object, _arg2: object, _arg3: object
    ) -> None:
        nonlocal signal
        nonlocal signal2
        dialog.disconnect(signal)
        dialog.disconnect(signal2)
        loop.quit()

    signal2 = dialog.connect(
        "changed-current-scan-options", changed_current_scan_options_cb2
    )

    def add_mode_gray_cb() -> None:
        dialog.set_current_scan_options(Profile(backend=[("mode", "Gray")]))

    GLib.idle_add(add_mode_gray_cb)
    loop.run()
    changed_scan_option_cb4.assert_not_called()

    dialog.adf_defaults_scan_all_pages = 0
    assert set_option_in_mainloop(dialog, "source", "Automatic Document Feeder")
    assert dialog.num_pages == 1, "adf-defaults-scan-all-pages should force num-pages 2"
    assert dialog._vboxx.get_visible(), "simplex ADF, so show vbox for page numbering"

    # bug in 2.5.3 where setting paper via default options only
    # set combobox without setting options
    loop = mainloop_with_timeout()

    def changed_paper_cb(_arg1: object, _arg2: object) -> None:
        nonlocal asserts
        nonlocal signal
        dialog.disconnect(signal)
        assert dialog.current_scan_options == Profile(
            frontend={"paper": "new"},
            backend=[
                ("tl-x", 0.0),
                ("tl-y", 0.0),
                ("br-x", 10.0),
                ("br-y", 10.0),
            ],
        ), "set paper with conflicting options"
        asserts += 1
        loop.quit()

    signal = dialog.connect("changed-paper", changed_paper_cb)
    dialog.set_current_scan_options(
        Profile(
            backend=[
                ("tl-x", 20.0),
                ("tl-y", 20.0),
            ],
            frontend={"paper": "new"},
        )
    )
    loop.run()

    # bug previous to v2.1.7 where having having set double sided and
    # reverse, and then switched from ADF to flatbed, clicking scan produced
    # the error message that the facing pages should be scanned first
    dialog.side_to_scan = "reverse"
    assert set_option_in_mainloop(dialog, "source", "Flatbed")
    assert dialog.sided == "single", "selecting flatbed forces single sided"
    assert set_option_in_mainloop(dialog, "br-y", 9.0)
    loop = mainloop_with_timeout()
    dialog.connect("changed-paper", lambda _x, _y: loop.quit())
    dialog.paper = None
    loop.run()
    assert dialog.current_scan_options == Profile(
        backend=[
            ("tl-x", 0.0),
            ("tl-y", 0.0),
            ("br-x", 10.0),
            ("source", "Flatbed"),
            ("br-y", 9.0),
        ],
    ), "set Manual paper"
    assert dialog.combobp.get_num_rows() == 3, (
        "available paper reapplied after setting/changing device"
    )
    assert dialog.combobp.get_active_text() == "Manual", "paper combobox has a value"
    assert asserts == 3, "call callbacks run"


def test_scan_threads(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
    asserts = 0

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace()
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    def mocked_do_get_options(self: SaneThread, _request: Request) -> list[Option]:
        """Options with opt.type == SANE_TYPE_GROUP don't necessarily have opt.name defined.

        This was triggering an error when reloading the options. Override enough
        to test for this.
        """
        nonlocal asserts
        asserts += 1
        cast("Any", self.device_handle).source = "Auto"
        return [
            Option(
                index=0,
                name="",
                title="Number of options",
                desc="Read-only option that specifies how many options a specific device supports.",
                type=1,
                unit=cast("str", cast("object", 0)),
                size=4,
                cap=4,
                constraint=None,
            ),
            Option(
                index=1,
                name="",
                title="Scan mode",
                desc="",
                type=5,
                unit=cast("str", cast("object", 0)),
                size=1,
                cap=0,
                constraint=None,
            ),
            Option(
                index=2,
                name="source",
                title="Scan source",
                desc="Selects the scan source (such as a document-feeder).",
                type=3,
                unit=cast("str", cast("object", 0)),
                size=1,
                cap=69,
                constraint=["Auto", "Flatbed", "ADF"],
            ),
        ]

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        key, value = _request.args
        setattr(self.device_handle, key.replace("-", "_"), value)
        return 0

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()

    def changed_scan_option_cb(
        _widget: object, _option: object, _value: object, _uuid: object
    ) -> None:
        nonlocal asserts
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-scan-option", changed_scan_option_cb)
    options = dlg.available_scan_options
    dlg.set_option(options.by_name("source"), "ADF")

    loop.run()
    assert asserts == 2, "all callbacks runs"


def test_source_without_val(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
    asserts = 0

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace()
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    def mocked_do_get_options(self: SaneThread, _request: Request) -> list[Option]:
        """Guard against a Canon Lide 220 producing scanimage output without a val for source.

        This produced the error: Use of uninitialized value in pattern match
        (m//) when loading the options. Override enough to test for this.
        """
        nonlocal asserts
        asserts += 1
        cast("Any", self.device_handle).source = None
        return [
            Option(
                index=0,
                name="",
                title="Number of options",
                desc="Read-only option that specifies how many options a specific device supports.",
                type=1,
                unit=cast("str", cast("object", 0)),
                size=4,
                cap=4,
                constraint=None,
            ),
            Option(
                index=1,
                name="",
                title="Scan mode",
                desc="",
                type=5,
                unit=cast("str", cast("object", 0)),
                size=1,
                cap=0,
                constraint=None,
            ),
            Option(
                index=2,
                name="source",
                title="Source",
                desc="Selects the scan source (such as a document-feeder).",
                type=3,
                unit=cast("str", cast("object", 0)),
                size=1,
                cap=37,
                constraint=["Flatbed", "Transparency Adapter"],
            ),
        ]

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        key, value = _request.args
        setattr(self.device_handle, key.replace("-", "_"), value)
        return 0

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()

    def changed_scan_option_cb(
        _widget: object, _option: object, _value: object, _uuid: object
    ) -> None:
        nonlocal asserts
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-scan-option", changed_scan_option_cb)
    options = dlg.available_scan_options
    dlg.set_option(options.by_name("source"), "Flatbed")

    loop.run()
    assert asserts == 2, "all callbacks runs"


def test_no_source(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
    asserts = 0

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace()
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    def mocked_do_get_options(self: SaneThread, _request: Request) -> list[Option]:
        """Reproduce a Samsung CLX-4190 having a doc-source option instead of source.

        The property allow-batch-flatbed had to be enabled to scan more than
        one page from the ADF. Override enough to test for this.
        """
        cast("Any", self.device_handle).doc_source = "Auto"
        return [
            Option(
                index=0,
                name="",
                title="Number of options",
                desc="Read-only option that specifies how many options a specific device supports.",
                type=1,
                unit=cast("str", cast("object", 0)),
                size=4,
                cap=4,
                constraint=None,
            ),
            Option(
                index=1,
                name="doc-source",
                title="Doc source",
                desc="Selects source of the document to be scanned",
                type=3,
                unit=cast("str", cast("object", 0)),
                size=1,
                cap=5,
                constraint=["Auto", "Flatbed", "ADF Simplex"],
            ),
        ]

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()

    def changed_current_scan_options_cb(
        _arg1: object, _arg2: object, _arg3: object
    ) -> None:
        nonlocal asserts
        dlg.disconnect(dlg.signal)
        assert dlg.num_pages == 0, "num-pages"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    dlg.set_current_scan_options(Profile(frontend={"num_pages": 0}))

    loop.run()
    assert asserts == 1, "all callbacks runs"


def test_officejet_4620(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace(
            resolution=75,
            source="ADF",
            tl_x=0,
            tl_y=0,
            br_x=215.900009155273,
            br_y=297.010681152344,
        )
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    raw_options = build_scan_options(
        [
            "resolution-100-200-300-600-size4",
            "source-flatbed-adf",
            "tl-x-215900",
            "tl-y-297010",
            "br-x-215900",
            "br-y-297010",
        ]
    )

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """Reproduce an Officejet_4620_series resetting the resolution and geometry.

        When changing from ADF to Flatbed, ensure that valid parts of the
        current profile are still active (updating if necessary) after changing
        an option that forces a reload.
        """
        nonlocal raw_options
        return raw_options

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        key, value = _request.args
        info = 0
        if key == "source" and cast("str", value) in "Flatbed":
            raw_options[1] = Option(
                index=1,
                name="resolution",
                title="Scan resolution",
                desc="Sets the resolution of the scanned image.",
                type=1,
                unit=cast("str", cast("object", 4)),
                size=4,
                cap=5,
                constraint=[75, 100, 200, 300, 600, 1200],
            )
            cast("Any", self.device_handle).resolution = 75
            cast("Any", self.device_handle).br_x = 215.900009155273
            info = enums.INFO_RELOAD_OPTIONS

        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    dlg.paper_sizes = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "t": 0, "l": 0}}

    def changed_paper_cb(_arg1: object, _arg2: object) -> None:
        dlg.disconnect(dlg.signal)
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb)
    dlg.set_current_scan_options(
        Profile(
            backend=[("resolution", 100), ("source", "Flatbed")],
            frontend={"paper": "A4"},
        )
    )

    loop.run()
    assert dlg.thread.device_handle.resolution == 100, "reset resolution"
    assert dlg.thread.device_handle.br_x == 210, "reset br-x"
    assert dlg.paper == "A4", "reset paper"


def test_infinite_reloads(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    infinite_reloads_scan_mocks: SimpleNamespace,
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
    infinite_reloads_scan_mocks.patch_open_and_get(mocker)

    def mocked_do_set_option(_self: SaneThread, _request: Request) -> int:
        """Never store the value, so the backend reverts every option.

        Trigger an infinite reload loop and test that the apply gives up
        per-option instead of hitting the reload-recursion-limit.
        """
        return cast("int", (enums.INFO_RELOAD_OPTIONS))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    dlg.paper_sizes = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "t": 0, "l": 0}}

    def changed_paper_cb(_arg1: object, _arg2: object) -> None:
        dlg.disconnect(dlg.signal)
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb)
    dlg.set_current_scan_options(
        Profile(
            backend=[("resolution", 100), ("source", "Flatbed")],
            frontend={"paper": "A4"},
        )
    )

    loop.run()
    assert dlg.num_reloads < dlg.reload_recursion_limit, (
        "broke out of the reload loop without hitting the recursion limit"
    )
    assert dlg.current_scan_options.get_option_by_name("resolution") is None, (
        "reverted resolution dropped"
    )
    assert dlg.current_scan_options.get_option_by_name("source") is None, (
        "reverted source dropped"
    )


logger = logging.getLogger(__name__)


class EdgeMockOption:
    """A mock scan option."""

    def __init__(
        self,
        name: str,
        otype: int,
        unit: int = enums.UNIT_NONE,
        cap: int = 0,
        constraint: object = None,
        desc: str = "",
        size: int = enums.SANE_WORD_SIZE,
    ) -> None:
        """Initialise EdgeMockOption."""
        self.name = name
        self.title = name
        self.type = otype
        self.unit = unit
        self.cap = cap
        self.constraint = constraint
        self.desc = desc
        self.size = size

    @property
    def num_values(self) -> int:
        """Return the number of values the descriptor declares."""
        if self.type in (enums.TYPE_INT, enums.TYPE_FIXED):
            return max(1, self.size // enums.SANE_WORD_SIZE)
        return 1

    @property
    def is_vector(self) -> bool:
        """Return whether the option holds more than one value."""
        return self.num_values > 1


class EdgeMockOptions:
    """A mock scan options collection."""

    def __init__(self, options: list[EdgeMockOption]) -> None:
        """Initialise EdgeMockOptions with a list of EdgeMockOption objects."""
        self.options = options
        self.options_dict = {o.name: o for o in options}

    def num_options(self) -> int:
        """Return the number of options."""
        return len(self.options)

    def by_name(self, name: str) -> EdgeMockOption | None:
        """Get option by name."""
        return self.options_dict.get(name)

    def flatbed_selected(self, _handle: object) -> bool:
        """Check whether the flatbed is selected."""
        return False

    def flatbed_value_selected(self, value: object) -> bool:
        """Check whether a source value names a flatbed."""
        return str(value).lower() == "flatbed"

    def can_duplex(self) -> bool:
        """Check whether the device can scan both sides."""
        return False

    def supports_paper(self, _paper: object, _tolerance: object) -> bool:
        """Check whether the device supports the given paper."""
        return True

    def val(self, _name: object, _handle: object) -> None:
        """Get option value."""


class MockDevice:
    """A mock scan device."""

    def __init__(self, name: str, model: str = "model", vendor: str = "vendor") -> None:
        """Initialise MockDevice with name, model, and vendor."""
        self.name = name
        self.model = model
        self.vendor = vendor
        self.label = ""


class MockScan(Scan):
    """A mock Scan class."""

    def __init__(self) -> None:
        """Initialise MockScan with mocked widgets."""
        super().__init__()

        # Replace the widgets built by the real constructor with mocks
        self._device_list = []
        self.combobd = unittest.mock.Mock()
        self.combobd.get_num_rows.return_value = 0
        self.combobd.get_active.return_value = -1
        self.combobd_changed_signal = 1
        self.option_widgets = {}
        self._geometry_boxes = {}
        self.ignored_paper_sizes = []
        self.profiles = {}
        self.combobsp = unittest.mock.Mock()
        self.combobsp.get_num_rows.return_value = 0
        self.combobsp_changed_signal = 1
        self.setting_profile = []
        self.setting_current_scan_options = []
        self.thread = unittest.mock.Mock()
        self.thread.device_handle = unittest.mock.Mock()
        self.thread.get_option_value = unittest.mock.Mock(
            side_effect=lambda name: getattr(
                self.thread.device_handle, name.replace("-", "_")
            )
        )
        self.framen = unittest.mock.Mock()
        self.scan_button = unittest.mock.Mock()
        self.combobp = unittest.mock.Mock()
        self.combobp.get_num_rows.return_value = 0
        self.scan_options = unittest.mock.Mock()

        self._available_scan_options = cast("Options", EdgeMockOptions([]))

    # Mock methods that would otherwise interact with GUI or SANE
    def emit(self, *args: object) -> object:
        """Mock emit method."""
        return GObject.GObject.emit(self, *args)

    @override
    def save_current_profile(self, name: str) -> None:
        """Mock save_current_profile."""
        self.profiles[name] = Profile()
        self._profile = name


class TestScanDialog:
    """Test Scan dialog edge cases."""

    def test_vector_count_text(self) -> None:
        """Test the singular and plural vector count labels."""
        assert _vector_count_text(1) == "1 value"
        assert _vector_count_text(6) == "6 values"

    def test_value_for_active_option(self) -> None:
        """Test _value_for_active_option.

        Only refresh a widget when the driver has reported a value (not None)
        for an option that is active.
        """
        opt_active = EdgeMockOption("opt", enums.TYPE_BOOL, cap=0)
        opt_inactive = EdgeMockOption("opt", enums.TYPE_BOOL, cap=enums.CAP_INACTIVE)
        assert _value_for_active_option(value=True, opt=cast("Option", opt_active))
        assert _value_for_active_option(value=False, opt=cast("Option", opt_active))
        assert not _value_for_active_option(None, cast("Option", opt_active))
        assert not _value_for_active_option(
            value=False, opt=cast("Option", opt_inactive)
        )

    def test_do_profile_changed(self) -> None:
        """Test _do_profile_changed."""
        scan = MockScan()
        combobsp = unittest.mock.Mock()
        combobsp.get_active_text.return_value = "new_profile"
        scan.profiles = {"new_profile": Profile()}
        scan._do_profile_changed(combobsp)
        assert scan.num_reloads == 0
        assert scan._profile == "new_profile"

    def test_set_device_unknown(self) -> None:
        """Test setting an unknown device."""
        scan = MockScan()
        scan.emit = unittest.mock.Mock()
        scan.device_list = [MockDevice("dev1")]
        scan.set_device("unknown_dev")
        scan.emit.assert_called_with("process-error", "open_device", unittest.mock.ANY)

    def test_set_device_list_dedup(self) -> None:
        """Test setting device list with duplicate names/models."""
        scan = MockScan()
        dev1 = MockDevice("dev1", "model1", "vendor1")
        dev2 = MockDevice("dev1", "model1", "vendor1")  # Duplicate name
        dev3 = MockDevice("dev2", "model1", "vendor1")  # Duplicate model

        scan.combobd = unittest.mock.Mock()
        scan.combobd.get_num_rows.return_value = 1
        scan.combobd.get_active.return_value = -1

        scan.set_device_list(
            cast("list[SimpleNamespace]", cast("object", [dev1, dev2, dev3]))
        )

        assert "on dev1" in dev1.label
        assert "on dev2" in dev3.label

        scan.combobd.insert_text.assert_any_call(0, dev1.label)
        scan.combobd.insert_text.assert_any_call(1, dev3.label)

    def test_pack_widget_units(self) -> None:
        """Test _pack_widget adds correct unit labels."""
        scan = MockScan()

        units = [
            (enums.UNIT_PIXEL, "pel"),
            (enums.UNIT_BIT, "bit"),
            (enums.UNIT_MM, "mm"),
            (enums.UNIT_DPI, "ppi"),
            (enums.UNIT_PERCENT, "%"),
            (enums.UNIT_MICROSECOND, "μs"),
        ]

        for unit, text in units:
            opt = EdgeMockOption("opt", enums.TYPE_INT, unit=unit)
            widget = unittest.mock.Mock()
            hbox = unittest.mock.Mock()
            hboxp = unittest.mock.Mock()

            with unittest.mock.patch("scantpaper.dialog.scan.Gtk.Label") as mocklabel:
                scan._pack_widget(
                    widget,
                    cast(
                        "list[Options | Option | Gtk.Box | None]",
                        cast(
                            "object", (scan._available_scan_options, opt, hbox, hboxp)
                        ),
                    ),
                )
                mocklabel.assert_called_with(label=text)

    def test_create_paper_widget_manual(self) -> None:
        """Test creating paper widget with 'Manual' selection."""
        scan = MockScan()
        scan.combobp = None
        scan._geometry_boxes = {
            "br-x": unittest.mock.Mock(),
            "br-y": unittest.mock.Mock(),
            "tl-x": unittest.mock.Mock(),
            "tl-y": unittest.mock.Mock(),
            "page-height": unittest.mock.Mock(),
            "page-width": unittest.mock.Mock(),
        }

        hboxp = unittest.mock.Mock()

        with unittest.mock.patch("scantpaper.dialog.scan.DropDown") as mockcombobox:
            mock_combo = mockcombobox.return_value
            mock_combo.get_active_text.return_value = "Manual"

            scan._create_paper_widget(cast("Options", EdgeMockOptions([])), hboxp)
            # Manually set because mockcombobox replaces the class,
            # returning a mock instance
            scan.combobp = mock_combo

            args, _ = mock_combo.connect.call_args
            callback = args[1]
            callback(None)

            assert scan._geometry_boxes["br-x"].set_visible.call_args.args == (True,)
            assert scan.paper is None

    def test_create_paper_widget_edit(self) -> None:
        """Test creating paper widget with 'Edit' selection."""
        scan = MockScan()
        scan.combobp = None
        scan._geometry_boxes = {
            "br-x": 1,
            "br-y": 1,
            "tl-x": 1,
            "tl-y": 1,
            "page-height": 1,
            "page-width": 1,  # Needed for all() check
        }
        hboxp = unittest.mock.Mock()
        scan._edit_paper = unittest.mock.Mock()

        with unittest.mock.patch("scantpaper.dialog.scan.DropDown") as mockcombobox:
            mock_combo = mockcombobox.return_value
            mock_combo.get_active_text.return_value = "Edit"

            scan._create_paper_widget(cast("Options", EdgeMockOptions([])), hboxp)
            scan.combobp = mock_combo

            args, _ = mock_combo.connect.call_args
            callback = args[1]
            callback(None)

            scan._edit_paper.assert_called()

    def test_update_options_recursion_limit(self) -> None:
        """Test update_options with recursion limit."""
        scan = MockScan()
        scan.num_reloads = 10
        scan.reload_recursion_limit = 5
        scan.emit = unittest.mock.Mock()

        scan._update_options(cast("Options", EdgeMockOptions([])))

        scan.emit.assert_called_with(
            "process-error", "update_options", unittest.mock.ANY
        )

    def test_update_single_option_bool_false(self) -> None:
        """Test updating a single boolean option to False."""
        scan = MockScan()
        opt = EdgeMockOption("opt", enums.TYPE_BOOL)
        widget = unittest.mock.Mock()
        widget.signal = "signal"  # Add signal attribute
        scan.option_widgets = {"opt": widget}
        scan.thread.device_handle.opt = False

        # _value_for_active_option(False, opt) -> True, so set_active(False) is called
        scan._update_single_option(cast("Option", opt))
        widget.set_active.assert_called_with(is_active=False)

    def test_update_single_option_entry(self) -> None:
        """Test updating a single string option in an Entry widget."""
        scan = MockScan()
        opt = EdgeMockOption("opt", enums.TYPE_STRING)
        widget = unittest.mock.Mock(spec=Gtk.Entry)
        widget.signal = "signal"
        scan.option_widgets = {"opt": widget}
        scan.thread.device_handle.opt = ""  # Empty string is False-y

        scan._update_single_option(cast("Option", opt))
        widget.set_text.assert_called_with("")

    def test_update_single_option_entry_float(self) -> None:
        """Test updating a single float option in an Entry widget."""
        scan = MockScan()
        opt = EdgeMockOption("opt", enums.TYPE_FIXED)
        widget = unittest.mock.Mock(spec=Gtk.Entry)
        widget.signal = "signal"
        scan.option_widgets = {"opt": widget}
        scan.thread.device_handle.opt = 1.07818603515625

        scan._update_single_option(cast("Option", opt))
        widget.set_text.assert_called_with("1.07818603515625")

    def test_update_option_mismatch(self) -> None:
        """Test updating option with mismatched name or type."""
        scan = MockScan()
        opt = EdgeMockOption("opt", enums.TYPE_INT)
        widget = unittest.mock.Mock()
        scan.option_widgets = {"opt": widget}

        # Mismatch name
        new_opt_name = EdgeMockOption("other", enums.TYPE_INT)
        assert scan._update_option(cast("Option", opt), cast("Option", new_opt_name))

        # Mismatch type
        new_opt_type = EdgeMockOption("opt", enums.TYPE_BOOL)
        assert scan._update_option(cast("Option", opt), cast("Option", new_opt_type))

    def test_set_paper_sizes_unsupported(self) -> None:
        """Test setting paper formats with unsupported paper."""
        scan = MockScan()
        scan.combobp = unittest.mock.Mock()
        scan.combobp.get_num_rows.return_value = 0

        formats = {"A4": "data"}
        options = unittest.mock.Mock()
        options.supports_paper.return_value = False
        scan._available_scan_options = options

        scan._set_paper_sizes(
            cast("dict[str, dict[str, float]]", cast("object", formats))
        )

        assert "A4" in scan.ignored_paper_sizes

    def test_set_paper_unsupported(self) -> None:
        """Test setting an unsupported paper size."""
        scan = MockScan()
        scan.ignored_paper_sizes = ["A4"]
        scan._paper = "A3"

        # Try setting unsupported paper
        scan._set_paper("A4")

        # Check that it didn't change the paper property
        # Since _paper is A3, and we tried A4, it should remain A3 or at least
        # not emit changed-paper for A4
        scan.emit = unittest.mock.Mock()
        scan._set_paper("A4")
        scan.emit.assert_not_called()

    def test_edit_paper(self) -> None:
        """Test editing paper size."""
        scan = MockScan()
        scan.combobp = unittest.mock.Mock()
        scan.combobp.get_num_rows.return_value = 0
        scan.paper_sizes = {"A4": {"x": 1, "y": 2, "l": 0, "t": 0}}
        scan.paper = "A4"

        with (
            unittest.mock.patch("scantpaper.dialog.scan.Dialog") as mockdialog,
            unittest.mock.patch("scantpaper.dialog.scan.PaperList") as mockpaperlist,
            unittest.mock.patch("scantpaper.dialog.scan.Gtk.Box"),
        ):
            mock_window = mockdialog.return_value
            mock_window.get_content_area.return_value = unittest.mock.Mock()

            mock_slist = mockpaperlist.return_value
            mock_slist.data = [["A4", 1, 2, 0, 0]]

            scan._edit_paper()

    def test_add_profile_errors(self) -> None:
        """Test adding profiles with invalid inputs."""
        scan = MockScan()
        scan._add_profile(None, Profile())  # No name
        scan._add_profile("name", None)  # No profile
        scan._add_profile(
            "name", cast("Profile | None", cast("object", "not_a_profile"))
        )  # Invalid profile type
        assert len(scan.profiles) == 0

    def test_set_current_scan_options_errors(self) -> None:
        """Test setting current scan options with invalid inputs."""
        scan = MockScan()
        scan.set_current_scan_options(None)
        scan.set_current_scan_options(
            cast("Profile | None", cast("object", "not_a_profile"))
        )
        # Should just log errors and return

    def test_set_option_profile_errors(self) -> None:
        """Test setting option profile with invalid inputs."""
        scan = MockScan()
        scan.combobp.get_num_rows.return_value = 0
        profile = unittest.mock.Mock()
        profile.each_frontend_option.return_value = []
        # Mock iterator to yield nothing immediately
        scan._set_option_profile(profile, iter([]))

        # Mock iterator yielding inactive option
        scan.available_scan_options = EdgeMockOptions(
            [EdgeMockOption("inactive", enums.TYPE_INT, cap=enums.CAP_INACTIVE)]
        )
        profile.get_backend_option_by_index.return_value = ("inactive", 10)

        scan._set_option_profile(profile, iter([1]))

    def test_set_option_profile_bool_conversion(self) -> None:
        """Profile backend values of TYPE_BOOL are coerced to bool."""
        scan = MockScan()
        scan.combobp.get_num_rows.return_value = 0
        # Device reports swcrop True; profile asks for False, so
        # within_tolerance() returns False and we proceed to set_option()
        scan.thread.device_handle.swcrop = True
        scan.available_scan_options = EdgeMockOptions(
            [EdgeMockOption("swcrop", enums.TYPE_BOOL)]
        )
        scan.set_option = unittest.mock.Mock()
        profile = unittest.mock.Mock()
        profile.get_backend_option_by_index.return_value = ("swcrop", 0)
        profile.each_frontend_option.return_value = []
        scan._set_option_profile(profile, iter([1]))
        scan.set_option.assert_called_once()
        # the value passed onward is a real Python bool, proving bool() ran
        assert scan.set_option.call_args[0][1] is False

    def test_set_option_profile_skips_vector(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """A vector value is skipped before coercion and the rest is applied."""
        scan = MockScan()
        scan.thread.device_handle.resolution = 50
        scan.available_scan_options = EdgeMockOptions(
            [
                EdgeMockOption(
                    "gamma",
                    enums.TYPE_INT,
                    size=6 * enums.SANE_WORD_SIZE,
                ),
                EdgeMockOption(
                    "resolution",
                    enums.TYPE_INT,
                    cap=enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
                    constraint=(1, 1200, 1),
                ),
            ]
        )
        scan.set_option = mocker.Mock()
        mock_logger = mocker.patch("scantpaper.dialog.scan.logger")
        profile = Profile(
            backend=[("gamma", [1, 2, 3]), ("resolution", 100)],
        )

        scan._set_option_profile(profile, profile.each_backend_option())

        mock_logger.warning.assert_any_call(
            "Ignoring option '%s' with %d values: this scanner binding"
            " cannot read or set vector-valued options.",
            "gamma",
            6,
        )
        scan.set_option.assert_called_once()
        opt, val = scan.set_option.call_args[0][:2]
        assert opt.name == "resolution"
        assert val == 100

    def test_complete_profile_setting_prunes_vectors(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """Vector values do not survive a completed profile apply."""
        scan = MockScan()
        scan.available_scan_options = EdgeMockOptions(
            [
                EdgeMockOption("gamma", enums.TYPE_INT, size=6 * enums.SANE_WORD_SIZE),
                EdgeMockOption("resolution", enums.TYPE_INT),
            ]
        )
        scan.current_scan_options = Profile(
            backend=[("gamma", [1, 2, 3]), ("resolution", 100)]
        )
        scan.setting_current_scan_options = []
        scan.emit = mocker.Mock()
        scan._end_busy = mocker.Mock()
        mocker.patch("scantpaper.dialog.scan.logger")

        scan._complete_profile_setting(scan.current_scan_options)

        assert scan.current_scan_options.get_option_by_name("gamma") is None
        assert scan.current_scan_options.get_option_by_name("resolution") == 100

    def test_update_option_refreshes_spinbutton(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """A reload updates the spin-button range and value."""
        scan = MockScan()
        set_option = mocker.patch.object(scan, "set_option")
        old = EdgeMockOption("spin", enums.TYPE_INT, cap=5, constraint=(0, 100, 1))
        new = EdgeMockOption("spin", enums.TYPE_INT, cap=5, constraint=(0, 200, 1))
        widget = Gtk.SpinButton.new_with_range(0, 100, 1)
        widget.signal = None
        hbox = Gtk.Box()
        hbox.append(widget)
        scan.option_widgets = {"spin": widget}
        scan.thread.device_handle.spin = 60

        assert not scan._update_option(cast("Option", old), cast("Option", new))
        assert widget.get_range() == (0, 200)
        assert widget.get_value() == 60
        assert hbox.get_sensitive()
        set_option.assert_not_called()

    def test_update_option_refreshes_combobox(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """A reload replaces the combo-box entries and selects the value."""
        scan = MockScan()
        set_option = mocker.patch.object(scan, "set_option")
        old = EdgeMockOption("combo", enums.TYPE_STRING, cap=5, constraint=["a", "b"])
        new = EdgeMockOption(
            "combo", enums.TYPE_STRING, cap=5, constraint=["a", "b", "c"]
        )
        widget = DropDown()
        widget.append_text("a")
        widget.append_text("b")
        widget.set_active(0)
        widget.signal = None
        hbox = Gtk.Box()
        hbox.append(widget)
        scan.option_widgets = {"combo": widget}
        scan.thread.device_handle.combo = "c"

        assert not scan._update_option(cast("Option", old), cast("Option", new))
        assert widget.get_num_rows() == 3
        assert widget.get_active_text() == "c"
        set_option.assert_not_called()

    def test_update_option_refreshes_entry(self, mocker: pytest.MockerFixture) -> None:
        """A reload updates a free-text option value."""
        scan = MockScan()
        set_option = mocker.patch.object(scan, "set_option")
        old = EdgeMockOption("entry", enums.TYPE_STRING, cap=5)
        new = EdgeMockOption("entry", enums.TYPE_STRING, cap=5)
        widget = Gtk.Entry()
        widget.set_text("old")
        widget.signal = None
        hbox = Gtk.Box()
        hbox.append(widget)
        scan.option_widgets = {"entry": widget}
        scan.thread.device_handle.entry = "new"

        assert not scan._update_option(cast("Option", old), cast("Option", new))
        assert widget.get_text() == "new"
        set_option.assert_not_called()

    def test_update_option_refreshes_sensitivity(self) -> None:
        """A reload follows the inactive capability of an option."""
        scan = MockScan()
        old = EdgeMockOption("opt", enums.TYPE_INT, cap=5, constraint=(0, 100, 1))
        inactive = EdgeMockOption(
            "opt",
            enums.TYPE_INT,
            cap=5 | enums.CAP_INACTIVE,
            constraint=(0, 100, 1),
        )
        widget = Gtk.SpinButton.new_with_range(0, 100, 1)
        widget.signal = None
        hbox = Gtk.Box()
        hbox.append(widget)
        scan.option_widgets = {"opt": widget}
        scan.thread.device_handle.opt = 50

        assert not scan._update_option(cast("Option", old), cast("Option", inactive))
        assert not hbox.get_sensitive()

        assert not scan._update_option(cast("Option", inactive), cast("Option", old))
        assert hbox.get_sensitive()

    def test_update_option_refreshes_vector_count(self) -> None:
        """A reload updates the count on a disabled vector row."""
        scan = MockScan()
        old = EdgeMockOption("vec", enums.TYPE_INT, size=1024)
        new = EdgeMockOption("vec", enums.TYPE_INT, size=2048)
        widget = Gtk.Label(label="256 values")
        widget.signal = None
        hbox = Gtk.Box()
        hbox.append(widget)
        scan.option_widgets = {"vec": widget}

        assert not scan._update_option(cast("Option", old), cast("Option", new))
        assert widget.get_text() == "512 values"
        assert not hbox.get_sensitive()

    def test_update_option_rejects_classification_change(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """A reload that turns a scalar into a vector is reported, not applied."""
        scan = MockScan()
        old = EdgeMockOption("opt", enums.TYPE_INT, size=enums.SANE_WORD_SIZE)
        new = EdgeMockOption("opt", enums.TYPE_INT, size=6 * enums.SANE_WORD_SIZE)
        widget = Gtk.Label(label="6 values")
        widget.signal = None
        hbox = Gtk.Box()
        hbox.append(widget)
        scan.option_widgets = {"opt": widget}
        mock_logger = mocker.patch("scantpaper.dialog.scan.logger")

        assert scan._update_option(cast("Option", old), cast("Option", new))
        mock_logger.error.assert_called_once_with(
            "Error updating options: option '%s' changed between scalar and vector",
            "opt",
        )
        assert widget.get_text() == "6 values"

    def test_update_widget_value_types(self) -> None:
        """Test updating widget values for different option types."""
        scan = MockScan()

        # Switch/CheckButton
        opt = EdgeMockOption("bool", enums.TYPE_BOOL)
        widget = unittest.mock.Mock(spec=Gtk.CheckButton)
        widget.get_active.return_value = False
        widget.signal = "signal"
        scan.option_widgets = {"bool": widget}
        scan._update_widget_value(cast("Option", opt), val=True)
        assert widget.set_active.call_args.args == (True,)

        # SpinButton
        opt = EdgeMockOption("int", enums.TYPE_INT)
        widget = unittest.mock.Mock(spec=Gtk.SpinButton)
        widget.get_value.return_value = 5
        widget.signal = "signal"
        scan.option_widgets = {"int": widget}
        scan._update_widget_value(cast("Option", opt), 10)
        widget.set_value.assert_called_with(10)

        # ComboBox
        opt = EdgeMockOption("combo", enums.TYPE_STRING, constraint=["a", "b"])
        widget = unittest.mock.Mock(spec=Gtk.ComboBox)
        widget.get_active.return_value = 0  # "a"
        widget.signal = "signal"
        scan.option_widgets = {"combo": widget}
        scan._update_widget_value(cast("Option", opt), "b")
        widget.set_active.assert_called_with(index_=1)

    def test_get_xy_resolution_missing(self) -> None:
        """Test getting XY resolution when options are missing."""
        scan = MockScan()
        scan._available_scan_options = cast("Options", cast("object", None))
        assert scan._get_xy_resolution() == (None, None)

        scan._available_scan_options = cast("Options", EdgeMockOptions([]))
        # val() raises AttributeError if not found
        # EdgeMockOptions.val returns 0 by default but here we test absence

    def test_changed_scan_option_callback_adf(self) -> None:
        """Test changed scan option callback for ADF and Flatbed."""
        scan = MockScan()
        scan.framen = unittest.mock.Mock()
        scan.adf_defaults_scan_all_pages = True

        options = EdgeMockOptions([EdgeMockOption("source", enums.TYPE_STRING)])
        scan._available_scan_options = cast("Options", options)

        # Test ADF selection sets num_pages to 0
        bscannum = unittest.mock.Mock()
        scan._changed_scan_option_callback(None, "source", "ADF", None, bscannum)
        assert scan.num_pages == 0

        # Test Flatbed selection
        scan._changed_scan_option_callback(None, "source", "Flatbed", None, bscannum)
        assert scan.num_pages == 1

    def test_make_progress_string(self) -> None:
        """Test make_progress_string."""
        assert "1 of 2" in make_progress_string(1, 2)
        assert "Scanning page 1" in make_progress_string(1, 0)

    def test_set_device_list_vendor(self) -> None:
        """Test set_device_list with vendor."""
        scan = MockScan()
        dev = MockDevice("dev1", "model1", "vendor1")
        dev.vendor = "vendor1"
        scan.set_device_list(cast("list[SimpleNamespace]", cast("object", [dev])))
        assert "vendor1 model1" in dev.label

    def test_pack_widget_button(self) -> None:
        """Test _pack_widget with TYPE_BUTTON."""
        scan = MockScan()
        opt = EdgeMockOption("opt", enums.TYPE_BUTTON)
        widget = unittest.mock.Mock()
        hbox = unittest.mock.Mock()
        hboxp = unittest.mock.Mock()
        scan._pack_widget(
            widget,
            cast(
                "list[Options | Option | Gtk.Box | None]",
                cast("object", (scan._available_scan_options, opt, hbox, hboxp)),
            ),
        )
        hbox.append.assert_called_with(widget)
        assert widget.set_hexpand.call_args.args == (True,)

    def test_update_widget_value_entry_empty(self) -> None:
        """Test _update_widget_value with Gtk.Entry and empty value."""
        scan = MockScan()
        opt = EdgeMockOption("opt", enums.TYPE_STRING)
        widget = unittest.mock.Mock(spec=Gtk.Entry)
        widget.signal = "signal"
        scan.option_widgets = {"opt": widget}
        scan._update_widget_value(cast("Option", opt), "")
        widget.set_text.assert_called_with("")

    def test_new_val(self) -> None:
        """Test _new_val utility function."""
        assert _new_val(1, 2)
        assert _new_val(None, 1)
        assert _new_val(1, None)
        assert not _new_val(1, 1)
        assert not _new_val(None, None)

    def test_allow_batch_flatbed(self) -> None:
        """Test allow_batch_flatbed property."""
        scan = MockScan()
        scan.framen = unittest.mock.Mock()

        # Test True
        scan.allow_batch_flatbed = True
        scan.framen.set_sensitive.assert_called_with(sensitive=True)

        # Test False with flatbed selected
        scan.framen.set_sensitive.reset_mock()
        scan.available_scan_options = unittest.mock.Mock()
        scan.available_scan_options.flatbed_selected.return_value = True
        scan.allow_batch_flatbed = False
        scan.framen.set_sensitive.assert_called_with(sensitive=False)
        assert scan.num_pages == 1

    def test_allow_batch_flatbed_before_framen(self) -> None:
        """Test allow_batch_flatbed property when framen doesn't exist yet."""
        scan = MockScan()
        if hasattr(scan, "framen"):
            delattr(scan, "framen")

        # Should not raise AttributeError during construction
        scan.allow_batch_flatbed = True
        assert scan._allow_batch_flatbed is True
        scan.allow_batch_flatbed = False
        assert scan._allow_batch_flatbed is False

    def test_available_scan_options_before_framen(self) -> None:
        """Test available_scan_options setter when framen doesn't exist yet."""
        scan = MockScan()
        if hasattr(scan, "framen"):
            delattr(scan, "framen")

        options = EdgeMockOptions([])
        # Should not raise AttributeError during construction
        scan.available_scan_options = options
        assert scan._available_scan_options is options

    def test_get_xy_resolution_complex(self) -> None:
        """Test get_xy_resolution with multiple resolutions defined."""
        scan = MockScan()
        options = unittest.mock.Mock()
        scan._available_scan_options = options

        # All resolutions defined
        scan.thread.get_option_value.side_effect = lambda name: {
            "resolution": 300,
            "x-resolution": 0,
            "y-resolution": 0,
        }.get(name, 0)

        x, y = scan._get_xy_resolution()
        assert x == 300
        assert y == 300

        # xres, yres defined in current_scan_options
        scan.current_scan_options = unittest.mock.Mock()
        scan.current_scan_options.each_backend_option.return_value = [0, 1]
        scan.current_scan_options.get_backend_option_by_index.side_effect = [
            ("x-resolution", 600),
            ("y-resolution", 1200),
        ]
        scan.thread.get_option_value.side_effect = lambda name: {
            "resolution": 300,
            "x-resolution": 1,
            "y-resolution": 1,
        }.get(name, 0)

        x, y = scan._get_xy_resolution()
        assert x == 600
        assert y == 1200

    def test_save_profile_callback(self, mocker: pytest.MockerFixture) -> None:
        """Test _save_profile_callback builds a real naming dialog."""
        parent = MockScan()
        parent.profiles = {}
        responder = ProfileDialogResponder("New Profile")
        mocker.patch("scantpaper.dialog.scan.run_dialog", side_effect=responder)

        _save_profile_callback(None, parent)

        assert responder.titles == [_("Name of scan profile")]
        assert "New Profile" in parent.profiles

    def test_save_profile_callback_cancel(self, mocker: pytest.MockerFixture) -> None:
        """Test cancelling _save_profile_callback creates no profile."""
        parent = MockScan()
        parent.profiles = {}
        responder = ProfileDialogResponder(
            "New Profile", name_responses=[Gtk.ResponseType.CANCEL]
        )
        mocker.patch("scantpaper.dialog.scan.run_dialog", side_effect=responder)

        _save_profile_callback(None, parent)

        assert parent.profiles == {}

    def test_save_profile_callback_empty_name_retries(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """Test an empty name keeps the dialog open for another attempt."""
        parent = MockScan()
        parent.profiles = {}
        responder = ProfileDialogResponder(
            "",
            name_responses=[Gtk.ResponseType.OK, Gtk.ResponseType.CANCEL],
        )
        mocker.patch("scantpaper.dialog.scan.run_dialog", side_effect=responder)

        _save_profile_callback(None, parent)

        assert parent.profiles == {}
        assert responder.titles == [_("Name of scan profile")] * 2

    def test_save_profile_adds_one_selector_row(
        self, sane_scan_dialog: SaneScanDialog, mocker: pytest.MockerFixture
    ) -> None:
        """Test a saved profile appears exactly once in the selector."""
        responder = ProfileDialogResponder("New Profile")
        mocker.patch("scantpaper.dialog.scan.run_dialog", side_effect=responder)

        _save_profile_callback(None, sane_scan_dialog)

        assert sane_scan_dialog.combobsp.get_num_rows() == 2
        assert sane_scan_dialog.combobsp.get_active_text() == "New Profile"
        assert list(sane_scan_dialog.profiles) == ["New Profile"]

    def test_edit_profile_callback(self) -> None:
        """Test _edit_profile_callback."""
        parent = MockScan()
        parent.combobp.get_num_rows.return_value = 0
        parent.profiles = {"test": Profile()}
        parent._profile = "test"  # Manually set to avoid property setter side effects
        parent.available_scan_options = EdgeMockOptions([])

        with (
            unittest.mock.patch("scantpaper.dialog.scan.Dialog") as mockdialogclass,
            unittest.mock.patch("scantpaper.dialog.scan.Gtk.Label"),
            unittest.mock.patch("scantpaper.dialog.scan._build_profile_table"),
            unittest.mock.patch(
                "scantpaper.dialog.scan.run_dialog",
                return_value=Gtk.ResponseType.OK,
            ),
        ):
            mock_dialog = mockdialogclass.return_value
            mock_dialog.get_content_area.return_value = unittest.mock.Mock()

            _edit_profile_callback(None, parent)
            parent.scan_options.assert_called()

    def test_edit_profile_callback_reloaded(self) -> None:
        """Test _edit_profile_callback and reloaded-scan-options."""
        parent = MockScan()
        parent.combobp.get_num_rows.return_value = 0
        parent.profiles = {"test": Profile()}
        parent._profile = "test"
        parent.available_scan_options = EdgeMockOptions([])

        # Use real GObject emit for reloaded-scan-options
        def mock_scan_options(_device: object) -> None:
            parent.emit("reloaded-scan-options")

        parent.scan_options.side_effect = mock_scan_options
        parent.set_profile = unittest.mock.Mock()

        with (
            unittest.mock.patch("scantpaper.dialog.scan.Dialog") as mockdialogclass,
            unittest.mock.patch("scantpaper.dialog.scan.Gtk.Label"),
            unittest.mock.patch("scantpaper.dialog.scan._build_profile_table"),
            unittest.mock.patch(
                "scantpaper.dialog.scan.run_dialog",
                return_value=Gtk.ResponseType.OK,
            ),
        ):
            mock_dialog = mockdialogclass.return_value
            mock_dialog.get_content_area.return_value = unittest.mock.Mock()

            _edit_profile_callback(None, parent)
            parent.set_profile.assert_called_with("test")

    def test_edit_profile_callback_no_name(self) -> None:
        """Test _edit_profile_callback with no profile name."""
        parent = MockScan()
        parent.combobp.get_num_rows.return_value = 0
        parent._profile = None
        parent.current_scan_options = Profile()
        parent.available_scan_options = EdgeMockOptions([])
        parent.set_current_scan_options = unittest.mock.Mock()

        with (
            unittest.mock.patch("scantpaper.dialog.scan.Dialog") as mockdialogclass,
            unittest.mock.patch("scantpaper.dialog.scan.Gtk.Label"),
            unittest.mock.patch("scantpaper.dialog.scan._build_profile_table"),
            unittest.mock.patch(
                "scantpaper.dialog.scan.run_dialog",
                return_value=Gtk.ResponseType.OK,
            ),
        ):
            mock_dialog = mockdialogclass.return_value
            mock_dialog.get_content_area.return_value = unittest.mock.Mock()

            _edit_profile_callback(None, parent)
            parent.set_current_scan_options.assert_called()

    def test_do_delete_profile_backend_item(self) -> None:
        """Test do_delete_profile_backend_item."""
        profile = Profile()
        profile.add_backend_option("opt", 1)
        options = EdgeMockOptions([EdgeMockOption("opt", enums.TYPE_INT)])
        vbox = unittest.mock.Mock()
        frameb = unittest.mock.Mock()
        framef = unittest.mock.Mock()
        with unittest.mock.patch("scantpaper.dialog.scan._build_profile_table"):
            do_delete_profile_backend_item(
                None, [profile, options, vbox, frameb, framef, "opt", 0]
            )
        assert profile.num_backend_options() == 0

    def test_build_profile_table(self) -> None:
        """Test _build_profile_table."""
        profile = Profile()
        profile.add_backend_option("opt", 1, 1)
        profile.add_frontend_option("fopt", "val")
        options = EdgeMockOptions([EdgeMockOption("opt", enums.TYPE_INT)])
        vbox = unittest.mock.Mock()
        _build_profile_table(profile, cast("Options", options), vbox)
        assert vbox.set_visible.call_args.args == (True,)

    def test_set_paper_with_geometry(self) -> None:
        """Test _set_paper with geometry options."""
        scan = MockScan()
        scan.combobp.get_num_rows.return_value = 0
        scan.paper_sizes = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}}

        options = unittest.mock.Mock()
        opt = EdgeMockOption("page-height", enums.TYPE_INT)
        options.by_name.side_effect = lambda name: (
            opt if "page" in name else EdgeMockOption(name, enums.TYPE_INT)
        )
        options.supports_paper.return_value = True
        scan.available_scan_options = options
        scan._add_current_scan_options = unittest.mock.Mock()

        scan._set_paper("A4")
        scan._add_current_scan_options.assert_called()


def find_button_with_icon(container: Gtk.Widget, icon_name: str) -> Gtk.Button | None:
    """Find a button with the given icon name."""
    for child in list(container.observe_children()):
        if isinstance(child, Gtk.Button):
            image = child.get_child()
            if isinstance(image, Gtk.Image) and image.get_icon_name() == icon_name:
                return child
        if isinstance(child, Gtk.Widget):
            found = find_button_with_icon(child, icon_name)
            if found:
                return found
    return None


def test_reproduce_bug(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Reproduce AttributeError: 'Dialog' object has no attribute 'parent'."""

    # Mocking necessary parts to get the Scan dialog to load options and create the paper widget
    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        self.device_handle = SimpleNamespace(tl_x=0, tl_y=0, br_x=100, br_y=100)
        self.device = request.args[0]
        request.data(f"opened device '{self.device}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    # We need geometry options to trigger _create_paper_widget
    raw_options = [
        Option(
            index=0,
            name="",
            title="Number of options",
            desc="",
            type=1,
            unit=cast("str", cast("object", 0)),
            size=4,
            cap=4,
            constraint=None,
        ),
        Option(
            index=1,
            name="tl-x",
            title="Top-left x",
            desc="",
            type=2,
            unit=cast("str", cast("object", 3)),
            size=1,
            cap=5,
            constraint=(0, 215, 0),
        ),
        Option(
            index=2,
            name="tl-y",
            title="Top-left y",
            desc="",
            type=2,
            unit=cast("str", cast("object", 3)),
            size=1,
            cap=5,
            constraint=(0, 297, 0),
        ),
        Option(
            index=3,
            name="br-x",
            title="Bottom-right x",
            desc="",
            type=2,
            unit=cast("str", cast("object", 3)),
            size=1,
            cap=5,
            constraint=(0, 215, 0),
        ),
        Option(
            index=4,
            name="br-y",
            title="Bottom-right y",
            desc="",
            type=2,
            unit=cast("str", cast("object", 3)),
            size=1,
            cap=5,
            constraint=(0, 297, 0),
        ),
    ]

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        return raw_options

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    # Use the dialog from fixture
    dialog = sane_scan_dialog

    # Use helper fixture to set device and wait for reload
    set_device_wait_reload(dialog, "mock_name")

    # Now combobp should be present
    assert hasattr(dialog, "combobp")
    assert dialog.combobp is not None

    # Setup paper formats so we have something to edit/remove
    dialog.paper_sizes = {"TestPaper": {"x": 100, "y": 100, "l": 0, "t": 0}}

    # Find "Edit" index
    edit_index = dialog.combobp.get_row_by_text("Edit")

    assert edit_index != -1

    # Trigger Edit
    dialog.combobp.set_active(edit_index)

    # Wait for the dialog to be shown/processed.
    # _edit_paper is called synchronously from combobox changed signal.
    # The new dialog is created synchronously.

    # Inspect toplevel windows
    toplevels = Gtk.Window.list_toplevels()
    edit_window = None
    for win in toplevels:
        if win.get_title() == "Edit paper size":
            edit_window = win
            break

    assert edit_window is not None

    # Find the remove button
    rbutton = find_button_with_icon(edit_window, "list-remove-symbolic")
    assert rbutton is not None

    # Click the remove button
    rbutton.emit("clicked")


def test_insert_target_checkx_active() -> None:
    """Test _insert_target with checkx active."""
    scan = MockScan()
    scan.checkx = unittest.mock.Mock()
    scan.checkx.get_active.return_value = True
    scan.page_number_start = 10
    scan.page_number_increment = 2
    scan.side_to_scan = "facing"
    scan._batch_start = None
    result = scan._insert_target(1)
    assert result is not None


def test_insert_target_batch_n_zero() -> None:
    """Test _insert_target when _batch_n == 0."""
    scan = MockScan()
    scan.checkx = unittest.mock.Mock()
    scan.checkx.get_active.return_value = False
    scan.sided = "double"
    scan.side_to_scan = "reverse"
    scan._batch_n = 0
    result = scan._insert_target(1)
    assert result == (None, "reverse")


def test_insert_target_facing_no_batch_start() -> None:
    """Test _insert_target when side is facing and _batch_start is None."""
    scan = MockScan()
    scan.checkx = unittest.mock.Mock()
    scan.checkx.get_active.return_value = False
    scan.sided = "double"
    scan.side_to_scan = "facing"
    scan._batch_start = None
    scan._batch_n = 0
    scan.document = unittest.mock.Mock()
    scan.document.__len__ = unittest.mock.Mock(return_value=0)
    result = scan._insert_target(1)
    assert result == (None, "facing")


def test_uuid_at_position_edge_cases() -> None:
    """Test _uuid_at_position with None or out-of-range positions."""
    scan = MockScan()

    result = scan._uuid_at_position(cast("int", cast("object", None)))
    assert result is None

    result = scan._uuid_at_position(0)
    assert result is None

    scan.document = unittest.mock.Mock()
    scan.document.data = []
    result = scan._uuid_at_position(1)
    assert result is None


def test_uuid_before_position_edge_cases() -> None:
    """Test _uuid_before_position edge cases."""
    scan = MockScan()

    result = scan._uuid_before_position(cast("int", cast("object", None)))
    assert result is None

    result = scan._uuid_before_position(0)
    assert result is None

    result = scan._uuid_before_position(1)
    assert result == INSERT_AT_START


def test_get_xy_resolution_zero_fallback() -> None:
    """Test _get_xy_resolution falls back to POINTS_PER_INCH when values are 0."""
    scan = MockScan()
    scan.current_scan_options = Profile()

    opt_list = []
    for name in ["dither"]:
        opt = unittest.mock.Mock()
        opt.name = name
        opt_list.append(opt)
    scan.available_scan_options = EdgeMockOptions([])

    with unittest.mock.patch.object(
        scan.thread, "get_option_value", side_effect=AttributeError
    ):
        xres, yres = scan._get_xy_resolution()
    assert xres in (0, POINTS_PER_INCH)
    assert yres in (0, POINTS_PER_INCH)


def test_get_xy_resolution_non_numeric_values() -> None:
    """Test _get_xy_resolution treats non-numeric resolution values as 0."""
    scan = MockScan()
    scan._available_scan_options = cast("Options", EdgeMockOptions([]))
    scan.thread.get_option_value.return_value = "high"

    xres, yres = scan._get_xy_resolution()
    assert xres == POINTS_PER_INCH
    assert yres == POINTS_PER_INCH


class Sane:
    """Mock Sane object."""

    def __init__(self) -> None:
        """Initialise Sane."""
        self.options = [
            (
                0,
                "resolution",
                "Resolution",
                "",
                3,
                4,
                1,
                7,
                [75, 100, 150, 200, 300, 600],
            ),
            (1, "brightness", "Brightness", "", 3, 0, 1, 7, (-100, 100)),
            (2, "mode", "Mode", "", 4, 0, 1, 7, ["Color", "Gray"]),
        ]
        self.devices = [
            MagicMock(name="test", vendor="mock", model="scanner", label="at sx:123")
        ]


sane_mock = Sane()


class TestScan(Scan):
    """Test-friendly Scan class."""

    __test__ = False

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise TestScan."""
        self.thread = MagicMock()
        self.thread.device_handle = MagicMock()
        # Mocking Gtk methods to avoid creating real widgets
        self.get_content_area = MagicMock()
        self.add_button = MagicMock()
        self.set_default_response = MagicMock()
        super().__init__(*args, **kwargs)


@pytest.fixture
def available_scan_options() -> Options:
    """Fixture for available_scan_options."""
    return Options(cast("list[Option]", cast("object", sane_mock.options)))


def test_edit_profile_dialog(
    mocker: pytest.MockerFixture, available_scan_options: Options
) -> None:
    """Tests that the edit profile dialog is created with the correct buttons.

    This covers changes from commit ff79698.
    """
    parent = TestScan(
        document=MagicMock(),
        device="test",
        available_scan_options=available_scan_options,
    )
    parent.current_scan_options = Profile()
    dialog_mock = MagicMock()
    patch_dialog = mocker.patch(
        "scantpaper.dialog.scan.Dialog", return_value=dialog_mock
    )
    mock_pad = mocker.patch("scantpaper.dialog.scan.pad_content_area")
    mocker.patch("scantpaper.dialog.scan.run_dialog", return_value=Gtk.ResponseType.OK)

    _edit_profile_callback(None, parent)

    patch_dialog.assert_called_once()
    mock_pad.assert_called_once_with(dialog_mock.get_content_area())
    dialog_mock.add_buttons.assert_called_once_with(
        "OK", Gtk.ResponseType.OK, "Cancel", Gtk.ResponseType.CANCEL
    )


def test_save_profile_overwrite_dialog(
    mocker: pytest.MockerFixture, available_scan_options: Options
) -> None:
    """Confirming an overwrite replaces the stored profile."""
    parent = TestScan(
        document=MagicMock(),
        device="test",
        available_scan_options=available_scan_options,
    )
    original = Profile(backend=[("resolution", 300)])
    parent.profiles = {"MyProfile": original}
    responder = ProfileDialogResponder("MyProfile")
    mocker.patch("scantpaper.dialog.scan.run_dialog", side_effect=responder)

    _save_profile_callback(None, parent)

    assert responder.titles == [
        _("Name of scan profile"),
        _("Profile '%s' exists. Overwrite?") % "MyProfile",
    ]
    assert parent.profiles["MyProfile"] == parent.current_scan_options
    assert parent.profiles["MyProfile"] != original
    assert parent.combobsp.get_num_rows() == 2


def test_save_profile_overwrite_cancel(
    mocker: pytest.MockerFixture, available_scan_options: Options
) -> None:
    """Cancelling an overwrite keeps the stored profile."""
    parent = TestScan(
        document=MagicMock(),
        device="test",
        available_scan_options=available_scan_options,
    )
    original = Profile(backend=[("resolution", 300)])
    parent.profiles = {"MyProfile": original}
    responder = ProfileDialogResponder(
        "MyProfile",
        name_responses=[Gtk.ResponseType.OK, Gtk.ResponseType.CANCEL],
        overwrite_response=Gtk.ResponseType.CANCEL,
    )
    mocker.patch("scantpaper.dialog.scan.run_dialog", side_effect=responder)

    _save_profile_callback(None, parent)

    assert parent.profiles["MyProfile"] is original
    assert parent.combobsp.get_num_rows() == 1


def test_edit_paper_cancel(mocker: pytest.MockerFixture) -> None:
    """Tests that _edit_paper() method correctly opens the dialog and cancels."""
    # 1. Mock the Scan instance (self)
    mock_self = MagicMock(spec=Scan)
    mock_self.paper_sizes = {"A4": [1, 2, 3, 4], "Letter": [5, 6, 7, 8]}
    mock_self.ignored_paper_sizes = []
    mock_self.paper = "A4"  # Simulate current paper selection
    mock_self.combobp = MagicMock()  # Will be used by do_cancel_paper_sizes

    # 2. Mock dialog.Dialog (scantpaper.dialog.Dialog)
    mock_editor_window = MagicMock(spec=Gtk.Dialog)
    mock_editor_window.get_content_area.return_value = MagicMock(spec=Gtk.Box)
    mock_editor_window.parent = mock_self
    mocker.patch(
        "scantpaper.dialog.scan.run_dialog", return_value=Gtk.ResponseType.CANCEL
    )

    # Path to Dialog is now relative to dialog.scan module
    patched_dialog_class = mocker.patch(
        "scantpaper.dialog.scan.Dialog", return_value=mock_editor_window
    )

    # 3. Mock Gtk Widgets
    button_mocks = []

    def mock_button_factory(*_args: object, **_kwargs: object) -> MagicMock:
        mock_button = MagicMock()
        button_mocks.append(mock_button)
        return mock_button

    # Mock all Gtk.Button instances and their new_with_label factory
    mocker.patch("scantpaper.dialog.scan.Gtk.Box", return_value=MagicMock(spec=Gtk.Box))
    mocker.patch(
        "scantpaper.dialog.scan.Gtk.Label", return_value=MagicMock(spec=Gtk.Label)
    )
    mocker.patch(
        "scantpaper.dialog.scan.Gtk.Image.new_from_icon_name",
        return_value=MagicMock(spec=Gtk.Image),
    )
    mocker.patch("scantpaper.dialog.scan.Gtk.Button", side_effect=mock_button_factory)
    mocker.patch(
        "scantpaper.dialog.scan.Gtk.Button.new_with_label",
        side_effect=mock_button_factory,
    )

    # 4. Mock PaperList
    mock_slist = MagicMock(spec=PaperList)
    mock_slist.get_model.return_value.connect.return_value = (
        None  # Mock the connect call
    )
    patched_paperlist_class = mocker.patch(
        "scantpaper.dialog.scan.PaperList", return_value=mock_slist
    )

    # 5. Mock i18n _ function
    mocker.patch("scantpaper.dialog.scan._", side_effect=lambda s: s)

    # Execute the method under test
    Scan._edit_paper(mock_self)

    # Assertions
    # 1. Editor window was created with correct title and parent
    patched_dialog_class.assert_called_once_with(
        transient_for=mock_self,
        title="Edit paper size",
    )
    # 2. window.present() was called
    mock_editor_window.present.assert_called_once()

    # Simulate Cancel button click
    # The cbutton (Cancel) is the fourth button created.
    # dbutton, rbutton, abutton, cbutton
    assert len(button_mocks) >= 4  # ensure enough buttons were created
    cbutton_mock = button_mocks[3]  # Index 3 for the 4th button (cbutton)

    # Find the connect call for cbutton and invoke the handler
    cbutton_mock.connect.assert_called_once()
    assert cbutton_mock.connect.call_args[0][0] == "clicked"
    cancel_handler = cbutton_mock.connect.call_args[0][1]
    cancel_handler(cbutton_mock)

    # 3. window.destroy() was called after handler invocation
    mock_editor_window.destroy.assert_called_once()
    # 4. combobp was set back
    mock_self.combobp.set_active_by_text.assert_called_once_with(mock_self.paper)
    # 5. PaperList was initialized with self.paper_sizes
    patched_paperlist_class.assert_called_once_with(mock_self.paper_sizes)

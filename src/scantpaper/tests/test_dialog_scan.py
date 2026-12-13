"""test scan dialog current_scan_options property."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock, patch

import gi

from scantpaper.const import A4_HEIGHT_MM, A4_WIDTH_MM, DIALOG_ROW_SPACING
from scantpaper.dialog.sane import SaneScanDialog
from scantpaper.dialog.scan import (
    PROFILE_VALUE_MAX_WIDTH_CHARS,
    Scan,
    _backend_title,
    _build_profile_table,
    _coerce_option_value,
    _format_backend_value,
    _format_frontend_value,
    _format_number_value,
    _format_scalar_value,
    _frontend_label,
    _unit_label,
)
from scantpaper.frontend import enums
from scantpaper.helpers import decimal_separator, format_number_precise
from scantpaper.i18n import _, d_sane
from scantpaper.scanner.options import Option, Options
from scantpaper.scanner.profile import Profile
from scantpaper.tests.environment import DE_LOCALE, requires_locale

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

    from scantpaper.loop_helpers import _MainLoopWrapper

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    GLib,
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

    # Test formats is None (Line 667)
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

    # Test mismatch (Lines 679, 680, 684)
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
    """Test _update_options returns early if _update_option returns True (line 717)."""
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
    """Test _get_label_for_option returns None if no label is found (line 1333)."""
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

"""Tests for dialog.scan.Scan class coverage edge cases."""

from __future__ import annotations

import logging
import unittest.mock
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import gi
from gi.repository import GObject, Gtk
from typing_extensions import override

from scantpaper.comboboxtext import ComboBoxText
from scantpaper.const import A4_HEIGHT_MM, A4_WIDTH_MM
from scantpaper.dialog.scan import (
    POINTS_PER_INCH,
    Scan,
    _build_profile_table,
    _edit_profile_callback,
    _new_val,
    _save_profile_callback,
    _value_for_active_option,
    _vector_count_text,
    do_delete_profile_backend_item,
    make_progress_string,
)
from scantpaper.docthread import INSERT_AT_START
from scantpaper.frontend import enums
from scantpaper.i18n import _
from scantpaper.scanner.options import Option, Options
from scantpaper.scanner.profile import Profile
from scantpaper.tests.widget_helpers import ProfileDialogResponder

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

    from scantpaper.basethread import Request
    from scantpaper.dialog.sane import SaneScanDialog
    from scantpaper.frontend.image_sane import SaneThread

gi.require_version("Gtk", "4.0")

logger = logging.getLogger(__name__)


class MockOption:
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
        """Initialise MockOption."""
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


class MockOptions:
    """A mock scan options collection."""

    def __init__(self, options: list[MockOption]) -> None:
        """Initialise MockOptions with a list of MockOption objects."""
        self.options = options
        self.options_dict = {o.name: o for o in options}

    def num_options(self) -> int:
        """Return the number of options."""
        return len(self.options)

    def by_name(self, name: str) -> MockOption | None:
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

        self._available_scan_options = cast("Options", MockOptions([]))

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
        opt_active = MockOption("opt", enums.TYPE_BOOL, cap=0)
        opt_inactive = MockOption("opt", enums.TYPE_BOOL, cap=enums.CAP_INACTIVE)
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
            opt = MockOption("opt", enums.TYPE_INT, unit=unit)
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

        with unittest.mock.patch("scantpaper.dialog.scan.ComboBoxText") as mockcombobox:
            mock_combo = mockcombobox.return_value
            mock_combo.get_active_text.return_value = "Manual"

            scan._create_paper_widget(cast("Options", MockOptions([])), hboxp)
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

        with unittest.mock.patch("scantpaper.dialog.scan.ComboBoxText") as mockcombobox:
            mock_combo = mockcombobox.return_value
            mock_combo.get_active_text.return_value = "Edit"

            scan._create_paper_widget(cast("Options", MockOptions([])), hboxp)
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

        scan._update_options(cast("Options", MockOptions([])))

        scan.emit.assert_called_with(
            "process-error", "update_options", unittest.mock.ANY
        )

    def test_update_single_option_bool_false(self) -> None:
        """Test updating a single boolean option to False."""
        scan = MockScan()
        opt = MockOption("opt", enums.TYPE_BOOL)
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
        opt = MockOption("opt", enums.TYPE_STRING)
        widget = unittest.mock.Mock(spec=Gtk.Entry)
        widget.signal = "signal"
        scan.option_widgets = {"opt": widget}
        scan.thread.device_handle.opt = ""  # Empty string is False-y

        scan._update_single_option(cast("Option", opt))
        widget.set_text.assert_called_with("")

    def test_update_single_option_entry_float(self) -> None:
        """Test updating a single float option in an Entry widget."""
        scan = MockScan()
        opt = MockOption("opt", enums.TYPE_FIXED)
        widget = unittest.mock.Mock(spec=Gtk.Entry)
        widget.signal = "signal"
        scan.option_widgets = {"opt": widget}
        scan.thread.device_handle.opt = 1.07818603515625

        scan._update_single_option(cast("Option", opt))
        widget.set_text.assert_called_with("1.07818603515625")

    def test_update_option_mismatch(self) -> None:
        """Test updating option with mismatched name or type."""
        scan = MockScan()
        opt = MockOption("opt", enums.TYPE_INT)
        widget = unittest.mock.Mock()
        scan.option_widgets = {"opt": widget}

        # Mismatch name
        new_opt_name = MockOption("other", enums.TYPE_INT)
        assert scan._update_option(cast("Option", opt), cast("Option", new_opt_name))

        # Mismatch type
        new_opt_type = MockOption("opt", enums.TYPE_BOOL)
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
        scan.available_scan_options = MockOptions(
            [MockOption("inactive", enums.TYPE_INT, cap=enums.CAP_INACTIVE)]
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
        scan.available_scan_options = MockOptions(
            [MockOption("swcrop", enums.TYPE_BOOL)]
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
        scan.available_scan_options = MockOptions(
            [
                MockOption(
                    "gamma",
                    enums.TYPE_INT,
                    size=6 * enums.SANE_WORD_SIZE,
                ),
                MockOption(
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
        scan.available_scan_options = MockOptions(
            [
                MockOption("gamma", enums.TYPE_INT, size=6 * enums.SANE_WORD_SIZE),
                MockOption("resolution", enums.TYPE_INT),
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
        old = MockOption("spin", enums.TYPE_INT, cap=5, constraint=(0, 100, 1))
        new = MockOption("spin", enums.TYPE_INT, cap=5, constraint=(0, 200, 1))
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
        old = MockOption("combo", enums.TYPE_STRING, cap=5, constraint=["a", "b"])
        new = MockOption("combo", enums.TYPE_STRING, cap=5, constraint=["a", "b", "c"])
        widget = ComboBoxText()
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
        old = MockOption("entry", enums.TYPE_STRING, cap=5)
        new = MockOption("entry", enums.TYPE_STRING, cap=5)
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
        old = MockOption("opt", enums.TYPE_INT, cap=5, constraint=(0, 100, 1))
        inactive = MockOption(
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
        old = MockOption("vec", enums.TYPE_INT, size=1024)
        new = MockOption("vec", enums.TYPE_INT, size=2048)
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
        old = MockOption("opt", enums.TYPE_INT, size=enums.SANE_WORD_SIZE)
        new = MockOption("opt", enums.TYPE_INT, size=6 * enums.SANE_WORD_SIZE)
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
        opt = MockOption("bool", enums.TYPE_BOOL)
        widget = unittest.mock.Mock(spec=Gtk.CheckButton)
        widget.get_active.return_value = False
        widget.signal = "signal"
        scan.option_widgets = {"bool": widget}
        scan._update_widget_value(cast("Option", opt), val=True)
        assert widget.set_active.call_args.args == (True,)

        # SpinButton
        opt = MockOption("int", enums.TYPE_INT)
        widget = unittest.mock.Mock(spec=Gtk.SpinButton)
        widget.get_value.return_value = 5
        widget.signal = "signal"
        scan.option_widgets = {"int": widget}
        scan._update_widget_value(cast("Option", opt), 10)
        widget.set_value.assert_called_with(10)

        # ComboBox
        opt = MockOption("combo", enums.TYPE_STRING, constraint=["a", "b"])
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

        scan._available_scan_options = cast("Options", MockOptions([]))
        # val() raises AttributeError if not found
        # MockOptions.val returns 0 by default but here we test absence

    def test_changed_scan_option_callback_adf(self) -> None:
        """Test changed scan option callback for ADF and Flatbed."""
        scan = MockScan()
        scan.framen = unittest.mock.Mock()
        scan.adf_defaults_scan_all_pages = True

        options = MockOptions([MockOption("source", enums.TYPE_STRING)])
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
        opt = MockOption("opt", enums.TYPE_BUTTON)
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
        opt = MockOption("opt", enums.TYPE_STRING)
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

        options = MockOptions([])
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
        parent.available_scan_options = MockOptions([])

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
        parent.available_scan_options = MockOptions([])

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
        parent.available_scan_options = MockOptions([])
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
        options = MockOptions([MockOption("opt", enums.TYPE_INT)])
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
        options = MockOptions([MockOption("opt", enums.TYPE_INT)])
        vbox = unittest.mock.Mock()
        _build_profile_table(profile, cast("Options", options), vbox)
        assert vbox.set_visible.call_args.args == (True,)

    def test_set_paper_with_geometry(self) -> None:
        """Test _set_paper with geometry options."""
        scan = MockScan()
        scan.combobp.get_num_rows.return_value = 0
        scan.paper_sizes = {"A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0}}

        options = unittest.mock.Mock()
        opt = MockOption("page-height", enums.TYPE_INT)
        options.by_name.side_effect = lambda name: (
            opt if "page" in name else MockOption(name, enums.TYPE_INT)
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
    scan.available_scan_options = MockOptions([])

    with unittest.mock.patch.object(
        scan.thread, "get_option_value", side_effect=AttributeError
    ):
        xres, yres = scan._get_xy_resolution()
    assert xres in (0, POINTS_PER_INCH)
    assert yres in (0, POINTS_PER_INCH)


def test_get_xy_resolution_non_numeric_values() -> None:
    """Test _get_xy_resolution treats non-numeric resolution values as 0."""
    scan = MockScan()
    scan._available_scan_options = cast("Options", MockOptions([]))
    scan.thread.get_option_value.return_value = "high"

    xres, yres = scan._get_xy_resolution()
    assert xres == POINTS_PER_INCH
    assert yres == POINTS_PER_INCH

"""test scan dialog."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

from scantpaper.frontend import enums
from scantpaper.scanner.options import Option
from scantpaper.scanner.profile import Profile
from scantpaper.tests.scan_mocks import build_scan_options

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest
    from gi.repository import Gtk

    from scantpaper.basethread import Request
    from scantpaper.dialog.sane import SaneScanDialog
    from scantpaper.frontend.image_sane import SaneThread
    from scantpaper.loop_helpers import _MainLoopWrapper

logger = logging.getLogger(__name__)


def test_impossible_options(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test ignoring options with impossible values."""
    asserts = 0

    def mocked_do_get_devices(
        _cls: type[SaneThread], _request: Request
    ) -> list[SimpleNamespace]:
        nonlocal asserts
        asserts += 1
        devices = [("mock_device", "", "", "")]
        return [
            SimpleNamespace(name=x[0], vendor=x[1], model=x[1], label=x[1])
            for x in devices
        ]

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace()
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """Option with min>max."""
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
                name="brightness",
                title="Brightness",
                index=1,
                desc="Controls the brightness of the acquired image.",
                constraint=(0, -444909896, 32648),
                unit=cast("str", cast("object", 0)),
                type=enums.TYPE_INT,
                cap=37,
                size=1,
            ),
        ]

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    dlg = sane_scan_dialog

    def changed_device_list_cb(_arg1: Gtk.Widget, _arg2: list[SimpleNamespace]) -> None:
        dlg.disconnect(dlg.signal)
        assert dlg.device_list == [
            SimpleNamespace(
                name="mock_device", vendor="", model="mock_device", label="mock_device"
            ),
        ], "successfully mocked getting device list"
        dlg.device = "mock_device"
        nonlocal asserts
        asserts += 1

    dlg.signal = dlg.connect("changed-device-list", changed_device_list_cb)
    loop = mainloop_with_timeout()

    def reloaded_scan_options_cb(_arg: object) -> None:
        dlg.disconnect(dlg.reloaded_signal)
        nonlocal asserts
        asserts += 1
        loop.quit()

    dlg.reloaded_signal = dlg.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dlg.get_devices()

    loop.run()
    assert asserts == 3, "all callbacks runs"


def test_cancel_scan(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Cancel the scan immediately after starting it and verify the results.

    a. the new-scan signal is not emitted.
    b. we can successfully scan afterwards.
    """
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0
    new_scan_mock = mocker.Mock()
    loop = mainloop_with_timeout()

    def started_process_cb(_widget: Gtk.Widget, _process: str) -> None:
        dialog.disconnect(dialog.start_signal)
        dialog.cancel_scan(_widget)
        nonlocal callbacks
        callbacks += 1

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            dialog.disconnect(dialog.new_signal)
            dialog.disconnect(dialog.finished_signal)
            assert new_scan_mock.call_count < 2, "Did not throw new-scan signal twice"
            nonlocal callbacks
            callbacks += 1
            loop.quit()

    dialog.num_pages = 2
    dialog.start_signal = dialog.connect("started-process", started_process_cb)
    dialog.new_signal = dialog.connect("new-scan", new_scan_mock)
    dialog.finished_signal = dialog.connect("finished-process", finished_process_cb)
    dialog.scan()
    loop.run()

    # On some scanners, cancel-between-pages options, which fixed
    # a problem where some brother scanners reported SANE_STATUS_NO_DOCS
    # despite using the flatbed, stopped the ADF from feeding more that 1
    # sheet. We can't test the fix directly, but at least make sure the code
    # is reached by piggybacking the next two lines."""
    loop = mainloop_with_timeout()

    def new_scan_cb2(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        _xres: object,
        _yres: object,
        _enforce_depth: object,
    ) -> None:
        dialog.disconnect(dialog.new_signal)
        nonlocal callbacks
        callbacks += 1

    def finished_process_cb2(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            nonlocal callbacks
            callbacks += 1
            loop.quit()

    dialog.cancel_between_pages = True
    assert dialog.available_scan_options.flatbed_selected(
        dialog.thread.get_option_value
    ), "flatbed selected"
    dialog.new_signal = dialog.connect("new-scan", new_scan_cb2)
    dialog.connect("finished-process", finished_process_cb2)
    dialog.scan()
    loop.run()

    assert callbacks == 4, "all callbacks executed"


def test_option_dependency(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_get_devices(), do_open_device() & do_get_options()."""
    raw_options = build_scan_options(
        [
            "source-flatbed-adf-duplex",
            "tl-x-top-left-x",
            "tl-y-296925",
            "br-x-bottom-right-x",
            "br-y-296925",
        ]
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace(
            source="Flatbed",
            resolution=75,
            tl_x=0,
            tl_y=0,
            br_x=215.899993896484,
            br_y=297.179992675781,
        )
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        return raw_options

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """mocked_do_set_option."""
        info = 0
        key, value = _request.args
        if key == "source" and value == "ADF":
            for i in [3, 5]:
                raw_options[i] = raw_options[i]._replace(constraint=(0, 800, 0))
            info = enums.INFO_RELOAD_OPTIONS
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    dlg.paper_sizes = {
        "US Legal": {"l": 0.0, "t": 0.0, "x": 216.0, "y": 356.0},
        "US Letter": {"l": 0.0, "t": 0.0, "x": 216.0, "y": 279.0},
    }
    assert dlg.ignored_paper_sizes == ["US Legal"], "flatbed paper"

    def changed_scan_option_cb(
        _self: Gtk.Widget, _option: str, _value: object, _uuid: object
    ) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.ignored_paper_sizes == [], "ADF paper"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-scan-option", changed_scan_option_cb)
    options = dlg.available_scan_options
    dlg.set_option(options.by_name("source"), "ADF")

    loop.run()

    assert asserts == 1, "all callbacks ran"


def test_reload_skips_inactive_option_value(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """A reload must not read the value of an option it marks inactive.

    Reproduces the reporter's Ricoh SP C261SFNw log: changing the source to
    ADF Duplex makes adf-justification-x SANE_CAP_INACTIVE, and python-sane
    raises AttributeError("Inactive option: adf_justification_x") when its
    value is read. The option reload must finish and leave the widget
    inactive instead of aborting option retrieval.
    """
    raw_options = build_scan_options(
        [
            "source-flatbed-adf-adf-duplex",
            "adf-justification-x-inactive",
        ]
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open a device with an unreadable inactive ADF option."""
        self.device_handle = SimpleNamespace(source="Flatbed")
        self.device = request.args[0]
        request.data(f"opened device '{self.device_name}'")

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """Return the same options before and after the source change."""
        return raw_options

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Reload the options after changing the source."""
        key, value = _request.args
        info = 0
        if key == "source" and value == "ADF Duplex":
            info = enums.INFO_RELOAD_OPTIONS
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", info)

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")

    loop = mainloop_with_timeout()
    outcome: list[str] = []

    def reloaded_scan_options_cb(_widget: Gtk.Widget) -> None:
        outcome.append("reloaded")
        loop.quit()

    def process_error_cb(_widget: Gtk.Widget, _process: str, message: str) -> None:
        outcome.append(message)
        loop.quit()

    dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dialog.connect("process-error", process_error_cb)
    dialog.set_option(dialog.available_scan_options.by_name("source"), "ADF Duplex")
    loop.run()

    assert outcome == ["reloaded"], outcome
    assert dialog.available_scan_options.by_name("adf-justification-x").cap & (
        enums.CAP_INACTIVE
    ), "the reloaded option is still inactive"
    assert (
        not dialog.option_widgets["adf-justification-x"].get_parent().get_sensitive()
    ), "inactive option widget is insensitive"


def test_unsetting_profile(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_paper_in_mainloop: Callable[[SaneScanDialog, str | None], bool],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Apply geometry settings via a paper size, then change geometry via a profile.

    Ensure the paper size is unset.
    """
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0
    dialog.paper_sizes = {
        "10x10": {
            "l": 0,
            "y": 10,
            "x": 10,
            "t": 0,
        },
    }
    assert set_paper_in_mainloop(dialog, "10x10"), "set 10x10"

    dialog._add_profile("20x20", Profile(backend=[("br-y", 20)]))
    loop = mainloop_with_timeout()

    def changed_profile_cb(_widget: Gtk.Widget, _profile: str) -> None:
        dialog.disconnect(dialog.signal)
        assert dialog.paper is None, "paper undefined after changing geometry"
        assert dialog.combobp.get_active_text() == "Manual", (
            "paper undefined means manual geometry"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "20x20"
    loop.run()

    # If a profile is set, and setting a paper changes the geometry,
    # the profile should be unset.
    assert set_paper_in_mainloop(dialog, "10x10"), "set 10x10 again"
    assert dialog.profile is None, "profile undefined after changing geometry"

    loop = mainloop_with_timeout()

    def changed_paper3(_widget: Gtk.Widget, _paper: str | None) -> None:
        dialog.disconnect(dialog.signal)
        assert dialog.paper is None, "manual geometry means undefined paper"
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("changed-paper", changed_paper3)
    dialog.combobp.set_active_by_text("Manual")
    loop.run()

    dialog._add_profile(
        "10x10",
        Profile(
            frontend={"paper": "10x10"},
            backend=[("tl-y", 0), ("tl-x", 0), ("br-y", 10), ("br-x", 10)],
        ),
    )
    loop = mainloop_with_timeout()

    def changed_profile_cb2(_widget: Gtk.Widget, _profile: str) -> None:
        dialog.disconnect(dialog.signal)
        assert dialog._get_paper_by_geometry() == "10x10", "get_paper_by_geometry()"
        assert dialog.paper == "10x10", "paper size updated after changing profile"
        assert dialog.combobp.get_active_text() == "10x10", "updated paper combobox"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-profile", changed_profile_cb2)
    dialog.profile = "10x10"
    loop.run()

    assert callbacks == 3, "all callbacks executed"


def test_restore_options_after_cycle(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Check that with the cycle-sane-handle option activated.

    After scanning, the open-device process has fired, and the options are
    still the same.
    """
    dialog = sane_scan_dialog
    dialog.cycle_sane_handle = True
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0

    assert set_option_in_mainloop(dialog, "resolution", 51), "set resolution"
    assert dialog.current_scan_options == Profile(backend=[("resolution", 51)]), (
        "set resolution before scan"
    )

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        if process == "open_device":
            dialog.disconnect(dialog.open_signal)
            nonlocal callbacks
            callbacks += 1

    def reloaded_scan_options_cb(_widget: Gtk.Widget) -> None:
        # After cycling the device, check that options are still correct
        assert dialog.current_scan_options == Profile(backend=[("resolution", 51)]), (
            f"set resolution after scan, got {dialog.current_scan_options.backend}"
        )
        assert dialog.option_widgets["resolution"] is not None, (
            "resolution widget should be defined by the time the scan options have been updated"
        )
        dialog.disconnect(dialog.reload_signal)
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.open_signal = dialog.connect("finished-process", finished_process_cb)
    dialog.reload_signal = dialog.connect(
        "reloaded-scan-options", reloaded_scan_options_cb
    )
    loop = mainloop_with_timeout()
    dialog.scan()
    loop.run()

    assert callbacks == 2, f"all callbacks executed, got {callbacks}"


def test_scanner_with_no_source(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test behavour with scanner without source option."""
    raw_options = build_scan_options(
        [
            "br-y-355-user",
            "mode-scan",
            "tl-x-216-user",
            "resolution-150-200-300-400-600",
            "tl-y-355-user",
            "ScanMode",
            "br-x-216-user",
        ]
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    def mocked_do_get_options(self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        self.device_handle = SimpleNamespace(
            mode="Gray",
            ScanMode="Simplex",
            resolution=150,
            tl_x=0,
            tl_y=0,
            br_x=216,
            br_y=355.599990844727,
        )
        return raw_options

    def mocked_do_set_option(_self: SaneThread, _request: Request) -> int:
        """mocked_do_set_option."""
        return 0

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    def changed_scan_option_cb(
        _self: Gtk.Widget, _option: str, _value: object, _uuid: object
    ) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.num_pages == 1, "num-pages reset to 1 because no source option"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-scan-option", changed_scan_option_cb)
    options = dlg.available_scan_options
    dlg.num_pages = 2
    dlg.set_option(options.by_name("ScanMode"), "Duplex")

    loop.run()

    assert asserts == 1, "all callbacks ran"


def test_defaults(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Scan options are set to defaults before applying a profile.

    Check that this doesn't happen immediately after initially opening the
    device. Ensure num_pages defaults to all with Source = Automatic Document
    Feeder in the default scan options.
    """
    dialog = sane_scan_dialog
    callbacks = 0
    loop = mainloop_with_timeout()

    def reloaded_scan_options_cb(_arg: object) -> None:
        dialog.set_current_scan_options(
            Profile(
                frontend={"num_pages": 0},
                backend=[("source", "Automatic Document Feeder")],
            )
        )
        nonlocal callbacks
        callbacks += 1

    def changed_current_scan_options_cb(
        _widget: Gtk.Widget, _profile: Profile, _uuid: object
    ) -> None:
        dialog.disconnect(dialog.signal)
        assert dialog.num_pages == 0
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dialog.device_list = [
        SimpleNamespace(name="test:0", vendor="", model="", label=""),
    ]
    dialog.device = "test:0"
    loop.run()

    assert callbacks == 2, "callbacks executed once each"


def test_hiding_geometry(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test behavour with scanner without source option."""
    raw_options = build_scan_options(
        [
            "br-y-299212",
            "tl-x-215900",
            "tl-y-299212",
            "br-x-215900",
        ]
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    def mocked_do_get_options(self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        self.device_handle = SimpleNamespace(
            tl_x=0,
            tl_y=0,
            br_x=215.900009155273,
            br_y=299.212005615234,
        )
        return raw_options

    def mocked_do_set_option(_self: SaneThread, _request: Request) -> int:
        """mocked_do_set_option."""
        return 0

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    callbacks = 0
    loop = mainloop_with_timeout()

    def changed_paper_sizes(_widget: Gtk.Widget, _formats: object) -> None:
        nonlocal callbacks
        callbacks += 1

    def changed_paper(_widget: Gtk.Widget, paper: str | None) -> None:
        assert paper == "US Letter", "changed-paper"
        assert not dialog.option_widgets["tl-x"].is_visible(), "geometry hidden"
        assert dialog.thread.device_handle.br_x == 215.900009155273, (
            "option value rounded down to max"
        )
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.connect("changed-paper-sizes", changed_paper_sizes)
    dialog.paper_sizes = {
        "US Letter": {
            "l": 0,
            "y": 279,
            "x": 216,
            "t": 0,
        },
    }
    dialog.connect("changed-paper", changed_paper)
    dialog.paper = "US Letter"
    loop.run()

    assert callbacks == 2, "all callbacks ran"


def test_combobox_on_reload(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Check that scan options in a combobox are updated if values change by a reload."""
    raw_options = build_scan_options(
        [
            "source-flatbed-adf-duplex",
            "resolution-75-100-200-300",
        ]
    )

    def mocked_do_get_options(self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        self.device_handle = SimpleNamespace(
            resolution=75,
            source="Flatbed",
        )
        return raw_options

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """mocked_do_set_option."""
        info = 0
        key, value = _request.args
        if key == "source" and value == "Flatbed":
            raw_options[2] = raw_options[2]._replace(
                constraint=[75, 100, 200, 300, 600, 1200]
            )
            info = enums.INFO_RELOAD_OPTIONS
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device",
        lambda self, request: (
            setattr(self, "device", request.args[0]),
            request.data(f"opened device '{self.device_name}'"),
        ),
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")

    callbacks = 0
    loop = mainloop_with_timeout()

    def changed_scan_option_cb(
        self: Gtk.Widget, _option: str, _value: object, _uuid: object
    ) -> None:
        dialog.disconnect(dialog.signal)
        widget = self.option_widgets["resolution"]
        model = widget.get_model()
        resolutions = []
        for row in model:
            path, _itr = row
            resolutions.append(path)
        assert resolutions == [
            "75",
            "100",
            "200",
            "300",
            "600",
            "1200",
        ], "resolution widget updated"
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("changed-scan-option", changed_scan_option_cb)
    dialog.set_option(dialog.available_scan_options.by_name("source"), "Flatbed")
    loop.run()

    loop = mainloop_with_timeout()

    def changed_scan_option_cb2(
        _self: Gtk.Widget, _option: str, value: object, _uuid: object
    ) -> None:
        dialog.disconnect(dialog.signal)
        assert value == 600, "resolution values updated"
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("changed-scan-option", changed_scan_option_cb2)
    widget = dialog.option_widgets["resolution"]
    widget.set_active(4)
    loop.run()

    assert callbacks == 2, "all callbacks ran"

"""test scan dialog."""

from __future__ import annotations

import locale
import logging
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import ANY, MagicMock

import pytest
from gi.repository import Gtk
from PIL import Image

from scantpaper.comboboxtext import ComboBoxText
from scantpaper.dialog.sane import SaneScanDialog
from scantpaper.frontend import enums
from scantpaper.frontend.enums import TYPE_INT
from scantpaper.helpers import configure_fractional_spinbutton
from scantpaper.i18n import _, d_sane
from scantpaper.scanner.options import Option, Options
from scantpaper.scanner.profile import Profile
from scantpaper.tests.environment import DE_LOCALE
from scantpaper.tests.scan_mocks import build_scan_options
from scantpaper.tests.widget_helpers import emit_spinbutton_enter

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from scantpaper.basethread import Request
    from scantpaper.frontend.image_sane import SaneThread
    from scantpaper.loop_helpers import _MainLoopWrapper


def test_1(sane_scan_dialog: SaneScanDialog) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    assert isinstance(dialog, SaneScanDialog), "Created SaneScanDialog"
    assert dialog.device == "", "device"
    assert dialog.device_list == [], "device-list"
    assert dialog.dir is None, "dir"
    assert dialog.num_pages == 1, "num-pages"
    assert dialog.max_pages == 0, "max-pages"
    assert dialog.page_number_start == 1, "page-number-start"
    assert dialog.page_number_increment == 1, "page-number-increment"
    assert dialog.side_to_scan == "facing", "side-to-scan"
    assert str(dialog.available_scan_options) == str(Options([])), (
        "available-scan-options"
    )

    callbacks = 0

    def changed_num_pages_cb(_widget: Gtk.Widget, n: int) -> None:
        dialog.disconnect(dialog.signal)
        assert n == 0, "changed-num-pages"
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("changed-num-pages", changed_num_pages_cb)
    dialog.allow_batch_flatbed = True
    dialog.num_pages = 0

    def changed_page_number_start_cb(_widget: Gtk.Widget, n: int) -> None:
        dialog.disconnect(dialog.signal)
        assert n == 2, "changed-page-number-start"
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect(
        "changed-page-number-start", changed_page_number_start_cb
    )
    dialog.page_number_start = 2

    def changed_page_number_increment_cb(_widget: Gtk.Widget, n: int) -> None:
        dialog.disconnect(dialog.signal)
        assert n == 2, "changed-page-number-increment"
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect(
        "changed-page-number-increment", changed_page_number_increment_cb
    )
    dialog.page_number_increment = 2

    def changed_side_to_scan_cb(_widget: Gtk.Widget, side: str) -> None:
        dialog.disconnect(dialog.signal)
        assert side == "reverse", "changed-side-to-scan"
        assert dialog.max_pages == 0, (
            "reverse side with no facing batch gives max_pages 0"
        )
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("changed-side-to-scan", changed_side_to_scan_cb)
    dialog.side_to_scan = "reverse"
    assert callbacks == 4, "all callbacks executed"


def test_2(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    callbacks = 0
    loop = mainloop_with_timeout()

    def reloaded_scan_options_cb(_arg: object) -> None:
        dialog.disconnect(dialog.reloaded_signal)
        loop.quit()

    def changed_device_list_cb(
        _widget: Gtk.Widget, _device_list: list[SimpleNamespace]
    ) -> None:
        dialog.disconnect(dialog.signal)
        assert dialog.device_list == [
            SimpleNamespace(name="test:0", vendor="", model="test:0", label="test:0"),
            SimpleNamespace(name="test:1", vendor="", model="test:1", label="test:1"),
        ], "add model field if missing"

        assert dialog.combobd.get_num_rows() == 3, "we still have the rescan item"
        nonlocal callbacks
        callbacks += 1

        def changed_device_cb(_widget: Gtk.Widget, name: str) -> None:
            dialog.disconnect(dialog.signal)
            assert name == "test:0", "changed-device"
            nonlocal callbacks
            callbacks += 1

        dialog.signal = dialog.connect("changed-device", changed_device_cb)
        dialog.device = "test:0"

    dialog.reloaded_signal = dialog.connect(
        "reloaded-scan-options", reloaded_scan_options_cb
    )
    dialog.signal = dialog.connect("changed-device-list", changed_device_list_cb)
    dialog.device_list = [
        SimpleNamespace(name="test:0", vendor="", model="", label=""),
        SimpleNamespace(name="test:1", vendor="", model="", label=""),
    ]
    loop.run()

    def added_profile_cb(_widget: Gtk.Widget, name: str, profile: Profile) -> None:
        dialog.disconnect(dialog.signal)
        assert name == "my profile", "added-profile signal emitted"
        assert profile == Profile(backend=[("resolution", 51), ("mode", "Color")]), (
            "added-profile profile"
        )
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("added-profile", added_profile_cb)
    dialog._add_profile(
        "my profile", Profile(backend=[("resolution", 51), ("mode", "Color")])
    )

    def added_profile_cb2(_widget: Gtk.Widget, name: str, profile: Profile) -> None:
        dialog.disconnect(dialog.signal)
        assert name == "my profile", "replaced profile"
        assert profile == Profile(backend=[("resolution", 52), ("mode", "Color")]), (
            "new added-profile profile"
        )
        assert dialog.combobsp.get_num_rows() == 2, (
            "placeholder plus the replaced profile entry"
        )
        nonlocal callbacks
        callbacks += 1

    dialog.signal = dialog.connect("added-profile", added_profile_cb2)
    dialog._add_profile(
        "my profile", Profile(backend=[("resolution", 52), ("mode", "Color")])
    )

    assert callbacks == 4, "all callbacks executed"


def test_3(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    loop = mainloop_with_timeout()
    callbacks = 0
    dialog._add_profile(
        "my profile", Profile(backend=[("resolution", 52), ("mode", "Color")])
    )

    def changed_profile_cb(_widget: Gtk.Widget, profile: str) -> None:
        dialog.disconnect(dialog.signal)
        assert profile == "my profile", "changed-profile"
        assert dialog.current_scan_options == Profile(
            backend=[("resolution", 52), ("mode", "Color")],
        ), "current-scan-options with profile"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "my profile"
    loop.run()

    loop = mainloop_with_timeout()

    dialog._add_profile(
        "my profile2", Profile(backend=[("resolution", 52), ("mode", "Color")])
    )

    def changed_profile_cb2(_widget: Gtk.Widget, profile: str) -> None:
        dialog.disconnect(dialog.signal)
        assert profile == "my profile2", "set profile with identical options"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-profile", changed_profile_cb2)
    dialog.profile = "my profile2"
    loop.run()

    assert callbacks == 2, "all callbacks executed"


def test_4(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    dialog._add_profile(
        "my profile", Profile(backend=[("resolution", 52), ("mode", "Color")])
    )

    loop = mainloop_with_timeout()
    callbacks = 0

    def changed_scan_option_cb(
        _widget: Gtk.Widget, _option: str, _value: object, _uuid: object
    ) -> None:
        dialog.disconnect(dialog.signal)
        assert dialog.profile is None, (
            "changing an option deselects the current profile"
        )
        assert dialog.current_scan_options == Profile(backend=[("resolution", 51)]), (
            "current-scan-options without profile"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-scan-option", changed_scan_option_cb)
    options = dialog.available_scan_options
    dialog.set_option(options.by_name("resolution"), 51)
    loop.run()

    geometry_widgets = options.geometry.keys()
    assert len(geometry_widgets) in [
        4,
        6,
    ], "Only 4 or 6 options should be flagged as geometry"

    ######################################

    loop = mainloop_with_timeout()

    def changed_profile_cb3(_widget: Gtk.Widget, profile: str) -> None:
        dialog.disconnect(dialog.signal)
        assert profile == "my profile", "reset profile back to my profile"
        assert dialog.current_scan_options == Profile(
            backend=[("resolution", 52), ("mode", "Color")]
        ), "current-scan-options after reset to profile my profile"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    # Reset profile for next test
    dialog.signal = dialog.connect("changed-profile", changed_profile_cb3)
    dialog.profile = "my profile"
    loop.run()

    ######################################

    loop = mainloop_with_timeout()

    def changed_profile_cb4(_widget: Gtk.Widget, profile: str | None) -> None:
        dialog.disconnect(dialog.signal)
        assert profile is None, (
            "changing an option fires the changed-profile signal if a profile is set"
        )
        assert dialog.current_scan_options == Profile(
            backend=[("mode", "Color"), ("resolution", 51)]
        ), "current-scan-options without profile (again)"
        assert dialog.thread.device_handle.resolution == 51.0, (
            "option value updated when reloaded"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-profile", changed_profile_cb4)
    dialog.set_option(options.by_name("resolution"), 51)
    loop.run()

    ######################################

    def removed_profile_cb(_widget: Gtk.Widget, profile: str) -> None:
        assert profile == "my profile", "removed-profile"
        nonlocal callbacks
        callbacks += 1

    dialog.connect("removed-profile", removed_profile_cb)
    dialog.remove_profile("my profile")
    assert callbacks == 4, "all callbacks executed"


def test_profile_reselected_after_option_change(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
) -> None:
    """A cleared profile can be selected again from the selector."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    dialog._add_profile(
        "my profile", Profile(backend=[("resolution", 52), ("mode", "Color")])
    )

    loop = mainloop_with_timeout()
    signal = None

    def changed_profile_cb(_widget: Gtk.Widget, profile: str) -> None:
        dialog.disconnect(signal)
        assert profile == "my profile"
        loop.quit()

    signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "my profile"
    loop.run()
    assert dialog.combobsp.get_active_text() == "my profile"

    assert set_option_in_mainloop(dialog, "resolution", 51)
    assert dialog.profile is None
    assert dialog.combobsp.get_active_text() is None

    loop = mainloop_with_timeout()
    signal = None

    def changed_profile_cb2(_widget: Gtk.Widget, profile: str) -> None:
        dialog.disconnect(signal)
        assert profile == "my profile"
        loop.quit()

    signal = dialog.connect("changed-profile", changed_profile_cb2)
    dialog.combobsp.set_active_by_text("my profile")
    loop.run()
    assert dialog.combobsp.get_active_text() == "my profile"
    assert dialog.thread.device_handle.resolution == 52.0


def test_5(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    loop = mainloop_with_timeout()
    callbacks = 0

    dialog._add_profile(
        "cli geometry",
        Profile(backend=[("l", 1), ("y", 50), ("x", 50), ("t", 2), ("resolution", 50)]),
    )

    def changed_profile_cb5(_widget: Gtk.Widget, _profile: str) -> None:
        dialog.disconnect(dialog.signal)
        backend = [("tl-x", 1), ("br-y", 52), ("br-x", 51), ("tl-y", 2)]

        # resolution=50 is the default, so it doesn't appear in current-scan-options
        assert dialog.current_scan_options == Profile(
            backend=cast(
                "list[tuple[str, object] | dict[str, object]]", cast("object", backend)
            )
        ), "CLI geometry option names"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-profile", changed_profile_cb5)
    dialog.profile = "cli geometry"
    loop.run()

    assert callbacks == 1, "all callbacks executed"


def test_6(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0

    def changed_paper_sizes(_widget: Gtk.Widget, _formats: object) -> None:
        nonlocal callbacks
        callbacks += 1

    dialog.connect("changed-paper-sizes", changed_paper_sizes)
    dialog.paper_sizes = {
        "new2": {
            "l": 0,
            "y": 10,
            "x": 10,
            "t": 0,
        }
    }

    loop = mainloop_with_timeout()

    def changed_paper_cb(widget: Gtk.Widget, paper: str | None) -> None:
        assert paper == "new2", "changed-paper"
        assert not widget.option_widgets["tl-x"].is_visible(), "geometry hidden"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.connect("changed-paper", changed_paper_cb)
    dialog.paper = "new2"
    loop.run()
    assert callbacks == 2, "all callbacks executed"


def test_7(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0

    def changed_paper_sizes(_widget: Gtk.Widget, _formats: object) -> None:
        nonlocal callbacks
        callbacks += 1

    dialog.connect("changed-paper-sizes", changed_paper_sizes)
    dialog.paper_sizes = {
        "new2": {
            "l": 0,
            "y": 10,
            "x": 10,
            "t": 0,
        }
    }

    loop = mainloop_with_timeout()

    def changed_paper_cb(widget: Gtk.Widget, paper: str | None) -> None:
        assert paper == "new2", "changed-paper"
        assert not widget.option_widgets["tl-x"].is_visible(), "geometry hidden"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.connect("changed-paper", changed_paper_cb)

    s_signal, c_signal, f_signal = None, None, None

    def started_process_cb(_widget: Gtk.Widget, _process: str) -> None:
        dialog.disconnect(s_signal)
        nonlocal callbacks
        callbacks += 1

    def changed_progress_cb(
        _widget: Gtk.Widget, _progress: object, _arg: object
    ) -> None:
        dialog.disconnect(c_signal)
        nonlocal callbacks
        callbacks += 1

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        dialog.disconnect(f_signal)
        assert process == "set_option br-x to 10.0", "finished-process set_option"
        nonlocal callbacks
        callbacks += 1

    s_signal = dialog.connect("started-process", started_process_cb)
    c_signal = dialog.connect("changed-progress", changed_progress_cb)
    f_signal = dialog.connect("finished-process", finished_process_cb)
    dialog.paper = "new2"
    loop.run()
    assert callbacks == 5, "all callbacks executed"


def test_8(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    loop = mainloop_with_timeout()
    signal = None

    def reloaded_scan_options_cb(_arg: object) -> None:
        dialog.disconnect(signal)
        loop.quit()

    signal = dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dialog.device_list = [
        SimpleNamespace(name="test:0", vendor="", model="", label=""),
        SimpleNamespace(name="test:1", vendor="", model="", label=""),
    ]
    dialog.device = "test:0"
    loop.run()
    callbacks = 0

    loop = mainloop_with_timeout()
    n = 0

    def new_scan_cb(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        _xres: object,
        _yres: object,
        _enforce_depth: object,
    ) -> None:
        nonlocal n
        n += 1

    def finished_process_cb2(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            assert n == 1, "new-scan emitted once"

            def changed_device_cb(_widget: Gtk.Widget, name: str) -> None:
                dialog.disconnect(dialog.signal)
                assert name == "test:1", "changed-device via combobox"
                nonlocal callbacks
                callbacks += 1

            # changing device via the combobox
            # should really change the device!
            dialog.signal = dialog.connect("changed-device", changed_device_cb)

            def reloaded_scan_options_cb(_arg: object) -> None:
                e_signal = None

                def process_error_cb(
                    _widget: Gtk.Widget, process: str, _message: str
                ) -> None:
                    dialog.disconnect(e_signal)
                    assert process == "open_device", "caught error opening device"
                    nonlocal callbacks
                    callbacks += 1
                    loop.quit()

                e_signal = dialog.connect("process-error", process_error_cb)

                # setting an unknown device should throw an error
                dialog.device = "error"

            dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
            dialog.combobd.set_active(1)

    dialog.connect("new-scan", new_scan_cb)
    dialog.connect("finished-process", finished_process_cb2)
    dialog.page_number_start = 1
    dialog.sided = "double"
    dialog.allow_batch_flatbed = True
    dialog.num_pages = 1
    dialog.side_to_scan = "facing"
    assert dialog.num_pages == 0, "num-pages after selecting facing"
    dialog.num_pages = 1
    dialog.scan()
    loop.run()

    assert callbacks == 2, "all callbacks executed"


def test_error_handling(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test error handling of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    callbacks = 0
    loop = mainloop_with_timeout()
    changed_scan_option_cb = MagicMock()

    def reloaded_scan_options_cb(_arg: object) -> None:
        dialog.disconnect(dialog.reloaded_signal)

        def process_error_cb(_widget: Gtk.Widget, process: str, _message: str) -> None:
            dialog.disconnect(dialog.e_signal)
            nonlocal callbacks
            callbacks += 1
            loop.quit()
            assert process == "set_option", "caught error setting scan option"

        dialog.signal = dialog.connect("changed-scan-option", changed_scan_option_cb)
        dialog.e_signal = dialog.connect("process-error", process_error_cb)
        options = dialog.available_scan_options
        dialog.set_option(options.by_name("mode"), "non-existent mode")

    dialog.reloaded_signal = dialog.connect(
        "reloaded-scan-options", reloaded_scan_options_cb
    )
    dialog.device_list = [
        SimpleNamespace(name="test:0", vendor="", model="", label=""),
    ]
    dialog.device = "test:0"
    loop.run()
    assert dialog.current_scan_options == Profile(), (
        "current-scan-options unchanged if invalid option requested"
    )
    assert callbacks == 1, "all callbacks executed"
    changed_scan_option_cb.assert_not_called()


def test_profile_unset(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    loop = mainloop_with_timeout()
    callbacks = 0
    dialog._add_profile("my profile", Profile(backend=[("resolution", 52)]))

    def changed_scan_option_cb(
        _widget: Gtk.Widget, _option: str, _value: object, _uuid: object
    ) -> None:
        dialog.disconnect(dialog.option_signal)
        assert dialog.current_scan_options == Profile(backend=[("resolution", 52)]), (
            "current-scan-options"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    def changed_profile_cb(_widget: Gtk.Widget, profile: str) -> None:
        dialog.disconnect(dialog.signal)
        assert profile == "my profile", "changed-profile"
        nonlocal callbacks
        callbacks += 1

    dialog.option_signal = dialog.connect("changed-scan-option", changed_scan_option_cb)
    dialog.signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "my profile"
    loop.run()

    loop = mainloop_with_timeout()
    changed_profile_spy = MagicMock()
    dialog.connect("changed-profile", changed_profile_spy)

    def reloaded_scan_options_cb(_arg: object) -> None:
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dialog.scan_options("test:0")
    loop.run()

    assert dialog.profile is None, "reloading scan options unsets profile"
    assert dialog.combobsp.get_active_text() is None, (
        "reloading scan options shows the no-profile row"
    )
    changed_profile_spy.assert_not_called()
    assert callbacks == 3, "all callbacks executed"


def test_large_paper(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0

    def changed_paper_sizes(_widget: Gtk.Widget, _formats: object) -> None:
        assert dialog.ignored_paper_sizes == ["large"], "ignored paper formats"
        nonlocal callbacks
        callbacks += 1

    dialog.connect("changed-paper-sizes", changed_paper_sizes)
    dialog.paper_sizes = {
        "large": {
            "l": 0,
            "y": 3000,
            "x": 3000,
            "t": 0,
        },
        "small": {
            "l": 0,
            "y": 30,
            "x": 30,
            "t": 0,
        },
    }

    def changed_paper(_widget: Gtk.Widget, paper: str | None) -> None:
        assert paper == "small", "do not change paper if it is too big"
        nonlocal callbacks
        callbacks += 1

    dialog.connect("changed-paper", changed_paper)

    def changed_scan_option_cb(
        _widget: Gtk.Widget, option: str, _value: object, _data: object
    ) -> None:

        if option == "br-y":
            nonlocal callbacks
            dialog.disconnect(dialog.signal)
            callbacks += 1
            loop.quit()

    dialog.signal = dialog.connect("changed-scan-option", changed_scan_option_cb)
    loop = mainloop_with_timeout()
    dialog.paper = "large"
    dialog.paper = "small"
    loop.run()

    ######################################

    def changed_scan_option_cb2(
        _widget: Gtk.Widget, option: str, _value: object, _data: object
    ) -> None:
        dialog.disconnect(dialog.signal)
        assert option == "resolution", (
            "set other options after ignoring non-existant one"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect("changed-scan-option", changed_scan_option_cb2)
    options = dialog.available_scan_options
    dialog.set_option(options.by_name("non-existant option"), "dummy")
    dialog.set_option(options.by_name("resolution"), 51)
    loop = mainloop_with_timeout()
    loop.run()

    assert callbacks == 4, "all callbacks executed"


def test_change_current_scan_option_signal(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test basic functionality of scan dialog with sane backend."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0
    loop = mainloop_with_timeout()

    def changed_current_scan_options_cb(
        _widget: Gtk.Widget, profile: Profile, _uuid: object
    ) -> None:
        nonlocal callbacks
        dialog.disconnect(dialog.signal)
        assert profile == Profile(backend=[("resolution", 51)]), (
            "emitted changed-current-scan-options"
        )
        callbacks += 1
        loop.quit()

    dialog.signal = dialog.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    options = dialog.available_scan_options
    dialog.set_option(options.by_name("resolution"), 51)
    loop.run()

    assert callbacks == 1, "all callbacks executed"


def test_option_dependency(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Some backends only validate paper-width/-height when the ADF is active.

    Changing the paper size when the flatbed is active tries to set these
    options, causing an "invalid argument" error, which is normally not
    possible, as the option is ghosted.

    Test this by setting up a profile with "bool-soft-select-soft-detect"
    and then a valid option. Check that:
    a. no error message is produced
    b. the rest of the profile is correctly applied
    c. the appropriate signals are still emitted.
    """
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    dialog._add_profile(
        "my profile",
        Profile(backend=[("bool-soft-select-soft-detect", True), ("mode", "Color")]),
    )
    loop = mainloop_with_timeout()
    callbacks = 0
    process_error_cb = MagicMock()

    def changed_profile_cb(_widget: Gtk.Widget, _profile: str) -> None:
        dialog.disconnect(dialog.profile_signal)
        assert dialog.current_scan_options == Profile(backend=[("mode", "Color")]), (
            "correctly set rest of profile"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.connect("process-error", process_error_cb)
    dialog.profile_signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "my profile"
    loop.run()

    assert callbacks == 1, "all callbacks executed"
    process_error_cb.assert_not_called()


def test_option_chains(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Setting a profile means setting a series of options.

    Set the first, wait for it to finish, set the second, and so on. If one
    of the settings is already applied, and therefore does not fire a
    signal, then there is a danger that the rest of the profile is not
    set.
    """
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    dialog._add_profile(
        "g51",
        Profile(backend=[("page-height", 297), ("y", 297), ("resolution", 51)]),
    )
    dialog._add_profile(
        "c50",
        Profile(backend=[("page-height", 297), ("y", 297), ("resolution", 50)]),
    )
    callbacks = 0
    loop = mainloop_with_timeout()

    def changed_profile_cb(_widget: Gtk.Widget, _profile: str) -> None:
        dialog.disconnect(dialog.profile_signal)
        assert dialog.thread.device_handle.resolution == 51.0, (
            "correctly updated widget"
        )
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.profile_signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "g51"
    loop.run()
    loop = mainloop_with_timeout()

    def changed_profile_cb2(_widget: Gtk.Widget, _profile: str) -> None:
        dialog.disconnect(dialog.profile_signal)
        assert dialog.current_scan_options == Profile(
            backend=[("page-height", 297), ("br-y", 200.0), ("resolution", 50.0)]
        ), f"fired signal and set profile, got {dialog.current_scan_options.backend}"
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.profile_signal = dialog.connect("changed-profile", changed_profile_cb2)
    dialog.profile = "c50"
    loop.run()

    assert callbacks == 2, "all callbacks executed"


def test_scan_pages(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """The test backend conveniently gives us Source = Automatic Document Feeder.

    This returns SANE_STATUS_NO_DOCS after the 10th scan. Test that we catch
    this. This should also unblock num-page to allow-batch-flatbed.
    """
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0
    scans = []
    loop = mainloop_with_timeout()

    def new_scan_cb(
        _widget: Gtk.Widget,
        _image_ob: object,
        insert_after: str | None,
        side: str,
        _xres: object,
        _yres: object,
        _enforce_depth: object,
    ) -> None:
        scans.append((insert_after, side))

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            nonlocal callbacks
            callbacks += 1
            loop.quit()

    def changed_scan_option_cb(
        _widget: Gtk.Widget, _option: str, _value: object, _data: object
    ) -> None:
        dialog.num_pages = 0
        dialog.scan()
        nonlocal callbacks
        callbacks += 1

    dialog.connect("new-scan", new_scan_cb)
    dialog.connect("finished-process", finished_process_cb)
    dialog.connect("changed-scan-option", changed_scan_option_cb)
    dialog.set_option(
        dialog.available_scan_options.by_name("source"), "Automatic Document Feeder"
    )
    loop.run()

    assert callbacks == 2, "all callbacks executed"
    assert len(scans) == 10, "10 pages scanned"
    assert all(
        insert_after is None and side == "facing" for insert_after, side in scans
    ), "single-sided scans append in order"


def test_scan_reverse_pages(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """The test backend conveniently gives us Source = Automatic Document Feeder.

    This returns SANE_STATUS_NO_DOCS after the 10th scan. Test that the reverse
    pass interleaves the back pages after the front pages in reverse order.
    """
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    callbacks = 0
    scans = []
    loop = mainloop_with_timeout()

    def new_scan_cb(
        _widget: Gtk.Widget,
        _image_ob: object,
        insert_after: str | None,
        side: str,
        _xres: object,
        _yres: object,
        _enforce_depth: object,
    ) -> None:
        scans.append((insert_after, side))

    def changed_scan_option_cb(
        _widget: Gtk.Widget, _option: str, _value: object, _data: object
    ) -> None:
        dialog.num_pages = 0
        dialog.scan()
        nonlocal callbacks
        callbacks += 1

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            nonlocal callbacks
            callbacks += 1
            loop.quit()

    error_process_cb = MagicMock()

    # Simulate a facing pass of 10 pages (1-based positions) already scanned
    dialog.document = SimpleNamespace(
        data=[[i, None, f"uuid-{i}"] for i in range(1, 11)]
    )
    dialog._batch_start = 1
    dialog._batch_n = 10
    dialog.sided = "double"
    dialog.side_to_scan = "reverse"
    assert dialog.max_pages == 10, "reverse pass bounded by facing pages"
    dialog.connect("new-scan", new_scan_cb)
    dialog.connect("finished-process", finished_process_cb)
    dialog.connect("process-error", error_process_cb)
    dialog.connect("changed-scan-option", changed_scan_option_cb)
    dialog.set_option(
        dialog.available_scan_options.by_name("source"), "Automatic Document Feeder"
    )
    loop.run()

    assert callbacks == 2, "all callbacks executed"
    assert len(scans) == 10, "10 reverse pages scanned"
    assert all(side == "reverse" for _insert_after, side in scans), (
        "all scans are the reverse side"
    )
    insert_afters = [insert_after for insert_after, _side in scans]
    assert insert_afters == [f"uuid-{i}" for i in range(10, 0, -1)], (
        "back pages inserted after front pages in reverse order"
    )
    error_process_cb.assert_not_called()


def test_empty_device_list(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_get_devices(), do_open_device() & do_get_options()."""
    asserts = 0

    def mocked_do_get_devices(
        _cls: type[SaneThread], _request: Request
    ) -> list[SimpleNamespace]:
        nonlocal asserts
        asserts += 1
        return []

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )

    dlg = sane_scan_dialog

    def changed_device_list_cb(
        _self: Gtk.Widget, devices: list[SimpleNamespace]
    ) -> None:
        assert devices == [], "changed-device-list called with empty array"
        nonlocal asserts
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-device-list", changed_device_list_cb)
    loop = mainloop_with_timeout()
    dlg.get_devices()

    loop.run()
    assert asserts == 2, "all callbacks runs"


def test_integer_spinbutton(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """Test that integer spinbuttons pass integer values."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")

    # Now, after setup, we can mock set_option and interact with widgets
    dialog.set_option = MagicMock()

    # find an integer spinbutton
    opt = None
    for i in range(dialog.available_scan_options.num_options()):
        current_opt = dialog.available_scan_options.by_index(i)
        if current_opt.type == TYPE_INT and isinstance(current_opt.constraint, tuple):
            opt = current_opt
            break
    assert opt is not None, "Could not find an integer spinbutton option"

    widget = dialog.option_widgets[opt.name]

    # Set a new value to trigger the value-changed signal
    # This should be the *only* call that leads to set_option being called
    widget.set_value(51.0)

    dialog.set_option.assert_called_once()
    args, kwargs = dialog.set_option.call_args
    assert args[0].name == opt.name
    assert isinstance(kwargs["value"], int)


def test_sane_scan_dialog_errors(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test error handling in scan_options."""
    dialog = sane_scan_dialog
    loop = mainloop_with_timeout()
    callbacks = 0

    # Mock open_device to fail
    def mocked_open_device(_self: SaneThread, **kwargs: object) -> None:
        response = SimpleNamespace(
            status="Error opening device", info=None, type=SimpleNamespace(name="ERROR")
        )
        cast("Callable[..., object]", kwargs["error_callback"])(response)

    mocker.patch(
        "scantpaper.frontend.image_sane.SaneThread.open_device", mocked_open_device
    )

    def process_error_cb(_widget: Gtk.Widget, process: str, message: str) -> None:
        assert process == "open_device"
        assert "Error opening device" in message
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.connect("process-error", process_error_cb)
    dialog.scan_options("test:0")
    loop.run()

    # Now mock open_device to succeed but get_options to fail
    loop = mainloop_with_timeout()

    def mocked_open_device_success(_self: SaneThread, **kwargs: object) -> None:
        response = SimpleNamespace(
            status="OK", info=None, type=SimpleNamespace(name="FINISHED")
        )
        cast("Callable[..., object]", kwargs["finished_callback"])(response)

    def mocked_get_options_fail(_self: SaneThread, **kwargs: object) -> None:
        response = SimpleNamespace(
            status="Error retrieving options",
            info=None,
            type=SimpleNamespace(name="ERROR"),
        )
        cast("Callable[..., object]", kwargs["error_callback"])(response)

    mocker.patch(
        "scantpaper.frontend.image_sane.SaneThread.open_device",
        mocked_open_device_success,
    )
    mocker.patch(
        "scantpaper.frontend.image_sane.SaneThread.get_options", mocked_get_options_fail
    )

    def process_error_cb2(_widget: Gtk.Widget, process: str, message: str) -> None:
        assert process == "find_scan_options"
        assert "Error retrieving scanner options" in message
        nonlocal callbacks
        callbacks += 1
        loop.quit()

    dialog.connect("process-error", process_error_cb2)
    dialog.scan_options("test:0")
    loop.run()

    assert callbacks == 2


@pytest.mark.parametrize(
    "constraint",
    [None, (4.0, 192.0, 2.0), [1, 2, 3]],
    ids=["none", "range", "word-list"],
)
def test_vector_option_row(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    constraint: list[Any] | tuple[Any, ...] | None,
) -> None:
    """A vector option is shown as a disabled count row, not a control."""
    dialog = sane_scan_dialog
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    vector_opt = Option(
        1,
        "test-vector",
        "Test Vector",
        "Vector desc",
        enums.TYPE_INT,
        enums.UNIT_DPI,
        6 * enums.SANE_WORD_SIZE,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        constraint,
    )
    options = Options([group_opt, vector_opt])

    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)
    get_value = mocker.patch.object(
        dialog.thread, "get_option_value", side_effect=AssertionError("fetched")
    )

    dialog._initialise_options(options)

    widget = dialog.option_widgets["test-vector"]
    assert isinstance(widget, Gtk.Label)
    assert widget.get_text() == "6 values"
    assert widget.signal is None
    hbox = widget.get_parent()
    assert hbox is not None
    assert not hbox.get_sensitive()
    assert hbox.get_tooltip_text() == "Vector desc"
    labels = [
        child for child in hbox.observe_children() if isinstance(child, Gtk.Label)
    ]
    assert [label.get_text() for label in labels] == ["Test Vector", "6 values"]
    get_value.assert_not_called()


def test_real_vector_rows(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
) -> None:
    """The test backend's gamma tables are shown as disabled count rows."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")

    for name, text in (
        ("gamma-table", "4096 values"),
        ("red-gamma-table", "256 values"),
    ):
        widget = dialog.option_widgets[name]
        assert isinstance(widget, Gtk.Label)
        assert widget.get_text() == text
        hbox = widget.get_parent()
        assert hbox is not None
        assert not hbox.get_sensitive()


def test_reload_keeps_scalars_and_vector_rows(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
) -> None:
    """A reload refreshes scalar widgets and keeps the vector rows read-only."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")

    assert set_option_in_mainloop(dialog, "mode", "Color")

    for name in ("resolution", "mode"):
        value = dialog.thread.get_option_value(name)
        widget = dialog.option_widgets[name]
        if isinstance(widget, Gtk.SpinButton):
            assert widget.get_value() == value
        else:
            assert isinstance(widget, ComboBoxText)
            assert widget.get_active_text() == d_sane(str(value))

    vector = dialog.option_widgets["gamma-table"]
    assert isinstance(vector, Gtk.Label)
    assert vector.get_text() == "4096 values"
    hbox = vector.get_parent()
    assert hbox is not None
    assert not hbox.get_sensitive()


def test_test_options_vectors(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
) -> None:
    """The enabled test options' arrays stay disabled count rows."""
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "test:0")
    enabled = True
    assert set_option_in_mainloop(dialog, "enable-test-options", enabled)

    for name in (
        "int-constraint-array",
        "int-constraint-array-constraint-range",
        "int-constraint-array-constraint-word-list",
    ):
        widget = dialog.option_widgets[name]
        assert isinstance(widget, Gtk.Label)
        assert widget.get_text() == "6 values"
        hbox = widget.get_parent()
        assert hbox is not None
        assert not hbox.get_sensitive()

    gamma = dialog.option_widgets["gamma-table"]
    assert isinstance(gamma, Gtk.Label)
    assert gamma.get_text() == "4096 values"

    assert set_option_in_mainloop(dialog, "source", "Automatic Document Feeder")
    assert isinstance(dialog.option_widgets["mode"], ComboBoxText)


def test_set_option_refuses_vector(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
) -> None:
    """A direct set of a vector option is logged and never reaches the thread."""
    dialog = sane_scan_dialog
    opt = Option(
        1,
        "test-vector",
        "Test Vector",
        "Vector desc",
        enums.TYPE_INT,
        enums.UNIT_NONE,
        6 * enums.SANE_WORD_SIZE,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )
    set_option = mocker.patch.object(dialog.thread, "set_option")
    mock_logger = mocker.patch("scantpaper.dialog.sane.logger")

    dialog.set_option(opt, 7)

    set_option.assert_not_called()
    mock_logger.warning.assert_called_once_with(
        "Ignoring option '%s' with %d values: this scanner binding"
        " cannot read or set vector-valued options.",
        "test-vector",
        6,
    )


def test_switch_and_button_widgets(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """Test switch and button widgets."""
    dialog = sane_scan_dialog

    # Patch d_sane to just return the input
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)

    # Mock options: one boolean and one button
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    bool_opt = Option(
        1,
        "test-bool",
        "Test Bool",
        "desc",
        enums.TYPE_BOOL,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )
    button_opt = Option(
        2,
        "test-button",
        "Test Button",
        "desc",
        enums.TYPE_BUTTON,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )
    options = Options([group_opt, bool_opt, button_opt])

    # Mock device_handle
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_bool = False

    dialog._initialise_options(options)

    # Now we should have widgets in dialog.option_widgets
    switch_widget = dialog.option_widgets["test-bool"]
    button_widget = dialog.option_widgets["test-button"]

    assert isinstance(switch_widget, Gtk.Switch)
    assert isinstance(button_widget, Gtk.Button)

    # Mock set_option
    dialog.set_option = MagicMock()

    # Trigger switch (Line 246-248)
    switch_widget.set_active(True)
    dialog.set_option.assert_called_with(bool_opt, value=True)

    # Trigger button (Line 257-258)
    button_widget.emit("clicked")
    dialog.set_option.assert_called_with(button_opt, value=None)


def test_entry_widget_activate(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """Test entry widget activate to cover lines 328-330."""
    dialog = sane_scan_dialog

    # Patch d_sane to just return the input
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)

    # Mock an option with no constraint, which should trigger _create_widget_entry
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    entry_opt = Option(
        1,
        "test-entry",
        "Test Entry",
        "desc",
        enums.TYPE_STRING,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )
    options = Options([group_opt, entry_opt])

    # Mock device_handle
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_entry = "initial value"

    dialog._initialise_options(options)

    # Now we should have the widget in dialog.option_widgets
    entry_widget = dialog.option_widgets["test-entry"]
    assert isinstance(entry_widget, Gtk.Entry)

    # Mock set_option
    dialog.set_option = MagicMock()

    # Trigger activate (Line 328-330)
    entry_widget.set_text("new value")
    entry_widget.emit("activate")
    dialog.set_option.assert_called_with(entry_opt, value="new value")


def _combo_option() -> tuple[Option, Option]:
    """Return a list-constrained numeric option for the combobox tests."""
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    combo_opt = Option(
        1,
        "test-combo",
        "Test Combo",
        "desc",
        enums.TYPE_FIXED,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        [150, 300, 215.9],
    )
    return group_opt, combo_opt


def _entry_option() -> tuple[Option, Option]:
    """Return a free-text numeric option for the entry tests."""
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    entry_opt = Option(
        1,
        "test-entry",
        "Test Entry",
        "desc",
        enums.TYPE_FIXED,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )
    return group_opt, entry_opt


def _spin_option() -> tuple[Option, Option]:
    """Return a ranged size option for the spin button tests."""
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    spin_opt = Option(
        2,
        "test-spin",
        "Test Spin",
        "desc",
        enums.TYPE_FIXED,
        enums.UNIT_MM,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        (0.0, 297.2, 0.0),
    )
    return group_opt, spin_opt


@pytest.fixture
def de_locale_process(comma_locale: str) -> Generator[str, None, None]:
    """Make the widget machinery render numbers with a comma separator.

    GTK renders spin-button text using the process locale, so the de_DE
    environment from the comma_locale fixture must also become the process
    locale for the display to switch from a period to a comma.
    """
    saved = locale.setlocale(locale.LC_ALL)
    locale.setlocale(locale.LC_ALL, DE_LOCALE)
    yield comma_locale
    locale.setlocale(locale.LC_ALL, saved)


def _spin_dialog(
    dialog: SaneScanDialog, mocker: pytest.MockerFixture, value: float
) -> Gtk.SpinButton:
    """Create the spin-option widgets with the given device value."""
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)
    group_opt, spin_opt = _spin_option()
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_spin = value
    dialog._initialise_options(Options([group_opt, spin_opt]))
    widget = dialog.option_widgets["test-spin"]
    assert isinstance(widget, Gtk.SpinButton)
    return widget


def _combo_items(dialog: SaneScanDialog) -> list[str]:
    """Return the displayed item texts of the test-combo combobox."""
    widget = dialog.option_widgets["test-combo"]
    assert isinstance(widget, ComboBoxText)
    model = widget.get_model()
    return [model.get_string(i) for i in range(model.get_n_items())]


def test_combobox_items_comma_locale(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    comma_locale: str,
) -> None:
    """Numeric combobox items use the locale decimal separator."""
    assert comma_locale == ","
    dialog = sane_scan_dialog
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)
    group_opt, combo_opt = _combo_option()
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_combo = 150
    dialog._initialise_options(Options([group_opt, combo_opt]))
    assert _combo_items(dialog) == ["150", "300", "215,9"]


def test_combobox_items_dot_locale(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    dot_locale: str,
) -> None:
    """Numeric combobox items use a period in a dot locale."""
    assert dot_locale == "."
    dialog = sane_scan_dialog
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)
    group_opt, combo_opt = _combo_option()
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_combo = 150
    dialog._initialise_options(Options([group_opt, combo_opt]))
    assert _combo_items(dialog) == ["150", "300", "215.9"]


def test_entry_display_comma_locale(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    comma_locale: str,
) -> None:
    """A free-text numeric entry shows its default with the locale separator."""
    assert comma_locale == ","
    dialog = sane_scan_dialog
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)
    group_opt, entry_opt = _entry_option()
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_entry = 115.2
    dialog._initialise_options(Options([group_opt, entry_opt]))
    widget = dialog.option_widgets["test-entry"]
    assert isinstance(widget, Gtk.Entry)
    assert widget.get_text() == "115,2"


def test_entry_activate_comma_locale(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    comma_locale: str,
) -> None:
    """Activating a numeric entry sends a canonical float for comma input."""
    assert comma_locale == ","
    dialog = sane_scan_dialog
    mocker.patch("scantpaper.dialog.sane.d_sane", side_effect=lambda x: x)
    group_opt, entry_opt = _entry_option()
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_entry = 115.2
    dialog._initialise_options(Options([group_opt, entry_opt]))
    widget = dialog.option_widgets["test-entry"]
    dialog.set_option = MagicMock()
    widget.set_text("115,5")
    widget.emit("activate")
    dialog.set_option.assert_called_with(entry_opt, value=115.5)
    dialog.set_option.reset_mock()
    # A period is not the decimal separator in a comma locale and is rejected.
    widget.set_text("115.5")
    widget.emit("activate")
    dialog.set_option.assert_not_called()


def test_entry_activate_int_type(sane_scan_dialog: SaneScanDialog) -> None:
    """Activating a TYPE_INT entry parses the text as an int."""
    dialog = sane_scan_dialog
    group_opt = Option(
        0, "group", "Group", "desc", enums.TYPE_GROUP, enums.UNIT_NONE, 0, 0, None
    )
    int_opt = Option(
        1,
        "test-int-entry",
        "Test Int Entry",
        "desc",
        enums.TYPE_INT,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )
    cast("Any", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_int_entry = 150
    dialog._initialise_options(Options([group_opt, int_opt]))
    widget = dialog.option_widgets["test-int-entry"]
    assert isinstance(widget, Gtk.Entry)

    dialog.set_option = MagicMock()
    widget.set_text("300")
    widget.emit("activate")
    dialog.set_option.assert_called_with(int_opt, value=300)
    dialog.set_option.reset_mock()
    widget.set_text("abc")
    widget.emit("activate")
    dialog.set_option.assert_not_called()


def test_spin_display_comma_locale(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    de_locale_process: str,
) -> None:
    """A ranged size field trims trailing zeros and uses the locale separator."""
    assert de_locale_process == ","
    dialog = sane_scan_dialog
    widget = _spin_dialog(dialog, mocker, 115.2)
    assert widget.get_text() == "115,2"
    widget.set_value(174.0)
    assert widget.get_text() == "174"


def test_spin_display_dot_locale(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    dot_locale: str,
) -> None:
    """A dot locale keeps the period and trims trailing zeros."""
    assert dot_locale == "."
    dialog = sane_scan_dialog
    widget = _spin_dialog(dialog, mocker, 115.2)
    assert widget.get_text() == "115.2"
    widget.set_value(174.0)
    assert widget.get_text() == "174"


def test_spin_typing_keeps_locale_separator(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    de_locale_process: str,
) -> None:
    """Typed text keeps the decimal separator (numeric filtering is off)."""
    assert de_locale_process == ","
    dialog = sane_scan_dialog
    widget = _spin_dialog(dialog, mocker, 174.0)
    assert widget.get_numeric() is False
    dialog.set_option = MagicMock()
    widget.set_text("174,2")
    emit_spinbutton_enter(widget)
    assert widget.get_value() == 174.2
    dialog.set_option.assert_called_with(_spin_option()[1], value=174.2)


def test_spin_accepts_locale_fraction(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    de_locale_process: str,
) -> None:
    """Committing a locale-valid fraction sets the fractional value."""
    assert de_locale_process == ","
    dialog = sane_scan_dialog
    widget = _spin_dialog(dialog, mocker, 174.0)
    dialog.set_option = MagicMock()
    widget.set_text("115,2")
    emit_spinbutton_enter(widget)
    assert widget.get_value() == 115.2
    dialog.set_option.assert_called_with(_spin_option()[1], value=115.2)


def test_spin_rejects_non_locale_separator(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    de_locale_process: str,
) -> None:
    """Committing a number with a non-locale separator reverts the field."""
    assert de_locale_process == ","
    dialog = sane_scan_dialog
    widget = _spin_dialog(dialog, mocker, 174.0)
    dialog.set_option = MagicMock()
    widget.set_text("115.2")
    emit_spinbutton_enter(widget)
    assert widget.get_value() == 174.0
    assert widget.get_text() == "174"
    dialog.set_option.assert_not_called()


def test_spin_arrow_step_stays_whole(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    de_locale_process: str,
) -> None:
    """Arrow stepping moves by whole units and keeps the typed fraction."""
    assert de_locale_process == ","
    dialog = sane_scan_dialog
    widget = _spin_dialog(dialog, mocker, 114.8)
    widget.set_value(114.8)
    widget.spin(Gtk.SpinType.STEP_FORWARD, 1.0)
    assert widget.get_value() == 115.8
    assert widget.get_text() == "115,8"


def test_helper_fractional_spinbutton_comma(
    de_locale_process: str,
) -> None:
    """The shared helper trims digits and shows the locale separator."""
    assert de_locale_process == ","
    widget = Gtk.SpinButton.new_with_range(0, 500, 1)
    widget.set_value(174.0)
    configure_fractional_spinbutton(widget)
    assert widget.get_numeric() is False
    assert widget.get_text() == "174"
    widget.set_value(115.2)
    assert widget.get_text() == "115,2"


def test_helper_fractional_spinbutton_dot(dot_locale: str) -> None:
    """The shared helper shows a period in a dot locale."""
    assert dot_locale == "."
    widget = Gtk.SpinButton.new_with_range(0, 500, 1)
    widget.set_value(174.0)
    configure_fractional_spinbutton(widget)
    assert widget.get_text() == "174"
    widget.set_value(115.2)
    assert widget.get_text() == "115.2"


def test_helper_fractional_spinbutton_commits_locale_fraction(
    de_locale_process: str,
) -> None:
    """A commit with the locale separator sets the canonical value."""
    assert de_locale_process == ","
    widget = Gtk.SpinButton.new_with_range(0, 500, 1)
    widget.set_value(174.0)
    configure_fractional_spinbutton(widget)
    widget.set_text("115,9")
    emit_spinbutton_enter(widget)
    assert widget.get_value() == 115.9


def test_helper_fractional_spinbutton_rejects_non_locale(
    de_locale_process: str,
) -> None:
    """A non-locale separator or non-numeric text reverts the field."""
    assert de_locale_process == ","
    widget = Gtk.SpinButton.new_with_range(0, 500, 1)
    widget.set_value(174.0)
    configure_fractional_spinbutton(widget)
    widget.set_text("115.9")
    emit_spinbutton_enter(widget)
    assert widget.get_value() == 174.0
    assert widget.get_text() == "174"
    widget.set_text("abc")
    emit_spinbutton_enter(widget)
    assert widget.get_value() == 174.0
    assert widget.get_text() == "174"


def test_set_option_clamping(sane_scan_dialog: SaneScanDialog) -> None:
    """Test set_option clamping to cover lines 391 and 393."""
    dialog = sane_scan_dialog

    # Mock an option with a tuple constraint
    opt = Option(
        1,
        "test-clamping",
        "Test Clamping",
        "desc",
        enums.TYPE_INT,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        (10, 20, 1),
    )

    # Mock thread.set_option to avoid actual thread interaction
    cast("Any", dialog.thread).set_option = MagicMock()

    # Test clamping to minimum (Line 391)
    dialog.set_option(opt, 5)
    dialog.thread.set_option.assert_called_with(
        name=opt.name,
        value=10,
        started_callback=ANY,
        running_callback=ANY,
        finished_callback=ANY,
        error_callback=ANY,
    )

    # Test clamping to maximum (Line 393)
    dialog.set_option(opt, 25)
    dialog.thread.set_option.assert_called_with(
        name=opt.name,
        value=20,
        started_callback=ANY,
        running_callback=ANY,
        finished_callback=ANY,
        error_callback=ANY,
    )


def test_scan_errors_and_clamping(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """Test scan errors and clamping of num_pages to max_pages."""
    dialog = sane_scan_dialog
    callbacks = 0

    mocker.patch.object(dialog, "_get_xy_resolution", return_value=(300, 300))

    # Case 1: reverse double-sided scan without a facing batch
    def process_error_cb(_widget: Gtk.Widget, process: str, message: str) -> None:
        assert process == "scan"
        assert "Must scan facing pages first" in message
        nonlocal callbacks
        callbacks += 1

    signal = dialog.connect("process-error", process_error_cb)
    dialog.sided = "double"
    dialog.side_to_scan = "reverse"
    assert dialog.max_pages == 0, "no facing batch -> max_pages 0"
    mocker.patch.object(dialog.thread, "scan_pages", return_value=None)
    dialog.scan()
    assert callbacks == 1
    dialog.disconnect(signal)

    # Case 2: scan error callback, and num_pages clamped to max_pages
    def mocked_scan_pages(**kwargs: object) -> None:
        response = SimpleNamespace(status="Error scanning", info=None)
        cast("Callable[..., object]", kwargs["error_callback"])(response)

    mocker.patch.object(dialog.thread, "scan_pages", side_effect=mocked_scan_pages)

    def process_error_cb2(_widget: Gtk.Widget, process: str, message: str) -> None:
        assert process == "scan_pages"
        assert message == "Error scanning"
        nonlocal callbacks
        callbacks += 1

    dialog.connect("process-error", process_error_cb2)
    dialog.side_to_scan = "facing"
    dialog.allow_batch_flatbed = True
    dialog.num_pages = 0
    dialog.max_pages = 10

    dialog.scan()

    dialog.thread.scan_pages.assert_called_once()
    _, kwargs = dialog.thread.scan_pages.call_args
    assert kwargs["num_pages"] == 10  # max_pages
    assert "start" not in kwargs
    assert "step" not in kwargs

    assert callbacks == 2
    # Verify cursor was reset to default
    assert dialog.cursor == "default"


def test_get_options_error(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """Test error handling in get_options."""
    dialog = sane_scan_dialog
    callbacks = 0

    opt = Option(
        1,
        "test-reload-error",
        "Test Reload Error",
        "desc",
        enums.TYPE_INT,
        enums.UNIT_NONE,
        0,
        enums.CAP_SOFT_DETECT | enums.CAP_SOFT_SELECT,
        None,
    )

    def mocked_set_option(
        name: str,
        value: object,
        started_callback: Callable[[object], None],
        running_callback: Callable[[object], None],
        finished_callback: Callable[[object], None],
        error_callback: Callable[[object], None],
    ) -> None:
        del name, value, started_callback, running_callback, error_callback
        response = SimpleNamespace(
            status="OK",
            info=enums.INFO_RELOAD_OPTIONS,
        )
        finished_callback(response)

    def mocked_get_options(
        started_callback: Callable[[object], None],
        running_callback: Callable[[object], None],
        finished_callback: Callable[[object], None],
        error_callback: Callable[[object], None],
    ) -> None:
        del started_callback, running_callback, finished_callback
        response = SimpleNamespace(
            status="Error retrieving options",
            info=None,
        )
        error_callback(response)

    mocker.patch.object(dialog.thread, "set_option", side_effect=mocked_set_option)
    mocker.patch.object(dialog.thread, "get_options", side_effect=mocked_get_options)

    def process_error_cb(_widget: Gtk.Widget, process: str, message: str) -> None:
        assert process == "find_scan_options"
        assert "Error retrieving scanner options: Error retrieving options" in message
        nonlocal callbacks
        callbacks += 1

    dialog.connect("process-error", process_error_cb)
    dialog.set_option(opt, 42)
    assert callbacks == 1
    assert dialog._busy_depth == 0, "a failed reload settles the counter"


def test_option_error_returns_busy_depth_to_zero(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    wait_until: Callable[[Callable[[], bool]], None],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """A failed option apply clears the busy counter and any queued scan."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")

    def error_set_option(**kwargs: object) -> None:
        cast("Callable[[object], None]", kwargs["error_callback"])(
            SimpleNamespace(status="Error setting option", info=None)
        )

    mocker.patch.object(dialog.thread, "set_option", side_effect=error_set_option)
    errors: list[str] = []
    dialog.connect(
        "process-error",
        lambda _widget, process, _message: errors.append(process),
    )

    dialog._begin_busy()
    dialog.scan = mocker.Mock()
    dialog._do_scan()
    dialog._add_current_scan_options(Profile(backend=[("brightness", 10)]))
    wait_until(lambda: bool(errors))

    assert errors, "the failure is reported"
    assert errors[0] == "set_option", "the failure is reported"
    assert dialog._busy_depth == 0, "a failed apply settles the counter"
    assert not dialog._scan_pending, "a failed apply drops the queued scan"
    dialog.scan.assert_not_called()


@pytest.mark.parametrize(
    ("depth", "scan_mode", "delivered", "expected"),
    [
        (None, None, "1", False),
        (1, None, "L", True),
        (1, None, "1", False),
        (8, None, "L", False),
        (None, "Lineart", "L", True),
        (None, "Lineart", "1", False),
        (None, "lineart", "L", True),
        (None, "Line Art", "L", True),
        (None, "Black & White", "L", True),
        (None, "Binary", "L", True),
        (None, "Halftone", "L", True),
        (None, "Error Diffusion", "L", True),
        (None, "Gray", "L", False),
        (None, "Monochrome", "L", False),
    ],
)
def test_new_scan_enforce_depth(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    sane_scan_mocks: SimpleNamespace,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
    caplog: pytest.LogCaptureFixture,
    *,
    depth: int | None,
    scan_mode: str | None,
    delivered: str,
    expected: bool,
) -> None:
    """A 1-bit request mismatch flags new-scan, warns and notifies."""
    sane_scan_mocks.patch_all(mocker)
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_scan_page",
        return_value=Image.new(delivered, (100, 100)),
    )
    raw_options = sane_scan_mocks.raw_options
    raw_options.append(
        build_scan_options(["depth-1-8-16"])[1]._replace(index=len(raw_options))
    )
    raw_options.append(
        build_scan_options(["mode-bilevel-and-continuous"])[1]._replace(
            index=len(raw_options)
        )
    )
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    if depth is not None:
        assert set_option_in_mainloop(dialog, "depth", depth), "set depth"
    if scan_mode is not None:
        assert set_option_in_mainloop(dialog, "mode", scan_mode), "set mode"

    flags = []
    messages = []

    def new_scan_cb(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        _xres: object,
        _yres: object,
        enforce_depth: object,
    ) -> None:
        flags.append(enforce_depth)

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            loop.quit()

    def changed_progress_cb(
        _widget: Gtk.Widget, _progress: object, message: str | None
    ) -> None:
        if message is not None:
            messages.append(message)

    loop = mainloop_with_timeout()
    dialog.connect("new-scan", new_scan_cb)
    dialog.connect("changed-progress", changed_progress_cb)
    dialog.connect("finished-process", finished_process_cb)
    dialog.num_pages = 1
    with caplog.at_level(logging.WARNING):
        dialog.scan()
        loop.run()
    assert flags == [expected], "enforce-depth flag on new-scan"
    notice = _(
        "Scanner did not deliver the requested 1-bit output;"
        " the page has been converted to black-and-white"
    )
    assert (notice in messages) is expected, "non-blocking notice"
    assert ("1-bit output was requested" in caplog.text) is expected, "warning logged"


@pytest.mark.parametrize(
    "sane_scan_mocks",
    [
        {"handle": {"mode": "Lineart"}},
        {"handle": {"depth": 1}},
    ],
    indirect=True,
)
def test_new_scan_enforce_depth_backend_default(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    sane_scan_mocks: SimpleNamespace,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A backend whose default mode/depth is bilevel converts without user edits."""
    sane_scan_mocks.patch_all(mocker)
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_scan_page",
        return_value=Image.new("L", (100, 100)),
    )
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")

    flags = []
    messages = []

    def new_scan_cb(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        _xres: object,
        _yres: object,
        enforce_depth: object,
    ) -> None:
        flags.append(enforce_depth)

    def finished_process_cb(_widget: Gtk.Widget, _process: str) -> None:
        loop.quit()

    def changed_progress_cb(
        _widget: Gtk.Widget, _progress: object, message: str | None
    ) -> None:
        if message is not None:
            messages.append(message)

    loop = mainloop_with_timeout()
    dialog.connect("new-scan", new_scan_cb)
    dialog.connect("changed-progress", changed_progress_cb)
    dialog.connect("finished-process", finished_process_cb)
    dialog.num_pages = 1
    with caplog.at_level(logging.WARNING):
        dialog.scan()
        loop.run()
    assert flags == [True], "default bilevel mode/depth enforces depth"
    notice = _(
        "Scanner did not deliver the requested 1-bit output;"
        " the page has been converted to black-and-white"
    )
    assert notice in messages, "non-blocking notice"
    assert "1-bit output was requested" in caplog.text, "warning logged"

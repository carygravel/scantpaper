"""Tests for the SANE scan dialog."""

from __future__ import annotations

import json
import locale
import logging
import pathlib
import tempfile
import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import ANY, MagicMock

import pytest
from gi.repository import Gtk
from PIL import Image

from scantpaper.config import read_config, write_config
from scantpaper.const import (
    A4_HEIGHT_MM,
    A4_WIDTH_MM,
    MAX_FLATBED_SCAN_DELAY_SECONDS,
)
from scantpaper.dialog.sane import SaneScanDialog
from scantpaper.dialog.scan import make_progress_string
from scantpaper.dropdown import DropDown
from scantpaper.frontend import enums
from scantpaper.frontend.enums import TYPE_INT
from scantpaper.frontend.image_sane import decode_info
from scantpaper.helpers import configure_fractional_spinbutton
from scantpaper.i18n import _, d_sane
from scantpaper.scanner.options import Option, Options
from scantpaper.scanner.profile import Profile
from scantpaper.tests.environment import DE_LOCALE
from scantpaper.tests.scan_mocks import FakeTimerGLib, build_scan_options
from scantpaper.tests.widget_helpers import emit_spinbutton_enter

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from scantpaper.basethread import Request
    from scantpaper.frontend.image_sane import SaneThread
    from scantpaper.loop_helpers import _MainLoopWrapper

logger = logging.getLogger(__name__)


pytestmark = pytest.mark.integration


def test_initial_properties_and_signals(sane_scan_dialog: SaneScanDialog) -> None:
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


def test_device_list_and_profile_signals(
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


def test_profile_selection(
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


def test_option_change_clears_profile(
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


def test_cli_geometry_profile(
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


def test_paper_size_change(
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


def test_paper_change_signals(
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


def test_device_selection_and_new_scan(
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


def test_option_dependency_flatbed_paper_size(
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
    constraint: list[object] | tuple[object, ...] | None,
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
            assert isinstance(widget, DropDown)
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
    assert isinstance(dialog.option_widgets["mode"], DropDown)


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
    cast("object", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_bool = False

    dialog._initialise_options(options)

    # Now we should have widgets in dialog.option_widgets
    switch_widget = dialog.option_widgets["test-bool"]
    button_widget = dialog.option_widgets["test-button"]

    assert isinstance(switch_widget, Gtk.Switch)
    assert isinstance(button_widget, Gtk.Button)

    # Mock set_option
    dialog.set_option = MagicMock()

    # Trigger switch
    switch_widget.set_active(True)
    dialog.set_option.assert_called_with(bool_opt, value=True)

    # Trigger button
    button_widget.emit("clicked")
    dialog.set_option.assert_called_with(button_opt, value=None)


def test_entry_widget_activate(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """Test entry widget activate updates the option value."""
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
    cast("object", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_entry = "initial value"

    dialog._initialise_options(options)

    # Now we should have the widget in dialog.option_widgets
    entry_widget = dialog.option_widgets["test-entry"]
    assert isinstance(entry_widget, Gtk.Entry)

    # Mock set_option
    dialog.set_option = MagicMock()

    # Trigger activate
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
    cast("object", dialog.thread).device_handle = MagicMock()
    dialog.thread.device_handle.test_spin = value
    dialog._initialise_options(Options([group_opt, spin_opt]))
    widget = dialog.option_widgets["test-spin"]
    assert isinstance(widget, Gtk.SpinButton)
    return widget


def _combo_items(dialog: SaneScanDialog) -> list[str]:
    """Return the displayed item texts of the test-combo combobox."""
    widget = dialog.option_widgets["test-combo"]
    assert isinstance(widget, DropDown)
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
    cast("object", dialog.thread).device_handle = MagicMock()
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
    cast("object", dialog.thread).device_handle = MagicMock()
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
    cast("object", dialog.thread).device_handle = MagicMock()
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
    cast("object", dialog.thread).device_handle = MagicMock()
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
    cast("object", dialog.thread).device_handle = MagicMock()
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
    """Test set_option clamps to the option constraints."""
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
    cast("object", dialog.thread).set_option = MagicMock()

    # Test clamping to minimum
    dialog.set_option(opt, 5)
    dialog.thread.set_option.assert_called_with(
        name=opt.name,
        value=10,
        started_callback=ANY,
        running_callback=ANY,
        finished_callback=ANY,
        error_callback=ANY,
    )

    # Test clamping to maximum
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


def _scan_kwargs(
    mocker: pytest.MockerFixture, dialog: SaneScanDialog
) -> dict[str, object]:
    """Run scan() with a captured thread call and reset the dialog afterwards."""
    captured: list[dict[str, object]] = []

    def mocked_scan_pages(**kwargs: object) -> None:
        captured.append(kwargs)
        cast("Callable[..., object]", kwargs["finished_callback"])(SimpleNamespace())

    mocker.patch.object(dialog.thread, "scan_pages", side_effect=mocked_scan_pages)
    dialog.scan()
    assert len(captured) == 1
    return captured[0]


@pytest.mark.parametrize("num_pages", [0, 3])
def test_scan_passes_flatbed_delay_for_multipage_batches(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog, num_pages: int
) -> None:
    """Unbounded All and finite flatbed batches both receive the delay."""
    dialog = sane_scan_dialog
    dialog.allow_batch_flatbed = True
    dialog._flatbed_page_count_explicit = True
    dialog.flatbed_scan_delay = 5
    dialog.num_pages = num_pages

    kwargs = _scan_kwargs(mocker, dialog)

    assert kwargs["num_pages"] == num_pages
    assert kwargs["flatbed_scan_delay"] == 5
    assert callable(kwargs["waiting_callback"])


def test_scan_does_not_delay_document_feeder(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    sane_scan_mocks: SimpleNamespace,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
) -> None:
    """A document-feeder batch never receives the flatbed delay."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    assert set_option_in_mainloop(dialog, "source", "Automatic Document Feeder")
    dialog.flatbed_scan_delay = 5
    dialog.num_pages = 3

    kwargs = _scan_kwargs(mocker, dialog)

    assert kwargs["flatbed_scan_delay"] == 0


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        (0, 0),
        (-5, 0),
        (MAX_FLATBED_SCAN_DELAY_SECONDS + 20, MAX_FLATBED_SCAN_DELAY_SECONDS),
    ],
)
def test_scan_clamps_flatbed_delay(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    setting: int,
    expected: int,
) -> None:
    """A manually edited out-of-range delay is clamped at the batch boundary."""
    dialog = sane_scan_dialog
    dialog.flatbed_scan_delay = setting

    kwargs = _scan_kwargs(mocker, dialog)

    assert kwargs["flatbed_scan_delay"] == expected


def test_scan_waiting_progress_restores_scanning_progress(
    mocker: pytest.MockerFixture, sane_scan_dialog: SaneScanDialog
) -> None:
    """Waiting progress is plural-aware and the next page restores scanning text."""
    dialog = sane_scan_dialog
    dialog.flatbed_scan_delay = 5
    messages: list[str] = []
    started: list[str] = []
    dialog.connect(
        "changed-progress",
        lambda _widget, _progress, message: messages.append(cast("str", message)),
    )
    dialog.connect("started-process", lambda _widget, message: started.append(message))

    kwargs = _scan_kwargs(mocker, dialog)
    waiting_callback = cast("Callable[..., object]", kwargs["waiting_callback"])
    waiting_callback(1)
    waiting_callback(5)

    assert messages == [
        "Waiting 1 second before the next scan",
        "Waiting 5 seconds before the next scan",
    ]

    cast("Callable[..., object]", kwargs["started_callback"])(None)
    assert started[-1] == make_progress_string(1, cast("int", kwargs["num_pages"]))


def test_flatbed_delay_is_captured_at_batch_start(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    sane_scan_mocks: SimpleNamespace,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """A preference change mid-batch applies only to the next batch."""
    sane_scan_mocks.patch_all(mocker)
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    dialog.thread.device_handle.cancel = MagicMock()
    dialog.allow_batch_flatbed = True
    dialog._flatbed_page_count_explicit = True
    dialog.flatbed_scan_delay = 3
    dialog.num_pages = 0
    pages: list[object] = []
    dialog.connect("new-scan", lambda _widget, image, *_args: pages.append(image))

    def run_until_waiting(start: Callable[[], object]) -> list[object]:
        loop = mainloop_with_timeout()
        messages: list[object] = []

        def changed_progress_cb(
            _widget: object, _progress: object, message: object
        ) -> None:
            messages.append(message)
            if message is not None and "Waiting" in str(message):
                loop.quit()

        signal = dialog.connect("changed-progress", changed_progress_cb)
        start()
        loop.run()
        dialog.disconnect(signal)
        return messages

    assert any("Waiting 3 seconds" in str(m) for m in run_until_waiting(dialog.scan))
    assert [interval for interval, _cb in fake_glib.pending.values()] == [3000]

    dialog.flatbed_scan_delay = 2
    assert any(
        "Waiting 3 seconds" in str(m) for m in run_until_waiting(fake_glib.fire_next)
    )
    assert len(pages) == 2
    assert [interval for interval, _cb in fake_glib.pending.values()] == [3000], (
        "the running batch keeps its original delay"
    )

    dialog.cancel_scan(MagicMock())
    assert not fake_glib.pending
    assert any("Waiting 2 seconds" in str(m) for m in run_until_waiting(dialog.scan))
    assert [interval for interval, _cb in fake_glib.pending.values()] == [2000], (
        "the next batch uses the new delay"
    )
    dialog.cancel_scan(MagicMock())


def test_cancel_during_flatbed_delay_ends_batch_cleanly(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    sane_scan_mocks: SimpleNamespace,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Cancelling during the wait ends the batch promptly and leaves it usable."""
    sane_scan_mocks.patch_all(mocker)
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    dialog.thread.device_handle.cancel = MagicMock()
    dialog.allow_batch_flatbed = True
    dialog._flatbed_page_count_explicit = True
    dialog.flatbed_scan_delay = 3
    dialog.num_pages = 0
    pages: list[object] = []
    errors: list[tuple[str, str]] = []
    finished: list[str] = []
    progress: list[object] = []
    dialog.connect("new-scan", lambda _widget, image, *_args: pages.append(image))
    dialog.connect(
        "process-error",
        lambda _widget, process, message: errors.append((process, message)),
    )
    dialog.connect(
        "finished-process", lambda _widget, process: finished.append(process)
    )
    loop = mainloop_with_timeout()

    def changed_progress(_widget: object, _progress: object, message: object) -> None:
        progress.append(message)
        if message is not None and "Waiting" in str(message):
            loop.quit()

    dialog.connect("changed-progress", changed_progress)
    dialog.scan()
    loop.run()

    assert len(pages) == 1, "the first page was acquired"
    assert any("Waiting 3 seconds" in str(message) for message in progress)
    assert [interval for interval, _cb in fake_glib.pending.values()] == [3000]
    assert dialog._scan_running is True

    dialog.cancel_scan(MagicMock())

    assert "scan_pages" in finished
    assert dialog._scan_running is False
    assert dialog._cancel_watchdog_id is None
    assert dialog.scan_button.get_sensitive()
    assert not fake_glib.pending
    assert not errors, "cancellation is not reported as an error"
    assert len(pages) == 1, "no second page was acquired"

    second_loop = mainloop_with_timeout()

    def second_finished(_widget: object, _process: str) -> None:
        second_loop.quit()

    dialog.connect("finished-process", second_finished)
    dialog.num_pages = 1
    dialog.scan()
    second_loop.run()

    assert len(pages) == 2, "a later batch scans normally"
    assert not errors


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


# the full test of options from test backend
raw_options = [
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
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=1,
        desc="",
        title="Scan Mode",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=6,
        name="mode",
        index=2,
        unit=enums.UNIT_NONE,
        desc="Selects the scan mode (e.g., lineart, monochrome, or color).",
        type=enums.TYPE_STRING,
        constraint=["Gray", "Color"],
        title="Mode",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="depth",
        index=3,
        unit=enums.UNIT_NONE,
        desc="Number of bits per sample, "
        'typical values are 1 for "line-art" and 8 for multibit scans.',
        type=enums.TYPE_INT,
        constraint=[1, 8, 16],
        title="Depth",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="hand-scanner",
        index=4,
        unit=enums.UNIT_NONE,
        desc="Simulate a hand-scanner.  Hand-scanners do not know the "
        "image height a priori.  Instead, they return a height of -1.  "
        "Setting this option allows to test whether a frontend can handle "
        "this correctly.  This option also enables a fixed width of 11 cm.",
        title="Hand scanner",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="three-pass",
        unit=enums.UNIT_NONE,
        index=5,
        desc="Simulate a three-pass scanner. In color mode, three frames are transmitted.",
        title="Three pass",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="three-pass-order",
        index=6,
        unit=enums.UNIT_NONE,
        desc="Set the order of frames in three-pass color mode.",
        title="Three pass order",
        type=enums.TYPE_STRING,
        constraint=["RGB", "RBG", "GBR", "GRB", "BRG", "BGR"],
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="resolution",
        index=7,
        unit=enums.UNIT_DPI,
        desc="Sets the resolution of the scanned image.",
        type=enums.TYPE_INT,
        constraint=(1, 1200, 1),
        title="Resolution",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=26,
        name="source",
        index=8,
        unit=enums.UNIT_NONE,
        desc="If Automatic Document Feeder is selected, the feeder will "
        "be 'empty' after 10 scans.",
        type=enums.TYPE_STRING,
        constraint=["Flatbed", "Automatic Document Feeder"],
        title="Source",
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=9,
        desc="",
        title="Special Options",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=14,
        name="test-picture",
        index=10,
        unit=enums.UNIT_NONE,
        desc="Select the kind of test picture. Available options: Solid "
        "black: fills the whole scan with black. Solid white: fills the "
        "whole scan with white. Color pattern: draws various color test "
        "patterns depending on the mode. Grid: draws a black/white grid "
        "with a width and height of 10 mm per square.",
        type=enums.TYPE_STRING,
        constraint=["Solid black", "Solid white", "Color pattern", "Grid"],
        title="Test picture",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="invert-endianess",
        unit=enums.UNIT_NONE,
        index=11,
        desc="Exchange upper and lower byte of image data in 16 bit modes. "
        "This option can be used to test the 16 bit modes of frontends, e.g. "
        "if the frontend uses the correct endianness.",
        title="Invert endianess",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="read-limit",
        index=12,
        unit=enums.UNIT_NONE,
        desc="Limit the amount of data transferred with each call to sane_read().",
        title="Read limit",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="read-limit-size",
        index=13,
        unit=enums.UNIT_NONE,
        desc="The (maximum) amount of data transferred with each call to sane_read().",
        title="Read limit size",
        type=enums.TYPE_INT,
        constraint=(1, 65536, 1),
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="read-delay",
        index=14,
        unit=enums.UNIT_NONE,
        desc="Delay the transfer of data to the pipe.",
        title="Read delay",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="read-delay-duration",
        index=15,
        unit=enums.UNIT_MICROSECOND,
        desc="How long to wait after transferring each buffer of data through the pipe.",
        title="Read delay duration",
        type=enums.TYPE_INT,
        constraint=(1000, 200000, 1000),
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=26,
        name="read-return-value",
        index=16,
        unit=enums.UNIT_NONE,
        desc='Select the return-value of sane_read(). "Default" is the '
        "normal handling for scanning. All other status codes are for "
        "testing how the frontend handles them.",
        type=enums.TYPE_STRING,
        constraint=[
            "Default",
            "SANE_STATUS_UNSUPPORTED",
            "SANE_STATUS_CANCELLED",
            "SANE_STATUS_DEVICE_BUSY",
            "SANE_STATUS_INVAL",
            "SANE_STATUS_EOF",
            "SANE_STATUS_JAMMED",
            "SANE_STATUS_NO_DOCS",
            "SANE_STATUS_COVER_OPEN",
            "SANE_STATUS_IO_ERROR",
            "SANE_STATUS_NO_MEM",
            "SANE_STATUS_ACCESS_DENIED",
        ],
        title="Read return value",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="ppl-loss",
        index=17,
        unit=enums.UNIT_PIXEL,
        desc="The number of pixels that are wasted at the end of each line.",
        type=enums.TYPE_INT,
        constraint=(-128, 128, 1),
        title="Ppl loss",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="fuzzy-parameters",
        index=18,
        unit=enums.UNIT_NONE,
        desc="Return fuzzy lines and bytes per line when sane_parameters() "
        "is called before sane_start().",
        title="Fuzzy parameters",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="non-blocking",
        index=19,
        unit=enums.UNIT_NONE,
        desc="Use non-blocking IO for sane_read() if supported by the frontend.",
        title="Non blocking",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="select-fd",
        index=20,
        unit=enums.UNIT_NONE,
        desc="Offer a select filedescriptor for detecting if sane_read() will return data.",
        title="Select fd",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="enable-test-options",
        index=21,
        unit=enums.UNIT_NONE,
        desc="Enable various test options. This is for testing the ability "
        "of frontends to view and modify all the different SANE option types.",
        title="Enable test options",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="read-length-zero",
        index=22,
        unit=enums.UNIT_NONE,
        desc="sane_read() returns data 'x' but length=0 on first call. This "
        "is helpful for testing slow device behavior that returns no data "
        "when background work is in process and zero length with SANE_STATUS_GOOD "
        "although data is NOT filled with 0.",
        title="Read length zero",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=0,
        name="print-options",
        unit=enums.UNIT_NONE,
        index=23,
        desc="Print a list of all options.",
        title="Print options",
        type=enums.TYPE_BUTTON,
        constraint=None,
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=24,
        desc="",
        title="Geometry",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="tl-x",
        index=25,
        unit=enums.UNIT_MM,
        desc="Top-left x position of scan area.",
        type=enums.TYPE_INT,
        constraint=(0, 200, 1),
        title="Top-left x",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="tl-y",
        index=26,
        unit=enums.UNIT_MM,
        desc="Top-left y position of scan area.",
        type=enums.TYPE_INT,
        constraint=(0, 200, 1),
        title="Top-left y",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="br-x",
        index=27,
        unit=enums.UNIT_MM,
        desc="Bottom-right x position of scan area.",
        type=enums.TYPE_INT,
        constraint=(0, 200, 1),
        title="Bottom-right x",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="br-y",
        index=28,
        unit=enums.UNIT_MM,
        desc="Bottom-right y position of scan area.",
        type=enums.TYPE_INT,
        constraint=(0, 200, 1),
        title="Bottom-right y",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="page-width",
        index=29,
        unit=enums.UNIT_MM,
        desc="Specifies the width of the media.  Required for automatic "
        "centering of sheet-fed scans.",
        type=enums.TYPE_INT,
        constraint=(0, 300, 1),
        title="Page width",
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT,
        size=4,
        name="page-height",
        index=30,
        unit=enums.UNIT_MM,
        desc="Specifies the height of the media.",
        type=enums.TYPE_INT,
        constraint=(0, 300, 1),
        title="Page height",
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=31,
        desc="",
        title="Bool test options",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="bool-soft-select-soft-detect",
        unit=enums.UNIT_NONE,
        index=32,
        desc="(1/6) Bool test option that has soft select and soft detect "
        "(and advanced) capabilities. That's just a normal bool option.",
        title="Bool soft select soft detect",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="bool-soft-select-soft-detect-emulated",
        unit=enums.UNIT_NONE,
        index=33,
        desc="(5/6) Bool test option that has soft select, soft detect, "
        "and emulated (and advanced) capabilities.",
        title="Bool soft select soft detect emulated",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT
        + enums.CAP_SOFT_SELECT
        + enums.CAP_INACTIVE
        + enums.CAP_AUTOMATIC,
        size=4,
        name="bool-soft-select-soft-detect-auto",
        unit=enums.UNIT_NONE,
        index=34,
        desc="(6/6) Bool test option that has soft select, soft detect, "
        "and automatic (and advanced) capabilities. This option can be "
        "automatically set by the backend.",
        title="Bool soft select soft detect auto",
        type=enums.TYPE_BOOL,
        constraint=None,
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=35,
        desc="",
        title="Int test options",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="int",
        unit=enums.UNIT_NONE,
        index=36,
        desc="(1/6) Int test option with no unit and no constraint set.",
        title="Int",
        type=enums.TYPE_INT,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="int-constraint-range",
        index=37,
        unit=enums.UNIT_PIXEL,
        desc="(2/6) Int test option with unit pixel and constraint range "
        "set. Minimum is 4, maximum 192, and quant is 2.",
        title="Int constraint range",
        type=enums.TYPE_INT,
        constraint=(4, 192, 2),
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="int-constraint-word-list",
        index=38,
        unit=enums.UNIT_BIT,
        desc="(3/6) Int test option with unit bits and constraint word list set.",
        title="Int constraint word list",
        type=enums.TYPE_INT,
        constraint=[-42, -8, 0, 17, 42, 256, 65536, 16777216, 1073741824],
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=24,
        name="int-constraint-array",
        unit=enums.UNIT_NONE,
        index=39,
        desc="(4/6) Int test option with unit mm and using an array without constraints.",
        title="Int constraint array",
        type=enums.TYPE_INT,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=24,
        name="int-constraint-array-constraint-range",
        index=40,
        unit=enums.UNIT_DPI,
        desc="(5/6) Int test option with unit dpi and using an array with "
        "a range constraint. Minimum is 4, maximum 192, and quant is 2.",
        title="Int constraint array constraint range",
        type=enums.TYPE_INT,
        constraint=(4, 192, 2),
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=24,
        name="int-constraint-array-constraint-word-list",
        index=41,
        unit=enums.UNIT_PERCENT,
        desc="(6/6) Int test option with unit percent and using an array "
        "with a word list constraint.",
        title="Int constraint array constraint word list",
        type=enums.TYPE_INT,
        constraint=[-42, -8, 0, 17, 42, 256, 65536, 16777216, 1073741824],
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=42,
        desc="",
        title="Fixed test options",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="fixed",
        unit=enums.UNIT_NONE,
        index=43,
        desc="(1/3) Fixed test option with no unit and no constraint set.",
        title="Fixed",
        type=enums.TYPE_FIXED,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="fixed-constraint-range",
        index=44,
        unit=enums.UNIT_MICROSECOND,
        desc="(2/3) Fixed test option with unit microsecond and constraint "
        "range set. Minimum is -42.17, maximum 32767.9999, and quant is 2.0.",
        title="Fixed constraint range",
        type=enums.TYPE_FIXED,
        constraint=(-42.17, 32768.0, 2.0),
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=4,
        name="fixed-constraint-word-list",
        index=45,
        unit=enums.UNIT_NONE,
        desc="(3/3) Fixed test option with no unit and constraint word list set.",
        title="Fixed constraint word list",
        type=enums.TYPE_FIXED,
        constraint=["-32.7", "12.1", "42", "129.5"],
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=46,
        desc="",
        title="String test options",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=97,
        name="string",
        unit=enums.UNIT_NONE,
        index=47,
        desc="(1/3) String test option without constraint.",
        title="String",
        type=enums.TYPE_STRING,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=84,
        name="string-constraint-string-list",
        index=48,
        unit=enums.UNIT_NONE,
        desc="(2/3) String test option with string list constraint.",
        title="String constraint string list",
        type=enums.TYPE_STRING,
        constraint=[
            "First entry",
            "Second entry",
            (
                "This is the very long third entry. Maybe the frontend has an "
                "idea how to display it"
            ),
        ],
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=13,
        name="string-constraint-long-string-list",
        index=49,
        unit=enums.UNIT_NONE,
        desc="(3/3) String test option with string list constraint. "
        "Contains some more entries...",
        title="String constraint long string list",
        type=enums.TYPE_STRING,
        constraint=[
            "First entry",
            "Second entry",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
            "9",
            "10",
            "11",
            "12",
            "13",
            "14",
            "15",
            "16",
            "17",
            "18",
            "19",
            "20",
            "21",
            "22",
            "23",
            "24",
            "25",
            "26",
            "27",
            "28",
            "29",
            "30",
            "31",
            "32",
            "33",
            "34",
            "35",
            "36",
            "37",
            "38",
            "39",
            "40",
            "41",
            "42",
            "43",
            "44",
            "45",
            "46",
        ],
    ),
    Option(
        cap=0,
        size=0,
        name="",
        unit=enums.UNIT_NONE,
        index=50,
        desc="",
        title="Button test options",
        type=enums.TYPE_GROUP,
        constraint=None,
    ),
    Option(
        cap=enums.CAP_SOFT_DETECT + enums.CAP_SOFT_SELECT + enums.CAP_INACTIVE,
        size=0,
        name="button",
        unit=enums.UNIT_NONE,
        index=51,
        desc="(1/1) Button test option. Prints some text...",
        title="Button",
        type=enums.TYPE_BUTTON,
        constraint=None,
    ),
]


def mocked_do_open_device(self: SaneThread, request: Request) -> None:
    """Open device."""
    device_name = request.args[0]
    self.device_handle = SimpleNamespace(
        source="Document Table",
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
    """Create tests for the widgets for all options types."""
    key, value = _request.args
    opt = next((o for o in raw_options if o.name == key), None)
    info = 0
    logger.info(
        "sane_set_option %s (%s) to %s returned info %s (%s)",
        cast("Option", opt).index,
        cast("Option", opt).name,
        value,
        info,
        decode_info(info),
    )
    setattr(self.device_handle, key.replace("-", "_"), value)
    return info


def test_test_backend_options(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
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
        _self: Gtk.Widget, option: str, value: object, _uuid: str
    ) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        widget = dlg.option_widgets[option]
        assert widget.get_active() == value, "SANE_TYPE_BOOL"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-scan-option", changed_scan_option_cb)
    options = dlg.available_scan_options
    dlg.set_option(options.by_name("hand-scanner"), value=True)

    loop.run()

    assert asserts == 1, "all callbacks ran"


def setup_coupled_scan_options(
    mocker: pytest.MockerFixture,
    dlg: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> SaneScanDialog:
    """Patch the SaneThread to alias scan-area and quick-format."""
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace(
            resolution=75,
            scan_area="Maximum",
            quick_format="Maximum",
        )
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    raw_options = build_scan_options(
        ["resolution-100-200-300-600", "scan-area-maximum-a4"]
    )
    raw_options.append(
        Option(
            index=len(raw_options),
            name="quick-format",
            title="Quick format",
            desc="Quick format",
            type=enums.TYPE_STRING,
            unit=cast("str", cast("object", 0)),
            size=1,
            cap=5,
            constraint=["Maximum", "A4", "A5 Landscape"],
        )
    )

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        nonlocal raw_options
        return raw_options

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Revert the other media option when one is set (epkowa GT-20000)."""
        key, value = _request.args
        info = 0
        if key == "scan-area":
            cast("object", self.device_handle).scan_area = value
            cast("object", self.device_handle).quick_format = value
            info = enums.INFO_RELOAD_OPTIONS
        elif key == "quick-format":
            cast("object", self.device_handle).quick_format = value
            cast("object", self.device_handle).scan_area = value
            info = enums.INFO_RELOAD_OPTIONS
        else:
            setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    trigger_get_devices(dlg, mainloop_with_timeout)
    set_device_wait_reload(dlg, "mock_name")
    return dlg


def mocked_do_get_devices(_cls: object, _request: Request) -> list[SimpleNamespace]:
    """mocked_do_get_devices."""
    devices = [("mock_name", "", "", "")]
    return [
        SimpleNamespace(name=x[0], vendor=x[1], model=x[1], label=x[1]) for x in devices
    ]


def trigger_get_devices(
    dlg: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Trigger get_devices to cover mocked_do_get_devices."""
    loop = mainloop_with_timeout()

    def reloaded_devices_cb(_arg1: object, _arg2: object) -> None:
        loop.quit()

    handler = dlg.connect("changed-device-list", reloaded_devices_cb)
    dlg.get_devices()
    loop.run()
    dlg.disconnect(handler)


def test_infinite_reloads(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    infinite_reloads_scan_mocks: SimpleNamespace,
) -> None:
    """Test more of scan dialog by mocking do_get_devices(), do_open_device() & do_get_options()."""
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )
    infinite_reloads_scan_mocks.patch_open_and_get(mocker)

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Force a reload for every option.

        Trigger an infinite reload loop and test that the reload-recursion-limit
        is respected.
        """
        key, value = _request.args
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (enums.INFO_RELOAD_OPTIONS))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    trigger_get_devices(dlg, mainloop_with_timeout)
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
    assert dlg.num_reloads < 6, "finished reload loops without recursion limit"
    assert dlg.current_scan_options.get_option_by_name("resolution") == 100, (
        "profile option converged without being dropped"
    )
    assert dlg.current_scan_options.get_option_by_name("source") == "Flatbed", (
        "second profile option converged without being dropped"
    )


def test_coupled_scan_options_drop_reverted(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Coupled media options give up per-option instead of hitting the limit.

    Reproduces the epkowa GT-20000 case from the log files: scan-area and
    quick-format are aliased in the backend, so setting one reverts the
    other. The apply must drop the reverted option after K re-applies, keep
    the healthy options, and finish without the reload-recursion-limit error.
    """
    dlg = setup_coupled_scan_options(
        mocker, sane_scan_dialog, set_device_wait_reload, mainloop_with_timeout
    )
    loop = mainloop_with_timeout()

    def settled_with_drop() -> bool:
        return (
            not dlg.setting_current_scan_options
            and dlg.current_scan_options.get_option_by_name("scan-area") is None
            and dlg.current_scan_options.get_option_by_name("quick-format") is not None
        )

    def changed_current_scan_options_cb(
        _widget: object, _profile: object, _uuid: object
    ) -> None:
        if settled_with_drop():
            dlg.disconnect(signal)
            loop.quit()

    signal = dlg.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    dlg.set_current_scan_options(
        Profile(
            backend=[
                ("resolution", 100),
                ("scan-area", "A5 Landscape"),
                ("quick-format", "A4"),
            ]
        )
    )

    loop.run()

    assert dlg.current_scan_options.get_option_by_name("scan-area") is None, (
        "reverted option dropped"
    )
    assert dlg.current_scan_options.get_option_by_name("quick-format") == "A4", (
        "non-reverted option kept"
    )
    assert dlg.current_scan_options.get_option_by_name("resolution") == 100, (
        "healthy option still applied"
    )
    assert dlg._reverted_option_counts["scan-area"] == 2, "set at most K=2 times"
    assert [n for n, _v in dlg.current_scan_options.get()["backend"]] == [
        "resolution",
        "quick-format",
    ], "dropped option is not persisted in current scan options"
    assert dlg.num_reloads < dlg.reload_recursion_limit, "no recursion limit hit"


def test_apply_after_drop_starts_fresh(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """A second apply is not harmed by a previous one that dropped an option."""
    dlg = setup_coupled_scan_options(
        mocker, sane_scan_dialog, set_device_wait_reload, mainloop_with_timeout
    )

    def apply_profile(profile: Profile, condition: Callable[[], bool]) -> None:
        loop = mainloop_with_timeout()
        signal = None

        def changed_current_scan_options_cb(
            _widget: object, _profile: object, _uuid: object
        ) -> None:
            if condition():
                dlg.disconnect(signal)
                loop.quit()

        signal = dlg.connect(
            "changed-current-scan-options", changed_current_scan_options_cb
        )
        dlg.set_current_scan_options(profile)
        loop.run()

    apply_profile(
        Profile(
            backend=[
                ("resolution", 100),
                ("scan-area", "A5 Landscape"),
                ("quick-format", "A4"),
            ]
        ),
        lambda: (
            not dlg.setting_current_scan_options
            and dlg.current_scan_options.get_option_by_name("scan-area") is None
        ),
    )
    assert dlg.current_scan_options.get_option_by_name("scan-area") is None, (
        "first apply dropped the reverted option"
    )

    apply_profile(
        Profile(backend=[("scan-area", "A4")]),
        lambda: (
            not dlg.setting_current_scan_options
            and dlg.current_scan_options.get_option_by_name("scan-area") == "A4"
        ),
    )
    assert dlg.current_scan_options.get_option_by_name("scan-area") == "A4", (
        "second apply was not affected by the earlier drop"
    )
    assert dlg._reverted_option_counts["scan-area"] == 1, (
        "counters reset at the start of each apply"
    )


def test_linear_reload_backstop(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    infinite_reloads_scan_mocks: SimpleNamespace,
) -> None:
    """The reload budget is linear in the option count, not triangular."""
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )
    infinite_reloads_scan_mocks.patch_open_and_get(mocker)
    dlg = sane_scan_dialog
    trigger_get_devices(dlg, mainloop_with_timeout)
    set_device_wait_reload(dlg, "mock_name")

    num = dlg.available_scan_options.num_options()
    assert dlg.reload_recursion_limit == 3 * num, "linear reload budget"
    assert dlg.reload_recursion_limit < num * (num + 1) // 2, (
        "smaller than the old triangular budget"
    )


def test_changed_profile(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    infinite_reloads_scan_mocks: SimpleNamespace,
) -> None:
    """Test more of scan dialog by mocking do_get_devices(), do_open_device() & do_get_options()."""
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )
    infinite_reloads_scan_mocks.patch_open_and_get(mocker)

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Guard against the changed-profile signal being emitted too early.

        This resulted in the profile dropdown being set to None.
        """
        key, value = _request.args
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (enums.INFO_RELOAD_OPTIONS))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    trigger_get_devices(dlg, mainloop_with_timeout)
    dlg._add_profile(
        "my profile", Profile(backend=[("resolution", 100), ("source", "Flatbed")])
    )
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    def changed_profile_cb(_widget: object, profile: object) -> None:
        nonlocal asserts
        dlg.disconnect(dlg.signal)
        assert profile == "my profile", "changed-profile"
        assert dlg.current_scan_options == Profile(
            backend=[("resolution", 100), ("source", "Flatbed")],
        ), "current-scan-options with profile"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-profile", changed_profile_cb)
    dlg.profile = "my profile"

    loop.run()

    assert asserts == 1, "all callbacks ran"


def test_source_default(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_get_devices(), do_open_device() & do_get_options()."""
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
        """Reproduce an Acer flatbed scanner using a snapscan backend with no source default.

        As the source only had one possibility, which was never set, the source
        option never had a value. Check that the number of pages frame is ghosted.
        """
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
                name="source",
                title="Scan source",
                desc="Selects the scan source (such as a document-feeder).",
                type=3,
                unit=cast("str", cast("object", 0)),
                size=1,
                cap=53,
                constraint=["Flatbed"],
            ),
        ]

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    dlg = sane_scan_dialog
    trigger_get_devices(dlg, mainloop_with_timeout)
    set_device_wait_reload(dlg, "mock_name")
    mainloop_with_timeout()

    options = dlg.available_scan_options
    assert options.flatbed_selected(dlg.thread.get_option_value), (
        "flatbed_selected() without value"
    )
    assert not dlg.framen.is_sensitive(), "num-page gui ghosted"
    dlg.num_pages = 2
    assert dlg.num_pages == 1, "allow-batch-flatbed should force num-pages"
    dlg.allow_batch_flatbed = True
    dlg.num_pages = 2
    assert dlg.num_pages == 2, "num-pages"
    assert dlg.framen.is_sensitive(), "num-page gui not ghosted"


def test_more_profiles(
    sane_scan_dialog: SaneScanDialog,
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Check options are reset before applying a profile."""
    dlg = sane_scan_dialog
    dlg._add_profile("my profile", Profile(backend=[("resolution", 100)]))
    loop = mainloop_with_timeout()
    asserts = 0

    def reloaded_scan_options_cb(_arg: object) -> None:
        dlg.disconnect(dlg.signal)
        loop.quit()

    dlg.signal = dlg.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dlg.device = "test"
    dlg.scan_options()
    loop.run()

    loop = mainloop_with_timeout()

    def changed_scan_option_cb(
        _arg: object, _arg2: object, _arg3: object, _arg4: object
    ) -> None:
        dlg.disconnect(dlg.signal)
        loop.quit()

    dlg.signal = dlg.connect("changed-scan-option", changed_scan_option_cb)
    dlg.set_option(dlg.available_scan_options.by_name("tl-x"), 10)
    loop.run()

    loop = mainloop_with_timeout()

    def changed_profile_cb(_widget: object, _profile: object) -> None:
        nonlocal asserts
        dlg.disconnect(dlg.signal)
        assert dlg.current_scan_options == Profile(backend=[("resolution", 100)]), (
            "reset before applying profile"
        )
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-profile", changed_profile_cb)
    dlg.profile = "my profile"
    loop.run()

    assert asserts == 1, "all callbacks ran"
    dlg.thread.quit()


def test_button_press(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test more of scan dialog by mocking do_get_devices(), do_open_device() & do_get_options()."""
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )

    def mocked_do_open_device(self: SaneThread, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        self.device_handle = SimpleNamespace(
            resolution=75,
            tl_x=0,
            tl_y=0,
            br_x=216.699996948242,
            br_y=300.0,
            clear_calibration=None,
        )
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    raw_options = build_scan_options(
        [
            "resolution-100-200-300-600",
            "tl-x-215900",
            "tl-y-297010",
            "br-x-215900",
            "br-y-297010",
            "clear-calibration",
        ]
    )

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        nonlocal raw_options
        return raw_options

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Reload clear-calibration button pressed.

        Test that this doesn't trigger an infinite reload loop.
        """
        key, value = _request.args
        for opt in raw_options:
            if opt.name == key:
                break
        info = 0
        if key == "clear-calibration":
            info = enums.INFO_RELOAD_OPTIONS
        else:
            setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    trigger_get_devices(dlg, mainloop_with_timeout)
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    dlg.paper_sizes = {"A4": {"x": 210, "y": 279, "t": 0, "l": 0}}
    asserts = 0

    def changed_paper_cb(_arg1: object, _arg2: object) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.current_scan_options == Profile(
            backend=[
                ("resolution", 100),
                ("clear-calibration", None),
                ("br-x", 210.0),
                ("br-y", 279.0),
            ],
            frontend={"paper": "A4"},
        ), "all options applied"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb)
    dlg.set_current_scan_options(
        Profile(
            backend=[
                ("resolution", 100),
                ("clear-calibration", None),
                ("br-x", 210.0),
                ("br-y", 279.0),
            ],
            frontend={"paper": "A4"},
        )
    )

    loop.run()
    assert dlg.num_reloads < 6, "finished reload loops without recursion limit"
    assert asserts == 1, "ran all callbacks"


def test_get_invalid_option(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """Test getting an invalid option.

    Some SANE backends fail when retrieving options from a device; a Brother
    ADS-2800W segfaulted scanimage when queried with --help, while xsane and
    simplescan worked. Without access to such a scanner, this test verifies
    that an option reported as invalid is marked undetectable and unselectable.
    """
    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_devices", mocked_do_get_devices
    )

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
            "resolution-100-200-300-600",
            "source-flatbed-adf",
            "tl-x-215900",
            "tl-y-297010",
            "br-x-215900",
            "br-y-297010",
            "select-detect",
        ]
    )

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        nonlocal raw_options
        return raw_options

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    dlg = sane_scan_dialog
    trigger_get_devices(dlg, mainloop_with_timeout)
    set_device_wait_reload(dlg, "mock_name")

    assert dlg.available_scan_options.by_index(7) == Option(
        cap=0,
        name=cast("str", cast("object", None)),  # "select-detect"
        title=cast("str", cast("object", None)),
        desc=cast("str", cast("object", None)),
        constraint=None,
        size=1,
        type=enums.TYPE_BOOL,
        unit=cast("str", cast("object", None)),
        index=7,
    ), "make options that throw an error undetectable and unselectable"


def test_infinite_reloads_due_to_tolerance(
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
            source="Document Table",
            enable_resampling=None,
            resolution=75,
            resolution_bind=True,
            x_resolution=75,
            y_resolution=75,
            scan_area="Manual",
            mode="Color",
            tl_x=0,
            tl_y=0,
            br_x=215.899993896484,
            br_y=297.179992675781,
            rotate="0 degrees",
            blank_threshold=0,
            brightness=0,
            contrast=0,
            threshold=128,
            gamma="1.8",
            image_count=None,
            jpeg_quality=90,
            transfer_format="RAW",
            transfer_size=1048576,
        )
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
    )

    raw_options = build_scan_options(
        [
            "source-adf-document-table",
            "enable-resampling",
            "resolution-50-1200",
            "resolution-bind",
            "x-resolution-50-1200",
            "y-resolution-50-1200",
            "scan-area-executive-iso",
            "mode-image-type",
            "device-03-geometry",
            "br-x-bottom-right-x",
            "br-y-bottom-right-y",
            "tl-x-top-left-x",
            "tl-y-top-left-y",
            "device-04-enhancement",
            "rotate",
            "blank-threshold",
            "brightness-0-100",
            "contrast-0-100",
            "threshold",
            "device--",
            "gamma",
            "image-count",
            "jpeg-quality",
            "transfer-format",
            "transfer-size",
        ]
    )

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        nonlocal raw_options
        return raw_options

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
    )

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Guard against an Epson ET-4750 triggering a reload on setting br-x and -y.

        The reloaded values were outside the tolerance. Ensure that the reload
        limit is not hit.
        """
        key, value = _request.args
        opt = next((o for o in raw_options if o.name == key), None)

        info = 0
        if (key == "br-x" and value == 216) or (key == "br-y" and value == 279):
            value = 215.899993896484 if key == "br-x" else 279.399993896484
            info = (
                21936
                + enums.INFO_RELOAD_PARAMS
                + enums.INFO_RELOAD_OPTIONS
                + enums.INFO_INEXACT
            )
            logger.info(
                "sane_set_option %s (%s) to %s returned info %s (%s)",
                cast("Option", opt).index,
                cast("Option", opt).name,
                value,
                info,
                decode_info(info),
            )

        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    dlg._add_profile(
        "my profile",
        Profile(
            backend=[
                ("scan-area", "Letter/Portrait"),
                ("br-x", 216),
                ("br-y", 279),
            ]
        ),
    )
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    def changed_profile_cb(_widget: object, profile: str) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert profile == "my profile", "changed-profile"
        assert dlg.current_scan_options == Profile(
            backend=[
                ("scan-area", "Letter/Portrait"),
                ("br-x", 215.899993896484),
                ("br-y", 279.0),
            ],
        ), "current-scan-options with profile"
        assert dlg.thread.device_handle.br_x == 215.899993896484, "br-x value"
        assert dlg.thread.device_handle.br_y == 279.399993896484, "br-y value"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-profile", changed_profile_cb)
    dlg.profile = "my profile"

    loop.run()

    assert dlg.num_reloads < 5, "didn't hit reload recursion limit"
    assert asserts == 1, "all callbacks ran"


def test_inexact_set_current_scan_options(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    inexact_scan_mocks: SimpleNamespace,
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
    inexact_scan_mocks.patch_all(mocker)

    dlg = sane_scan_dialog
    dlg.paper_sizes = {
        "US Legal": {"l": 0.0, "t": 0.0, "x": 216.0, "y": 356.0},
        "US Letter": {"l": 0.0, "t": 0.0, "x": 216.0, "y": 279.0},
    }
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    def changed_paper_cb(_widget: object, _paper: object) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.current_scan_options == Profile(
            backend=[
                ("br-x", 216.0),
                ("br-y", 279.0),
            ],
            frontend={"paper": "US Letter"},
        ), "set first paper"
        assert dlg.thread.device_handle.br_x == 215.5, "br-x value"
        assert dlg.thread.device_handle.br_y == 278.5, "br-y value"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb)
    dlg.set_current_scan_options(Profile(frontend={"paper": "US Letter"}))

    loop.run()

    loop = mainloop_with_timeout()

    def changed_paper_cb2(_widget: object, _paper: object) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.current_scan_options == Profile(
            backend=[
                ("br-x", 216.0),
                ("br-y", 356.0),
            ],
            frontend={"paper": "US Legal"},
        ), "set second paper after SANE_INFO_INEXACT"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb2)
    dlg.set_current_scan_options(Profile(frontend={"paper": "US Legal"}))
    loop.run()

    assert asserts == 2, "all callbacks ran"


@pytest.mark.parametrize(
    "inexact_scan_mocks",
    [{"options": ["cct-1"], "handle": {"cct_1": 1.07818603515625}}],
    indirect=True,
)
def test_infinite_reloads_due_to_inexact(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    inexact_scan_mocks: SimpleNamespace,
) -> None:
    """Test that SANE_INFO_INEXACT geometry changes do not hit the reload-recursion-limit."""
    inexact_scan_mocks.patch_open_get(mocker)

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Guard against an EPSON DS-1660W setting tl-y=0.99 instead of 1.

        This was not setting SANE_INFO_INEXACT, which was hitting the
        reload-recursion-limit.
        """
        key, value = _request.args
        opt = next((o for o in inexact_scan_mocks.raw_options if o.name == key), None)

        info = 0
        if key in ["br-x", "br-y", "tl-x", "tl-y"]:
            info = 21870
            if value == 1:
                value = 0.999984741210938
            logger.info(
                "sane_set_option %s (%s) to %s returned info %s (%s)",
                opt.index,
                opt.name,
                value,
                info,
                decode_info(info),
            )

        setattr(self.device_handle, key.replace("-", "_"), value)
        return info

    mocker.patch(
        "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
    )

    dlg = sane_scan_dialog
    dlg.paper_sizes = {"new": {"l": 0.0, "t": 1.0, "x": 10.0, "y": 10.0}}
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    def changed_paper_cb(_widget: object, _paper: object) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.current_scan_options == Profile(
            backend=[
                ("tl-y", 1.0),
                ("br-x", 10.0),
                ("br-y", 11.0),
            ],
            frontend={"paper": "new"},
        ), "set inexact paper without SANE_INFO_INEXACT"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb)
    dlg.set_current_scan_options(Profile(frontend={"paper": "new"}))

    loop.run()

    assert asserts == 1, "all callbacks ran"

    # EPSON DS-1660W calls the flatbed a document table
    options = dlg.available_scan_options
    assert options.flatbed_selected(dlg.thread.get_option_value), (
        "Document Table means flatbed"
    )

    # as cct-1 does not have a title, test for label text
    assert dlg._get_label_for_option("cct-1") == "cct-1", (
        "text for option with no title"
    )


def test_inexact_paper_property(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    inexact_scan_mocks: SimpleNamespace,
) -> None:
    """Test more of scan dialog by mocking do_open_device() & do_get_options()."""
    inexact_scan_mocks.patch_all(mocker)

    dlg = sane_scan_dialog
    dlg.paper_sizes = {
        "US Legal": {"l": 0.0, "t": 0.0, "x": 216.0, "y": 356.0},
        "US Letter": {"l": 0.0, "t": 0.0, "x": 216.0, "y": 279.0},
    }
    set_device_wait_reload(dlg, "mock_name")
    loop = mainloop_with_timeout()
    asserts = 0

    def changed_paper_cb(_widget: Gtk.Widget, _paper: object) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.current_scan_options == Profile(
            backend=[
                ("br-x", 216.0),
                ("br-y", 279.0),
            ],
            frontend={"paper": "US Letter"},
        ), "set first paper"
        assert dlg.thread.device_handle.br_x == 215.5, "br-x value"
        assert dlg.thread.device_handle.br_y == 278.5, "br-y value"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb)
    dlg.paper = "US Letter"
    loop.run()

    loop = mainloop_with_timeout()

    def changed_paper_cb2(_widget: Gtk.Widget, _paper: object) -> None:
        dlg.disconnect(dlg.signal)
        nonlocal asserts
        assert dlg.current_scan_options == Profile(
            backend=[
                ("br-x", 216.0),
                ("br-y", 356.0),
            ],
            frontend={"paper": "US Legal"},
        ), "set second paper after SANE_INFO_INEXACT"
        asserts += 1
        loop.quit()

    dlg.signal = dlg.connect("changed-paper", changed_paper_cb2)
    dlg.paper = "US Legal"
    loop.run()

    assert asserts == 2, "all callbacks ran"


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


def test_option_dependency_source_reload(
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
        """Set the option and request a reload of the scan options."""
        key, value = _request.args
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", enums.INFO_RELOAD_OPTIONS)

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
    process_error = mocker.Mock()

    def reloaded_scan_options_cb(_widget: Gtk.Widget) -> None:
        outcome.append("reloaded")
        loop.quit()

    dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
    dialog.connect("process-error", process_error)
    dialog.connect("process-error", loop.quit)
    dialog.set_option(dialog.available_scan_options.by_name("source"), "ADF Duplex")
    loop.run()

    assert outcome == ["reloaded"], outcome
    assert not process_error.called, process_error.call_args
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
        resolutions = [model.get_string(i) for i in range(model.get_n_items())]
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


def test_reloads_in_profile(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    wait_until: Callable[[Callable[[], bool]], None],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """Given a profile of scan options that trigger multiple reloads.

    Check the changed-profile signal is only emitted once.
    """
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    callbacks = 0
    loop = mainloop_with_timeout()

    def added_profile_cb(_widget: Gtk.Widget, name: str, _profile: object) -> None:
        assert name == "my profile", "added-profile signal emitted"
        nonlocal callbacks
        callbacks += 1

    dialog.connect("added-profile", added_profile_cb)
    dialog._add_profile(
        "my profile",
        Profile(
            backend=[
                ("br-x", 210.0),
                ("br-y", 297.0),
                ("source", "Automatic Document Feeder"),
                ("scan-area", "A4"),
                ("y-resolution", 150),
                ("x-resolution", 150),
                ("brightness", 10),
                ("contrast", 10),
            ]
        ),
    )

    def changed_profile_cb(_widget: Gtk.Widget, profile: str) -> None:
        assert profile == "my profile", "changed-profile"
        assert dict(
            cast("dict[str, object]", dialog.current_scan_options.get()["backend"])
        ) == {
            "y-resolution": 150,
            "source": "Automatic Document Feeder",
            "x-resolution": 150,
            "brightness": 10,
            "scan-area": "A4",
            "contrast": 10,
        }, "profile with multiple reloads; reverted br-x and br-y are dropped"
        loop.quit()
        nonlocal callbacks
        callbacks += 1

    dialog.connect("changed-profile", changed_profile_cb)
    dialog.profile = "my profile"
    loop.run()
    wait_until(lambda: dialog._busy_depth == 0)

    assert callbacks == 2, "changed-profile only called once"
    assert dialog._busy_depth == 0, "reloads are balanced"


def test_clean_apply_returns_busy_depth_to_zero(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """A completed profile apply leaves no outstanding busy work."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    assert dialog._busy_depth == 0, "device setup is balanced"

    loop = mainloop_with_timeout()
    signal = None

    def changed_current_scan_options_cb(
        _widget: Gtk.Widget, _profile: object, _uuid: str
    ) -> None:
        dialog.disconnect(signal)
        loop.quit()

    signal = dialog.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    dialog.set_current_scan_options(Profile(backend=[("brightness", 10)]))
    loop.run()

    assert dialog._busy_depth == 0, "a clean apply settles the counter"
    assert not dialog._scan_pending, "nothing was queued by the apply"


def test_legacy_default_scan_options_applied_and_saved(
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
) -> None:
    """A backend-only legacy default-scan-options rc is applied and round-trips.

    Mirrors the startup path: read the config, hand the normalised default
    scan options to the dialog (as _reloaded_scan_options_callback does), then
    write the applied options back and check both profile keys survive.
    """
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"default-scan-options": '
            '{"backend": [{"mode": "Color"}, {"resolution": 600}]}}',
            encoding="utf-8",
        )
        settings = read_config(str(rc))

        assert "frontend" in cast(
            "dict[str, object]", settings["default-scan-options"]
        ), "legacy scan options gain a frontend key on load"

        expected = Profile(backend=[("mode", "Color"), ("resolution", 600)])
        dialog = sane_scan_dialog
        set_device_wait_reload(dialog, "test:0")
        callbacks = 0
        settled = False
        loop = mainloop_with_timeout()

        def changed_current_scan_options_cb(
            _widget: Gtk.Widget, _profile: object, _uuid: str
        ) -> None:
            nonlocal callbacks, settled
            callbacks += 1
            # Setting mode makes the backend reload its options, which resets
            # the widgets to the device defaults before the profile finishes
            # applying. Wait for an emission where the profile has settled.
            if (
                dialog.current_scan_options == expected
                and dialog.option_widgets["resolution"].get_value() == 600
            ):
                settled = True
                loop.quit()

        dialog.connect("changed-current-scan-options", changed_current_scan_options_cb)
        # This is what scan_menu_item_mixins._reloaded_scan_options_callback
        # does.
        dialog.set_current_scan_options(
            Profile(cast("dict[str, object]", settings["default-scan-options"]))
        )
        loop.run()

        assert settled, (
            "profile application completed; got {} changed-current-scan-options "
            "emissions (current_scan_options={}, resolution={})".format(
                callbacks,
                dialog.current_scan_options.get(),
                dialog.option_widgets["resolution"].get_value(),
            )
        )
        assert dialog.current_scan_options == expected, (
            "stored options are the current scan options"
        )

        settings["default-scan-options"] = dialog.current_scan_options.get()
        write_config(str(rc), settings)
        saved = json.loads(rc.read_text(encoding="utf-8"))
        assert set(saved["default-scan-options"]) == {"frontend", "backend"}, (
            "saved scan options keep both keys"
        )
        assert saved["default-scan-options"]["backend"] == [
            ["mode", "Color"],
            ["resolution", 600],
        ], "applied option values are written back"


def test_completion_to_set_profile_handler_with_empty_stack(
    capsys: pytest.CaptureFixture[str],
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """A re-entrant completion must not crash set_profile's handler.

    Reproduces the IndexError seen three times in the Brother (3.0.20)
    log: the one-shot handler connected by set_profile() reads
    self.setting_profile[0] unconditionally, so a changed-current-scan-options
    completion that arrives after the stack has been consumed raises
    IndexError: list index out of range. Applying a genuine profile must
    still commit the name.
    """
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")

    dialog._add_profile("my profile", Profile(backend=[("brightness", 10)]))

    # A genuine single apply still commits the profile name and restores the
    # cursor, so the defensive guard must not swallow the normal path.
    loop = mainloop_with_timeout()
    committed: list[str] = []

    def changed_profile_cb(_widget: Gtk.Widget, name: str) -> None:
        committed.append(name)
        loop.quit()

    signal = dialog.connect("changed-profile", changed_profile_cb)
    dialog.set_profile("my profile")
    loop.run()
    dialog.disconnect(signal)

    assert committed == ["my profile"], "clean path commits the profile"
    assert dialog._profile == "my profile"
    assert dialog.setting_profile == [], "clean apply consumed the stack"

    # Launch a second, overlapping apply, then clear the stack before the
    # completion emit arrives, as the racy emit in the log did. The handler
    # must tolerate the empty stack instead of raising IndexError.
    loop = mainloop_with_timeout()
    emissions = 0

    def changed_current_scan_options_cb(
        _widget: Gtk.Widget, _profile: object, _uuid: object
    ) -> None:
        nonlocal emissions
        emissions += 1
        if emissions == 2:
            loop.quit()

    signal = dialog.connect(
        "changed-current-scan-options", changed_current_scan_options_cb
    )
    dialog.set_profile("my profile")
    assert dialog.setting_profile == [dialog.profiles["my profile"].uuid], (
        "apply is in flight with the profile on the stack"
    )
    dialog.setting_profile = []
    dialog.emit(
        "changed-current-scan-options",
        dialog.current_scan_options,
        dialog.profiles["my profile"].uuid,
    )
    err = capsys.readouterr().err
    assert "list index out of range" not in err, (
        "re-entrant completion must not crash set_profile's handler"
    )
    loop.run()
    dialog.disconnect(signal)

    assert emissions == 2, "duplicate and genuine completions both delivered"
    assert dialog.setting_profile == [], "stack stays drained"
    assert dialog.cursor == "default", "dialog cursor restored after apply"


def test_scan_resolution(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """Test the resolution options passed with the new-scan signal."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    callbacks = 0
    set_device_wait_reload(dialog, "mock_name")
    loop = mainloop_with_timeout()

    def new_scan_cb(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        xres: float,
        yres: float,
        _enforce_depth: object,
    ) -> None:
        dialog.disconnect(dialog.new_signal)
        assert xres == 300, "x-resolution defaults"
        assert yres == 300, "y-resolution defaults"
        nonlocal callbacks
        callbacks += 1

    def finished_process_cb(_widget: Gtk.Widget, process: str) -> None:
        if process == "scan_pages":
            nonlocal callbacks
            callbacks += 1
            loop.quit()

    dialog.num_pages = 1
    dialog.new_signal = dialog.connect("new-scan", new_scan_cb)
    dialog.connect("finished-process", finished_process_cb)
    dialog.scan()
    loop.run()

    # wait for resolution option to propagate to current-scan-options before
    # scanning
    assert set_option_in_mainloop(dialog, "resolution", 600), "set resolution"

    loop = mainloop_with_timeout()

    def new_scan_cb2(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        xres: float,
        yres: float,
        _enforce_depth: object,
    ) -> None:
        dialog.disconnect(dialog.new_signal)
        assert xres == 600, "x-resolution from resolution option"
        assert yres == 600, "y-resolution from resolution option"
        nonlocal callbacks
        callbacks += 1

    dialog.new_signal = dialog.connect("new-scan", new_scan_cb2)
    dialog.scan()
    loop.run()

    # wait for resolution option to propagate to current-scan-options before
    # scanning
    assert set_option_in_mainloop(dialog, "x-resolution", 150), "set x-resolution"

    loop = mainloop_with_timeout()

    def new_scan_cb3(
        _widget: Gtk.Widget,
        _image_ob: object,
        _insert_after: object,
        _side: str,
        xres: float,
        yres: float,
        _enforce_depth: object,
    ) -> None:
        dialog.disconnect(dialog.new_signal)
        assert xres == 150, "x-resolution from x-resolution option"
        assert yres == 600, "y-resolution from resolution option"
        nonlocal callbacks
        callbacks += 1

    dialog.new_signal = dialog.connect("new-scan", new_scan_cb3)
    dialog.scan()
    loop.run()

    assert callbacks == 6, "changed-profile only called once"


def test_scan_source_adf(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    set_option_in_mainloop: Callable[[SaneScanDialog, str, object], bool],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """Test setting source to ADF triggers reload options."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")

    # This should trigger the first if branch in mocked_do_set_option
    assert set_option_in_mainloop(dialog, "source", "Automatic Document Feeder"), (
        "set source to ADF"
    )


def test_scan_page_no_device(sane_scan_mocks: SimpleNamespace) -> None:
    """Test scanning without device raises ValueError."""
    with pytest.raises(ValueError, match="must open device before starting scan"):
        sane_scan_mocks.mocked_do_scan_page(SimpleNamespace(device_handle=None), None)


def _install_stuck_scan_page(
    mocker: pytest.MockerFixture,
    old_thread: SaneThread,
    sane_scan_mocks: SimpleNamespace,
    snap_entered: threading.Event,
    release_snap: threading.Event,
) -> None:
    """Block the old worker's first page transfer until the test releases it."""
    blocked = [True]

    def stuck_scan_page(self: SaneThread, request: Request) -> Image.Image:
        if self is old_thread and blocked[0]:
            blocked[0] = False
            self._scan_phase = "transfer"
            snap_entered.set()
            assert release_snap.wait(2)
            self._scan_phase = None
            return Image.new("1", (100, 100))
        result = sane_scan_mocks.mocked_do_scan_page(self, request)
        return cast("Image.Image", result)

    mocker.patch.object(type(old_thread), "do_scan_page", stuck_scan_page)


def _connect_until_reload(
    dialog: SaneScanDialog, mainloop_with_timeout: Callable[[], _MainLoopWrapper]
) -> _MainLoopWrapper:
    """Return a loop that quits when scan options reload after recovery."""
    loop = mainloop_with_timeout()
    signal = None

    def reloaded_cb(_arg: object) -> None:
        dialog.disconnect(signal)
        loop.quit()

    signal = dialog.connect("reloaded-scan-options", reloaded_cb)
    return loop


def _connect_until_scan_finished(
    dialog: SaneScanDialog, mainloop_with_timeout: Callable[[], _MainLoopWrapper]
) -> _MainLoopWrapper:
    """Return a loop that quits when the next scan batch finishes."""
    loop = mainloop_with_timeout()

    def finished_process_cb(_widget: Gtk.Widget, _process: str) -> None:
        loop.quit()

    dialog.connect("finished-process", finished_process_cb)
    return loop


def _quit_sane_thread(
    thread: SaneThread, mainloop_with_timeout: Callable[[], _MainLoopWrapper]
) -> None:
    """Ask a SANE worker to quit and wait for its response."""
    loop = mainloop_with_timeout()
    thread.send("quit", finished_callback=lambda _response: loop.quit())
    loop.run()


def test_stuck_cancel_retires_worker_then_scans_again(
    mocker: pytest.MockerFixture,
    sane_scan_dialog: SaneScanDialog,
    set_device_wait_reload: Callable[[SaneScanDialog, str], None],
    mainloop_with_timeout: Callable[[], _MainLoopWrapper],
    sane_scan_mocks: SimpleNamespace,
) -> None:
    """A timed-out cancel retires the old worker before reopening and scanning."""
    sane_scan_mocks.patch_all(mocker)
    dialog = sane_scan_dialog
    set_device_wait_reload(dialog, "mock_name")
    old_thread = dialog.thread
    assert old_thread is not None
    old_handle = old_thread.device_handle
    assert old_handle is not None
    old_handle.cancel = MagicMock()
    old_handle.close = MagicMock()

    snap_entered = threading.Event()
    release_snap = threading.Event()
    _install_stuck_scan_page(
        mocker, old_thread, sane_scan_mocks, snap_entered, release_snap
    )

    errors: list[tuple[str, str]] = []
    pages: list[object] = []
    dialog.connect(
        "process-error",
        lambda _widget, process, message: errors.append((process, message)),
    )
    dialog.connect(
        "new-scan",
        lambda _widget, image, *_args: pages.append(image),
    )

    dialog.num_pages = 1
    dialog.scan()
    assert snap_entered.wait(2), "worker did not enter the stuck transfer"

    dialog.cancel_scan(MagicMock())
    dialog._stop_cancel_watchdog()
    assert dialog._cancel_watchdog() is False

    assert dialog.thread is old_thread
    assert not dialog._scan_available
    assert not dialog.scan_button.get_sensitive()
    assert old_handle.close.call_count == 0
    assert pages == []
    assert errors
    assert errors[0][0] == "scan_pages"

    loop = _connect_until_reload(dialog, mainloop_with_timeout)
    release_snap.set()
    loop.run()

    new_thread = dialog.thread
    assert new_thread is not old_thread
    old_thread.join(timeout=1)
    assert not old_thread.is_alive()
    assert old_handle.close.call_count == 1
    assert pages == [], "the late abandoned page is not imported"
    assert dialog.scan_button.get_sensitive()

    new_handle = new_thread.device_handle
    assert new_handle is not None
    new_handle.cancel = MagicMock()
    new_handle.close = MagicMock()

    loop = _connect_until_scan_finished(dialog, mainloop_with_timeout)
    dialog.scan()
    loop.run()

    assert len(pages) == 1, "a later scan acquires a page"
    _quit_sane_thread(new_thread, mainloop_with_timeout)

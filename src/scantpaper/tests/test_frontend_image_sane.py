"""test frontend/image_sane.py."""

from __future__ import annotations

import logging
import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import pytest
from gi.repository import GLib
from PIL import Image
from typing_extensions import override

from scantpaper.basethread import ResponseType
from scantpaper.const import IN_PROCESS_WAIT_MS
from scantpaper.frontend import enums
from scantpaper.frontend.image_sane import SaneThread
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.tests.scan_mocks import FakeTimerGLib

if TYPE_CHECKING:
    from scantpaper.basethread import Response


pytestmark = pytest.mark.integration


class FeederEmptyError(Exception):
    """Raised when a document feeder has no more pages to scan."""


class DeviceError(Exception):
    """Raised to emulate a SANE device failure during scanning."""


class FakeBrscan5Device:
    """Emulate a backend with brscan5-style frame prefetching.

    The feeder starts successfully while pages remain buffered, otherwise it
    fails like a feeder that has run out of paper. Calling cancel() drops any
    prefetched-but-unread frames, mirroring ``sane_cancel()`` discarding the
    backend's buffer. Flatbed mode refills the glass on every ``start()``.
    """

    def __init__(
        self, frames: list[int] | None = None, *, refill: bool = False
    ) -> None:
        """Initialise FeederEmptyError."""
        self.buffered = list(frames) if frames is not None else []
        self.refill = refill
        self.page_counter = 0
        self.cancel_calls = 0
        self.start_calls = 0
        self.snap_no_cancel = []
        self.error_on_frame = None
        self.block_after_first = False
        self.slow_event = threading.Event()
        self.cancel_event = threading.Event()

    def start(self) -> None:
        """Start a page: flatbed refills the glass, feeder runs out when empty."""
        if self.refill:
            self.page_counter += 1
            self.buffered.append(self.page_counter)
        if not self.buffered:
            msg = "Document feeder out of documents"
            raise FeederEmptyError(msg)
        self.start_calls += 1
        # a transfer intentionally interrupted by cancel() is not a fresh start
        self.cancel_event.clear()

    def get_parameters(self) -> tuple[str, int, tuple[int, int], int, int]:
        """Report scan parameters with a small but positive line count."""
        return ("color", 1, (100, 10), 8, 30)

    def snap(self, *, no_cancel: bool = False, progress: object = None) -> int:
        """Read the next buffered frame, optionally blocking to emulate a transfer."""
        del progress
        self.snap_no_cancel.append(no_cancel)
        frame = self.buffered.pop(0)
        if self.block_after_first:
            self.block_after_first = False
            # block until either the transfer completes (slow_event) or a
            # cancel arrives from another thread (cancel_event)
            while not self.slow_event.wait(0.05):
                if self.cancel_event.is_set():
                    msg = "SANE_STATUS_CANCELLED"
                    raise DeviceError(msg)
        if frame == self.error_on_frame:
            msg = "SANE device exploded"
            raise DeviceError(msg)
        if not no_cancel:
            self.cancel()
        return frame

    def cancel(self) -> None:
        """cancel: drop any prefetched-but-unread frames."""
        self.cancel_calls += 1
        self.buffered.clear()
        self.cancel_event.set()


class CancelRaisesDevice(FakeBrscan5Device):
    """emulate a backend whose cross-thread cancel() raises before cancelling."""

    @override
    def cancel(self) -> None:
        """Cancel."""
        super().cancel()
        msg = "Invalid argument"
        raise DeviceError(msg)


class SetupCancelDevice:
    """Device whose setup call can block until a cancel arrives."""

    def __init__(self, thread: SaneThread, block_stage: str | None = None) -> None:
        """Initialise with the owning thread and optional blocking stage."""
        self.thread = thread
        self.block_stage = block_stage
        self.entered = threading.Event()
        self.release = threading.Event()
        self.phases: list[str | None] = []
        self.snap_calls = 0
        self.cancel_calls = 0
        self.cancel_threads: list[int] = []

    def _block(self, stage: str) -> None:
        self.phases.append(self.thread._scan_phase)
        if self.block_stage == stage:
            self.entered.set()
            assert self.release.wait(2), f"{stage} was not released"

    def start(self) -> None:
        """Record the setup phase and optionally block there."""
        self._block("start")

    def get_parameters(self) -> tuple[str, int, tuple[int, int], int, int]:
        """Record the setup phase and return valid scan parameters."""
        self._block("get_parameters")
        return ("color", 1, (100, 10), 8, 30)

    def snap(self, *, no_cancel: bool = False, progress: object = None) -> object:
        """Record the transfer phase and return a dummy page."""
        del no_cancel, progress
        self.snap_calls += 1
        self.phases.append(self.thread._scan_phase)
        return object()

    def cancel(self) -> None:
        """Record the calling thread."""
        self.cancel_calls += 1
        self.cancel_threads.append(threading.get_ident())


class StuckDevice(FakeBrscan5Device):
    """Fake backend that ignores cancel until the transfer is released."""

    def __init__(self, frames: list[int] | None = None) -> None:
        """Initialise the blocking device."""
        super().__init__(frames=frames)
        self.snap_entered = threading.Event()
        self.release_snap = threading.Event()
        self.close_calls = 0
        self.close_threads: list[int] = []
        self.cancel_threads: list[int] = []

    @override
    def snap(self, *, no_cancel: bool = False, progress: object = None) -> int:
        """Block in the transfer until the test releases it."""
        del progress
        self.snap_no_cancel.append(no_cancel)
        self.snap_entered.set()
        assert self.release_snap.wait(2), "transfer was not released"
        return self.buffered.pop(0)

    @override
    def cancel(self) -> None:
        """Ignore cancel and record the calling thread."""
        self.cancel_calls += 1
        self.cancel_threads.append(threading.get_ident())

    def close(self) -> None:
        """Record the thread that closed the device."""
        self.close_calls += 1
        self.close_threads.append(threading.get_ident())


def _open_fake_device(thread: SaneThread, fake: FakeBrscan5Device) -> None:
    """Open a fake SANE device and run the main loop until it is open."""
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    with patch("sane.open", return_value=fake):
        thread.open_device(device_name="fake", finished_callback=lambda _r: mlp.quit())
        mlp.run()


def _quit_thread(thread: SaneThread) -> None:
    """Quit a test worker and drain its terminal response."""
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=lambda _r: mlp.quit())
    mlp.run()


class MockDevice:
    """Custom mock device class to avoid MagicMock hasattr issues and ensure structure."""

    def __init__(self) -> None:
        """Initialize mock device with options and dev mock."""
        self.opt = {}
        self.dev = MagicMock()
        # Initial setup for first reload test
        # We need __load_option_dict for hasattr check
        self.__dict__["__load_option_dict"] = MagicMock()
        # And _SaneThread__load_option_dict because SaneThread mangles the call
        self.__dict__["_SaneThread__load_option_dict"] = self.__dict__[
            "__load_option_dict"
        ]

    def close(self) -> None:
        """Mock close method."""


def test_error_handling() -> None:
    """Test frontend/image_sane.py."""
    thread = SaneThread()
    thread.start()

    asserts = 0

    def scan_error_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "scan_page", (
            "scan_page without opening device"
        )
        assert response.status == "must open device before starting scan", (
            "scan_error_callback status"
        )
        asserts += 1

    thread.scan_page(error_callback=scan_error_callback)
    thread.send("quit", finished_callback=lambda _: mlp.quit())
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    mlp.run()
    assert asserts == 1, "checked all expected responses #1"


def test_get_devices() -> None:
    """Test frontend/image_sane.py #2."""
    thread = SaneThread()
    thread.start()

    asserts = 0

    def get_devices_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "get_devices", (
            "get_devices_finished_callback"
        )
        assert isinstance(response.info, list), "get_devices_finished_callback"
        asserts += 1

    thread.get_devices(finished_callback=get_devices_callback)
    thread.send("quit", finished_callback=lambda _: mlp.quit())
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    mlp.run()
    assert asserts == 1, "checked all expected responses #2"


def _check_scan_response(response: Response, *labels: str) -> None:
    """Assert a scan_page response contains an image of non-zero size."""
    assert isinstance(response.info, Image.Image), labels[0]
    assert response.info.size[0] > 0, labels[1]
    assert response.info.size[1] > 0, labels[2]


def test_open_and_scan_pages() -> None:
    """Test frontend/image_sane.py #3."""
    thread = SaneThread()
    thread.start()

    asserts = 0

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def open_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "open_device", "open_callback"
        asserts += 1
        mlp.quit()

    thread.open_device(device_name="test", finished_callback=open_callback)
    mlp.run()
    assert thread.device_name == "test", "set device_name"
    assert asserts == 1, "checked all expected responses #3"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def scan_page_finished_callback(response: Response) -> None:
        nonlocal asserts
        _check_scan_response(
            response,
            "scan_page finished_callback returned image",
            "scan_page finished_callback image width",
            "scan_page finished_callback image height",
        )
        asserts += 1
        mlp.quit()

    thread.scan_page(finished_callback=scan_page_finished_callback)
    mlp.run()
    assert asserts == 2, "checked all expected responses #4"

    def new_page_callback(image: Image.Image) -> None:
        nonlocal asserts
        assert isinstance(image, Image.Image), (
            "scan_page finished_callback returned image"
        )
        assert image.size[0] > 0, "scan_page finished_callback image width"
        assert image.size[1] > 0, "scan_page finished_callback image height"
        asserts += 1

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def scan_pages_finished_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "scan_page", "scan_pages_finished_callback"
        assert thread.num_pages_scanned == 2, "scanned 2 pages"
        asserts += 1
        mlp.quit()

    thread.scan_pages(
        num_pages=2,
        new_page_callback=new_page_callback,
        finished_callback=scan_pages_finished_callback,
    )
    mlp.run()
    assert asserts == 5, "checked all expected responses #5"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def open_again_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "open_device", "open without closing"
        asserts += 1
        mlp.quit()

    thread.open_device(device_name="test", finished_callback=open_again_callback)
    thread.send("quit")
    mlp.run()
    assert asserts == 6, "checked all expected responses #6"


def test_get_and_set_options() -> None:
    """Test frontend/image_sane.py #4."""
    thread = SaneThread()
    thread.start()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    asserts = 0

    def get_options_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "get_options", "get_options"
        assert isinstance(response.info, list), "get_options return a list of options"
        assert response.info[21][1] == "enable-test-options"
        asserts += 1
        mlp.quit()

    thread.open_device(device_name="test")
    thread.get_options(finished_callback=get_options_callback)
    mlp.run()
    assert asserts == 1, "checked all expected responses #7"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def get_option_callback(response: Response) -> None:
        nonlocal asserts
        assert response.info == 0, "enable-test-options defaults to False"
        asserts += 1
        mlp.quit()

    thread.get_option("enable-test-options", finished_callback=get_option_callback)
    mlp.run()
    assert asserts == 2, "checked all expected responses #8"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.set_option(
        "enable-test-options",
        value=True,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def get_option_callback2(response: Response) -> None:
        nonlocal asserts
        assert response.info == 1, "enable-test-options now True"
        asserts += 1
        mlp.quit()

    thread.get_option("enable-test-options", finished_callback=get_option_callback2)
    mlp.run()
    assert asserts == 3, "checked all expected responses #9"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def close_device_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "close_device", "close_device"
        asserts += 1
        mlp.quit()

    thread.close_device(finished_callback=close_device_callback)
    mlp.run()
    assert thread.device_handle is None, "closed device"
    thread.send("quit")
    assert asserts == 4, "checked all expected responses #10"


def test_set_option_readonly_and_inactive() -> None:
    """Test frontend/image_sane.py edge cases part 1."""
    thread = SaneThread()
    thread.start()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    asserts = 0

    # Open device
    def open_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "open_device"
        asserts += 1
        mlp.quit()

    thread.open_device(device_name="test", finished_callback=open_callback)
    mlp.run()
    assert asserts == 1, "opened device"

    # 1. Read-only attribute
    def error_callback_readonly(response: Response) -> None:
        nonlocal asserts
        assert "Read-only attribute: dev" in cast("str", response.status)
        asserts += 1
        mlp.quit()

    thread.set_option("dev", "foo", error_callback=error_callback_readonly)
    mlp.run()
    assert asserts == 2, "checked read-only attribute"

    # 2. Inactive option
    def error_callback_inactive(response: Response) -> None:
        nonlocal asserts
        assert "Inactive option: three_pass" in cast("str", response.status)
        asserts += 1
        mlp.quit()

    thread.set_option("three-pass", value=True, error_callback=error_callback_inactive)
    mlp.run()
    assert asserts == 3, "checked inactive option"

    thread.send("quit", finished_callback=lambda _: mlp.quit())
    mlp.run()


def test_set_option_nonexistent_fixed_and_enable() -> None:
    """Test frontend/image_sane.py edge cases part 2."""
    thread = SaneThread()
    thread.start()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    asserts = 0

    # Open device
    def open_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "open_device"
        asserts += 1
        mlp.quit()

    thread.open_device(device_name="test", finished_callback=open_callback)
    mlp.run()

    # 3. Non-existent option
    def finished_callback_nonexistent(response: Response) -> None:
        nonlocal asserts
        assert response.info == 0
        asserts += 1
        mlp.quit()

    thread.set_option(
        "nonexistent-opt", 123, finished_callback=finished_callback_nonexistent
    )
    mlp.run()
    assert asserts == 2, "checked nonexistent option"

    # 4. Enable test options
    def finished_callback_enable(response: Response) -> None:
        nonlocal asserts
        assert isinstance(response.info, int)
        asserts += 1
        mlp.quit()

    thread.set_option(
        "enable-test-options", value=True, finished_callback=finished_callback_enable
    )
    mlp.run()
    assert asserts == 3, "enabled test options"

    # 5. Fixed type conversion
    def finished_callback_fixed(response: Response) -> None:
        nonlocal asserts
        assert isinstance(response.info, int)
        asserts += 1
        mlp.quit()

    thread.set_option("fixed", 42, finished_callback=finished_callback_fixed)
    mlp.run()
    assert asserts == 4, "checked fixed type conversion"

    thread.send("quit", finished_callback=lambda _: mlp.quit())
    mlp.run()


def _make_test_options() -> dict[str, SimpleNamespace]:
    """Return a dict of mock SANE options for the mock-device option reload tests."""
    opt_group = SimpleNamespace(
        name="group-option",
        type=enums.TYPE_GROUP,
        cap=enums.CAP_SOFT_SELECT,
        index=1,
    )
    opt_unsettable = SimpleNamespace(
        name="unsettable-option",
        type=enums.TYPE_BOOL,
        cap=enums.CAP_SOFT_DETECT,  # Not SOFT_SELECT (1)
        index=2,
    )
    opt_reload = SimpleNamespace(
        name="reload-option",
        type=enums.TYPE_BOOL,
        cap=enums.CAP_SOFT_SELECT,
        index=3,
    )
    return {
        "group_option": opt_group,
        "unsettable_option": opt_unsettable,
        "reload_option": opt_reload,
    }


def _set_option_side_effect(index: int, _value: object) -> int:
    """Side effect for mock SANE set_option that triggers a reload."""
    del index
    return cast("int", (enums.INFO_RELOAD_OPTIONS))


def test_mock_device_option_reloads() -> None:
    """Test with mocked device for specific edge cases."""
    with patch("sane.open") as mock_open:
        mock_dev_instance = MockDevice()
        mock_open.return_value = mock_dev_instance
        mock_dev_instance.opt = _make_test_options()

        mock_dev_instance.dev.set_option.side_effect = _set_option_side_effect

        thread = SaneThread()
        thread.start()

        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        asserts = 0

        # Open device (mocks sane.open)
        def open_cb(response: Response) -> None:
            nonlocal asserts
            assert response.request.process == "open_device"
            asserts += 1
            mlp.quit()

        thread.open_device("mock_device", finished_callback=open_cb)
        mlp.run()

        # 1. Test Group Option
        def error_cb_group(response: Response) -> None:
            nonlocal asserts
            assert "Groups don't have values: group_option" in cast(
                "str", response.status
            )
            asserts += 1
            mlp.quit()

        thread.set_option("group-option", "val", error_callback=error_cb_group)
        mlp.run()

        # 2. Test Unsettable Option
        def error_cb_unsettable(response: Response) -> None:
            nonlocal asserts
            assert "Option can't be set by software: unsettable_option" in cast(
                "str", response.status
            )
            asserts += 1
            mlp.quit()

        thread.set_option(
            "unsettable-option", value=True, error_callback=error_cb_unsettable
        )
        mlp.run()

        # 3. Test Reload Option with __load_option_dict
        def finished_cb_reload(_response: Response) -> None:
            nonlocal asserts
            asserts += 1
            mlp.quit()

        thread.set_option(
            "reload-option", value=True, finished_callback=finished_cb_reload
        )
        mlp.run()

        mock_dev_instance.__dict__["__load_option_dict"].assert_called_once()

        # Reset for next part
        mock_dev_instance.dev.set_option.reset_mock()
        mock_dev_instance.dev.set_option.side_effect = _set_option_side_effect

        # 4. Test Reload Option with _SaneDev__load_option_dict
        # Remove __load_option_dict and aliases
        del mock_dev_instance.__dict__["__load_option_dict"]
        del mock_dev_instance.__dict__["_SaneThread__load_option_dict"]

        mock_dev_instance.__dict__["_SaneDev__load_option_dict"] = MagicMock()

        thread.set_option(
            "reload-option", value=False, finished_callback=finished_cb_reload
        )
        mlp.run()

        mock_dev_instance.__dict__["_SaneDev__load_option_dict"].assert_called_once()

        assert asserts == 5

        thread.send("quit", finished_callback=lambda _: mlp.quit())
        mlp.run()


def test_close_device_not_open() -> None:
    """Test do_close_device when device is not open."""
    thread = SaneThread()
    thread.start()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    asserts = 0

    def data_callback(response: Response) -> None:
        nonlocal asserts
        assert response.info == "Ignoring close_device() call - no device open."
        asserts += 1

    def finished_callback(response: Response) -> None:
        nonlocal asserts
        assert response.request.process == "close_device"
        asserts += 1
        mlp.quit()

    thread.close_device(
        data_callback=data_callback, finished_callback=finished_callback
    )
    mlp.run()

    assert asserts == 2
    thread.send("quit", finished_callback=lambda _: mlp.quit())
    mlp.run()


def test_cancel_empties_queue() -> None:
    """Test cancel() empties the requests queue."""
    thread = SaneThread()
    # Don't start the thread yet, so requests stay in the queue

    thread.get_devices()
    thread.get_devices()
    assert thread.requests.qsize() == 2

    thread.cancel()

    # cancel() drains each existing request (notifying its requester), then
    # send("cancel") puts 1 request in the queue.
    assert thread.requests.qsize() == 1

    request = thread.requests.get()
    assert request.process == "cancel"


def test_queued_job_reports_cancelled(mocker: pytest.MockerFixture) -> None:
    """A cancel drops a queued scan-job and notifies its requester via cancelled_callback."""
    thread = SaneThread()
    finished_cb = mocker.Mock()
    cancelled_calls = []

    def cancelled_cb(_response: Response) -> None:
        cancelled_calls.append(_response)
        mlp.quit()

    # Queue a request and cancel it before the worker thread is started, so
    # the request is guaranteed to still be queued when the cancel drains it.
    uid = thread.get_options(
        finished_callback=finished_cb, cancelled_callback=cancelled_cb
    )
    thread.cancel()
    thread.start()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    mlp.run()

    assert cancelled_calls, "dropped request reported cancelled"
    finished_cb.assert_not_called()
    assert uid not in thread.callbacks, "cancelled request removed from the registry"

    thread.send("quit", finished_callback=lambda _response: mlp.quit())
    mlp.run()


def test_quit_handles_sane_exit_exception() -> None:
    """Test do_quit handles exception from sane.exit()."""
    with patch("sane.exit") as mock_exit:
        # Make sane.exit() raise an exception
        mock_exit.side_effect = RuntimeError("sane.exit() failed")

        thread = SaneThread()
        thread.start()

        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

        def open_callback(response: Response) -> None:
            assert response.request.process == "open_device"
            mlp.quit()

        # Open a device to ensure sane is initialized
        thread.open_device(device_name="test", finished_callback=open_callback)
        mlp.run()

        # Quit should handle the exception from sane.exit() gracefully
        thread.send("quit", finished_callback=lambda _: mlp.quit())
        mlp.run()

        # Verify sane.exit() was called and the exception was handled
        mock_exit.assert_called_once()


def test_get_option_value_timeout() -> None:
    """get_option_value raises TimeoutError when the worker does not respond in time."""
    thread = SaneThread()
    thread.start()
    # Replace the worker-side handler with one that never sets the completion
    # event, so the blocking wait must time out.
    with (
        patch.object(thread, "do_get_option_blocking", lambda _request: None),
        pytest.raises(TimeoutError),
    ):
        thread.get_option_value(
            "enable-test-options", timeout=cast("int", cast("object", 0.05))
        )
    thread.send("quit")
    thread.join(timeout=1)


def _run_with_fake(
    fake: FakeBrscan5Device, scan_kwargs: object
) -> tuple[SaneThread, list[int], list[str]]:
    """Open a fake device, run scan_pages with the given kwargs, then quit."""
    thread = SaneThread()
    thread.start()

    pages = []
    errors = []

    def new_page(image: object) -> None:
        pages.append(cast("int", image))

    def error(response: Response) -> None:
        errors.append(cast("str", response.status))
        mlp.quit()

    def quit_mlp(_response: Response) -> None:
        mlp.quit()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    with patch("sane.open", return_value=fake):
        thread.open_device(device_name="fake", finished_callback=quit_mlp)
        mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        new_page_callback=new_page,
        error_callback=error,
        finished_callback=quit_mlp,
        cancel_between_pages=cast(
            "bool", scan_kwargs.get("cancel_between_pages", False)
        ),
        **{k: v for k, v in scan_kwargs.items() if k != "cancel_between_pages"},
    )
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=quit_mlp)
    mlp.run()
    return thread, pages, errors


def test_duplex_feeder_imports_both_sides() -> None:
    """Regression test for issue #73: a duplex feeder imports both sides."""
    fake = FakeBrscan5Device(frames=[1, 2])
    _thread, pages, _errors = _run_with_fake(fake, {"num_pages": 2})
    assert pages == [1, 2], "both sides of the duplex sheet imported"
    assert fake.cancel_calls == 1, "a single cancel at batch end"
    assert fake.snap_no_cancel == [True, True], "no cancel requested between pages"


def test_flatbed_cancel_between_pages_enabled() -> None:
    """Flatbed with the setting enabled cancels the session between pages."""
    fake = FakeBrscan5Device(refill=True)
    _thread, pages, _errors = _run_with_fake(
        fake, {"num_pages": 2, "cancel_between_pages": True}
    )
    assert pages == [1, 2], "both flatbed pages imported"
    assert fake.cancel_calls == 3, "cancelled after each page and at batch end"
    assert fake.snap_no_cancel == [False, False], "cancel requested between pages"


def test_flatbed_cancel_between_pages_disabled() -> None:
    """Flatbed with the setting disabled only cancels at batch end."""
    fake = FakeBrscan5Device(refill=True)
    _thread, pages, _errors = _run_with_fake(
        fake, {"num_pages": 2, "cancel_between_pages": False}
    )
    assert pages == [1, 2], "both flatbed pages imported"
    assert fake.cancel_calls == 1, "only one cancel at batch end"
    assert fake.snap_no_cancel == [True, True], "no cancel requested between pages"


def test_new_batch_gets_new_token_and_clears_cancelled() -> None:
    """A new batch starts with a fresh token and no cancelled flag."""
    thread = SaneThread()
    thread._batch_cancelled = True

    thread.scan_pages(
        num_pages=1,
        new_page_callback=lambda _image: None,
        finished_callback=lambda _response: None,
        error_callback=lambda _response: None,
    )
    first = thread._active_batch_id
    assert thread._batch_cancelled is False
    assert isinstance(first, int)

    thread.scan_pages(
        num_pages=1,
        new_page_callback=lambda _image: None,
        finished_callback=lambda _response: None,
        error_callback=lambda _response: None,
    )
    assert thread._active_batch_id == first + 1


def test_natural_end_does_not_mark_batch_cancelled() -> None:
    """A page-limit end is not a user cancel."""
    fake = FakeBrscan5Device(refill=True)
    thread, pages, _errors = _run_with_fake(fake, {"num_pages": 2})
    assert pages == [1, 2]
    assert thread._batch_cancelled is False
    assert thread._active_batch_id is None


def test_stale_batch_response_is_ignored() -> None:
    """A response from a superseded batch is not imported or re-queued."""
    thread = SaneThread()
    thread._active_batch_id = 2
    new_page = MagicMock()
    finished = MagicMock()
    response = cast("Response", MagicMock(info=object(), status=None))

    thread._scan_pages_finished_callback(
        response,
        batch_id=1,
        new_page_callback=new_page,
        finished_callback=finished,
    )

    new_page.assert_not_called()
    finished.assert_not_called()


def test_abandon_batch_defers_close_and_ignores_further_cancels() -> None:
    """Abandoning a wedged batch defers closing to the worker thread."""
    thread = SaneThread()
    thread._active_batch_id = 1
    handle = MagicMock()
    thread.device_handle = handle
    thread.callbacks = {
        "uid": {"request": SimpleNamespace(process="scan_page")},
    }

    thread.abandon_batch()
    thread.abandon_batch()
    assert thread.cancel() is None

    handle.close.assert_not_called()
    assert thread.device_handle is handle
    assert thread._active_batch_id is None
    assert thread._batch_cancelled is True
    assert thread._retire_requested is True
    assert "uid" not in thread.callbacks
    request = thread.requests.get_nowait()
    assert request.process == "retire"
    assert thread.requests.empty()


def test_stale_cancelled_batch_response_is_ignored() -> None:
    """A cancelled response from a superseded batch is ignored."""
    thread = SaneThread()
    thread._active_batch_id = 2
    finished = MagicMock()
    response = cast("Response", MagicMock())

    thread._scan_pages_cancelled_callback(
        response, batch_id=1, finished_callback=finished
    )

    finished.assert_not_called()


def test_cancel_from_new_page_stops_flatbed_batch() -> None:
    """Cancelling between pages must not queue another flatbed page."""
    fake = FakeBrscan5Device(refill=True)
    thread = SaneThread()
    thread.start()
    pages: list[object] = []
    finished: list[Response] = []
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def quit_mlp(_response: Response) -> None:
        mlp.quit()

    with patch("sane.open", return_value=fake):
        thread.open_device(device_name="fake", finished_callback=quit_mlp)
        mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def new_page(image: object) -> None:
        pages.append(image)
        if len(pages) == 2:
            thread.cancel()

    def finished_cb(response: Response) -> None:
        finished.append(response)
        mlp.quit()

    thread.scan_pages(
        num_pages=0,
        new_page_callback=new_page,
        finished_callback=finished_cb,
        error_callback=quit_mlp,
    )
    mlp.run()

    assert pages == [1, 2], "the completed page is kept and no third is acquired"
    assert finished, "the cancelled batch reports completion"
    assert thread._active_batch_id is None
    assert thread._batch_cancelled is True

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    second_pages: list[object] = []

    def second_new_page(image: object) -> None:
        second_pages.append(image)

    thread.scan_pages(
        num_pages=1,
        new_page_callback=second_new_page,
        finished_callback=quit_mlp,
        error_callback=quit_mlp,
    )
    mlp.run()

    assert second_pages == [3], "a new batch starts successfully"
    assert thread._batch_cancelled is False

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=quit_mlp)
    mlp.run()


def test_page_limit_discards_buffered_frames() -> None:
    """Reaching the requested page count terminates and drops buffered frames."""
    fake = FakeBrscan5Device(frames=[1, 2, 3])
    _thread, pages, _errors = _run_with_fake(fake, {"num_pages": 2})
    assert pages == [1, 2], "only the requested two pages imported"
    assert fake.cancel_calls == 1, "session terminated at page count"
    assert not fake.buffered, "prefetched page 3 discarded by the terminal cancel"


def test_mid_batch_error_reports_and_terminates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An error mid-batch is reported and the session is terminated."""
    caplog.set_level(logging.INFO, logger="scantpaper.frontend.image_sane")
    fake = FakeBrscan5Device(frames=[1, 2, 3])
    fake.error_on_frame = 2
    _thread, pages, errors = _run_with_fake(fake, {"num_pages": 5})
    assert pages == [1], "only the first page imported"
    assert errors == ["SANE device exploded"], "mid-batch error reported"
    assert fake.cancel_calls >= 1, "session terminated after the error"
    log_errors = [
        record
        for record in caplog.records
        if record.name == "scantpaper.frontend.image_sane"
        and record.levelno >= logging.ERROR
    ]
    assert log_errors, "a genuine device error is logged at ERROR"
    assert any(record.exc_info for record in log_errors), (
        "the error log carries a traceback"
    )


def test_user_cancel_terminates_session(mocker: pytest.MockerFixture) -> None:
    """A user cancel interrupts an in-flight transfer without importing the page."""
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(frames=[1, 2])
    fake.block_after_first = True
    new_page = mocker.Mock()
    error = mocker.Mock()
    cancel_sent = [False]

    def running(_response: Response) -> None:
        # only cancel once the in-flight transfer is actually active, so the
        # direct device cancel interrupts a blocked snap() rather than racing
        # with the still-unstarted page
        if not cancel_sent[0] and thread._scan_active:
            cancel_sent[0] = True
            thread.cancel()

    def quit_mlp(_response: Response) -> None:
        mlp.quit()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    with patch("sane.open", return_value=fake):
        thread.open_device(device_name="fake", finished_callback=quit_mlp)
        mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        num_pages=2,
        started_callback=lambda _response: None,
        running_callback=running,
        new_page_callback=new_page,
        error_callback=error,
        finished_callback=quit_mlp,
    )
    mlp.run()

    assert cancel_sent[0], "the user cancel was issued"
    new_page.assert_not_called()
    error.assert_not_called()
    assert fake.cancel_calls >= 1, "user cancel terminated the session"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=quit_mlp)
    mlp.run()


def test_feeder_empty_ends_batch_cleanly(
    mocker: pytest.MockerFixture, caplog: pytest.LogCaptureFixture
) -> None:
    """The batch ends cleanly with the acquired pages when the feeder runs dry."""
    caplog.set_level(logging.INFO, logger="scantpaper.frontend.image_sane")
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(frames=[1])
    pages = []
    error = mocker.Mock()

    def new_page(page: object) -> None:
        pages.append(page)

    def quit_mlp(_response: Response) -> None:
        mlp.quit()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    with patch("sane.open", return_value=fake):
        thread.open_device(device_name="fake", finished_callback=quit_mlp)
        mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        num_pages=0,
        started_callback=lambda _response: None,
        running_callback=lambda _response: None,
        new_page_callback=new_page,
        error_callback=error,
        finished_callback=quit_mlp,
    )
    mlp.run()

    assert pages == [1], "the available page was imported"
    error.assert_not_called()

    feeder_records = [
        record
        for record in caplog.records
        if record.name == "scantpaper.frontend.image_sane"
    ]
    log_errors = [r for r in feeder_records if r.levelno >= logging.ERROR]
    log_tracebacks = [r for r in feeder_records if r.exc_info is not None]
    log_infos = [r for r in feeder_records if r.levelno == logging.INFO]
    assert not log_errors, "a feeder-empty batch end must not be logged as an error"
    assert not log_tracebacks, "a feeder-empty batch end must not log a traceback"
    assert log_infos, "the end of batch is logged at INFO"

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=quit_mlp)
    mlp.run()

    assert fake.cancel_calls == 1, "session terminated when the feeder ran dry"


def test_cancel_raises_on_device_terminates_cleanly(
    mocker: pytest.MockerFixture,
) -> None:
    """A device cancel() that raises is tolerated; the session still ends cleanly."""
    thread = SaneThread()
    thread.start()
    fake = CancelRaisesDevice(frames=[1, 2])
    fake.block_after_first = True
    new_page = mocker.Mock()
    error = mocker.Mock()
    cancel_sent = [False]

    def running(_response: Response) -> None:
        if not cancel_sent[0] and thread._scan_active:
            cancel_sent[0] = True
            thread.cancel()

    def quit_mlp(_response: Response) -> None:
        mlp.quit()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    with patch("sane.open", return_value=fake):
        thread.open_device(device_name="fake", finished_callback=quit_mlp)
        mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        num_pages=2,
        started_callback=lambda _response: None,
        running_callback=running,
        new_page_callback=new_page,
        error_callback=error,
        finished_callback=quit_mlp,
    )
    mlp.run()

    assert cancel_sent[0], "the user cancel was issued"
    new_page.assert_not_called()
    error.assert_not_called()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=quit_mlp)
    mlp.run()

    assert fake.cancel_calls == 2, "direct and queued device cancels both attempted"


def test_scan_phase_tracks_setup_and_transfer() -> None:
    """The phase is setup until snap() is entered, then transfer."""
    thread = SaneThread()
    device = SetupCancelDevice(thread)
    thread.device_handle = device
    thread.device_name = "fake"
    pages: list[object] = []
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def finished_cb(_response: Response) -> None:
        mlp.quit()

    thread.start()
    thread.scan_pages(
        num_pages=1,
        new_page_callback=pages.append,
        finished_callback=finished_cb,
        error_callback=finished_cb,
    )
    mlp.run()

    assert device.phases == ["setup", "setup", "transfer"]
    assert thread._scan_phase is None
    assert pages
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=lambda _response: mlp.quit())
    mlp.run()


@pytest.mark.parametrize("block_stage", ["start", "get_parameters"])
def test_cancel_during_setup_skips_transfer(block_stage: str) -> None:
    """A cancel during page setup stops before snap() is called."""
    thread = SaneThread()
    device = SetupCancelDevice(thread, block_stage=block_stage)
    thread.device_handle = device
    thread.device_name = "fake"
    pages: list[object] = []
    finished: list[Response] = []
    main_thread = threading.get_ident()
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def finished_cb(response: Response) -> None:
        finished.append(response)
        mlp.quit()

    thread.start()
    thread.scan_pages(
        num_pages=2,
        new_page_callback=pages.append,
        finished_callback=finished_cb,
        error_callback=finished_cb,
    )
    assert device.entered.wait(2), "worker did not reach the setup call"
    thread.cancel()
    device.release.set()
    mlp.run()

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=lambda _response: mlp.quit())
    mlp.run()

    assert pages == []
    assert device.snap_calls == 0
    assert len(finished) == 1
    assert finished[0].type == ResponseType.CANCELLED
    assert all(phase == "setup" for phase in device.phases)
    assert device.cancel_calls >= 1
    assert main_thread not in device.cancel_threads
    assert all(thread_id == thread.ident for thread_id in device.cancel_threads), (
        "only the worker cancels the session during setup"
    )


def test_cancelled_scan_page_does_not_start_device() -> None:
    """A scan request cancelled before starting never calls start()."""
    thread = SaneThread()
    device = SetupCancelDevice(thread)
    thread.device_handle = device
    thread.device_name = "fake"
    thread._cancel_requested = True
    cancelled: list[Response] = []
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    def cancelled_cb(response: Response) -> None:
        cancelled.append(response)
        mlp.quit()

    thread.start()
    thread.scan_page(cancelled_callback=cancelled_cb)
    mlp.run()

    assert len(cancelled) == 1
    assert cancelled[0].type == ResponseType.CANCELLED
    assert device.phases == []
    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.send("quit", finished_callback=lambda _response: mlp.quit())
    mlp.run()


def _tick_once() -> list[bool]:
    """Run a short GLib loop and report whether its timer fired."""
    ticked: list[bool] = []
    responsive_loop = safe_mainloop(IN_PROCESS_WAIT_MS)

    def tick() -> bool:
        ticked.append(True)
        responsive_loop.quit()
        return False

    GLib.timeout_add(20, tick)
    responsive_loop.run()
    return ticked


def _run_stuck_retirement() -> tuple[
    SaneThread,
    StuckDevice,
    list[object],
    MagicMock,
    MagicMock,
    list[Response],
    int,
]:
    """Start a stuck batch, abandon it, and return the observed retirement."""
    thread = SaneThread()
    device = StuckDevice(frames=[1, 2])
    thread.device_handle = device
    thread.device_name = "fake"
    pages: list[object] = []
    finished_callback = MagicMock()
    error_callback = MagicMock()
    retired: list[Response] = []
    main_thread = threading.get_ident()

    thread.start()
    thread.scan_pages(
        num_pages=2,
        new_page_callback=pages.append,
        finished_callback=finished_callback,
        error_callback=error_callback,
    )
    assert device.snap_entered.wait(2), "worker did not reach the transfer"

    thread.cancel()
    retired_loop = safe_mainloop(IN_PROCESS_WAIT_MS)

    def retired_cb(response: Response) -> None:
        retired.append(response)
        retired_loop.quit()

    thread.abandon_batch(retired_callback=retired_cb)
    assert device.close_calls == 0
    assert thread.device_handle is device

    assert _tick_once() == [True], "the application stays responsive while stuck"
    assert retired == []
    assert device.close_calls == 0

    device.release_snap.set()
    retired_loop.run()
    thread.join(timeout=1)
    return (
        thread,
        device,
        pages,
        finished_callback,
        error_callback,
        retired,
        main_thread,
    )


def test_stuck_backend_retires_without_concurrent_teardown() -> None:
    """A backend stuck past the timeout retires safely and a later scan works."""
    (
        thread,
        device,
        pages,
        finished_callback,
        error_callback,
        retired,
        main_thread,
    ) = _run_stuck_retirement()
    assert not thread.is_alive()
    assert len(retired) == 1
    assert retired[0].request.process == "retire"
    assert device.close_calls == 1
    assert device.close_threads == [thread.ident]
    assert main_thread not in device.close_threads
    assert pages == [], "the late abandoned page is not imported"
    finished_callback.assert_not_called()
    error_callback.assert_not_called()

    later_thread = SaneThread()
    later_device = StuckDevice(frames=[3])
    later_device.release_snap.set()
    later_thread.device_handle = later_device
    later_thread.device_name = "fake"
    later_pages: list[object] = []
    later_loop = safe_mainloop(IN_PROCESS_WAIT_MS)

    def later_finished(_response: Response) -> None:
        later_loop.quit()

    later_thread.start()
    later_thread.scan_pages(
        num_pages=1,
        new_page_callback=later_pages.append,
        finished_callback=later_finished,
        error_callback=later_finished,
    )
    later_loop.run()
    assert later_pages == [3]

    later_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    later_thread.send("quit", finished_callback=lambda _response: later_loop.quit())
    later_loop.run()


def test_flatbed_scan_delay_waits_between_finite_pages(
    mocker: pytest.MockerFixture,
) -> None:
    """A finite delayed batch waits between pages but not after the last."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    waits: list[int] = []
    finished: list[Response] = []
    errors: list[Response] = []
    current_loop: list[object] = []

    def quit_loop() -> None:
        current_loop[0].quit()

    def waiting(delay: int) -> None:
        waits.append(delay)
        quit_loop()

    def finished_cb(response: Response) -> None:
        finished.append(response)
        quit_loop()

    for step in range(3):
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        current_loop[:] = [mlp]
        if step == 0:
            thread.scan_pages(
                num_pages=3,
                flatbed_scan_delay=5,
                waiting_callback=waiting,
                new_page_callback=pages.append,
                finished_callback=finished_cb,
                error_callback=errors.append,
            )
        else:
            assert [interval for interval, _cb in fake_glib.pending.values()] == [5000]
            fake_glib.fire_next()
        mlp.run()

    assert pages == [1, 2, 3], "all three pages were acquired"
    assert waits == [5, 5], "a wait was shown before each non-final page"
    assert not fake_glib.pending, "no wait is scheduled after the final page"
    assert len(finished) == 1
    assert not errors
    _quit_thread(thread)


def test_flatbed_scan_delay_zero_keeps_immediate_scanning(
    mocker: pytest.MockerFixture,
) -> None:
    """A zero delay schedules no timer and shows no waiting message."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    fake = FakeBrscan5Device(refill=True)
    waits: list[int] = []

    _thread, pages, errors = _run_with_fake(
        fake,
        {
            "num_pages": 2,
            "flatbed_scan_delay": 0,
            "waiting_callback": waits.append,
        },
    )

    assert pages == [1, 2]
    assert not waits
    assert not fake_glib.pending
    assert not errors


def test_flatbed_scan_delay_applies_to_unbounded_batch(
    mocker: pytest.MockerFixture,
) -> None:
    """An unbounded flatbed batch also waits between pages."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(frames=[1, 2])
    _open_fake_device(thread, fake)
    pages: list[object] = []
    waits: list[int] = []
    finished: list[Response] = []
    errors: list[Response] = []
    current_loop: list[object] = []

    def quit_loop() -> None:
        current_loop[0].quit()

    def waiting(delay: int) -> None:
        waits.append(delay)
        quit_loop()

    def finished_cb(response: Response) -> None:
        finished.append(response)
        quit_loop()

    for step in range(3):
        mlp = safe_mainloop(IN_PROCESS_WAIT_MS)
        current_loop[:] = [mlp]
        if step == 0:
            thread.scan_pages(
                num_pages=0,
                flatbed_scan_delay=5,
                waiting_callback=waiting,
                new_page_callback=pages.append,
                finished_callback=finished_cb,
                error_callback=errors.append,
            )
        else:
            assert [interval for interval, _cb in fake_glib.pending.values()] == [5000]
            fake_glib.fire_next()
        mlp.run()

    assert pages == [1, 2]
    assert waits == [5, 5], "waits occurred before both later attempts"
    assert len(finished) == 1
    assert not errors
    _quit_thread(thread)


def test_flatbed_scan_delay_uses_per_batch_snapshot(
    mocker: pytest.MockerFixture,
) -> None:
    """A later batch's delay setting does not change an earlier batch."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    waits: list[int] = []

    first_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        num_pages=2,
        flatbed_scan_delay=5,
        waiting_callback=lambda delay: (waits.append(delay), first_loop.quit()),
        new_page_callback=pages.append,
        finished_callback=lambda _response: first_loop.quit(),
        error_callback=lambda _response: None,
    )
    first_loop.run()
    assert waits == [5]
    assert [interval for interval, _cb in fake_glib.pending.values()] == [5000]
    fake_glib.fire_next()
    first_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    first_loop.run()
    assert pages == [1, 2]

    second_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        num_pages=2,
        flatbed_scan_delay=2,
        waiting_callback=lambda delay: (waits.append(delay), second_loop.quit()),
        new_page_callback=pages.append,
        finished_callback=lambda _response: second_loop.quit(),
        error_callback=lambda _response: None,
    )
    second_loop.run()
    assert waits == [5, 2]
    assert [interval for interval, _cb in fake_glib.pending.values()] == [2000]
    fake_glib.fire_next()
    second_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    second_loop.run()
    assert pages == [1, 2, 3, 4]
    _quit_thread(thread)


def test_flatbed_scan_delay_cancel_interrupts_wait_and_next_batch_works(
    mocker: pytest.MockerFixture,
) -> None:
    """Cancelling during the delay ends the batch at once and keeps it usable."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    waits: list[int] = []
    finished: list[Response] = []
    errors: list[Response] = []
    loop = safe_mainloop(IN_PROCESS_WAIT_MS)

    thread.scan_pages(
        num_pages=0,
        flatbed_scan_delay=30,
        waiting_callback=lambda delay: (waits.append(delay), loop.quit()),
        new_page_callback=pages.append,
        finished_callback=finished.append,
        error_callback=errors.append,
    )
    loop.run()
    assert pages == [1]
    assert waits == [30]
    source_id = next(iter(fake_glib.pending))
    assert fake_glib.pending[source_id][0] == 30_000

    thread.cancel()

    assert len(finished) == 1
    assert finished[0].type == ResponseType.CANCELLED
    assert pages == [1], "the acquired page is kept"
    assert not thread.has_active_batch()
    assert not fake_glib.pending
    assert source_id in fake_glib.removed
    assert not errors, "cancelling during the wait is not an error"

    second_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    second_pages: list[object] = []

    def second_finished(_response: Response) -> None:
        second_loop.quit()

    thread.scan_pages(
        num_pages=1,
        flatbed_scan_delay=30,
        new_page_callback=second_pages.append,
        finished_callback=second_finished,
        error_callback=errors.append,
    )
    second_loop.run()

    assert second_pages == [2], "a later batch acquires pages normally"
    assert fake.cancel_calls >= 1, "the device session was terminated"
    assert not errors
    _quit_thread(thread)


def test_flatbed_scan_delay_new_batch_removes_stale_timer(
    mocker: pytest.MockerFixture,
) -> None:
    """Starting a new batch removes the previous timer and ignores its callback."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    waits: list[int] = []
    loop = safe_mainloop(IN_PROCESS_WAIT_MS)

    thread.scan_pages(
        num_pages=0,
        flatbed_scan_delay=5,
        waiting_callback=lambda delay: (waits.append(delay), loop.quit()),
        new_page_callback=pages.append,
        finished_callback=lambda _response: None,
        error_callback=lambda _response: None,
    )
    loop.run()
    old_id = next(iter(fake_glib.pending))
    _interval, old_callback = fake_glib.pending[old_id]

    second_loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    thread.scan_pages(
        num_pages=1,
        flatbed_scan_delay=0,
        new_page_callback=pages.append,
        finished_callback=lambda _response: second_loop.quit(),
        error_callback=lambda _response: None,
    )
    second_loop.run()

    assert old_id in fake_glib.removed
    assert not fake_glib.pending
    assert pages == [1, 2]
    assert old_callback() is False
    assert pages == [1, 2], "the stale timer did not start another scan"
    _quit_thread(thread)


def test_flatbed_scan_delay_quit_removes_pending_timer(
    mocker: pytest.MockerFixture,
) -> None:
    """Quitting the worker cancels any pending inter-page delay timer."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    loop = safe_mainloop(IN_PROCESS_WAIT_MS)

    thread.scan_pages(
        num_pages=0,
        flatbed_scan_delay=5,
        waiting_callback=lambda _delay: loop.quit(),
        new_page_callback=pages.append,
        finished_callback=lambda _response: None,
        error_callback=lambda _response: None,
    )
    loop.run()
    source_id = next(iter(fake_glib.pending))

    _quit_thread(thread)

    assert source_id in fake_glib.removed
    assert not fake_glib.pending
    assert pages == [1]


def test_flatbed_scan_delay_without_waiting_callback_ignores_stale_batch(
    mocker: pytest.MockerFixture,
) -> None:
    """A delay still works without optional callbacks and guards its batch."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    current_loop: list[object] = []

    def new_page(image: object) -> None:
        pages.append(image)
        current_loop[0].quit()

    loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    current_loop[:] = [loop]
    thread.scan_pages(
        num_pages=2,
        flatbed_scan_delay=5,
        new_page_callback=new_page,
    )
    loop.run()

    assert pages == [1]
    assert [interval for interval, _cb in fake_glib.pending.values()] == [5000]
    assert thread._delay_finished_callback is None
    assert thread._delay_last_response is not None

    thread._active_batch_id = None
    assert fake_glib.fire_next() is False
    assert pages == [1], "a callback from an ended batch starts no scan"
    assert thread._delay_timeout_id is None
    _quit_thread(thread)


def test_flatbed_scan_delay_cancel_without_finished_callback(
    mocker: pytest.MockerFixture,
) -> None:
    """Cancelling a delayed batch without a completion callback still ends it."""
    fake_glib = FakeTimerGLib()
    mocker.patch("scantpaper.frontend.image_sane.GLib", fake_glib)
    thread = SaneThread()
    thread.start()
    fake = FakeBrscan5Device(refill=True)
    _open_fake_device(thread, fake)
    pages: list[object] = []
    current_loop: list[object] = []

    def new_page(image: object) -> None:
        pages.append(image)
        current_loop[0].quit()

    loop = safe_mainloop(IN_PROCESS_WAIT_MS)
    current_loop[:] = [loop]
    thread.scan_pages(
        num_pages=0,
        flatbed_scan_delay=5,
        new_page_callback=new_page,
    )
    loop.run()

    assert pages == [1]
    source_id = next(iter(fake_glib.pending))
    thread.cancel()

    assert source_id in fake_glib.removed
    assert not fake_glib.pending
    assert not thread.has_active_batch()
    assert pages == [1]
    _quit_thread(thread)

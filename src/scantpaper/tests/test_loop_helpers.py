"""Tests for loop_helpers module."""

from __future__ import annotations

import pytest

from scantpaper.const import IN_PROCESS_WAIT_MS, REAL_TOOL_WAIT_MS
from scantpaper.loop_helpers import _MainLoopWrapper, safe_mainloop


class _FakeLoop:
    """Duck-typed loop stub for unit-testing the wrapper."""

    def __init__(self) -> None:
        self.run_count = 0
        self.quit_count = 0

    def is_running(self) -> bool:
        return False

    def run(self) -> None:
        self.run_count += 1

    def quit(self) -> None:
        self.quit_count += 1


def test_mainloop_wrapper_timeout_raises() -> None:
    """The wrapper raises TimeoutError when the safety timer fires."""
    loop = _FakeLoop()
    wrapper = _MainLoopWrapper(loop)
    wrapper.on_timeout()
    with pytest.raises(TimeoutError, match="Safety timeout fired"):
        wrapper.run()


def test_mainloop_wrapper_quit_before_run() -> None:
    """A quit before run() short-circuits run() without starting the loop."""
    loop = _FakeLoop()
    wrapper = _MainLoopWrapper(loop)
    wrapper.quit()
    wrapper.run()
    assert loop.run_count == 0
    assert loop.quit_count == 1


def test_mainloop_wrapper_timeout_message_names_budgets() -> None:
    """The timeout diagnostic names the shared wait budgets."""
    loop = _FakeLoop()
    wrapper = _MainLoopWrapper(loop, "write options")
    assert wrapper.on_timeout() is False
    with pytest.raises(TimeoutError, match="write options") as excinfo:
        wrapper.run()
    message = str(excinfo.value)
    assert "IN_PROCESS_WAIT_MS" in message
    assert "REAL_TOOL_WAIT_MS" in message


def test_safe_mainloop_uses_shared_budgets(
    mocker: pytest.MockerFixture,
) -> None:
    """safe_mainloop defaults to the in-process budget and accepts the tool one."""
    loop = _FakeLoop()
    mocker.patch("scantpaper.loop_helpers.GLib.MainLoop", return_value=loop)
    add_timeout = mocker.patch(
        "scantpaper.loop_helpers.GLib.timeout_add", return_value=42
    )

    wrapper = safe_mainloop()
    add_timeout.assert_called_once_with(IN_PROCESS_WAIT_MS, wrapper.on_timeout)

    add_timeout.reset_mock()
    tool_wrapper = safe_mainloop(REAL_TOOL_WAIT_MS)
    add_timeout.assert_called_once_with(REAL_TOOL_WAIT_MS, tool_wrapper.on_timeout)


def test_mainloop_wrapper_removes_timeout_source_after_run(
    mocker: pytest.MockerFixture,
) -> None:
    """An early quit removes the safety timeout source instead of leaking it."""
    loop = _FakeLoop()
    wrapper = _MainLoopWrapper(loop)
    add_timeout = mocker.patch(
        "scantpaper.loop_helpers.GLib.timeout_add", return_value=42
    )
    remove_source = mocker.patch("scantpaper.loop_helpers.GLib.source_remove")

    wrapper.install_timeout(123)
    add_timeout.assert_called_once_with(123, wrapper.on_timeout)
    wrapper.run()

    remove_source.assert_called_once_with(42)
    assert wrapper._timeout_id is None

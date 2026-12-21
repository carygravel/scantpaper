"""Tests for loop_helpers module."""

from __future__ import annotations

import pytest

from scantpaper.loop_helpers import _MainLoopWrapper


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


def test_mainloop_wrapper_timeout_message_includes_description() -> None:
    """The timeout diagnostic names the operation under test."""
    loop = _FakeLoop()
    wrapper = _MainLoopWrapper(loop, "write options")
    assert wrapper.on_timeout() is False
    with pytest.raises(TimeoutError, match="write options"):
        wrapper.run()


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

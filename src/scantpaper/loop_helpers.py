"""Safe GLib.MainLoop wrapper that fails if the safety timeout fires."""

from __future__ import annotations

from gi.repository import GLib

from scantpaper.const import IN_PROCESS_WAIT_MS


class _MainLoopWrapper:
    """Wraps GLib.MainLoop to fail if the safety timeout fires."""

    def __init__(self, loop: GLib.MainLoop, description: str | None = None) -> None:
        self._loop = loop
        self._description = description
        self._timed_out = False
        self._quit_before_run = False
        self._timeout_id: int | None = None

    def install_timeout(self, timeout: int) -> None:
        """Schedule the safety timeout on the GLib main context."""
        self._timeout_id = GLib.timeout_add(timeout, self.on_timeout)

    def _remove_timeout(self) -> None:
        """Remove an unfired timeout source so it cannot leak into later tests."""
        if self._timeout_id is not None:
            GLib.source_remove(self._timeout_id)
            self._timeout_id = None

    def on_timeout(self) -> bool:
        """Quit the loop and record that the safety timeout fired."""
        self._timed_out = True
        self._timeout_id = None
        self._loop.quit()
        return False

    def run(self) -> None:
        """Run the wrapped main loop, failing if the safety timeout fires."""
        if self._quit_before_run:
            self._remove_timeout()
            return
        try:
            self._loop.run()
        finally:
            self._remove_timeout()
        if self._timed_out:
            detail = f" ({self._description})" if bool(self._description) else ""
            msg = (
                "Safety timeout fired - the operation under test did not "
                "complete within the allowed time. Use IN_PROCESS_WAIT_MS "
                "for in-process waits and REAL_TOOL_WAIT_MS for operations "
                f"that run external tools.{detail}"
            )
            raise TimeoutError(msg)

    def quit(self, *_args: object) -> None:
        """Quit the wrapped main loop, recording a pre-run quit."""
        if not self._loop.is_running():
            self._quit_before_run = True
        self._loop.quit()

    def __getattr__(self, name: str) -> object:
        return getattr(self._loop, name)


def safe_mainloop(
    timeout: int = IN_PROCESS_WAIT_MS, description: str | None = None
) -> _MainLoopWrapper:
    """Return a MainLoop wrapper that fails if the safety timeout fires."""
    loop = GLib.MainLoop()
    wrapper = _MainLoopWrapper(loop, description)
    wrapper.install_timeout(timeout)
    return wrapper

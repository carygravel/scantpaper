"""Test Progress widget."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import gi
import pytest

from scantpaper.basethread import ResponseType
from scantpaper.progress import Progress

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

if TYPE_CHECKING:
    from scantpaper.basethread import Response


pytestmark = pytest.mark.integration


def test_progress_init() -> None:
    """Test initialization."""
    progress = Progress()
    assert isinstance(progress, Gtk.Box)
    children = list(progress.observe_children())
    assert len(children) == 2
    assert any(isinstance(c, Gtk.ProgressBar) for c in children)
    assert any(isinstance(c, Gtk.Button) for c in children)


def test_progress_methods() -> None:
    """Test simple methods."""
    progress = Progress()

    # Identify children
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    progress.set_fraction(0.5)
    assert pbar.get_fraction() == 0.5

    progress.set_text("Test")
    assert pbar.get_text() == "Test"

    progress.pulse()


def test_progress_pulse_interval(mocker: pytest.MockerFixture) -> None:
    """Test that pulse returns early when called within the minimum interval."""
    progress = Progress()
    mock_pulse = mocker.patch.object(progress._pbar, "pulse")
    mocker.patch("scantpaper.progress.time.monotonic", return_value=100.0)

    progress._last_pulse = 99.95
    progress.pulse()
    mock_pulse.assert_not_called()
    assert progress._last_pulse == 99.95

    progress._last_pulse = 99.0
    progress.pulse()
    mock_pulse.assert_called_once()
    assert progress._last_pulse == 100.0


def test_set_fraction_clamps_values() -> None:
    """Test that set_fraction clamps values to [0.0, 1.0]."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    progress.set_fraction(1.5)
    assert pbar.get_fraction() == 1.0

    progress.set_fraction(-0.5)
    assert pbar.get_fraction() == 0.0

    progress.set_fraction(0.75)
    assert pbar.get_fraction() == 0.75

    progress.set_fraction(1.0)
    assert pbar.get_fraction() == 1.0

    progress.set_fraction(0.0)
    assert pbar.get_fraction() == 0.0


def test_progress_queued_clamps_fraction() -> None:
    """Test that queued clamps fraction when num_completed >= total."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    response = Mock()
    response.request.process = "test"
    response.num_completed_jobs = 10
    response.total_jobs = 10

    progress.queued(response)
    assert pbar.get_fraction() <= 1.0


def test_progress_update_clamps_fraction() -> None:
    """Test that update clamps fraction when num_completed_jobs >= total_jobs."""
    progress = Progress()
    response = Mock()
    response.type = None  # not DATA
    response.request.process = "test"
    response.num_completed_jobs = 10
    response.total_jobs = 10

    progress.update(response)

    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )
    assert pbar.get_fraction() <= 1.0


def test_progress_update_data_string() -> None:
    """Test that update sets text when response.info is a string."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    response = Mock()
    response.type = ResponseType.DATA
    response.info = "Processing file..."

    progress.update(response)
    assert pbar.get_text() == "Processing file..."
    assert progress.get_visible()


def test_progress_update_data_float_clamps() -> None:
    """Test that update clamps float DATA values > 1.0."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    response = Mock()
    response.type = ResponseType.DATA
    response.info = 1.5

    progress.update(response)
    assert pbar.get_fraction() == 1.0


def test_progress_signal() -> None:
    """Test cancel button signal."""
    progress = Progress()

    signal_received = False

    def on_clicked(_widget: Progress) -> None:
        nonlocal signal_received
        signal_received = True

    progress.connect("clicked", on_clicked)

    # Find button and click it
    btn = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.Button)
    )
    btn.emit("clicked")

    assert signal_received


def test_progress_queued() -> None:
    """Test queued method."""
    progress = Progress()

    response = Mock()
    response.request.process = "test_process"
    response.num_completed_jobs = 1
    response.total_jobs = 10

    progress.queued(response)

    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )
    assert "test_process" in pbar.get_text()
    assert abs(pbar.get_fraction() - (1 + 0.5) / 10) < 0.001
    assert progress.get_visible()

    # Test that cancel logic connected in queued works (hides the progress)
    # Note: queued connects a signal handler that calls self.hide()
    # The button click will trigger self.emit("clicked"), which triggers the handler.
    btn = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.Button)
    )
    btn.emit("clicked")
    assert not progress.get_visible()


def test_progress_queued_cancel_callback() -> None:
    """Test that clicking cancel invokes cancel_callback and hides the bar."""
    progress = Progress()
    cancel_called = []

    def cancel_callback() -> None:
        cancel_called.append(True)

    progress.cancel_callback = cancel_callback

    response = Mock()
    response.request.process = "test_process"
    response.num_completed_jobs = 0
    response.total_jobs = 10
    progress.queued(response)

    btn = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.Button)
    )
    btn.emit("clicked")

    assert cancel_called == [True]
    assert not progress.get_visible()


def test_progress_init_cancel_callback_none() -> None:
    """Test that cancel_callback defaults to None."""
    progress = Progress()
    assert progress.cancel_callback is None


def test_progress_update() -> None:
    """Test update method."""
    progress = Progress()

    response = Mock()
    response.request.process = "test_process"
    response.num_completed_jobs = 2
    response.total_jobs = 10

    progress.update(response)

    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )
    assert "test_process" in pbar.get_text()
    assert abs(pbar.get_fraction() - (2 + 0.5) / 10) < 0.001

    # Test update without process name
    response.request.process = None
    progress.update(response)
    # "Process 3 of 10"
    assert "Process" in pbar.get_text()


def test_progress_finish() -> None:
    """Test finish method."""
    progress = Progress()
    progress.set_visible(True)

    response = Mock()
    response.pending = False

    # Setup _signal by calling queued first, because finish tries to disconnect it
    response_q = Mock()
    response_q.request.process = "test"
    response_q.num_completed_jobs = 0
    response_q.total_jobs = 10
    progress.queued(response_q)

    assert progress._signal is not None

    progress.finish(response)
    assert not progress.get_visible()

    # Check if finish handles None response
    progress.set_visible(True)
    progress.finish(None)
    assert not progress.get_visible()

    assert progress._signal is None


def test_progress_finish_with_pending() -> None:
    """Test finish with pending=True does not hide but disconnects signal."""
    progress = Progress()
    progress.set_visible(True)

    # Setup _signal via queued
    response_q = Mock()
    response_q.request.process = "test"
    response_q.num_completed_jobs = 0
    response_q.total_jobs = 10
    progress.queued(response_q)

    assert progress._signal is not None
    assert progress.get_visible()

    response = Mock()
    response.pending = True
    progress.finish(response)

    # Should still be visible (pending is True, so not hidden)
    assert progress.get_visible()
    # Signal should still be disconnected
    assert progress._signal is None


def test_progress_queued_no_total() -> None:
    """Test queued does nothing when total is 0."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    response = Mock()
    response.request.process = "test"
    response.num_completed_jobs = 0
    response.total_jobs = 0

    progress.queued(response)

    assert pbar.get_text() is None
    assert not progress.get_visible()
    assert progress._signal is None


def test_progress_queued_no_process_name() -> None:
    """Test queued does nothing when process_name is None."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    response = Mock()
    response.request.process = None
    response.num_completed_jobs = 0
    response.total_jobs = 10

    progress.queued(response)

    assert pbar.get_text() is None
    assert not progress.get_visible()
    assert progress._signal is None


def test_progress_update_data_other_type() -> None:
    """Test update with DATA type and non-str/non-float info returns early."""
    progress = Progress()
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )

    # Set some initial text/fraction to verify they don't change
    progress.set_text("initial")
    progress.set_fraction(0.5)
    assert pbar.get_text() == "initial"
    assert abs(pbar.get_fraction() - 0.5) < 0.001

    response = Mock()
    response.type = ResponseType.DATA
    response.info = 123  # int, neither str nor float

    progress.update(response)
    # Text and fraction should remain unchanged (early return)
    assert pbar.get_text() == "initial"
    assert abs(pbar.get_fraction() - 0.5) < 0.001


def test_progress_child_widgets_visible_after_show() -> None:
    """Test that child widgets are visible after calling show()."""
    progress = Progress()

    # Initially, the container is not shown
    assert not progress.get_visible()

    # After show(), the progress should be visible
    progress.set_visible(True)
    assert progress.get_visible()

    # Get child widgets
    children = list(progress.observe_children())
    pbar = next(c for c in children if isinstance(c, Gtk.ProgressBar))
    btn = next(c for c in children if isinstance(c, Gtk.Button))

    # Children should be visible
    assert pbar.get_visible()
    assert btn.get_visible()

    # Now hide and show again (simulating the app_window.py pattern)
    progress.set_visible(False)
    assert not progress.get_visible()

    progress.set_visible(True)
    assert progress.get_visible()
    assert pbar.get_visible()
    assert btn.get_visible()


def test_progress_visibility_after_hide_then_show() -> None:
    """Test that show() makes progress visible after hide()."""
    progress = Progress()

    # Get child widgets
    children = list(progress.observe_children())
    pbar = next(c for c in children if isinstance(c, Gtk.ProgressBar))
    btn = next(c for c in children if isinstance(c, Gtk.Button))

    # Prepare: show() then hide() (app_window.py pattern)
    progress.set_visible(True)
    progress.set_visible(False)

    # Child widgets should still be flagged as "visible" (just their parent is hidden)
    assert pbar.get_visible()
    assert btn.get_visible()
    assert not progress.get_visible()

    # Now call show() - this should make the progress visible
    progress.set_visible(True)
    assert progress.get_visible()
    assert pbar.get_visible()
    assert btn.get_visible()


def test_progress_update_no_total() -> None:
    """Test update does nothing when total_jobs is 0 (no division by zero)."""
    progress = Progress()

    response = Mock()
    response.request.process = "test_process"
    response.num_completed_jobs = 0
    response.total_jobs = 0

    progress.update(response)

    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )
    assert pbar.get_text() is None
    assert not progress.get_visible()


def test_progress_update_none() -> None:
    """Test that update returns early on falsy response."""
    progress = Progress()
    progress.update(None)
    response = False
    progress.update(cast("Response | None", cast("object", response)))


def test_progress_child_widgets_shown_after_init() -> None:
    """Test that Progress child widgets are shown after init."""
    progress = Progress()

    # Get child widgets
    pbar = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.ProgressBar)
    )
    btn = next(
        c for c in list(progress.observe_children()) if isinstance(c, Gtk.Button)
    )

    # After creation, parent is not visible, but children are
    assert not progress.get_visible()
    assert pbar.get_visible(), "ProgressBar should be visible after init"
    assert btn.get_visible(), "Button should be visible after init"

    # Call show() on parent - this should make the container visible
    # (children are already visible)
    progress.set_visible(True)
    assert progress.get_visible()
    assert pbar.get_visible()
    assert btn.get_visible()

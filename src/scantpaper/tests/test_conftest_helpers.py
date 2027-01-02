"""Tests for conftest helper functions."""

from __future__ import annotations

import locale
import os
import pathlib
import subprocess
import sys
import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import pytest
from gi.repository import GLib
from PIL import Image, ImageFont
from typing_extensions import override

from scantpaper.basethread import BaseThread
from scantpaper.conftest import (
    _FONT_ENV,
    _FONT_PATHS,
    _FONT_PROBE_SIZE,
    _create_qbfox_image,
    _fc_match_font,
    _require_de_locale,
    _stop_lingering_threads,
    load_font_from,
    pytest_configure,
    resolve_test_font_path,
)
from scantpaper.const import IN_PROCESS_WAIT_MS, REAL_TOOL_WAIT_MS

if TYPE_CHECKING:
    from collections.abc import Callable

    from scantpaper.basethread import Request
    from scantpaper.loop_helpers import _MainLoopWrapper


def test_qbfox_uses_font_path() -> None:
    """Test _create_qbfox_image loads the font from the path it is given."""
    font = load_font_from(None, 72)
    with patch("scantpaper.conftest.load_font_from", return_value=font) as loader:
        img = _create_qbfox_image("/fonts/test.ttf")
    assert img is not None
    loader.assert_called_once_with("/fonts/test.ttf", 72)


def test_qbfox_no_bbox() -> None:
    """Test _create_qbfox_image handles getbbox returning None."""

    def mock_getbbox(_self: object) -> None:
        return None

    with patch.object(Image.Image, "getbbox", mock_getbbox):
        img = _create_qbfox_image()
        assert img is not None


def test_resolve_font_uses_valid_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A valid override is returned without consulting the fallbacks."""
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")
    monkeypatch.setenv(_FONT_ENV, str(font))
    with patch("PIL.ImageFont.truetype") as truetype:
        assert resolve_test_font_path() == str(font)
    truetype.assert_called_once_with(str(font), _FONT_PROBE_SIZE)


def test_resolve_font_rejects_missing_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A set override that names no file fails instead of falling back."""
    missing = tmp_path / "missing.ttf"
    monkeypatch.setenv(_FONT_ENV, str(missing))
    with pytest.raises(ValueError, match=_FONT_ENV):
        resolve_test_font_path()


def test_resolve_font_rejects_empty_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty override is still authoritative and fails."""
    monkeypatch.setenv(_FONT_ENV, "")
    with pytest.raises(ValueError, match=_FONT_ENV):
        resolve_test_font_path()


def test_resolve_font_rejects_unloadable_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A set override that Pillow cannot load fails instead of falling back."""
    font = tmp_path / "font.ttf"
    font.write_bytes(b"not a font")
    monkeypatch.setenv(_FONT_ENV, str(font))
    with (
        patch("PIL.ImageFont.truetype", side_effect=OSError("bad font")),
        pytest.raises(ValueError, match=_FONT_ENV),
    ):
        resolve_test_font_path()


def test_resolve_font_uses_known_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first known path that loads is returned before fc-match is tried."""
    monkeypatch.delenv(_FONT_ENV, raising=False)

    def truetype(path: str, _size: int) -> object:
        if path == _FONT_PATHS[0]:
            msg = "no font"
            raise OSError(msg)
        return object()

    monkeypatch.setattr(ImageFont, "truetype", truetype)
    monkeypatch.setattr(
        subprocess, "run", lambda *_a, **_k: pytest.fail("fc-match was called")
    )
    assert resolve_test_font_path() == _FONT_PATHS[1]


def test_resolve_font_uses_fc_match(monkeypatch: pytest.MonkeyPatch) -> None:
    """fc-match is used when no known path loads."""
    monkeypatch.delenv(_FONT_ENV, raising=False)
    matched = "/fonts/matched.ttf"

    def truetype(path: str, _size: int) -> object:
        if path in _FONT_PATHS:
            msg = "no font"
            raise OSError(msg)
        return object()

    monkeypatch.setattr(ImageFont, "truetype", truetype)
    result = SimpleNamespace(returncode=0, stdout=matched)
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: result)
    assert resolve_test_font_path() == matched


def test_resolve_font_ignores_unloadable_fc_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An fc-match result that Pillow cannot load is ignored."""
    monkeypatch.delenv(_FONT_ENV, raising=False)
    monkeypatch.setattr(
        ImageFont, "truetype", MagicMock(side_effect=OSError("no font"))
    )
    result = SimpleNamespace(returncode=0, stdout="/fonts/matched.ttf")
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: result)
    assert resolve_test_font_path() is None


def test_resolve_font_falls_back_to_pillow(monkeypatch: pytest.MonkeyPatch) -> None:
    """No loadable path and no fc-match result return None."""
    monkeypatch.delenv(_FONT_ENV, raising=False)
    monkeypatch.setattr(
        ImageFont, "truetype", MagicMock(side_effect=OSError("no font"))
    )
    result = SimpleNamespace(returncode=1, stdout="")
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: result)
    assert resolve_test_font_path() is None


def test_fc_match_font_returns_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """fc-match's file path is returned without trailing whitespace."""
    result = SimpleNamespace(returncode=0, stdout="/fonts/x.ttf\n")
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: result)
    assert _fc_match_font() == "/fonts/x.ttf"


def test_fc_match_font_returns_none_for_empty_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful fc-match with no file yields None."""
    result = SimpleNamespace(returncode=0, stdout="  \n")
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: result)
    assert _fc_match_font() is None


def test_fc_match_font_returns_none_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing fc-match binary yields None."""

    def run(*_args: object, **_kwargs: object) -> None:
        msg = "fc-match"
        raise FileNotFoundError(msg)

    monkeypatch.setattr(subprocess, "run", run)
    assert _fc_match_font() is None


def test_fc_match_font_returns_none_on_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An fc-match timeout yields None."""

    def run(*_args: object, **_kwargs: object) -> None:
        cmd = "fc-match"
        raise subprocess.TimeoutExpired(cmd, 5)

    monkeypatch.setattr(subprocess, "run", run)
    assert _fc_match_font() is None


def test_load_font_from_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """A path is loaded at the requested size."""
    monkeypatch.setattr(ImageFont, "truetype", lambda path, size: (path, size))
    assert load_font_from("/fonts/x.ttf", 12) == ("/fonts/x.ttf", 12)


def test_load_font_from_default_with_size(monkeypatch: pytest.MonkeyPatch) -> None:
    """No path uses Pillow's sized default font."""
    font = ImageFont.load_default()
    calls: list[dict[str, object]] = []

    def load_default(**kwargs: object) -> object:
        calls.append(kwargs)
        return font

    monkeypatch.setattr(ImageFont, "load_default", load_default)
    assert load_font_from(None, 12) is font
    assert calls == [{"size": 12}]


def test_load_font_from_bitmap_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Pillow without a sized default uses the bitmap font."""
    font = ImageFont.load_default()

    def load_default(**kwargs: object) -> object:
        if kwargs:
            msg = "no size"
            raise TypeError(msg)
        return font

    monkeypatch.setattr(ImageFont, "load_default", load_default)
    assert load_font_from(None, 12) is font


def test_pytest_configure_rejects_bad_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A bad override aborts the run before any test starts."""
    missing = tmp_path / "missing.ttf"
    monkeypatch.setenv(_FONT_ENV, str(missing))
    config = SimpleNamespace()
    with pytest.raises(pytest.UsageError, match=_FONT_ENV):
        pytest_configure(cast("pytest.Config", cast("object", config)))


def test_pytest_configure_rejects_empty_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty override aborts the run instead of falling back."""
    monkeypatch.setenv(_FONT_ENV, "")
    config = SimpleNamespace()
    with pytest.raises(pytest.UsageError, match=_FONT_ENV):
        pytest_configure(cast("pytest.Config", cast("object", config)))


def test_pytest_configure_accepts_valid_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """A valid override is accepted without setting a config timeout."""
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")
    monkeypatch.setenv(_FONT_ENV, str(font))
    config = SimpleNamespace()
    with patch("PIL.ImageFont.truetype"):
        pytest_configure(cast("pytest.Config", cast("object", config)))
    assert not hasattr(config, "timeout")


def test_pytest_configure_without_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """No override leaves the config untouched."""
    monkeypatch.delenv(_FONT_ENV, raising=False)
    config = SimpleNamespace()
    pytest_configure(cast("pytest.Config", cast("object", config)))
    assert not hasattr(config, "timeout")


def test_test_font_path_fixture(test_font_path: str | None) -> None:
    """The session fixture exposes the resolved font path."""
    assert test_font_path == resolve_test_font_path()


def test_qbfox_small_bbox_scale() -> None:
    """Test _create_qbfox_image scales up when cropped image is too small."""

    def mock_getbbox(_self: object) -> tuple[int, int, int, int]:
        return (0, 0, 10, 10)

    with patch.object(Image.Image, "getbbox", mock_getbbox):
        img = _create_qbfox_image()
        assert img is not None


def test_clean_up_files_non_existent(
    clean_up_files: Callable[[list[str]], None],
) -> None:
    """Test clean_up_files handles non-existent files without error."""
    clean_up_files(["/nonexistent/file.txt"])


def test_require_de_locale_skips_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """_require_de_locale skips when the de_DE.utf8 locale is unavailable."""

    def fail_setlocale(*_args: object) -> object:
        msg = "mocked missing locale"
        raise locale.Error(msg)

    monkeypatch.setattr(locale, "setlocale", fail_setlocale)

    with pytest.raises(pytest.skip.Exception, match=r"de_DE\.utf8"):
        _require_de_locale()


@pytest.mark.integration
def test_get_page_sync_error(get_page_sync: Callable[..., object]) -> None:
    """Test get_page_sync raises ValueError on error callback."""
    thread = MagicMock()

    def send_side_effect(*_: object, **kwargs: object) -> None:
        error_callback = cast("Callable[..., object]", kwargs["error_callback"])
        GLib.idle_add(lambda: error_callback(SimpleNamespace(status="mock_error")))

    thread.send.side_effect = send_side_effect

    with pytest.raises(ValueError, match="mock_error"):
        get_page_sync(thread)


@pytest.mark.integration
def test_mainloop_with_timeout_uses_budget(
    mainloop_with_timeout: Callable[..., _MainLoopWrapper],
    mocker: pytest.MockerFixture,
) -> None:
    """The fixture defaults to the in-process budget and accepts the tool one."""
    add_timeout = mocker.patch(
        "scantpaper.loop_helpers.GLib.timeout_add", return_value=1
    )

    default_wrapper = mainloop_with_timeout()
    add_timeout.assert_called_once_with(IN_PROCESS_WAIT_MS, default_wrapper.on_timeout)

    add_timeout.reset_mock()
    tool_wrapper = mainloop_with_timeout(timeout=REAL_TOOL_WAIT_MS)
    add_timeout.assert_called_once_with(REAL_TOOL_WAIT_MS, tool_wrapper.on_timeout)


@pytest.mark.integration
def test_import_in_mainloop_passes_budget(
    import_in_mainloop: Callable[..., None],
    mocker: pytest.MockerFixture,
) -> None:
    """The import fixture applies the budget passed for a real-tool import."""
    mlp = MagicMock()
    safe = mocker.patch("scantpaper.conftest.safe_mainloop", return_value=mlp)

    class _Doc:
        def import_files(self, **kwargs: object) -> None:
            cast("Callable[..., object]", kwargs["finished_callback"])(None)

    import_in_mainloop(_Doc(), ["image.png"], timeout=REAL_TOOL_WAIT_MS)
    safe.assert_called_once_with(REAL_TOOL_WAIT_MS)


@pytest.mark.integration
def test_wait_until_reports_timeout(wait_until: Callable[..., None]) -> None:
    """An unmet wait fails promptly and names the condition."""
    with pytest.raises(TimeoutError, match="wait condition"):
        wait_until(lambda: False, timeout=1, description="wait condition")


@pytest.mark.integration
def test_wait_until_reraises_predicate_error(wait_until: Callable[..., None]) -> None:
    """A failing predicate is reported instead of waiting for the timeout."""

    def fail() -> bool:
        msg = "bad predicate"
        raise ValueError(msg)

    with pytest.raises(ValueError, match="bad predicate"):
        wait_until(fail, timeout=IN_PROCESS_WAIT_MS)


class _BlockingThread(BaseThread):
    """Worker that blocks until teardown releases it."""

    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self.executed: list[str] = []

    @override
    def input_handler(self, request: Request) -> object:
        self.executed.append(request.process)
        self.started.set()
        self.release.wait(timeout=5)
        return request.args

    def do_block(self, _request: Request) -> None:
        """Wait in input_handler only."""

    def do_mark(self, _request: Request) -> None:
        """Record that queued work was not cancelled."""

    @override
    def drain_cancelled_requests(self) -> None:
        super().drain_cancelled_requests()
        self.release.set()


@pytest.mark.integration
def test_stop_lingering_threads_cancels_queued_work() -> None:
    """Teardown drops queued requests, joins the worker, and clears responses."""
    thread = _BlockingThread()
    thread.start()
    try:
        thread.send("block")
        assert thread.started.wait(timeout=5)
        thread.send("mark")
        assert thread in BaseThread.LiveThreads
        _stop_lingering_threads()
        assert thread.requests.empty(), "queued request drained"
        assert "mark" not in thread.executed, "queued work never ran"
        assert not thread.is_alive(), "worker joined"
        assert thread.responses.empty(), "responses drained"
        assert thread not in BaseThread.LiveThreads, "worker released"
    finally:
        thread.release.set()
        thread.join(timeout=5)


_STRAY_WORKER_TESTS = """
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

import pytest
from typing_extensions import override

from scantpaper.basethread import BaseThread

if TYPE_CHECKING:
    from scantpaper.basethread import Request

_STRAY = "stray worker log from previous test"
_GO = threading.Event()
_NOISY_DONE = threading.Event()
_WORKER: BaseThread | None = None


class _Worker(BaseThread):
    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()

    @override
    def input_handler(self, request: Request) -> object:
        if request.process == "block":
            self.started.set()
            _GO.wait(timeout=5)
        return request.args

    def do_block(self, _request: Request) -> None:
        pass

    def do_noisy(self, _request: Request) -> None:
        try:
            logging.getLogger("scantpaper.tests.stray").error(_STRAY)
        finally:
            _NOISY_DONE.set()

    @override
    def drain_cancelled_requests(self) -> None:
        super().drain_cancelled_requests()
        _GO.set()


def test_first_leaves_a_queued_noisy_request() -> None:
    global _WORKER
    worker = _Worker()
    _WORKER = worker
    worker.start()
    worker.send("block")
    assert worker.started.wait(timeout=5)
    worker.send("noisy")


def test_second_does_not_capture_previous_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert _WORKER is not None
    if _WORKER.is_alive():
        _GO.set()
        _NOISY_DONE.wait(timeout=5)
    assert _STRAY not in caplog.text
"""


@pytest.mark.integration
def test_previous_worker_log_does_not_reach_next_test(
    tmp_path: pathlib.Path,
) -> None:
    """A previous test's queued worker log stays out of the next test."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "test_stray.py").write_text(_STRAY_WORKER_TESTS, encoding="utf-8")
    repo_root = pathlib.Path(__file__).resolve().parents[3]
    env = dict(os.environ)
    env.pop("PYTEST_ADDOPTS", None)
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(repo_root / "src"),
            env.get("PYTHONPATH", ""),
        ]
    ).rstrip(os.pathsep)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-c",
            str(repo_root / "pyproject.toml"),
            "-p",
            "scantpaper.conftest",
            "-o",
            "addopts=",
            str(project / "test_stray.py"),
        ],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

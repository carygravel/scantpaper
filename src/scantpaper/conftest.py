"""Some helper functions to reduce boilerplate."""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import pathlib
import queue
import subprocess
import tempfile
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

# GTK4 auto-selects a GL-based renderer (ngl/gl), which under pytest-xvfb's
# Xvfb (no DRI3) runs on Mesa's software rasteriser and segfaults the suite
# (reproducibly in test_dialog_scan.py). Pin the cairo renderer and stop GDK
# from initialising EGL at display open, which also silences the
# "libEGL warning: DRI3 error" noise. setdefault so a developer can still
# override with e.g. GSK_RENDERER=ngl when debugging renderer behaviour.
os.environ.setdefault("GDK_DISABLE", "gl")
os.environ.setdefault("GSK_RENDERER", "cairo")

import gi
import pytest
from PIL import Image, ImageDraw, ImageFont

from scantpaper import config
from scantpaper.app_window import _attach_selection_css
from scantpaper.basethread import BaseThread
from scantpaper.const import IN_PROCESS_WAIT_MS
from scantpaper.deprecations import deprecated_symbol, is_allowed
from scantpaper.dialog.sane import SaneScanDialog
from scantpaper.frontend import enums
from scantpaper.frontend.image_sane import decode_info
from scantpaper.helpers import decimal_separator, grouping_separator
from scantpaper.loop_helpers import _MainLoopWrapper, safe_mainloop
from scantpaper.tests.environment import DE_LOCALE, has_locale
from scantpaper.tests.scan_mocks import FastSaneThread, build_scan_options

# Predicate failures are captured out of the GLib timeout callback so they do
# not get swallowed and turn into a timeout. Cover the builtin failure classes
# a test predicate can reasonably raise.
_PREDICATE_ERRORS = (
    AssertionError,
    AttributeError,
    KeyError,
    LookupError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)

if TYPE_CHECKING:
    import warnings
    from collections.abc import Callable, Generator, Iterable
    from typing import Protocol

    from scantpaper.basethread import Request, Response
    from scantpaper.frontend.image_sane import SaneThread
    from scantpaper.scanner.options import Option

    class _TerminalReporter(Protocol):
        def write_line(self, text: str, **markup: object) -> None: ...

    class _PluginManager(Protocol):
        def get_plugin(self, name: str) -> _TerminalReporter | None: ...

    class _SessionConfig(Protocol):
        @property
        def pluginmanager(self) -> _PluginManager: ...

    class _Session(Protocol):
        @property
        def config(self) -> _SessionConfig: ...

        exitstatus: int


gi.require_version("Gtk", "4.0")

from gi.repository import (  # noqa: E402
    Gdk,
    GLib,
    Gtk,
)

Image.MAX_IMAGE_PIXELS = None

WHITE = 255

# A test-only override naming a font file. A set value is authoritative.
_FONT_ENV = "SCANTPAPER_TEST_FONT"
_FONT_PROBE_SIZE = 12

# Fonts tried before asking fontconfig, in preference order.
_FONT_PATHS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
)

logger = logging.getLogger(__name__)


def _font_error(path: str) -> ValueError:
    """Return the error for an override that is not a loadable font file."""
    return ValueError(
        f"{_FONT_ENV} names {path!r}, which cannot be loaded as a font; "
        "unset it or point it at a font file"
    )


def _validate_font_file(path: str) -> None:
    """Raise ValueError when path is not a loadable font file."""
    if not pathlib.Path(path).is_file():
        raise _font_error(path)
    try:
        ImageFont.truetype(path, _FONT_PROBE_SIZE)
    except OSError as error:
        raise _font_error(path) from error


def _font_loads(path: str) -> bool:
    """Return whether Pillow can load path as a font."""
    try:
        ImageFont.truetype(path, _FONT_PROBE_SIZE)
    except OSError:
        return False
    return True


def _fc_match_font() -> str | None:
    """Return fontconfig's regular sans font, or None when unavailable."""
    try:
        result = subprocess.run(
            ["fc-match", "--format=%{file}", "sans:style=Regular"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return None


def resolve_test_font_path() -> str | None:
    """Return the test font path, or None when only Pillow's default loads."""
    override = os.environ.get(_FONT_ENV)
    if override is not None:
        _validate_font_file(override)
        return override
    for path in _FONT_PATHS:
        if _font_loads(path):
            return path
    matched = _fc_match_font()
    if matched is not None and _font_loads(matched):
        return matched
    return None


def load_font_from(
    path: str | None, size: int
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the font at path, or Pillow's default when path is None."""
    if path is not None:
        return ImageFont.truetype(path, size)
    try:
        return _load_default(size=size)
    except TypeError:
        return _load_default()


def pytest_configure(config: pytest.Config) -> None:
    """Validate the test font override, if any."""
    del config  # Only the hook signature needs the config argument now.
    override = os.environ.get(_FONT_ENV)
    if override is not None:
        try:
            _validate_font_file(override)
        except ValueError as error:
            raise pytest.UsageError(str(error)) from error


@pytest.fixture(scope="session")
def test_font_path() -> str | None:
    """Return the font path shared by the image fixtures."""
    return resolve_test_font_path()


_TEARDOWN_JOIN_TIMEOUT_S = 2


def _stop_lingering_threads() -> None:
    """Cancel queued work, stop lingering workers, and release their resources."""
    threads = list(BaseThread.LiveThreads)
    for thread in threads:
        thread.drain_cancelled_requests()
        if thread.is_alive():
            BaseThread.send(thread, "quit")
    for thread in threads:
        if thread.is_alive():
            thread.join(timeout=_TEARDOWN_JOIN_TIMEOUT_S)
    # A worker can still have responses or pending sources after the test that
    # created it. Release its sources and pipe descriptors directly and drop
    # any queued responses so the next test starts clean.
    for thread in threads:
        thread.release_resources()
        while not thread.responses.empty():
            with contextlib.suppress(queue.Empty):
                thread.responses.get_nowait()


@pytest.fixture(autouse=True)
def quit_lingering_threads() -> Generator[None, None, None]:
    """Quit any BaseThread still alive after a test, releasing its resources."""
    yield
    _stop_lingering_threads()


@pytest.fixture
def _selection_css() -> Generator[None, None, None]:
    """Attach the application's .rubberband rule and remove it afterwards.

    GTK CSS providers are global to the display, so a test that wants the
    shipped selection style must hold it for just its own duration and
    remove it again, or the rule leaks into every later pixel comparison.
    """
    display = Gdk.Display.get_default()
    provider = _attach_selection_css()
    try:
        yield
    finally:
        Gtk.StyleContext.remove_provider_for_display(display, provider)


def _require_de_locale() -> None:
    """Skip the current test when the de_DE.utf8 locale is not installed."""
    if not has_locale(DE_LOCALE):
        pytest.skip(f"{DE_LOCALE} locale not available")


@pytest.fixture
def comma_locale(monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    """Force the configured locale to a decimal-comma locale and reset the separator cache.

    Skips when the de_DE.utf8 locale is not installed on the system.
    """
    _require_de_locale()

    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()
    yield decimal_separator()
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()


@pytest.fixture
def dot_locale(monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    """Force the configured locale to a period decimal separator and reset the separator cache."""
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()
    yield decimal_separator()
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()


@pytest.fixture
def read_only_session(mocker: pytest.MockerFixture) -> SimpleNamespace:
    """Toggle a simulated read-only session directory.

    Root ignores directory permission bits, so tests flip this switch to make
    PID-file creation fail deterministically instead of calling chmod.
    """
    state = SimpleNamespace(read_only=False)
    # Cast to a callable: the wrapper forwards arbitrary arguments, which no
    # single TemporaryFile overload signature accepts.
    real_temporary_file = cast("Callable[..., object]", tempfile.TemporaryFile)

    def temporary_file(*args: object, **kwargs: object) -> object:
        if state.read_only:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
        return real_temporary_file(*args, **kwargs)

    mocker.patch("tempfile.TemporaryFile", side_effect=temporary_file)
    return state


@pytest.fixture
def make_sane_scan_dialog(
    mocker: pytest.MockerFixture,
) -> Generator[Callable[..., SaneScanDialog], None, None]:
    """Build SaneScanDialogs with a worker double and destroy them after the test."""
    mocker.patch("scantpaper.dialog.sane.SaneThread", FastSaneThread)
    created: list[tuple[SaneScanDialog, Gtk.Window, BaseThread | None]] = []

    def make(*args: object, **kwargs: object) -> SaneScanDialog:
        parent = Gtk.Window()
        dialog = SaneScanDialog(*args, transient_for=parent, **kwargs)
        thread = getattr(dialog, "thread", None)
        created.append(
            (dialog, parent, thread if isinstance(thread, BaseThread) else None)
        )
        return dialog

    yield make
    for dialog, parent, thread in created:
        if thread is not None:
            if thread.is_alive():
                thread.quit()
                thread.join(timeout=1)
            thread.release_resources()
        dialog.destroy()
        parent.destroy()


@pytest.fixture
def sane_scan_dialog(
    make_sane_scan_dialog: Callable[..., SaneScanDialog],
) -> SaneScanDialog:
    """Return a SaneScanDialog with a mocked SANE backend and a disposable parent."""
    return make_sane_scan_dialog(title="title")


@pytest.fixture
def sane_scan_mocks(request: pytest.FixtureRequest) -> SimpleNamespace:
    """raw_options and mocked SaneThread do_* methods for scan-dialog tests."""
    extra_options = getattr(request, "param", None) or {}
    extra_handle = extra_options.get("handle", {})
    raw_options = build_scan_options(
        [
            "brightness-100-100-1",
            "contrast-100-100-1",
            "resolution-600",
            "x-resolution-150-225-300-600-900-1200",
            "y-resolution-150-225-300-600-900-1200-1800-2400",
            "geometry",
            "scan-area-maximum-a4",
            "tl-x-215899",
            "tl-y-297179",
            "br-x-215899",
            "br-y-297179",
            "source-flatbed-automatic-document-feeder",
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
            brightness=0,
            contrast=0,
            resolution=600,
            x_resolution=300,
            y_resolution=300,
            scan_area="Maximum",
            tl_x=0,
            tl_y=0,
            br_x=215.899993896484,
            br_y=297.179992675781,
            source="Flatbed",
            **extra_handle,
        )
        return raw_options

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """mocked_do_set_option."""
        info = 0
        key, value = _request.args
        if key == "source" and value == "Automatic Document Feeder":
            raw_options[10] = raw_options[10]._replace(
                constraint=(0, 215.899993896484, 0)
            )
            cast("object", self.device_handle).br_x = 215.899993896484
            raw_options[11] = raw_options[11]._replace(
                constraint=(0, 355.599990844727, 0)
            )
            cast("object", self.device_handle).br_y = 355.599990844727
            info = enums.INFO_RELOAD_OPTIONS
        setattr(self.device_handle, key.replace("-", "_"), value)
        return cast("int", (info))

    def mocked_do_scan_page(self: SaneThread, _request: Request) -> Image.Image:
        """mocked_do_scan_page page."""
        if self.device_handle is None:
            msg = "must open device before starting scan"
            raise ValueError(msg)
        return Image.new("1", (100, 100))

    def patch_all(mocker: pytest.MockerFixture) -> None:
        """Patch the SaneThread do_* methods used by scan-dialog tests."""
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_scan_page", mocked_do_scan_page
        )

    return SimpleNamespace(
        raw_options=raw_options,
        mocked_do_open_device=mocked_do_open_device,
        mocked_do_get_options=mocked_do_get_options,
        mocked_do_set_option=mocked_do_set_option,
        mocked_do_scan_page=mocked_do_scan_page,
        patch_all=patch_all,
    )


@pytest.fixture
def inexact_scan_mocks(
    request: pytest.FixtureRequest,
) -> SimpleNamespace:
    """raw_options and mocked SaneThread do_* methods for the test_inexact family."""
    extra_options = getattr(request, "param", None) or {}
    extra_handle = extra_options.get("handle", {})
    extra_option_names = extra_options.get("options", [])
    raw_options = build_scan_options(
        [
            "source-adf-document-table",
            "resolution-50-1200",
            "br-x-356",
            "br-y-356",
            "tl-x-top-left-x",
            "tl-y-top-left-y",
        ]
    )
    for i, name in enumerate(extra_option_names, start=len(raw_options)):
        raw_options.append(build_scan_options([name])[1]._replace(index=i))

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
            **extra_handle,
        )
        self.device = device_name
        request.data(f"opened device '{self.device_name}'")

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        return raw_options

    def mocked_do_set_option(self: SaneThread, _request: Request) -> int:
        """Reproduce fi-4220C2dj ignoring paper changes due to INFO_INEXACT."""
        key, value = _request.args
        opt = next((o for o in raw_options if o.name == key), None)

        info = 0
        if key in ["br-x", "br-y", "tl-x", "tl-y"]:
            info = enums.INFO_RELOAD_PARAMS + enums.INFO_INEXACT
            value = cast("float", value) - 0.5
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

    def patch_all(mocker: pytest.MockerFixture) -> None:
        """Patch the SaneThread do_* methods used by the test_inexact family."""
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_set_option", mocked_do_set_option
        )

    def patch_open_get(mocker: pytest.MockerFixture) -> None:
        """Patch do_open_device/do_get_options, leaving do_set_option to the caller."""
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
        )

    return SimpleNamespace(
        raw_options=raw_options,
        mocked_do_open_device=mocked_do_open_device,
        mocked_do_get_options=mocked_do_get_options,
        mocked_do_set_option=mocked_do_set_option,
        patch_all=patch_all,
        patch_open_get=patch_open_get,
    )


@pytest.fixture
def infinite_reloads_scan_mocks() -> SimpleNamespace:
    """raw_options and open/get mocks for the test_infinite_reloads family."""
    raw_options = build_scan_options(
        [
            "resolution-100-200-300-600",
            "source-flatbed-adf",
            "tl-x-215900",
            "tl-y-297010",
            "br-x-215900",
            "br-y-297010",
        ]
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

    def mocked_do_get_options(_self: SaneThread, _request: Request) -> list[Option]:
        """mocked_do_get_options."""
        nonlocal raw_options
        return raw_options

    def patch_open_and_get(mocker: pytest.MockerFixture) -> None:
        """Patch the SaneThread do_open_device/do_get_options methods."""
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_open_device", mocked_do_open_device
        )
        mocker.patch(
            "scantpaper.dialog.sane.SaneThread.do_get_options", mocked_do_get_options
        )

    return SimpleNamespace(
        raw_options=raw_options,
        mocked_do_open_device=mocked_do_open_device,
        mocked_do_get_options=mocked_do_get_options,
        patch_open_and_get=patch_open_and_get,
    )


@pytest.fixture
def import_in_mainloop() -> Callable[..., None]:
    """Import paths in a blocking mainloop."""

    def anonymous(
        slist: object, paths: list[str], *, timeout: int = IN_PROCESS_WAIT_MS
    ) -> None:
        mlp = safe_mainloop(timeout)
        slist.import_files(
            paths=paths,
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

    return anonymous


@pytest.fixture
def set_saved_in_mainloop() -> Callable[..., None]:
    """set_saved in a blocking mainloop."""

    def anonymous(
        slist: object,
        page_id: str,
        *,
        saved: bool = True,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> None:
        mlp = safe_mainloop(timeout)
        slist.thread.send(
            "set_saved", page_id, saved, finished_callback=lambda _response: mlp.quit()
        )
        mlp.run()

    return anonymous


@pytest.fixture
def set_text_in_mainloop() -> Callable[[object, str, str], None]:
    """set_text in a blocking mainloop."""

    def anonymous(
        slist: object,
        page_id: str,
        text: str,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> None:
        mlp = safe_mainloop(timeout)
        slist.thread.send(
            "set_text", page_id, text, finished_callback=lambda _response: mlp.quit()
        )
        mlp.run()

    return anonymous


@pytest.fixture
def set_annotations_in_mainloop() -> Callable[[object, str, object], None]:
    """set_annotations in a blocking mainloop."""

    def anonymous(
        slist: object,
        page_id: str,
        annotations: object,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> None:
        mlp = safe_mainloop(timeout)
        slist.thread.send(
            "set_annotations",
            page_id,
            annotations,
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

    return anonymous


@pytest.fixture
def set_resolution_in_mainloop() -> Callable[[object, str, float, float], None]:
    """set_resolution in a blocking mainloop."""

    def anonymous(
        slist: object,
        page_id: str,
        xres: float,
        yres: float,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> None:
        mlp = safe_mainloop(timeout)
        slist.thread.send(
            "set_resolution",
            page_id,
            xres,
            yres,
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

    return anonymous


@pytest.fixture
def get_page_sync() -> Callable[..., object]:
    """Get a page synchronously via async send()."""

    def anonymous(
        thread: BaseThread,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
        **kwargs: object,
    ) -> object:
        result = [None]
        error = [None]
        mlp = safe_mainloop(timeout)

        def on_finished(response: Response) -> None:
            result[0] = response.info
            mlp.quit()

        def on_error(response: Response) -> None:
            error[0] = response.status
            mlp.quit()

        thread.send(
            "get_page",
            kwargs,
            finished_callback=on_finished,
            error_callback=on_error,
        )
        mlp.run()

        if error[0] is not None:
            raise ValueError(error[0])

        return result[0]

    return anonymous


@pytest.fixture
def mainloop_with_timeout() -> Callable[..., _MainLoopWrapper]:
    """Start a mainloop with a wait budget."""

    def anonymous(*, timeout: int = IN_PROCESS_WAIT_MS) -> _MainLoopWrapper:
        wrapper = _MainLoopWrapper(GLib.MainLoop())
        wrapper.install_timeout(timeout)
        return wrapper

    return anonymous


@pytest.fixture
def wait_until() -> Callable[..., None]:
    """Pump the main loop until a predicate is true, or fail with a diagnostic."""

    def anonymous(
        predicate: Callable[[], bool],
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
        description: str | None = None,
    ) -> None:
        name = description or getattr(predicate, "__qualname__", repr(predicate))
        loop = safe_mainloop(timeout, f"condition not satisfied: {name}")
        poll_id = 0
        completed = False
        predicate_error: Exception | None = None

        def poll() -> bool:
            nonlocal completed, predicate_error
            try:
                satisfied = predicate()
            except _PREDICATE_ERRORS as err:
                predicate_error = err
                completed = True
                loop.quit()
                return False
            if satisfied:
                completed = True
                loop.quit()
                return False
            return True

        poll_id = GLib.timeout_add(10, poll)
        try:
            loop.run()
        finally:
            if not completed:
                GLib.source_remove(poll_id)
        if predicate_error is not None:
            raise predicate_error

    return anonymous


@pytest.fixture
def set_device_wait_reload(
    mainloop_with_timeout: Callable[..., _MainLoopWrapper],
) -> Callable[[SaneScanDialog, str], None]:
    """Set the device and wait for the options to load."""

    def anonymous(
        dialog: SaneScanDialog,
        device: str,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> None:
        loop = mainloop_with_timeout(timeout=timeout)
        signal = None

        def reloaded_scan_options_cb(_arg: object) -> None:
            dialog.disconnect(signal)
            loop.quit()

        signal = dialog.connect("reloaded-scan-options", reloaded_scan_options_cb)
        dialog.device_list = [
            SimpleNamespace(name=device, vendor="", model="", label=""),
        ]
        dialog.device = device
        loop.run()

    return anonymous


@pytest.fixture
def set_option_in_mainloop(
    mainloop_with_timeout: Callable[..., _MainLoopWrapper],
) -> Callable[[SaneScanDialog, str, object], bool]:
    """Set the given option, and wait for it to finish."""

    def anonymous(
        dialog: SaneScanDialog,
        name: str,
        value: object,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> bool:
        loop = mainloop_with_timeout(timeout=timeout)
        callback_ran = False

        def callback(
            _arg1: object, _arg2: object, _arg3: object, _arg4: object
        ) -> None:
            nonlocal loop
            nonlocal signal
            nonlocal callback_ran
            callback_ran = True
            dialog.disconnect(signal)
            loop.quit()

        signal = dialog.connect("changed-scan-option", callback)
        options = dialog.available_scan_options
        dialog.set_option(options.by_name(name), value)
        loop.run()
        return callback_ran

    return anonymous


@pytest.fixture
def set_paper_in_mainloop(
    mainloop_with_timeout: Callable[..., _MainLoopWrapper],
) -> Callable[[SaneScanDialog, str | None], bool]:
    """Set the given paper, and wait for it to finish."""

    def anonymous(
        dialog: SaneScanDialog,
        paper: str | None,
        *,
        timeout: int = IN_PROCESS_WAIT_MS,
    ) -> bool:
        loop = mainloop_with_timeout(timeout=timeout)
        callback_ran = False

        def changed_paper(_widget: object, _paper: object) -> None:
            nonlocal loop
            nonlocal signal
            nonlocal callback_ran
            callback_ran = True
            dialog.disconnect(signal)
            loop.quit()

        signal = dialog.connect("changed-paper", changed_paper)
        dialog.paper = paper
        loop.run()
        return callback_ran

    return anonymous


HOCR_HEADER = """<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">
<html>
<head>
<title></title>
<meta http-equiv="Content-Type" content="text/html;charset=utf-8" >
<meta name='ocr-system' content='tesseract'>
</head>
"""


@pytest.fixture
def temp_db() -> Generator[SimpleNamespace, None, None]:
    """Return a temporary db."""
    # SIM115 — cross-scope file handle used intentionally
    f = tempfile.NamedTemporaryFile(  # noqa: SIM115
        suffix=".db", delete=False
    )
    f.close()
    yield SimpleNamespace(name=f.name)
    for suffix in ("", "-wal", "-shm"):
        with contextlib.suppress(FileNotFoundError):
            pathlib.Path(f.name + suffix).unlink()


@pytest.fixture
def temp_cjb2() -> object:
    """Return a temporary cjb2."""
    return tempfile.NamedTemporaryFile(suffix=".cjb2")


@pytest.fixture
def temp_djvu() -> object:
    """Return a temporary djvu."""
    return tempfile.NamedTemporaryFile(suffix=".djvu")


@pytest.fixture
def temp_gif() -> object:
    """Return a temporary gif."""
    return tempfile.NamedTemporaryFile(suffix=".gif")


@pytest.fixture
def temp_jpg() -> object:
    """Return a temporary jpg."""
    return tempfile.NamedTemporaryFile(suffix=".jpg")


@pytest.fixture
def temp_pbm() -> object:
    """Return a temporary pbm."""
    return tempfile.NamedTemporaryFile(suffix=".pbm")


@pytest.fixture
def temp_pnm() -> object:
    """Return a temporary pnm."""
    return tempfile.NamedTemporaryFile(suffix=".pnm")


@pytest.fixture
def temp_ppm() -> object:
    """Return a temporary ppm."""
    return tempfile.NamedTemporaryFile(suffix=".ppm")


@pytest.fixture
def temp_png() -> object:
    """Return a temporary png."""
    return tempfile.NamedTemporaryFile(suffix=".png")


@pytest.fixture
def temp_pdf() -> object:
    """Return a temporary pdf."""
    return tempfile.NamedTemporaryFile(suffix=".pdf")


@pytest.fixture
def temp_tif() -> object:
    """Return a temporary tif file."""
    return tempfile.NamedTemporaryFile(suffix=".tif")


@pytest.fixture
def temp_txt() -> object:
    """Return a temporary txt file."""
    return tempfile.NamedTemporaryFile(suffix=".txt", mode="wt")


def _create_rose_image() -> Image.Image:
    """Create a 70x46 RGB image resembling the ImageMagick rose: sample."""
    img = Image.new("RGB", (70, 46))
    pixels = cast("dict[tuple[int, int], tuple[int, int, int]]", img.load())
    for y in range(46):
        for x in range(70):
            r = int(255 * (1 - ((x - 35) ** 2 + (y - 23) ** 2) / 2000))
            g = int(128 * (1 - ((x - 20) ** 2 + (y - 15) ** 2) / 1500))
            b = int(180 * (1 - ((x - 50) ** 2 + (y - 30) ** 2) / 1800))
            pixels[x, y] = (
                max(0, min(255, r)),
                max(0, min(255, g)),
                max(0, min(255, b)),
            )
    return img


def _load_default(
    **kwargs: float | None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Call Pillow's load_default, tolerating its version-varying signature."""
    return ImageFont.load_default(**kwargs)


def _create_qbfox_image(font_path: str | None = None) -> Image.Image:
    """Create a rotated grayscale image with 'The quick brown fox' text."""
    font_size = 72
    font = load_font_from(font_path, font_size)
    font_source = font_path or "PIL default"
    print(f"[conftest] _create_qbfox_image: font_source={font_source}", flush=True)
    print(
        f"[conftest] _create_qbfox_image: Pillow version={Image.__version__}",
        flush=True,
    )
    print(f"[conftest] _create_qbfox_image: font={font}", flush=True)
    text = "The quick brown fox"
    print(
        f"[conftest] _create_qbfox_image: font.getbbox(text)={font.getbbox(text)}",
        flush=True,
    )
    print(
        f"[conftest] _create_qbfox_image: font.getmetrics()={font.getmetrics()}",
        flush=True,
    )
    canvas = Image.new("L", (2400, 600), 255)
    draw = ImageDraw.Draw(canvas)
    draw.text((100, 200), text, fill=0, font=font)
    canvas.save("/tmp/qbfox_before_crop.png")
    # get_flattened_data was added in Pillow 12.1.0; fall back to getdata for older versions
    _get_data = getattr(canvas, "get_flattened_data", canvas.getdata)
    pixels = list(cast("Iterable[int]", _get_data()))
    print(
        f"[conftest] _create_qbfox_image: pixel min={min(pixels)} max={max(pixels)} "
        f"non_white={sum(1 for p in pixels if p != WHITE)}",
        flush=True,
    )
    mask = canvas.point(lambda x: 0 if x == WHITE else WHITE)
    bbox = mask.getbbox()
    print(f"[conftest] _create_qbfox_image: text_bbox={bbox}", flush=True)
    if bbox:
        pad = 40
        canvas = canvas.crop(
            (
                max(bbox[0] - pad, 0),
                max(bbox[1] - pad, 0),
                min(bbox[2] + pad, canvas.width),
                min(bbox[3] + pad, canvas.height),
            )
        )
    w, h = canvas.size
    min_w, min_h = 400, 100
    if w < min_w or h < min_h:
        scale = max(min_w / w, min_h / h)
        canvas = canvas.resize(
            (int(w * scale), int(h * scale)), Image.Resampling.LANCZOS
        )
    return canvas.rotate(90, expand=True)


@pytest.fixture(scope="session")
def rose_pnm() -> Generator[str, None, None]:
    """Return a session-scoped pnm file with a rose image."""
    fd, path = tempfile.mkstemp(suffix=".pnm")
    os.close(fd)
    _create_rose_image().save(path, "PPM")
    yield path
    pathlib.Path(path).unlink()


@pytest.fixture(scope="session")
def rose_png() -> Generator[str, None, None]:
    """Return a session-scoped png file with a rose image."""
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    _create_rose_image().save(path, "PNG")
    yield path
    pathlib.Path(path).unlink()


@pytest.fixture(scope="session")
def rose_jpg() -> Generator[str, None, None]:
    """Return a session-scoped jpg file with a rose image."""
    fd, path = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    _create_rose_image().save(path, "JPEG")
    yield path
    pathlib.Path(path).unlink()


@pytest.fixture(scope="session")
def rose_tif() -> Generator[str, None, None]:
    """Return a session-scoped tif file with a rose image."""
    fd, path = tempfile.mkstemp(suffix=".tif")
    os.close(fd)
    _create_rose_image().save(path, "TIFF")
    yield path
    pathlib.Path(path).unlink()


@pytest.fixture(scope="session")
def rotated_qbfox_pnm(
    test_font_path: str | None,
) -> Generator[str, None, None]:
    """Return a session-scoped image with quick brown fox text."""
    fd, path = tempfile.mkstemp(suffix=".pnm")
    os.close(fd)
    _create_qbfox_image(test_font_path).save(path)
    yield path
    pathlib.Path(path).unlink()


@pytest.fixture
def rotated_qbfox_pnm_im(temp_pnm: object) -> object:
    """Return an ImageMagick-generated image with quick brown fox text."""
    subprocess.run(  # noqa: S603 - test-controlled ImageMagick args; explicit shell=False
        [
            config.CONVERT_COMMAND,
            "-density",
            "300",
            "label:The quick brown fox",
            "-alpha",
            "Off",
            "-depth",
            "1",
            "-colorspace",
            "Gray",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            "-rotate",
            "-90",
            temp_pnm.name,
        ],
        check=True,
        shell=False,
    )
    return temp_pnm


@pytest.fixture
def clean_up_files() -> Callable[[list[str]], None]:
    """Clean up given files."""

    def anonymous(files: list[str]) -> None:
        for fname in files:
            if pathlib.Path(fname).is_file() or pathlib.Path(fname).is_symlink():
                pathlib.Path(fname).unlink()

    return anonymous


@pytest.fixture
def datadir(request: pytest.FixtureRequest) -> str:
    """Return the directory for test data."""
    return f"{request.fspath.dirname}/"


# Deprecation warnings from shipped code or from PyGObject overrides it
# triggers. Test-code and unrelated third-party warnings are out of scope.
_VIOLATIONS: dict[str, set[str]] = {}


def _is_shipped_warning(filename: str) -> bool:
    path = filename.replace("\\", "/")
    if "/scantpaper/tests/" in path or path.endswith("/conftest.py"):
        return False
    return "/scantpaper/" in path or "/gi/overrides/" in path


def pytest_warning_recorded(
    warning_message: warnings.WarningMessage,
    when: str,
    nodeid: str,
    location: tuple[str, int, str] | None,
) -> None:
    """Collect deprecations that are neither allowlisted nor test-only."""
    del when, nodeid, location
    if not issubclass(warning_message.category, DeprecationWarning):
        return
    filename = warning_message.filename or ""
    if not _is_shipped_warning(filename):
        return
    symbol = deprecated_symbol(str(warning_message.message))
    if symbol is None or is_allowed(symbol):
        return
    _VIOLATIONS.setdefault(symbol, set()).add(f"{filename}:{warning_message.lineno}")


def pytest_sessionfinish(session: _Session, exitstatus: int) -> None:
    """Fail the run when an unallowlisted shipped deprecation appeared."""
    del exitstatus
    if not _VIOLATIONS:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_line("")
        reporter.write_line("Unallowlisted deprecation warnings:", red=True)
        for symbol, locations in sorted(_VIOLATIONS.items()):
            reporter.write_line(f"  {symbol}")
            for location in sorted(locations):
                reporter.write_line(f"    {location}")
    session.exitstatus = int(pytest.ExitCode.TESTS_FAILED)

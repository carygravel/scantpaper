"""Various helper functions."""

from __future__ import annotations

import datetime as dt
import locale
import logging
import pathlib
import re
import shutil
import subprocess
import weakref
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, cast

import gi

from scantpaper.const import DIALOG_ROW_SPACING, EMPTY, FRACTIONAL_DIGITS
from scantpaper.dialog import Dialog, MultipleMessage
from scantpaper.i18n import _

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    Gio,
    GLib,
    Gtk,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable
    from os import PathLike
    from typing import BinaryIO, TextIO

logger = logging.getLogger(__name__)

PROCESS_FAILED = -1
SETTING = {}
_MESSAGE_DIALOG = {"dialog": None}


def add_filter(
    file_chooser: Gtk.FileChooser, name: str, file_extensions: list[str]
) -> None:
    """Create a file filter to show only supported file types in FileChooser dialog."""
    ffilter = Gtk.FileFilter()
    for extension in file_extensions:
        # Create case insensitive pattern
        pattern = ["[" + char.upper() + char.lower() + "]" for char in extension]

        ffilter.add_pattern("*." + EMPTY.join(pattern))

    types = None
    for ext in file_extensions:
        if types is not None:
            types += f", *.{ext}"

        else:
            types = f"*.{ext}"

    ffilter.set_name(f"{name} ({types})")
    file_chooser.add_filter(ffilter)
    ffilter = Gtk.FileFilter()
    ffilter.add_pattern("*")
    ffilter.set_name("All files")
    file_chooser.add_filter(ffilter)


def pack_box(
    box: Gtk.Box,
    child: Gtk.Widget,
    *,
    expand: bool = False,
) -> Gtk.Widget:
    """Add a child to a box, translating GTK3 packing to GTK4 child props.

    Replaces the GTK3 ``pack_start`` calls, preserving their behaviour by
    setting the GTK4 child property (hexpand/vexpand) that used to be an
    argument.
    """
    box.append(child)

    if expand:
        if box.get_orientation() == Gtk.Orientation.VERTICAL:
            child.set_vexpand(True)
        else:
            child.set_hexpand(True)

    return child


def set_margins(widget: Gtk.Widget, value: int) -> None:
    """Set the same margin on all four sides of a widget."""
    widget.set_margin_top(value)
    widget.set_margin_bottom(value)
    widget.set_margin_start(value)
    widget.set_margin_end(value)


def strip_mnemonic_markers(label: str) -> str:
    """Return label as GTK draws it, with mnemonic markers removed.

    GTK consumes a single ``_`` as the mnemonic marker and shows the
    character after it underlined. A doubled ``__`` is one literal
    underscore, and a trailing ``_`` cannot mark anything, so it is kept.
    """
    visible: list[str] = []
    i = 0
    while i < len(label):
        char = label[i]
        if char != "_" or i + 1 == len(label):
            visible.append(char)
            i += 1
        elif label[i + 1] == "_":
            visible.append("_")
            i += 2
        else:
            visible.append(label[i + 1])
            i += 2
    return "".join(visible)


def icon_button(icon_name: str, tooltip: str) -> Gtk.Button:
    """Build an icon-only button with a tooltip and an accessible name."""
    button = Gtk.Button()
    button.set_child(Gtk.Image.new_from_icon_name(icon_name))
    button.set_tooltip_text(tooltip)
    button.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
    return button


def labelled_icon_button(icon_name: str, label: str) -> Gtk.Button:
    """Build a button showing an icon and a visible, accessible label."""
    button = Gtk.Button()
    content = Gtk.Box(spacing=DIALOG_ROW_SPACING)
    content.append(Gtk.Image.new_from_icon_name(icon_name))
    content.append(Gtk.Label.new_with_mnemonic(label))
    button.set_child(content)
    button.update_property(
        [Gtk.AccessibleProperty.LABEL], [strip_mnemonic_markers(label)]
    )
    return button


@lru_cache
def decimal_separator() -> str:
    """Return the decimal separator of the configured locale.

    The separator is read from the environment rather than the ambient
    LC_NUMERIC, because other code temporarily flips LC_NUMERIC to "C".
    The previous LC_NUMERIC state is restored before returning.
    """
    previous = locale.setlocale(locale.LC_NUMERIC, None)
    locale.setlocale(locale.LC_NUMERIC, "")
    sep = locale.localeconv()["decimal_point"]
    locale.setlocale(locale.LC_NUMERIC, previous)
    return sep


@lru_cache
def grouping_separator() -> str:
    """Return the digit grouping separator of the configured locale.

    Mirrors decimal_separator(): read from the environment, restore the
    previous LC_NUMERIC state. May be empty for locales without digit
    grouping, such as "C".
    """
    previous = locale.setlocale(locale.LC_NUMERIC, None)
    locale.setlocale(locale.LC_NUMERIC, "")
    sep = locale.localeconv()["thousands_sep"]
    locale.setlocale(locale.LC_NUMERIC, previous)
    return sep


def format_number(number: float) -> str:
    """Format a number with the locale's decimal separator.

    Whole numbers keep no decimal part (210 not 210.0), while fractional
    values use the locale's separator (115,2 in a comma locale). Fractional
    precision follows Python's :g formatting.
    """
    text = f"{number:g}"
    sep = decimal_separator()
    if sep not in (".", ""):
        text = text.replace(".", sep)
    return text


def format_number_precise(number: float) -> str:
    """Format a number with the locale separator, keeping full precision.

    Scan-option values must round-trip unchanged (e.g. 1.07818603515625), so
    the text keeps str()'s precision and only the separator is localized.
    """
    text = str(number)
    sep = decimal_separator()
    if sep not in (".", ""):
        text = text.replace(".", sep)
    return text


def parse_number(
    text: str, number_type: type[int | float] = float, *, strict: bool = True
) -> int | float:
    """Parse user-entered text into a number, accepting the locale's separator.

    With strict=True only digits, a single locale decimal separator and
    right-aligned groups of three digits separated by the locale grouping
    separator are accepted; anything else raises ValueError. With
    strict=False the historical lenient behaviour is kept: the first locale
    decimal separator is translated and the rest is handed to number_type.
    """
    if strict:
        _validate_strict_number(text)
        grp = grouping_separator()
        if grp:
            text = text.replace(grp, "")
    sep = decimal_separator()
    if sep not in (".", ""):
        text = text.replace(sep, ".", 1)
    return number_type(text)


def _validate_strict_number(text: str) -> None:
    """Raise ValueError when text is not a number written in the locale."""
    dec = re.escape(decimal_separator())
    if grp := grouping_separator():
        grp = re.escape(grp)
        pattern = rf"^[+-]?(\d{{1,3}}({grp}\d{{3}})*|\d+)({dec}\d*)?$"
    else:
        pattern = rf"^[+-]?\d+({dec}\d*)?$"
    if not re.fullmatch(pattern, text):
        msg = f"'{text}' is not a number in this locale"
        raise ValueError(msg)


def spin_step(constraint: tuple[float, float, float]) -> int:
    """Whole-unit step for a ranged option, ignoring any fractional step."""
    if constraint[2] > 0:
        return max(1, int(constraint[2]))
    return 1


def fractional_digits(value: float, max_digits: int = FRACTIONAL_DIGITS) -> int:
    """Display precision for a numeric value, at most ``max_digits``.

    Trailing zeros are trimmed, so a whole value renders with 0 fractional
    digits, a value with one non-zero fraction digit with 1, and so on up to
    ``max_digits`` (``FRACTIONAL_DIGITS`` by default).
    """
    fraction = f"{value:.{max_digits}f}".partition(".")[2]
    return len(fraction.rstrip("0"))


def configure_fractional_spinbutton(
    widget: Gtk.SpinButton, digits: int = FRACTIONAL_DIGITS
) -> None:
    """Make a spin button fractional, locale-correct and strictly validated.

    Clears GTK's ``numeric`` filter so the locale decimal separator survives
    typing, keeps the displayed digits value-driven (trailing zeros are
    trimmed), and reverts any commit whose text is not a number written with
    the locale's separators.
    """
    widget.set_numeric(False)
    widget.set_digits(digits)

    def value_changed_trim_cb(_widget: Gtk.SpinButton) -> None:
        _widget.set_digits(fractional_digits(_widget.get_value(), digits))

    def commit_validate_cb(_widget: Gtk.SpinButton, *_args: object) -> None:
        try:
            value = float(parse_number(_widget.get_text()))
        except ValueError:
            # Invalid input: revert the text to the current value.
            value = _widget.get_value()
        _widget.set_value(value)

    def focus_leave_cb(_controller: Gtk.EventControllerFocus) -> None:
        commit_validate_cb(widget)

    def enter_key_cb(
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            commit_validate_cb(widget)
        return False

    widget.connect("value-changed", value_changed_trim_cb)
    focus_controller = Gtk.EventControllerFocus()
    focus_controller.connect("leave", focus_leave_cb)
    widget.add_controller(focus_controller)
    key_controller = Gtk.EventControllerKey()
    key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    key_controller.connect("key-pressed", enter_key_cb)
    widget.add_controller(key_controller)
    widget.set_digits(fractional_digits(widget.get_value(), digits))


def _weak_callback(obj: object, method_name: str) -> Callable[..., object | None]:
    """Create a weak callback."""
    ref = weakref.ref(obj)

    def callback(*args: object, **kwargs: object) -> object | None:
        instance = ref()
        if instance:
            return getattr(instance, method_name)(*args, **kwargs)
        return None

    return callback


@dataclass
class Proc:
    """Class for passing returncode, stdout & stderr."""

    returncode: int
    stdout: str | None
    stderr: str | None


def exec_command(cmd: list[str], pidfile: TextIO | None = None) -> Proc:
    """Wrap subprocess.Popen()."""
    logger.info(" ".join(cmd))
    try:
        # Put the child in its own session so that cancel() can killpg() it
        # without taking down the process group of the whole application.
        with subprocess.Popen(  # noqa: S603 - cmd from internal call sites; explicit shell=False
            cmd,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding=locale.getpreferredencoding(),
            start_new_session=pidfile is not None,
        ) as proc:
            logger.info("Spawned PID %s", proc.pid)
            if pidfile is not None:
                pidfile.write(str(proc.pid))
                pidfile.flush()
            stdout_data, stderr_data = proc.communicate()
            returncode = proc.returncode
    except FileNotFoundError as err:
        returncode, stdout_data, stderr_data = -1, None, str(err)

    return Proc(returncode, stdout_data, stderr_data)


def exec_command_run(  # noqa: PLR0913 - mirrors subprocess.run()'s surface; keyword-only after cmd/pidfile
    cmd: str | list[str],
    pidfile: TextIO | None = None,
    *,
    check: bool = False,
    capture_output: bool = False,
    text: bool = True,
    shell: bool = False,
    **kwargs: object,
) -> subprocess.CompletedProcess[str]:
    """Run a command like subprocess.run() but record the spawn pid for cancellation."""
    kwargs = dict(kwargs)
    if pidfile is not None:
        kwargs["start_new_session"] = True
    if capture_output:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
    kwargs["text"] = text
    try:
        # shell is forwarded deliberately; defaults to False
        with cast("Callable[..., subprocess.Popen[str]]", subprocess.Popen)(
            cmd,
            shell=shell,
            encoding=locale.getpreferredencoding(),
            **kwargs,
        ) as proc:
            if pidfile is not None:
                pidfile.write(str(proc.pid))
                pidfile.flush()
            stdout_data, stderr_data = proc.communicate()
            returncode = proc.returncode
    except FileNotFoundError as err:
        if check:
            raise
        return subprocess.CompletedProcess(cmd, PROCESS_FAILED, None, str(err))
    if check and returncode != 0:
        raise subprocess.CalledProcessError(
            returncode, cmd, output=stdout_data, stderr=stderr_data
        )
    return subprocess.CompletedProcess(cmd, returncode, stdout_data, stderr_data)


def program_version(
    stream: str, regex: str | re.Pattern[str], cmd: list[str]
) -> str | None:
    """Run command and parse version string from output."""
    return _program_version(stream, regex, exec_command(cmd))


def _program_version(
    stream: str, regex: str | re.Pattern[str], proc: Proc
) -> str | None:
    if proc.stdout is None:
        proc.stdout = ""
    if proc.stderr is None:
        proc.stderr = ""
    output = None
    if stream == "stdout":
        output = proc.stdout

    elif stream == "stderr":
        output = proc.stderr

    elif stream == "both":
        output = proc.stdout + proc.stderr

    else:
        logger.error("Unknown stream: '%s'", (stream,))

    regex2 = re.search(regex, output) if output is not None else None
    if regex2:
        return cast("str | None", (regex2.group(1)))
    if proc.returncode == PROCESS_FAILED:
        logger.info(proc.stderr)
        return None

    logger.info("Unable to parse version string from: '%s'", output)
    return None


def collate_metadata(
    settings: dict[str, object], today_and_now: dt.datetime
) -> dict[str, object]:
    """Collect metadata from settings dictionary."""
    metadata = {}
    for key in ["author", "title", "subject", "keywords"]:
        if key in settings:
            metadata[key] = settings[key]
    metadata["datetime"] = today_and_now + cast(
        "dt.timedelta", settings["datetime offset"]
    )
    if "use_time" not in settings:
        metadata["datetime"] = metadata["datetime"].replace(hour=0, minute=0, second=0)

    if "use_timezone" not in settings:
        metadata["datetime"] = metadata["datetime"].replace(tzinfo=dt.timezone.utc)
    return metadata


def expand_metadata_pattern(**kwargs: object) -> str:
    """Expand metadata template."""
    # Expand author, title and extension
    for key in ["author", "title", "subject", "keywords", "extension"]:
        if key not in kwargs or kwargs[key] is None:
            kwargs[key] = ""
        regex = r"%D" + key[0]
        kwargs["template"] = re.sub(
            regex,
            str(kwargs[key]),
            str(kwargs["template"]),
            flags=re.MULTILINE | re.DOTALL,
        )

    # Expand convert %Dx code to %x, convert using strftime and replace
    regex = re.search(
        r"%D([A-Za-z])", kwargs["template"], re.MULTILINE | re.DOTALL | re.VERBOSE
    )
    while regex:
        code = regex.group(1)
        template = f"%{code}"
        result = kwargs["docdate"].strftime(template)
        kwargs["template"] = re.sub(
            rf"%D{code}",
            result,
            kwargs["template"],
            flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        regex = re.search(
            r"%D([A-Za-z])", kwargs["template"], re.MULTILINE | re.DOTALL | re.VERBOSE
        )

    # Expand basic strftime codes
    kwargs["template"] = kwargs["today_and_now"].strftime(kwargs["template"])

    # avoid leading and trailing whitespace in expanded filename template
    kwargs["template"] = kwargs["template"].strip()
    if kwargs.get("convert_whitespace"):
        kwargs["template"] = re.sub(
            r"\s", r"_", kwargs["template"], flags=re.MULTILINE | re.DOTALL
        )
    return cast("str", (kwargs["template"]))


def run_dialog(dialog: Gtk.Dialog | Dialog) -> int | None:
    """Run a modal dialog synchronously, returning its response id.

    Gtk.Dialog.run() was removed in GTK4. GTK3 implemented run() as a nested
    main loop, so reimplement the same behaviour here to preserve the
    synchronous call sites that use it.
    """
    loop = GLib.MainLoop()
    response: list[int | None] = [None]

    def on_response(_widget: Gtk.Widget, resp: int) -> None:
        response[0] = resp
        loop.quit()

    dialog.connect("response", on_response)
    dialog.set_modal(True)
    dialog.present()
    loop.run()
    return response[0]


def show_message_dialog(**options: object) -> None:
    """Show message dialog."""
    dialog = _MESSAGE_DIALOG["dialog"]
    if not dialog:
        dialog = MultipleMessage(title=_("Messages"), transient_for=options["parent"])
        dialog.set_default_size(
            SETTING["message_window_width"], SETTING["message_window_height"]
        )
        _MESSAGE_DIALOG["dialog"] = dialog

    options["responses"] = SETTING["message"]
    dialog.add_message(options)

    response = None
    if dialog.grid_rows > 1:
        response = run_dialog(dialog)

    if response is not None:
        dialog.store_responses(response, SETTING["message"])
    # GTK4 removed the Gtk3 PyGObject Widget.get_size() tuple helper.
    SETTING["message_window_width"] = dialog.get_width()
    SETTING["message_window_height"] = dialog.get_height()
    dialog.destroy()


def get_tmp_dir(dirname: str | None, pattern: str) -> str | None:
    """If user selects session dir as tmp dir, return parent dir."""
    if dirname is None:
        return None
    while re.search(pattern, dirname):
        dirname = str(pathlib.Path(dirname).parent)
    return dirname


def remove_session_snapshot(snapshot: str | pathlib.Path) -> None:
    """Remove a session snapshot, its sidecars and its session directory."""
    path = pathlib.Path(snapshot)
    for suffix in ("", "-wal", "-shm"):
        pathlib.Path(f"{path}{suffix}").unlink(missing_ok=True)
    pathlib.Path(f"{path}.lock").unlink(missing_ok=True)

    if path.suffix != ".sdb":
        return
    session_dir = path.with_suffix("")
    if not session_dir.name.startswith("scantpaper-"):
        return
    try:
        shutil.rmtree(session_dir)
    except FileNotFoundError:
        return
    except OSError:
        logger.exception("Unable to remove session directory %s", session_dir)


def chooser_path(chooser: Gtk.FileChooser) -> str:
    """Return the path of the file selected in a GTK4 file chooser.

    GtkFileChooser.get_filename() was removed in GTK4; get_file() returns a
    Gio.File, which is always set once a save or open dialog is confirmed.
    """
    gfile = cast("Gio.File", chooser.get_file())
    return cast("str", gfile.get_path())


def chooser_paths(chooser: Gtk.FileChooser) -> list[str]:
    """Return the paths of the files selected in a GTK4 file chooser.

    Replaces GtkFileChooser.get_filenames(), which was removed in GTK4.
    """
    return [cast("str", gfile.get_path()) for gfile in chooser.get_files()]


def widget_allocation(widget: Gtk.Widget) -> Gdk.Rectangle:
    """Return a zero-origin allocation from a widget's current size.

    ``Gtk.Widget.get_allocation`` is deprecated in GTK 4.12; its supported
    replacements are the width and height accessors. The returned
    rectangle's ``x`` and ``y`` are always 0.
    """
    allocation = Gdk.Rectangle()
    allocation.width = widget.get_width()
    allocation.height = widget.get_height()
    return allocation


@contextmanager
def saved_style_context(
    widget: Gtk.Widget, *classes: str
) -> Generator[Gtk.StyleContext]:
    """Yield a saved style context with temporary CSS classes applied.

    The classes are attached to a transient CSS node created by saving the
    style context, not to the widget's own CSS node. This lets a draw or
    snapshot callback paint a styled variant without invalidating the
    widget's captured style. The saved state is restored even if the caller
    raises.
    """
    style = widget.get_style_context()
    style.save()
    try:
        for class_name in classes:
            style.add_class(class_name)
        yield style
    finally:
        style.restore()


def slurp(file: str | PathLike[str] | TextIO | BinaryIO) -> str:
    """Slurp file."""
    if hasattr(file, "read"):
        file.seek(0)
        content = cast("TextIO | BinaryIO", file).read()
        if isinstance(content, bytes):
            return content.decode("utf-8", "replace")
        return content
    with pathlib.Path(file).open(encoding="utf-8") as fhd:
        return fhd.read()


def recursive_slurp(files: Iterable[str | PathLike[str]]) -> None:
    """Recursively process files and directories, logging the contents of each file."""
    for file in files:
        if pathlib.Path(file).is_dir():
            recursive_slurp(pathlib.Path(file).glob("*"))
        else:
            output = slurp(file)
            if cast("str | None", output) is not None:
                output = output.rstrip()
                logger.info(output)

"""test helpers coverage."""

from __future__ import annotations

import datetime as dt
import gc
import locale
import pathlib
import subprocess
from io import BytesIO
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import gi
import pytest

from scantpaper import helpers
from scantpaper.const import (
    STYLE_CLASS_BACKGROUND,
    STYLE_CLASS_IMAGEVIEW,
    STYLE_CLASS_RUBBERBAND,
)
from scantpaper.dialog import COL_MESSAGE, Dialog, MultipleMessage
from scantpaper.helpers import (
    PROCESS_FAILED,
    Proc,
    _program_version,
    _weak_callback,
    chooser_path,
    chooser_paths,
    collate_metadata,
    configure_fractional_spinbutton,
    decimal_separator,
    exec_command,
    exec_command_run,
    expand_metadata_pattern,
    format_number,
    format_number_precise,
    fractional_digits,
    get_tmp_dir,
    grouping_separator,
    parse_number,
    program_version,
    recursive_slurp,
    run_dialog,
    saved_style_context,
    show_message_dialog,
    slurp,
    spin_step,
)
from scantpaper.tests.environment import DE_LOCALE, requires_locale

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo


def test_decimal_separator_default() -> None:
    """decimal_separator returns the configured separator and keeps LC_NUMERIC."""
    saved = locale.setlocale(locale.LC_NUMERIC)
    sep = decimal_separator()
    assert sep in (".", ","), "a separator is reported"
    assert locale.setlocale(locale.LC_NUMERIC) == saved, "state is restored"
    decimal_separator.cache_clear()


@requires_locale(DE_LOCALE)
def test_decimal_separator_comma_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """decimal_separator returns ',' when the configured locale uses a comma."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    assert decimal_separator() == ","
    decimal_separator.cache_clear()


@requires_locale(DE_LOCALE)
def test_decimal_separator_robust_to_lc_numeric_flip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The separator survives other code flipping LC_NUMERIC to 'C'."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    saved = locale.setlocale(locale.LC_NUMERIC, "C")
    assert decimal_separator() == ","
    assert locale.setlocale(locale.LC_NUMERIC) == "C", "ambient state preserved"
    locale.setlocale(locale.LC_NUMERIC, saved)
    decimal_separator.cache_clear()


def test_grouping_separator_default() -> None:
    """grouping_separator returns the configured separator and keeps LC_NUMERIC."""
    saved = locale.setlocale(locale.LC_NUMERIC)
    grp = grouping_separator()
    assert grp in (".", ",", ""), "a grouping separator is reported"
    assert locale.setlocale(locale.LC_NUMERIC) == saved, "state is restored"
    grouping_separator.cache_clear()


@requires_locale(DE_LOCALE)
def test_grouping_separator_comma_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """grouping_separator returns '.' in a de_DE locale."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    grouping_separator.cache_clear()
    assert grouping_separator() == "."
    grouping_separator.cache_clear()


def test_spin_step() -> None:
    """spin_step returns whole-unit steps, ignoring fractional ones."""
    assert spin_step((0.0, 100.0, 1.0)) == 1
    assert spin_step((0.0, 100.0, 0.0)) == 1
    assert spin_step((0.0, 100.0, -1.0)) == 1
    assert spin_step((0.0, 100.0, 0.5)) == 1
    assert spin_step((0.0, 100.0, 2.5)) == 2
    assert spin_step((0.0, 100.0, 297.18)) == 297


def test_fractional_digits() -> None:
    """fractional_digits trims trailing zeros up to the configured precision."""
    assert fractional_digits(174.0) == 0
    assert fractional_digits(174) == 0
    assert fractional_digits(115.2) == 1
    assert fractional_digits(115.25) == 2
    assert fractional_digits(115.20) == 1
    assert fractional_digits(-114.8) == 1
    assert fractional_digits(115.256) == 2


def test_format_number_default_locale() -> None:
    """format_number uses dots in a dot locale and trims whole numbers."""
    assert format_number(115.2) == "115.2"
    assert format_number(210.0) == "210"
    assert format_number(150) == "150"
    decimal_separator.cache_clear()


@requires_locale(DE_LOCALE)
def test_format_number_comma_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """format_number uses the comma in a comma locale."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    assert format_number(115.2) == "115,2"
    assert format_number(210.0) == "210"
    decimal_separator.cache_clear()


def test_parse_number_default_locale() -> None:
    """parse_number accepts dots in a dot locale and rejects junk."""
    assert parse_number("115.2") == 115.2
    assert parse_number("150", int) == 150
    with pytest.raises(ValueError, match="not a number"):
        parse_number("abc")
    with pytest.raises(ValueError, match="not a number"):
        parse_number("1,5")
    assert parse_number("1.5", strict=False) == 1.5
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()


def test_parse_number_strict_no_grouping_locale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Strict parsing accepts decimals in a locale without grouping."""
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()
    assert grouping_separator() == ""
    assert parse_number("115.5") == 115.5
    with pytest.raises(ValueError, match="not a number"):
        parse_number("115,5")
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()


@requires_locale(DE_LOCALE)
def test_parse_number_comma_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """parse_number accepts the comma in a comma locale, rejecting the dot."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()
    assert parse_number("115,2") == 115.2
    assert parse_number("150", int) == 150
    assert parse_number("1.234") == 1234
    with pytest.raises(ValueError, match="not a number"):
        parse_number("115.2")
    with pytest.raises(ValueError, match="not a number"):
        parse_number("1,2.3")
    assert parse_number("115.2", strict=False) == 115.2
    decimal_separator.cache_clear()
    grouping_separator.cache_clear()


def test_format_number_precise_default_locale() -> None:
    """format_number_precise keeps full precision and a dot separator."""
    assert format_number_precise(1.07818603515625) == "1.07818603515625"
    assert format_number_precise(150) == "150"
    assert format_number_precise(115.2) == "115.2"
    decimal_separator.cache_clear()


@requires_locale(DE_LOCALE)
def test_format_number_precise_comma_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """format_number_precise localizes the separator without trimming."""
    monkeypatch.setenv("LC_ALL", DE_LOCALE)
    monkeypatch.setenv("LANG", DE_LOCALE)
    decimal_separator.cache_clear()
    assert format_number_precise(1.07818603515625) == "1,07818603515625"
    assert format_number_precise(115.2) == "115,2"
    decimal_separator.cache_clear()


class MockObj:
    """A mock object for testing weak callbacks."""

    def method(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[object, ...], dict[str, object]]:
        """Return the method's arguments."""
        return args, kwargs


def test_weak_callback() -> None:
    """Test _weak_callback."""
    obj = MockObj()
    cb = _weak_callback(obj, "method")
    assert cb(1, a=2) == ((1,), {"a": 2})
    del obj
    gc.collect()
    assert cb(1, a=2) is None


def test_exec_command_success(mocker: pytest.MockerFixture) -> None:
    """Test exec_command success."""
    mock_popen = mocker.patch("subprocess.Popen")
    proc = mock_popen.return_value.__enter__.return_value
    proc.pid = 1234
    proc.communicate.return_value = ("stdout", "stderr")
    proc.returncode = 0

    pidfile = MagicMock()
    res = exec_command(["ls"], pidfile=pidfile)

    assert res.returncode == 0
    assert res.stdout == "stdout"
    assert res.stderr == "stderr"
    pidfile.write.assert_called_with("1234")


def test_exec_command_filenotfound(mocker: pytest.MockerFixture) -> None:
    """Test exec_command file not found."""
    mocker.patch("subprocess.Popen", side_effect=FileNotFoundError("not found"))
    res = exec_command(["nonexistent"])
    assert res.returncode == -1
    assert res.stdout is None
    assert res.stderr is not None
    assert "not found" in res.stderr


def test_exec_command_run_success(mocker: pytest.MockerFixture) -> None:
    """Test exec_command_run success path."""
    mock_popen = mocker.patch("subprocess.Popen")
    proc = mock_popen.return_value.__enter__.return_value
    proc.pid = 4321
    proc.communicate.return_value = ("out", "err")
    proc.returncode = 0

    pidfile = MagicMock()
    res = exec_command_run(["ls"], pidfile=pidfile, capture_output=True, check=True)

    assert res.returncode == 0
    assert res.stdout == "out"
    assert res.stderr == "err"
    pidfile.write.assert_called_with("4321")
    pidfile.flush.assert_called_once()


def test_exec_command_run_check_failure(mocker: pytest.MockerFixture) -> None:
    """Test exec_command_run raises CalledProcessError when check and nonzero."""
    mock_popen = mocker.patch("subprocess.Popen")
    proc = mock_popen.return_value.__enter__.return_value
    proc.communicate.return_value = ("", "boom")
    proc.returncode = 1

    with pytest.raises(subprocess.CalledProcessError) as exc_info:
        exec_command_run(["false"], capture_output=True, check=True)
    assert exc_info.value.returncode == 1
    assert exc_info.value.stderr == "boom"


def test_exec_command_run_no_check_returns_failed(mocker: pytest.MockerFixture) -> None:
    """Test exec_command_run with check=False returns PROCESS_FAILED on FileNotFoundError."""
    mocker.patch("subprocess.Popen", side_effect=FileNotFoundError("not found"))
    res = exec_command_run(["nonexistent"], check=False)
    assert res.returncode == PROCESS_FAILED
    assert res.stdout is None


def test_exec_command_run_check_propagates_filenotfound(
    mocker: pytest.MockerFixture,
) -> None:
    """Test exec_command_run with check=True propagates FileNotFoundError."""
    mocker.patch("subprocess.Popen", side_effect=FileNotFoundError("not found"))
    with pytest.raises(FileNotFoundError):
        exec_command_run(["nonexistent"], check=True)


def test_exec_command_run_sets_new_session(mocker: pytest.MockerFixture) -> None:
    """Test exec_command_run starts a new session when a pidfile is given."""
    mock_popen = mocker.patch("subprocess.Popen")
    proc = mock_popen.return_value.__enter__.return_value
    proc.communicate.return_value = ("", "")
    proc.returncode = 0

    exec_command_run(["ls"], pidfile=MagicMock())
    assert mock_popen.call_args.kwargs["start_new_session"] is True


def test_program_version(mocker: pytest.MockerFixture) -> None:
    """Test program_version."""
    mocker.patch(
        "scantpaper.helpers.exec_command", return_value=Proc(0, "version 1.2.3", "")
    )
    assert program_version("stdout", r"version ([\d.]+)", ["cmd"]) == "1.2.3"


def test_program_version_helper_branches() -> None:
    """Test _program_version branches."""
    # both stream
    proc = Proc(0, "out", "err")
    assert _program_version("both", r"(.*)", proc) == "outerr"

    # stderr stream
    assert _program_version("stderr", r"(.*)", proc) == "err"

    # unknown stream
    # Note: helpers.py:258 guards a missing output; an unknown stream yields None.
    with patch("scantpaper.helpers.logger") as mock_logger:
        assert _program_version("unknown", r".*", proc) is None
        mock_logger.error.assert_called()

    # PROCESS_FAILED
    proc_fail = Proc(PROCESS_FAILED, "", "some error")
    assert _program_version("stdout", r"regex", proc_fail) is None

    # No match
    assert _program_version("stdout", r"nomatch", proc) is None

    # None stdout/stderr
    proc_none = Proc(0, None, cast("str", cast("object", None)))
    assert _program_version("stdout", r"(.*)", proc_none) == ""


def test_collate_metadata() -> None:
    """Test collate_metadata."""
    settings: dict[str, object] = {
        "author": "me",
        "title": "work",
        "datetime offset": dt.timedelta(days=1),
        "use_time": True,
        "use_timezone": True,
    }
    now = dt.datetime(2023, 1, 1, 12, 0, 0, tzinfo=dt.timezone.utc)
    res = collate_metadata(settings, now)
    assert res["author"] == "me"
    assert res["title"] == "work"
    assert res["datetime"] == now + dt.timedelta(days=1)

    # Test branches without use_time and use_timezone
    settings.pop("use_time")
    settings.pop("use_timezone")
    res = collate_metadata(settings, now)
    assert res["datetime"].hour == 0
    assert res["datetime"].tzinfo == dt.timezone.utc

    # Test missing metadata keys
    settings: dict[str, object] = {"datetime offset": dt.timedelta(0)}
    res = collate_metadata(settings, now)
    assert "author" not in res


def test_expand_metadata_pattern() -> None:
    """Test expand_metadata_pattern."""
    kwargs = {
        "template": "%Da %Dt %Ds %Dk %De",
        "author": "A",
        "title": "T",
        "subject": "S",
        "keywords": "K",
        "extension": "E",
        "docdate": dt.datetime(2022, 1, 1, tzinfo=_LOCAL_TZ),
        "today_and_now": dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ),
        "convert_whitespace": True,
    }

    res = expand_metadata_pattern(**kwargs)
    assert res == "A_T_S_K_E"

    # Test %Dx conversion
    kwargs["template"] = "%DY"  # docdate year
    res = expand_metadata_pattern(**kwargs)
    assert "2022" in res

    # Test convert_whitespace
    kwargs["template"] = "a b"
    kwargs["convert_whitespace"] = True
    res = expand_metadata_pattern(**kwargs)
    assert res == "a_b"

    # Test missing keys or None values
    kwargs = {
        "template": "%Da %Dt",
        "docdate": dt.datetime(2022, 1, 1, tzinfo=_LOCAL_TZ),
        "today_and_now": dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ),
    }
    res = expand_metadata_pattern(**kwargs)
    # regex = r"%D" + key[0] -> re.sub(regex, "", template)
    # %Da -> "", %Dt -> "" -> " " -> strip() -> ""
    assert res == ""


def test_show_message_dialog(mocker: pytest.MockerFixture) -> None:
    """Test show_message_dialog."""
    # Mock global variables and MultipleMessage
    mock_multiple_message = mocker.patch("scantpaper.helpers.MultipleMessage")

    helpers._MESSAGE_DIALOG = {"dialog": None}
    helpers.SETTING = {
        "message_window_width": 100,
        "message": {},
    }

    mock_mm = mock_multiple_message.return_value
    mock_mm.grid_rows = 2
    mocker.patch("scantpaper.helpers.run_dialog", return_value=1)
    mock_mm.get_width.return_value = 200
    parent = MagicMock()

    show_message_dialog(parent=parent)

    mock_mm.set_default_size.assert_called_once_with(100, -1)
    mock_mm.fit_to_parent.assert_called_once_with(parent)
    assert helpers.SETTING["message_window_width"] == 200
    assert "message_window_height" not in helpers.SETTING
    mock_mm.destroy.assert_called()

    # Test second call when MESSAGE_DIALOG already exists
    mock_mm.reset_mock()
    helpers._MESSAGE_DIALOG = {"dialog": mock_mm}
    mock_mm.grid_rows = 2
    show_message_dialog(parent=parent)
    mock_mm.set_default_size.assert_not_called()
    mock_mm.fit_to_parent.assert_called_once_with(parent)


def test_get_tmp_dir() -> None:
    """Test get_tmp_dir."""
    assert get_tmp_dir(None, "pattern") is None
    assert get_tmp_dir("/a/b/c", "b") == "/a"
    assert get_tmp_dir("/a/b/c", "notfound") == "/a/b/c"


def test_slurp(tmp_path: pathlib.Path) -> None:
    """Test slurp."""
    f = tmp_path / "test.txt"
    f.write_text("content", encoding="utf-8")
    assert slurp(str(f)) == "content"


def test_slurp_file_object(tmp_path: pathlib.Path) -> None:
    """Test slurp reads a file object (e.g. a TemporaryFile pidfile)."""
    f = tmp_path / "pid"
    with pathlib.Path(f).open("w+", encoding="utf-8") as fhd:
        fhd.write("1234")
        fhd.flush()
        assert slurp(fhd) == "1234"


def test_slurp_binary_file_object() -> None:
    """Test slurp decodes bytes read from a binary file object."""
    fhd = BytesIO(b"1234")
    assert slurp(fhd) == "1234"


def test_recursive_slurp(tmp_path: pathlib.Path, mocker: pytest.MockerFixture) -> None:
    """Test recursive_slurp."""
    d = tmp_path / "dir"
    d.mkdir()
    f1 = d / "f1.txt"
    f1.write_text("c1", encoding="utf-8")

    # Test file branch
    mock_logger = mocker.patch("scantpaper.helpers.logger")
    recursive_slurp([str(f1)])
    mock_logger.info.assert_called_with("c1")

    # Test dir branch
    mock_logger.reset_mock()
    recursive_slurp([str(d)])
    mock_logger.info.assert_called_with("c1")

    # Test slurp returning None (simulated via mock because real slurp returns string or raises)
    mocker.patch("scantpaper.helpers.slurp", return_value=None)
    recursive_slurp([str(f1)])


@pytest.mark.integration
def test_configure_fractional_spinbutton_focus_leave_commits() -> None:
    """Losing focus commits valid text and reverts invalid text."""
    widget = Gtk.SpinButton.new_with_range(0, 1, 0.01)
    widget.set_value(0.9)
    configure_fractional_spinbutton(widget)
    focus_controller = next(
        c
        for c in widget.observe_controllers()
        if isinstance(c, Gtk.EventControllerFocus)
    )

    widget.set_text("0.8")
    focus_controller.emit("leave")
    assert widget.get_value() == 0.8
    assert widget.get_text() == "0.8"

    widget.set_text("abc")
    focus_controller.emit("leave")
    assert widget.get_value() == 0.8
    assert widget.get_text() == "0.8"


@pytest.mark.integration
def test_run_dialog_returns_response() -> None:
    """run_dialog runs a nested main loop until the dialog responds."""
    dialog = Dialog()
    dialog.add_button("OK", Gtk.ResponseType.OK)
    GLib.timeout_add(0, dialog.emit, "response", Gtk.ResponseType.OK)
    try:
        assert run_dialog(dialog) == Gtk.ResponseType.OK
    finally:
        dialog.destroy()


@pytest.mark.integration
def test_show_message_dialog_real_dialog_size(mocker: pytest.MockerFixture) -> None:
    """show_message_dialog reads the size via the GTK4 widget API.

    Regression test: Gtk3's PyGObject Widget.get_size() tuple helper does not
    exist in GTK4, where get_size() takes an orientation, so the real dialog
    must be read with get_width()/get_height().
    """
    original_dialog = helpers._MESSAGE_DIALOG
    original_setting = helpers.SETTING
    helpers._MESSAGE_DIALOG = {"dialog": None}
    helpers.SETTING = {
        "message_window_width": 100,
        # already acknowledged, so no row is added and no dialog is run
        "message": {"already seen": {"response": Gtk.ResponseType.OK}},
    }
    mock_run = mocker.patch(
        "scantpaper.helpers.run_dialog", return_value=Gtk.ResponseType.OK
    )
    try:
        show_message_dialog(parent=Gtk.Window(), text="already seen")

        mock_run.assert_not_called()
        assert isinstance(helpers.SETTING["message_window_width"], int)
        assert "message_window_height" not in helpers.SETTING
    finally:
        helpers._MESSAGE_DIALOG = original_dialog
        helpers.SETTING = original_setting


@pytest.mark.integration
def test_show_message_dialog_fits_wrapped_message_with_saved_small_height(
    mocker: pytest.MockerFixture,
    wait_until: Callable[..., None],
) -> None:
    """A saved undersized height cannot clip a real wrapped message."""
    original_dialog = helpers._MESSAGE_DIALOG
    original_setting = helpers.SETTING
    helpers._MESSAGE_DIALOG = {"dialog": None}
    helpers.SETTING = {
        "message_window_width": 250,
        "message_window_height": 100,
        "message": {},
    }
    parent = Gtk.Window()
    seen: dict[str, int] = {}

    def inspect_dialog(dialog: MultipleMessage) -> int:
        dialog.present()
        label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))
        scrolled = dialog.scrolled_window

        def laid_out() -> bool:
            return bool(
                dialog.get_mapped()
                and label.get_mapped()
                and label.get_height() > 0
                and scrolled.get_height() > 0
            )

        wait_until(laid_out)
        label_found, label_bounds = label.compute_bounds(scrolled)
        assert label_found
        assert label_bounds is not None
        seen.update(
            dialog_height=dialog.get_height(),
            label_right=label_bounds.get_x() + label_bounds.get_width(),
            label_bottom=label_bounds.get_y() + label_bounds.get_height(),
            viewport_width=scrolled.get_width(),
            viewport_height=scrolled.get_height(),
            hadj_upper=scrolled.get_hadjustment().get_upper(),
            hadj_page=scrolled.get_hadjustment().get_page_size(),
            vadj_upper=scrolled.get_vadjustment().get_upper(),
            vadj_page=scrolled.get_vadjustment().get_page_size(),
        )
        dialog.response(Gtk.ResponseType.CLOSE)
        return int(Gtk.ResponseType.CLOSE)

    mock_run = mocker.patch("scantpaper.helpers.run_dialog", side_effect=inspect_dialog)
    try:
        show_message_dialog(
            parent=parent,
            page=1,
            process="scan",
            message_type="error",
            text=" ".join(["wrapped"] * 50),
            store_response=False,
        )
        persisted_width = helpers.SETTING["message_window_width"]
    finally:
        parent.destroy()
        helpers._MESSAGE_DIALOG = original_dialog
        helpers.SETTING = original_setting

    mock_run.assert_called_once()
    assert seen["dialog_height"] > 100
    assert seen["label_right"] <= seen["viewport_width"] + 1
    assert seen["label_bottom"] <= seen["viewport_height"] + 1
    assert seen["hadj_upper"] <= seen["hadj_page"] + 1
    assert seen["vadj_upper"] <= seen["vadj_page"] + 1
    assert persisted_width > 0


def _current_folder(chooser: Gtk.FileChooser) -> str:
    """Return the chooser's current folder path."""
    return cast("str", cast("Gio.File", chooser.get_current_folder()).get_path())


@pytest.mark.integration
def test_chooser_path_helpers_with_real_chooser(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """chooser_path/chooser_paths read a real Gtk4 chooser's Gio.File.

    Regression test: GtkFileChooser.get_filename()/get_filenames() were
    removed in GTK4 in favour of the Gio.File API.
    """
    chooser = Gtk.FileChooserDialog(action=Gtk.FileChooserAction.SAVE)
    chooser.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
    chooser.present()

    # Wait for the dialog to map and for the asynchronous folder change to
    # land before pressing Save. Fixed delays raced the change on slow CI
    # runners and saved into the previous folder instead.
    wait_until(chooser.get_mapped)
    chooser.set_current_folder(Gio.File.new_for_path("/tmp"))
    wait_until(lambda: _current_folder(chooser) == "/tmp")

    chooser.set_current_name("round-trip.txt")
    chooser.get_widget_for_response(Gtk.ResponseType.OK).emit("clicked")

    assert chooser_path(chooser) == "/tmp/round-trip.txt"
    assert chooser_paths(chooser) == ["/tmp/round-trip.txt"]
    chooser.destroy()


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("_Löschen", "Löschen"),
        ("Lö_schen", "Löschen"),
        ("__Löschen", "_Löschen"),
        ("Löschen", "Löschen"),
        ("Text_", "Text_"),
        ("A_B_C", "ABC"),
    ],
)
def test_strip_mnemonic_markers(label: str, expected: str) -> None:
    """The visible text drops the marker exactly as GTK draws it."""
    assert helpers.strip_mnemonic_markers(label) == expected


@pytest.mark.integration
def test_strip_mnemonic_markers_matches_gtk() -> None:
    """Stripping agrees with the text GTK renders for each input."""
    for label in ("_Löschen", "Lö_schen", "__Löschen", "Löschen", "Text_"):
        rendered = Gtk.Label.new_with_mnemonic(label).get_layout()
        assert rendered is not None
        assert helpers.strip_mnemonic_markers(label) == rendered.get_text()


@pytest.mark.integration
def test_saved_style_context_restores_state() -> None:
    """Temporary classes stay on the saved context, not the widget."""
    widget = Gtk.DrawingArea()
    widget.add_css_class(STYLE_CLASS_IMAGEVIEW)
    original_classes = list(widget.get_css_classes())

    with saved_style_context(widget, STYLE_CLASS_RUBBERBAND) as style:
        assert style.has_class(STYLE_CLASS_RUBBERBAND)
        assert not widget.has_css_class(STYLE_CLASS_RUBBERBAND)
        assert widget.get_css_classes() == original_classes

    assert not style.has_class(STYLE_CLASS_RUBBERBAND)
    assert widget.get_css_classes() == original_classes


@pytest.mark.integration
def test_saved_style_context_restores_after_exception() -> None:
    """A failure inside the block still detaches the transient style state."""
    widget = Gtk.DrawingArea()
    with saved_style_context(widget, STYLE_CLASS_BACKGROUND) as style:
        assert style.has_class(STYLE_CLASS_BACKGROUND)
        with pytest.raises(RuntimeError):
            raise RuntimeError

    assert not style.has_class(STYLE_CLASS_BACKGROUND)
    assert not widget.has_css_class(STYLE_CLASS_BACKGROUND)

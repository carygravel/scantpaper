"""Test preferences dialog."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import gi
import pytest

from scantpaper.config import DEFAULTS
from scantpaper.const import (
    MAX_FLATBED_SCAN_DELAY_SECONDS,
    PREFERENCES_DEFAULT_HEIGHT,
)
from scantpaper.dialog.preferences import PreferencesDialog
from scantpaper.tests.widget_helpers import emit_spinbutton_enter

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


pytestmark = pytest.mark.integration


@patch("scantpaper.dialog.preferences.shutil.which")
def test_preferences_dialog(mock_which: MagicMock) -> None:
    """Test preferences dialog."""
    mock_which.return_value = "/usr/bin/gimp"

    with pytest.raises(KeyError):
        PreferencesDialog()
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    assert dialog is not None

    del dialog.settings["TMPDIR"]
    dialog._apply_callback()
    assert dialog.settings["TMPDIR"] == "/tmp", "updated settings"


def test_preferences_blacklist_setting() -> None:
    """Test that the device blacklist is set correctly in the preferences dialog."""
    # Mock settings with a device blacklist
    settings = DEFAULTS.copy()
    settings["device blacklist"] = "scanner1|scanner2"
    settings["TMPDIR"] = "/tmp"

    # Create the PreferencesDialog with the mocked settings
    dialog = PreferencesDialog(settings=settings)

    # Assert that the blacklist entry is set correctly
    assert dialog._blacklist.get_text() == "scanner1|scanner2"
    assert dialog._blacklist.get_placeholder_text() == "e.g. Camera or v4l:.*"
    tooltip = dialog._blacklist.get_tooltip_text()
    assert tooltip is not None
    assert "label and backend name" in tooltip


def test_preferences_threshold_spins_fractional() -> None:
    """Blank/dark threshold spins render fractional values exactly."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)

    blank = dialog._spinbuttonb
    dark = dialog._spinbuttond
    assert blank.get_numeric() is False
    assert dark.get_numeric() is False
    assert blank.get_value() == 0.005
    assert blank.get_text() == "0.005"
    assert dark.get_value() == 0.12
    assert dark.get_text() == "0.12"


def test_preferences_threshold_spins_reject_bad_input() -> None:
    """Blank/dark threshold spins revert non-numeric or non-locale input."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)

    blank = dialog._spinbuttonb
    blank.set_text("0,5")
    emit_spinbutton_enter(blank)
    assert blank.get_value() == 0.005
    assert blank.get_text() == "0.005"

    dark = dialog._spinbuttond
    dark.set_text("abc")
    emit_spinbutton_enter(dark)
    assert dark.get_value() == 0.12
    assert dark.get_text() == "0.12"


@patch("scantpaper.dialog.preferences.Gtk.FileChooserDialog")
@patch("scantpaper.dialog.preferences.get_tmp_dir")
def test_choose_temp_dir(
    mock_get_tmp_dir: MagicMock, mock_file_chooser_dialog: MagicMock
) -> None:
    """Test the _choose_temp_dir method."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"

    # Create the PreferencesDialog with the mocked settings
    dialog = PreferencesDialog(settings=settings)

    # Mock the FileChooserDialog behavior
    mock_file_chooser = MagicMock()
    mock_file_chooser.get_file.return_value = Gio.File.new_for_path("/new/tmp")
    mock_file_chooser_dialog.return_value = mock_file_chooser

    # Mock the get_tmp_dir function
    mock_get_tmp_dir.return_value = "/new/tmp/scantpaper-xxxx"

    # Call the _choose_temp_dir method
    with patch(
        "scantpaper.dialog.preferences.run_dialog",
        return_value=Gtk.ResponseType.OK,
    ) as mock_run_dialog:
        dialog._choose_temp_dir(None)

    # Assert that the FileChooserDialog was created and run
    mock_file_chooser_dialog.assert_called_once_with(
        title="Select temporary directory",
        transient_for=dialog,
        action=Gtk.FileChooserAction.SELECT_FOLDER,
    )
    mock_run_dialog.assert_called_once()
    mock_file_chooser.get_file.assert_called_once()
    mock_file_chooser.destroy.assert_called_once()

    # Assert that get_tmp_dir was called with the correct arguments
    mock_get_tmp_dir.assert_called_once_with("/new/tmp", r"scantpaper-\w\w\w\w")

    # Assert that the TMPDIR setting was updated
    assert dialog._tmpentry.get_text() == "/new/tmp/scantpaper-xxxx"


def test_clicked_add_udt() -> None:
    """Test the _clicked_add_udt method."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = []

    # Create the PreferencesDialog with the mocked settings
    dialog = PreferencesDialog(settings=settings)

    # Create a mock button to pass as the argument
    mock_button = Gtk.Button()

    # Call the _clicked_add_udt method with the mock button
    dialog._clicked_add_udt(mock_button)

    # Verify that a new entry was added to the user-defined tools box
    children = list(dialog._vboxt.observe_children())
    assert len(children) > 0, "No children were added to the user-defined tools box"

    # Verify that the last child is a horizontal box containing the new entry
    last_child = children[-1]
    assert isinstance(last_child, Gtk.Box), "Last child is not a Gtk.Box"
    entry_found = any(
        isinstance(widget, Gtk.Entry) for widget in list(last_child.observe_children())
    )
    assert entry_found, "No Gtk.Entry found in the last child box"


def test_delete_udt() -> None:
    """Test the delete_udt callback."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = []

    # Create the PreferencesDialog with the mocked settings
    dialog = PreferencesDialog(settings=settings)

    # Initially, there's only the "Add" button
    children = list(dialog._vboxt.observe_children())
    assert len(children) == 1, "Only 'Add' button should be present"
    add_button = children[0]

    # Add a user-defined tool
    dialog._clicked_add_udt(add_button)

    # Now there should be 2 children: the hbox for the tool and the "Add" button
    children = list(dialog._vboxt.observe_children())
    assert len(children) == 2, "Should have 2 children: hbox and 'Add' button"

    hbox = children[0]
    assert isinstance(hbox, Gtk.Box), "The first child should be a Gtk.Box"

    # Find the delete button in the hbox
    delete_button = None
    for child in list(hbox.observe_children()):
        if isinstance(child, Gtk.Button) and child.get_label() == "_Delete":
            delete_button = child
            break

    assert delete_button is not None, "Delete button not found"

    # Simulate clicking the delete button
    delete_button.emit("clicked")

    # Verify that the hbox was destroyed
    assert hbox not in list(dialog._vboxt.observe_children()), (
        "User defined tool hbox was not destroyed"
    )
    assert len(list(dialog._vboxt.observe_children())) == 1, (
        "Only 'Add' button should remain"
    )


def test_bilevel_compression_combo_defaults_to_g4() -> None:
    """The bilevel codec preference defaults to Group 4."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    assert dialog._combobc.get_active_index() == "g4"


def test_bilevel_compression_combo_selects_jb2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The combo offers and selects JBIG2 when configured and available."""
    monkeypatch.setattr("scantpaper.dialog.preferences.jbig2_available", lambda: True)
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["bilevel compression"] = "jb2"
    dialog = PreferencesDialog(settings=settings)
    assert dialog._combobc.get_active_index() == "jb2"


def test_apply_callback_saves_bilevel_compression(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Applying the dialog persists the bilevel codec preference."""
    monkeypatch.setattr(
        "scantpaper.dialog.preferences.shutil.which", lambda _name: "/usr/bin/convert"
    )
    monkeypatch.setattr("scantpaper.dialog.preferences.jbig2_available", lambda: True)
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = []
    settings["bilevel compression"] = "g4"
    dialog = PreferencesDialog(settings=settings)
    dialog._combobc.set_active_index("jb2")
    dialog._apply_callback()
    assert dialog.settings["bilevel compression"] == "jb2"


@patch("scantpaper.dialog.preferences.shutil.which")
@patch("scantpaper.dialog.preferences.Gtk.MessageDialog")
def test_apply_callback_shows_error_for_nonexistent_tool(
    mock_message_dialog: MagicMock, mock_which: MagicMock
) -> None:
    """Test that an error dialog is shown when a user-defined tool is not found."""
    mock_which.return_value = None

    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = ["nonexistent_tool %i %o"]

    dialog = PreferencesDialog(settings=settings)
    with patch(
        "scantpaper.dialog.preferences.run_dialog",
        return_value=Gtk.ResponseType.OK,
    ):
        dialog._apply_callback()

    mock_message_dialog.assert_called_once()
    _args, kwargs = mock_message_dialog.call_args
    text = kwargs.get("text", "")
    assert "nonexistent_tool" in text, (
        f"Error message should mention the tool name, got: {text}"
    )

    assert dialog.get_visible(), "Dialog should remain visible when validation fails"

    assert dialog.settings["user_defined_tools"] == ["nonexistent_tool %i %o"], (
        "Settings should remain unchanged when validation fails"
    )


@patch("scantpaper.dialog.preferences.shutil.which")
@patch("scantpaper.dialog.preferences.Gtk.MessageDialog")
def test_apply_callback_multiple_invalid_tools(
    mock_message_dialog: MagicMock, mock_which: MagicMock
) -> None:
    """Test that all invalid tools are reported in the error dialog."""
    mock_which.return_value = None

    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = [
        "bad1 %i",
        "bad2 %i %o",
    ]

    dialog = PreferencesDialog(settings=settings)
    with patch(
        "scantpaper.dialog.preferences.run_dialog",
        return_value=Gtk.ResponseType.OK,
    ):
        dialog._apply_callback()

    mock_message_dialog.assert_called_once()
    _args, kwargs = mock_message_dialog.call_args
    text = kwargs.get("text", "")
    assert "bad1" in text, f"Error message should mention both tool names, got: {text}"
    assert "bad2" in text, f"Error message should mention both tool names, got: {text}"


@patch("scantpaper.dialog.preferences.shutil.which")
def test_apply_callback_allows_valid_tool(mock_which: MagicMock) -> None:
    """Test that a valid executable is saved without error."""
    mock_which.return_value = "/usr/bin/convert"

    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = ["convert %i -negate %o"]

    dialog = PreferencesDialog(settings=settings)
    dialog._apply_callback()

    assert "convert %i -negate %o" in cast(
        "list[object]", dialog.settings["user_defined_tools"]
    ), "Valid tool should be saved"


@pytest.mark.parametrize(
    ("allow_batch_flatbed", "expected_sensitive"),
    [(True, True), (False, False)],
)
def test_cancel_between_pages_sensitivity(
    *, allow_batch_flatbed: bool, expected_sensitive: bool
) -> None:
    """The cancel-between-pages checkbox tracks allow-batch-flatbed sensitivity."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["allow-batch-flatbed"] = allow_batch_flatbed

    dialog = PreferencesDialog(settings=settings)

    cancel_cb = dialog._cb_cancel_btw_pages
    assert cancel_cb.get_sensitive() is expected_sensitive, (
        "cancel-between-pages sensitivity should mirror allow-batch-flatbed"
    )


def test_cancel_between_pages_sensitivity_toggles() -> None:
    """Toggling allow-batch-flatbed updates the cancel-between-pages sensitivity."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["allow-batch-flatbed"] = False

    dialog = PreferencesDialog(settings=settings)
    cancel_cb = dialog._cb_cancel_btw_pages
    batch_cb = dialog._cb_batch_flatbed
    assert not cancel_cb.get_sensitive()

    batch_cb.set_active(True)
    assert cancel_cb.get_sensitive(), (
        "enabling allow-batch-flatbed should enable the cancel checkbox"
    )

    batch_cb.set_active(False)
    assert not cancel_cb.get_sensitive(), (
        "disabling allow-batch-flatbed should disable the cancel checkbox"
    )


def test_flatbed_scan_delay_defaults_off_and_bounded() -> None:
    """The delay spin button defaults to 0 and clamps out-of-range values."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    delay = dialog._spinbutton_delay

    assert delay.get_value_as_int() == 0
    delay.set_value(-5)
    assert delay.get_value_as_int() == 0
    delay.set_value(MAX_FLATBED_SCAN_DELAY_SECONDS + 10)
    assert delay.get_value_as_int() == MAX_FLATBED_SCAN_DELAY_SECONDS
    dialog.destroy()


def test_flatbed_scan_delay_sensitivity_and_retained_value() -> None:
    """The delay control follows flatbed batching and keeps its value."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["allow-batch-flatbed"] = False
    settings["delay-between-flatbed-scans"] = 7
    dialog = PreferencesDialog(settings=settings)
    delay = dialog._spinbutton_delay
    batch_cb = dialog._cb_batch_flatbed

    assert delay.get_value_as_int() == 7
    assert not delay.get_sensitive()

    batch_cb.set_active(True)
    assert delay.get_sensitive()
    batch_cb.set_active(False)
    assert not delay.get_sensitive()
    assert delay.get_value_as_int() == 7
    dialog.destroy()


@patch("scantpaper.dialog.preferences.shutil.which")
def test_flatbed_scan_delay_applies_as_integer(mock_which: MagicMock) -> None:
    """Applying Preferences saves the selected delay as an integer."""
    mock_which.return_value = "/usr/bin/gimp"
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    emitted: list[dict[str, object]] = []
    dialog.connect("changed-preferences", lambda _w, value: emitted.append(value))

    dialog._spinbutton_delay.set_value(5)
    dialog._apply_callback()

    value = emitted[-1]["delay-between-flatbed-scans"]
    assert value == 5
    assert type(value) is int
    dialog.destroy()


@patch("scantpaper.dialog.preferences.Gtk.MessageDialog")
def test_apply_callback_shows_error_for_empty_tool(
    mock_message_dialog: MagicMock,
) -> None:
    """Test that an error dialog is shown when a user-defined tool is empty or whitespace-only."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["user_defined_tools"] = ["   ", ""]

    dialog = PreferencesDialog(settings=settings)
    with patch(
        "scantpaper.dialog.preferences.run_dialog",
        return_value=Gtk.ResponseType.OK,
    ):
        dialog._apply_callback()

    mock_message_dialog.assert_called_once()
    _args, kwargs = mock_message_dialog.call_args
    text = kwargs.get("text", "")
    assert "could not be found" in text, (
        f"Error message should mention that tools could not be found, got: {text}"
    )

    assert dialog.get_visible(), "Dialog should remain visible when validation fails"

    assert dialog.settings["user_defined_tools"] == [
        "   ",
        "",
    ], "Settings should remain unchanged when validation fails"


def test_clear_metadata_preference_defaults_off() -> None:
    """The clear-metadata checkbox is off by default."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)

    assert dialog._cb_clear_metadata.get_active() is False
    tooltip = dialog._cb_clear_metadata.get_tooltip_text()
    assert tooltip is not None
    for field in ("title", "author", "subject", "keywords", "date"):
        assert field in tooltip
    dialog.destroy()


@patch("scantpaper.dialog.preferences.shutil.which")
def test_clear_metadata_preference_emits_enabled(mock_which: MagicMock) -> None:
    """Enabling the checkbox emits the updated setting."""
    mock_which.return_value = "/usr/bin/gimp"
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    emitted: list[dict[str, object]] = []
    dialog.connect("changed-preferences", lambda _w, value: emitted.append(value))

    dialog._cb_clear_metadata.set_active(True)
    dialog._apply_callback()

    assert emitted[-1]["clear-metadata-on-new-document"] is True
    dialog.destroy()


@patch("scantpaper.dialog.preferences.shutil.which")
def test_clear_metadata_preference_loads_and_emits_disabled(
    mock_which: MagicMock,
) -> None:
    """A stored enabled value loads and can be switched off."""
    mock_which.return_value = "/usr/bin/gimp"
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    settings["clear-metadata-on-new-document"] = True
    dialog = PreferencesDialog(settings=settings)
    emitted: list[dict[str, object]] = []
    dialog.connect("changed-preferences", lambda _w, value: emitted.append(value))

    assert dialog._cb_clear_metadata.get_active() is True
    dialog._cb_clear_metadata.set_active(False)
    dialog._apply_callback()

    assert emitted[-1]["clear-metadata-on-new-document"] is False
    dialog.destroy()


def _preferences_notebook(dialog: PreferencesDialog) -> Gtk.Notebook:
    """Return the Preferences options notebook."""
    return next(
        child
        for child in dialog.get_content_area().observe_children()
        if isinstance(child, Gtk.Notebook)
    )


def _preferences_page(dialog: PreferencesDialog, index: int) -> Gtk.ScrolledWindow:
    """Return a scrolled Preferences notebook page."""
    return cast("Gtk.ScrolledWindow", _preferences_notebook(dialog).get_nth_page(index))


def _preferences_general_page(dialog: PreferencesDialog) -> Gtk.Box:
    """Return the General options notebook page's content box."""
    page = _preferences_page(dialog, 1)
    return cast("Gtk.Box", cast("Gtk.Viewport", page.get_child()).get_child())


def _assert_row_reachable(
    page: Gtk.ScrolledWindow,
    row: Gtk.Widget,
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Scroll a page to the bottom and check a row becomes visible."""
    adjustment = page.get_vadjustment()

    def row_is_visible() -> bool:
        adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
        found, bounds = row.compute_bounds(page)
        return bool(
            found
            and bounds is not None
            and bounds.get_y() >= -2
            and bounds.get_y() + bounds.get_height() <= page.get_height() + 2
        )

    wait_until(row_is_visible)


def test_general_options_rows_keep_their_natural_height() -> None:
    """Rows on the General options page do not request vertical expansion."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    page = _preferences_general_page(dialog)

    assert page.get_valign() == Gtk.Align.START, "page content is top-aligned"
    for row in list(page.observe_children()):
        assert not row.compute_expand(Gtk.Orientation.VERTICAL), (
            f"{type(row).__name__} claims surplus height"
        )
    dialog.destroy()


def test_general_options_rows_keep_natural_height_in_tall_dialog(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A tall Preferences dialog does not stretch the General options rows."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    notebook = _preferences_notebook(dialog)
    notebook.set_current_page(1)
    page = _preferences_general_page(dialog)
    rows = list(page.observe_children())
    natural_heights = [row.measure(Gtk.Orientation.VERTICAL, -1)[1] for row in rows]
    dialog.set_default_size(500, 1000)

    wait_until(lambda: dialog.get_height() > 0 and rows[0].get_height() > 0)

    for row, natural_height in zip(rows, natural_heights, strict=True):
        assert row.get_height() <= natural_height + 2, (
            f"{type(row).__name__} absorbed the surplus dialog height"
        )
    dialog.destroy()


def test_preferences_notebook_pages_scroll() -> None:
    """Both Preferences pages scroll instead of driving the window height."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    notebook = _preferences_notebook(dialog)

    for index in range(notebook.get_n_pages()):
        page = notebook.get_nth_page(index)
        assert isinstance(page, Gtk.ScrolledWindow), f"page {index} does not scroll"
        assert page.get_policy() == (
            Gtk.PolicyType.NEVER,
            Gtk.PolicyType.AUTOMATIC,
        )
        content = cast("Gtk.Viewport", page.get_child()).get_child()
        assert isinstance(content, Gtk.Box)
        assert content.get_valign() == Gtk.Align.START
        assert not content.compute_expand(Gtk.Orientation.VERTICAL)

    dialog.destroy()


@pytest.mark.parametrize("page_index", [0, 1])
def test_preferences_pages_scroll_in_short_window(
    page_index: int,
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A short Preferences window leaves the last row of each page reachable."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    notebook = _preferences_notebook(dialog)
    notebook.set_current_page(page_index)
    dialog.set_default_size(500, 300)
    page = _preferences_page(dialog, page_index)
    adjustment = page.get_vadjustment()

    wait_until(
        lambda: (
            dialog.get_mapped()
            and dialog.get_height() == 300
            and page.get_height() > 100
            and adjustment.get_upper() > adjustment.get_page_size()
        ),
    )

    content = cast("Gtk.Box", cast("Gtk.Viewport", page.get_child()).get_child())
    _assert_row_reachable(page, list(content.observe_children())[-1], wait_until)
    dialog.destroy()


def test_preferences_default_height_is_bounded() -> None:
    """The Preferences dialog opens at a fixed height that fits a small screen."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)

    width, height = dialog.get_default_size()
    assert width > 0, "the width stays natural"
    assert height == PREFERENCES_DEFAULT_HEIGHT
    assert height <= 600
    dialog.destroy()


def test_many_user_defined_tools_do_not_grow_dialog(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Ten configured tools leave the window height and reachability intact."""
    for count in (1, 10):
        settings = DEFAULTS.copy()
        settings["TMPDIR"] = "/tmp"
        settings["user_defined_tools"] = [f"tool{index} %i" for index in range(count)]
        dialog = PreferencesDialog(settings=settings)
        notebook = _preferences_notebook(dialog)
        notebook.set_current_page(1)
        page = _preferences_page(dialog, 1)
        adjustment = page.get_vadjustment()

        wait_until(
            lambda d=dialog, a=adjustment: (
                d.get_mapped() and a.get_upper() > a.get_page_size()
            ),
        )
        assert dialog.get_height() == PREFERENCES_DEFAULT_HEIGHT
        if count == 10:
            _assert_row_reachable(
                page, list(dialog._vboxt.observe_children())[-1], wait_until
            )
        dialog.destroy()


def test_adding_user_defined_tool_keeps_dialog_height(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A new tool row scrolls into view without growing the open dialog."""
    settings = DEFAULTS.copy()
    settings["TMPDIR"] = "/tmp"
    dialog = PreferencesDialog(settings=settings)
    notebook = _preferences_notebook(dialog)
    notebook.set_current_page(1)
    page = _preferences_page(dialog, 1)
    adjustment = page.get_vadjustment()

    wait_until(
        lambda: (
            dialog.get_mapped()
            and dialog.get_height() == PREFERENCES_DEFAULT_HEIGHT
            and adjustment.get_upper() > adjustment.get_page_size()
        ),
    )
    height = dialog.get_height()
    add_button = list(dialog._vboxt.observe_children())[-1]
    add_button.emit("clicked")
    new_row = list(dialog._vboxt.observe_children())[-2]

    _assert_row_reachable(page, new_row, wait_until)
    assert dialog.get_height() == height, "adding a row grew the dialog"
    dialog.destroy()

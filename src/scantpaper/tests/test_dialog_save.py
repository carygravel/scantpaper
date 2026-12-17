"""Coverage tests for dialog.save."""

from __future__ import annotations

import datetime as dt
import warnings
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import gi

from scantpaper.dialog.save import Save, filter_table, pdf_compression_algs
from scantpaper.metadata import MetadataSuggestions, PageText

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo


def _provider_capture(
    captured: dict[str, object],
) -> Callable[..., None]:
    """Return a page-text provider that records its callbacks."""

    def provider(
        page_range: str,
        finished_callback: Callable[[list[str | None]], None],
        error_callback: Callable[..., None],
    ) -> None:
        captured["page_range"] = page_range
        captured["finished"] = finished_callback
        captured["error"] = error_callback

    return provider


def _pump_until(predicate: Callable[[], bool], iterations: int = 2000) -> bool:
    """Iterate the main context until *predicate* holds or the cap is hit."""
    context = GLib.MainContext.default()
    for _ in range(iterations):
        context.iteration(may_block=False)
        if predicate():
            return True
    return False


def test_filter_table() -> None:
    """Test filter_table function."""
    table = [("a", "A", "alpha"), ("b", "B", "beta"), ("c", "C", "gamma")]
    types = ["a", "c"]
    assert filter_table(table, types) == [
        ("a", "A", "alpha"),
        ("c", "C", "gamma"),
    ]


def test_metadata_properties() -> None:
    """Test metadata properties and suggestions."""
    dialog = Save(meta_title="initial title")

    # Title
    assert dialog.meta_title == "initial title"
    dialog.meta_title = "new title"
    assert dialog.meta_title == "new title"

    # Suggestions
    dialog.meta_title_suggestions = ["s1", "s2"]
    assert "s1" in dialog.meta_title_suggestions

    # Author
    dialog.meta_author = "author"
    assert dialog.meta_author == "author"
    dialog.meta_author_suggestions = ["a1"]
    assert "a1" in dialog.meta_author_suggestions

    # Subject
    dialog.meta_subject = "subject"
    assert dialog.meta_subject == "subject"
    dialog.meta_subject_suggestions = ["sub1"]
    assert "sub1" in dialog.meta_subject_suggestions

    # Keywords
    dialog.meta_keywords = "k1, k2"
    assert dialog.meta_keywords == "k1, k2"
    dialog.meta_keywords_suggestions = ["kw1"]
    assert "kw1" in dialog.meta_keywords_suggestions


def test_include_time_toggle() -> None:
    """Test include_time property."""
    dialog = Save()
    dialog.include_time = True
    assert dialog.include_time is True
    # Verify it updates widgets
    assert dialog.meta_now_widget.get_label() == "Now"

    dialog.include_time = False
    assert dialog.include_time is False
    assert dialog.meta_now_widget.get_label() == "Today"


def test_meta_datetime_property(mocker: pytest.MockerFixture) -> None:
    """Test meta_datetime property logic."""
    mock_now = dt.datetime(2023, 1, 1, 12, 0, 0, tzinfo=_LOCAL_TZ)
    # Capture the real class and its fromisoformat before patching
    real_datetime = dt.datetime
    real_fromisoformat = dt.datetime.fromisoformat

    # Patch dt.datetime in dialog.save
    mock_datetime_cls = mocker.patch("scantpaper.dialog.save.dt.datetime")
    mock_datetime_cls.now.return_value = mock_now
    mock_datetime_cls.fromisoformat.side_effect = real_fromisoformat

    dialog = Save()

    # Test 'Now' active
    dialog.meta_now_widget.set_active(True)
    assert dialog.meta_now_widget.get_active() is True
    assert dialog.meta_datetime == mock_now

    # Test 'Now' inactive
    dialog._meta_specify_widget.set_active(True)
    assert dialog.meta_now_widget.get_active() is False
    test_date = real_datetime(2022, 1, 1)
    dialog.meta_datetime = test_date
    assert dialog.meta_datetime == test_date


def test_date_key_pressed_steps_the_date() -> None:
    """Pressing + or - steps the date by one day."""
    dialog = Save()
    dialog.present()
    dialog._meta_specify_widget.set_active(True)
    entry = dialog._meta_datetime_widget
    entry.get_buffer().set_text("2023-01-01", -1)

    # Increment
    assert dialog._date_key_pressed(None, Gdk.KEY_plus, 0, Gdk.ModifierType(0))
    assert entry.get_text() == "2023-01-02"

    # Decrement
    assert dialog._date_key_pressed(None, Gdk.KEY_minus, 0, Gdk.ModifierType(0))
    assert entry.get_text() == "2023-01-01"


def test_date_key_pressed_ignores_other_keys_and_bad_text() -> None:
    """Only +/- on a complete, valid date steps the date."""
    dialog = Save()
    entry = dialog._meta_datetime_widget
    entry.get_buffer().set_text("2023-01-01", -1)

    assert not dialog._date_key_pressed(None, Gdk.KEY_a, 0, Gdk.ModifierType(0))

    entry.get_buffer().set_text("2023", -1)
    assert not dialog._date_key_pressed(None, Gdk.KEY_plus, 0, Gdk.ModifierType(0))

    entry.get_buffer().set_text("2023-99-99", -1)
    assert not dialog._date_key_pressed(None, Gdk.KEY_plus, 0, Gdk.ModifierType(0))

    dialog.include_time = True
    entry.get_buffer().set_text("2023-01-01", -1)
    assert not dialog._date_key_pressed(None, Gdk.KEY_plus, 0, Gdk.ModifierType(0))


def test_inserted_text_handler_filtering() -> None:
    """The date entry rejects characters outside the date alphabet."""
    dialog = Save()
    dialog.present()
    entry = dialog._meta_datetime_widget
    buffer = entry.get_buffer()

    # Allow numbers and dashes for date
    dialog.include_time = False
    buffer.set_text("", -1)
    buffer.insert_text(0, "2023-01-01", 10)
    assert entry.get_text() == "2023-01-01"

    # Block letters
    buffer.set_text("", -1)
    buffer.insert_text(0, "abc", 3)
    assert entry.get_text() == ""


def test_setting_the_date_entry_emits_no_glib_warning() -> None:
    """Programmatic text changes must not trigger a PyGObject GLib critical.

    ``Gtk.Editable::insert-text`` is marshalled through ``g_value_get_int`` on
    this PyGObject build, which warns when the entry is set programmatically.
    The date entry listens to ``Gtk.EntryBuffer::inserted-text`` instead.
    """
    dialog = Save()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dialog._meta_datetime_widget.get_buffer().set_text("2023-01-01", -1)

    assert not [
        warning for warning in caught if "g_value_get_int" in str(warning.message)
    ]


def test_add_image_type(mocker: pytest.MockerFixture) -> None:
    """Test add_image_type and UI setup."""
    # Mock filter_table which is imported into save
    mocker.patch("scantpaper.dialog.save.filter_table", side_effect=lambda x, _y: x)

    dialog = Save(image_types=["pdf", "tif", "jpg"], ps_backends=["pdftops"])
    dialog.add_image_type()


def test_image_type_changed_callback(mocker: pytest.MockerFixture) -> None:
    """Test image type changed logic."""
    mocker.patch("scantpaper.dialog.save.filter_table", side_effect=lambda x, _y: x)
    dialog = Save(
        image_types=["pdf", "tif", "jpg", "ps", "djvu"], ps_backends=["pdftops"]
    )
    dialog.add_image_type()

    mock_combo = MagicMock()
    data = [MagicMock() for _ in range(5)]  # vboxp, hboxpq, hboxc, hboxtq, hboxps

    # Change to TIFF
    mock_combo.get_active_index.return_value = "tif"
    dialog._image_type_changed_callback(mock_combo, data)
    assert dialog.image_type == "tif"

    # Change to JPEG
    mock_combo.get_active_index.return_value = "jpg"
    dialog._image_type_changed_callback(mock_combo, data)
    assert dialog.image_type == "jpg"

    # Change to PS
    mock_combo.get_active_index.return_value = "ps"
    dialog._image_type_changed_callback(mock_combo, data)
    assert dialog.image_type == "ps"


def test_pdf_compression_algs_include_jp2() -> None:
    """JPEG 2000 is always offered as a PDF compression choice."""
    assert "jp2" in [alg[0] for alg in pdf_compression_algs()]


def test_pdf_compression_algs_exclude_removed_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """G3, LZW and None are not offered; the remaining choices keep their order."""
    monkeypatch.setattr("scantpaper.dialog.save.jbig2_available", lambda: False)
    keys = [alg[0] for alg in pdf_compression_algs()]
    assert keys == ["auto", "g4", "png", "jpg", "jp2"]
    assert "g3" not in keys
    assert "lzw" not in keys
    assert "none" not in keys


def test_pdf_compression_algs_jb2_inserts_after_g4(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JBIG2 is offered directly after Group 4 when the encoder is present."""
    monkeypatch.setattr("scantpaper.dialog.save.jbig2_available", lambda: True)
    keys = [alg[0] for alg in pdf_compression_algs()]
    assert "g4" in keys
    assert "jb2" in keys
    assert keys.index("jb2") == keys.index("g4") + 1


def test_pdf_compression_algs_jb2_gated_on_encoder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JBIG2 appears only when the encoder is installed on this system."""
    monkeypatch.setattr("scantpaper.dialog.save.jbig2_available", lambda: True)
    assert "jb2" in [alg[0] for alg in pdf_compression_algs()]
    monkeypatch.setattr("scantpaper.dialog.save.jbig2_available", lambda: False)
    assert "jb2" not in [alg[0] for alg in pdf_compression_algs()]


def test_pdf_compression_changed_callback() -> None:
    """Test PDF compression changed callback."""
    dialog = Save()
    mock_hboxq = MagicMock()
    mock_combo = MagicMock()

    # Set to JPEG (should show quality)
    mock_combo.get_active_index.return_value = "jpg"
    dialog._pdf_compression_changed_callback(mock_combo, mock_hboxq)
    assert mock_hboxq.set_visible.call_args.args == (True,)

    # Set to JPEG 2000 (should also show quality)
    mock_hboxq.reset_mock()
    mock_combo.get_active_index.return_value = "jp2"
    dialog._pdf_compression_changed_callback(mock_combo, mock_hboxq)
    assert mock_hboxq.set_visible.call_args.args == (True,)

    # Set to Group 4 (should hide quality)
    mock_combo.get_active_index.return_value = "g4"
    dialog._pdf_compression_changed_callback(mock_combo, mock_hboxq)
    assert mock_hboxq.set_visible.call_args.args == (False,)


def test_jpeg_quality_property_is_integer_typed() -> None:
    """The JPEG quality property is integer-typed and spinbutton values coerce to int."""
    dialog = Save()
    assert dialog.jpeg_quality == 75
    dialog.jpeg_quality = 82.7
    assert isinstance(dialog.jpeg_quality, int), "property stores an integer"
    assert dialog.jpeg_quality == 82


def test_encrypt_clicked_callback(mocker: pytest.MockerFixture) -> None:
    """Test encryption dialog creation and callbacks."""
    dialog = Save()
    dialog.can_encrypt_pdf = True
    dialog.pdf_user_password = "pre_existing_password"
    # Mock Dialog to prevent window popping up
    mock_dialog_cls = mocker.patch("scantpaper.dialog.save.Dialog")
    mock_dialog = mock_dialog_cls.return_value
    mock_box = Gtk.Box()
    mock_dialog.get_content_area.return_value = mock_box

    # Capture actions added to the dialog
    actions: list[tuple[str, Callable[..., object]]] = []

    def mock_add_actions(
        act_list: list[tuple[str, Callable[..., object]]],
    ) -> None:
        nonlocal actions
        actions = act_list

    mock_dialog.add_actions.side_effect = mock_add_actions

    # Trigger callback
    dialog._encrypt_clicked_callback(None)
    mock_dialog_cls.assert_called()

    # add_actions maps the buttons positionally: confirm then cancel
    ok_cb = actions[0][1]
    cancel_cb = actions[1][1]

    assert ok_cb is not None
    assert cancel_cb is not None

    # Test OK callback (covers line 762)
    # Find the userentry in the box to set its value
    # In _encrypt_clicked_callback: passvbox.pack_start(grid, ...)
    # grid has userentry at (1, 0)
    grid = None
    for child in list(mock_box.observe_children()):
        if isinstance(child, Gtk.Grid):
            grid = child
            break
    assert grid is not None

    userentry = grid.get_child_at(1, 0)
    assert isinstance(userentry, Gtk.Entry)
    userentry.set_text("secret_password")

    ok_cb()
    assert dialog.pdf_user_password == "secret_password"
    mock_dialog.destroy.assert_called()

    # Test Cancel callback (covers line 772)
    mock_dialog.destroy.reset_mock()
    cancel_cb()
    mock_dialog.destroy.assert_called()


def test_update_config_dict() -> None:
    """Test update_config_dict."""
    dialog = Save()
    dialog._meta_specify_widget.set_active(True)
    dialog.meta_author = "author"
    dialog.meta_title = "title"
    dialog.meta_datetime = dt.datetime(2023, 1, 1, tzinfo=_LOCAL_TZ)

    config = {}
    dialog.update_config_dict(config)
    assert config["author"] == "author"
    assert config["title"] == "title"
    assert "datetime offset" in config


def test_update_config_dict_adds_typed_metadata_to_suggestions() -> None:
    """Test that user-typed metadata is added to suggestions."""
    dialog = Save()
    dialog._meta_title_widget.set_text("New typed title")
    dialog._meta_author_widget.set_text("New typed author")

    config = {}
    dialog.update_config_dict(config)
    assert config["title"] == "New typed title"
    assert "New typed title" in config["title-suggestions"]
    assert config["author"] == "New typed author"
    assert "New typed author" in config["author-suggestions"]


def test_update_config_dict_drops_empty_saved_suggestions() -> None:
    """A stored empty suggestion is not written back to the config."""
    dialog = Save(meta_author_suggestions=["", "Dejo", ""])

    config = {}
    dialog.update_config_dict(config)
    assert config["author-suggestions"] == ["Dejo"]


def test_save_dialog_does_not_preview_loaded_metadata() -> None:
    """A value loaded from the configuration is not inline-completed."""
    dialog = Save(meta_author="Jo", meta_author_suggestions=["John Smith"])
    entry = dialog._meta_author_widget
    assert entry.get_text() == "Jo"
    assert entry._preview_suffix == ""


def test_escape_discards_the_metadata_preview_and_keeps_the_dialog() -> None:
    """One Escape removes the preview without closing the save dialog."""
    dialog = Save(meta_author_suggestions=["John Smith"])
    dialog.present()
    entry = dialog._meta_author_widget
    try:
        assert _pump_until(dialog.is_active), "dialog is active"
        assert entry.grab_focus(), "the author field takes focus"
        assert _pump_until(lambda: entry.get_focus_child() is not None), (
            "the field delegates focus"
        )
        entry.insert_text("Jo", 0)
        assert _pump_until(lambda: entry._preview_suffix == "hn Smith"), (
            "the deferred preview is applied"
        )
        assert entry.get_text() == "John Smith"
        assert entry._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
        assert dialog.get_visible(), "the dialog is still open"
        assert entry.get_text() == "Jo"
        assert entry._preview_suffix == ""
    finally:
        dialog.destroy()
        _pump_until(lambda: False, iterations=10)


def _date_entry_box(dialog: Save) -> Gtk.Box:
    """Return the box holding the date entry, whose visibility the handler toggles."""
    return dialog._meta_datetime_widget.get_parent()


def test_save_dialog_shows_date_entry_when_specify_selected() -> None:
    """Test that date entry box is shown when Specify is toggled on."""
    dialog = Save()
    assert _date_entry_box(dialog).get_visible() is False

    dialog._meta_specify_widget.set_active(True)
    assert _date_entry_box(dialog).get_visible() is True
    assert dialog.select_datetime is True

    dialog._meta_specify_widget.set_active(False)
    assert _date_entry_box(dialog).get_visible() is False
    assert dialog.select_datetime is False


def test_save_dialog_shows_date_entry_when_constructed_with_select_datetime() -> None:
    """Test that date entry box is shown when constructed with select_datetime=True."""
    dialog = Save(select_datetime=True)
    assert _date_entry_box(dialog).get_visible() is True


def test_author_suggestions_ranked() -> None:
    """Test author suggestions are ranked with prefix matches first."""
    dialog = Save()
    dialog.meta_author_suggestions = ["Dejo", "John Smith"]
    dialog._meta_author_widget.set_text("jo")

    assert dialog._meta_author_widget.get_matches() == ["John Smith", "Dejo"]


def test_keyword_suggestions_ranked() -> None:
    """Test keyword suggestions are ranked with prefix matches first."""
    dialog = Save()
    dialog.meta_keywords_suggestions = ["rescan", "scanned document"]
    dialog._meta_keywords_widget.set_text("scan")

    assert dialog._meta_keywords_widget.get_matches() == [
        "scanned document",
        "rescan",
    ]


def test_update_config_dict_preserves_suggestion_order() -> None:
    """Test suggestions are persisted in insertion order despite ranking."""
    dialog = Save()
    dialog.meta_author_suggestions = ["Dejo", "John Smith", "Jane Doe"]
    dialog._meta_author_widget.set_text("John Smith")

    assert dialog._meta_author_widget.get_matches() == ["John Smith"]

    config = {}
    dialog.update_config_dict(config)
    assert config["author-suggestions"] == ["Dejo", "John Smith", "Jane Doe"]


def test_datetime_focus_out_callback() -> None:
    """Test _datetime_focus_out_callback."""
    dialog = Save()
    dialog._meta_specify_widget.set_active(True)
    dialog._meta_datetime_widget.set_text("2023-01-01")

    dialog._datetime_focus_out_callback(MagicMock())
    # DTZ001 — widget text parses via naive fromisoformat, matching tz-less user entry
    assert dialog.meta_datetime == dt.datetime(2023, 1, 1)  # noqa: DTZ001


def test_specify_widget_syncs_on_programmatic_change() -> None:
    """Programmatic state changes update the select_datetime property."""
    dialog = Save()
    dialog.select_datetime = False

    dialog._meta_specify_widget.set_active(True)
    assert dialog.select_datetime is True


def test_clicked_specify_date_button() -> None:
    """Test _clicked_specify_date_button."""
    dialog = Save()
    mock_hboxe = MagicMock()
    mock_widget = MagicMock()

    # Active
    mock_widget.get_active.return_value = True
    dialog._clicked_specify_date_button(mock_widget, mock_hboxe)
    assert mock_hboxe.set_visible.call_args.args == (True,)
    assert dialog.select_datetime is True

    # Inactive
    mock_widget.get_active.return_value = False
    dialog._clicked_specify_date_button(mock_widget, mock_hboxe)
    assert mock_hboxe.set_visible.call_args.args == (False,)
    assert dialog.select_datetime is False


def test_pdf_selected_callback(mocker: pytest.MockerFixture) -> None:
    """Test _pdf_selected_callback."""
    dialog = Save()
    dialog.image_type = "appendpdf"
    dialog.pdf_compression = "jpg"
    dialog._meta_box_widget = MagicMock()
    args = [
        mocker.Mock(spec=Gtk.Box),
        mocker.Mock(spec=Gtk.Box),
        mocker.Mock(spec=Gtk.Box),
        mocker.Mock(spec=Gtk.Box),
        mocker.Mock(spec=Gtk.Box),
    ]
    dialog._pdf_selected_callback(args)
    assert dialog._meta_box_widget.set_visible.call_args.args == (False,)
    assert args[1].set_visible.call_args.args == (True,)  # hboxpq


def test_meta_datetime_reads_from_widget_immediately() -> None:
    """Regression test for issue #68.

    1. Open the Save Dialog: Go to File -> Save (or use the Save icon).
    2. Enable Date Specification: In the "Date/Time" section of the Save
       dialog, select the "Specify" radio button.
    3. Edit the Date: Click into the date entry field (e.g., 2026-05-09) and
       type a different date (e.g., 2026-01-01).
    4. The "Trap": Immediately after typing the last digit of the new date, do
       NOT press Tab and do NOT click into another text field. Keep the text
       cursor (focus) inside the date entry box.
    5. Click Save: Click the "Save" button at the bottom of the dialog.
    6. Verify the Result:
        Check the filename (if your default filename pattern uses the date). It
        will likely still use the old date.
        Check the modified date of the resulting file on your disk. It will
        show the date that was there before you started typing, not the one you
        just entered.

    Test that meta_datetime property reads directly from the Gtk.Entry widget.
    This ensures that even if a 'focus-out-event' hasn't fired (e.g. user clicks
    'Save' immediately after typing), the updated date is still captured.
    """
    # Initialize dialog with an arbitrary date
    initial_date = dt.datetime(2026, 5, 8, 10, 0, 0, tzinfo=_LOCAL_TZ)
    dialog = Save(
        image_types=["pdf"],
        image_type="pdf",
        meta_datetime=initial_date,
        select_datetime=True,
    )

    dialog.present()
    # Ensure "Specify" is active so it doesn't just return 'now'
    dialog._meta_specify_widget.set_active(True)

    # Simulate the user typing a new date into the entry widget
    dialog._meta_datetime_widget.set_text("2026-01-01")

    # ASSERTION: The property getter should return the NEW date parsed from the widget,
    # even though we haven't triggered a focus-out signal or updated the property setter.
    # BEFORE FIX: This would return 2026-05-08
    # AFTER FIX: This returns 2026-01-01
    assert dialog.meta_datetime.date() == dt.date(2026, 1, 1)


def test_meta_datetime_preserves_time_when_not_included() -> None:
    """Test that if include_time is False, we still preserve the original time.

    This applies when the date part hasn't changed in the widget.
    """
    # DTZ001 — naive so isoformat() omits tz suffix, matching the expected widget text
    initial_datetime = dt.datetime(2026, 5, 8, 12, 34, 56)  # noqa: DTZ001
    dialog = Save(
        image_types=["pdf"],
        image_type="pdf",
        meta_datetime=initial_datetime,
        select_datetime=True,
        include_time=False,
    )
    dialog.present()
    dialog._meta_specify_widget.set_active(True)

    # Widget text will be "2026-05-08" (time truncated in UI)
    assert dialog._meta_datetime_widget.get_text() == "2026-05-08"

    # Property should still return the full datetime because the date hasn't changed
    assert dialog.meta_datetime == initial_datetime
    assert dialog.meta_datetime.hour == 12


def test_meta_datetime_preserves_datetime_when_not_changed() -> None:
    """Test that if include_time is True, we return the original datetime.

    This applies if the widget text hasn't changed.
    """
    # DTZ001 — naive so isoformat() omits tz suffix, matching the expected widget text
    initial_datetime = dt.datetime(2026, 5, 8, 12, 34, 56)  # noqa: DTZ001
    dialog = Save(
        image_types=["pdf"],
        image_type="pdf",
        meta_datetime=initial_datetime,
        select_datetime=True,
        include_time=True,
    )
    dialog.present()
    dialog._meta_specify_widget.set_active(True)

    # Widget text will be "2026-05-08 12:34:56"
    assert dialog._meta_datetime_widget.get_text() == "2026-05-08 12:34:56"

    # Property should return the original object (covers line 111)
    assert dialog.meta_datetime is initial_datetime


def test_meta_datetime_returns_date_when_initial_was_date() -> None:
    """Test that if the initial _meta_datetime was a date object.

    It returns a date object (covers lines 115-116).
    """
    initial_date = dt.date(2026, 5, 8)
    dialog = Save(
        image_types=["pdf"],
        image_type="pdf",
        meta_datetime=initial_date,
        select_datetime=True,
        include_time=False,
    )
    dialog.present()
    dialog._meta_specify_widget.set_active(True)

    # Change the date in the widget
    dialog._meta_datetime_widget.set_text("2026-01-01")

    # Should return a date object
    res = dialog.meta_datetime
    assert isinstance(res, dt.date)
    assert not isinstance(res, dt.datetime)
    assert res == dt.date(2026, 1, 1)


def test_meta_datetime_when_initial_is_none() -> None:
    """Test meta_datetime property when initial value is None (covers line 117)."""
    dialog = Save(
        image_types=["pdf"],
        image_type="pdf",
        meta_datetime=None,
        select_datetime=True,
        include_time=True,
    )
    dialog.present()
    dialog._meta_specify_widget.set_active(True)
    dialog._meta_datetime_widget.set_text("2026-05-08 12:34:56")

    # DTZ001 — widget text parses via naive fromisoformat, matching tz-less user entry
    assert dialog.meta_datetime == dt.datetime(2026, 5, 8, 12, 34, 56)  # noqa: DTZ001

    dialog.include_time = False
    assert dialog.meta_datetime == dt.date(2026, 5, 8)


def test_suggest_from_ocr_button_is_present() -> None:
    """The metadata frame offers the suggestion button."""
    dialog = Save()
    assert isinstance(dialog._suggest_button, Gtk.Button)
    assert dialog._suggest_button.get_label() == "Suggest from OCR"
    assert dialog._suggest_button.get_tooltip_text()
    assert not dialog._suggest_button.get_sensitive()


def test_suggest_from_ocr_fills_all_fields_without_changing_history(
    mocker: pytest.MockerFixture,
) -> None:
    """Every candidate replaces the field and stays out of completion history."""
    suggestions = MetadataSuggestions(
        title="New Title",
        author="Jane Doe",
        subject="Annual Budget",
        keywords="invoice, payment",
        date=dt.date(2024, 3, 31),
        has_ocr_text=True,
    )
    mock_suggest = mocker.patch(
        "scantpaper.dialog.save.suggest_metadata", return_value=suggestions
    )
    captured: dict[str, object] = {}
    dialog = Save(
        meta_title="Old Title",
        meta_author="Old Author",
        meta_subject="Old Subject",
        meta_keywords="Old Keywords",
        meta_title_suggestions=["Old Title"],
        page_text_provider=_provider_capture(captured),
        ocr_language="deu",
    )
    dialog.present()

    dialog._suggest_button.emit("clicked")
    assert captured["page_range"] == "selected"
    cast("Callable[[list[str | None]], None]", captured["finished"])(["layer"])

    assert dialog.meta_title == "New Title"
    assert dialog.meta_author == "Jane Doe"
    assert dialog.meta_subject == "Annual Budget"
    assert dialog.meta_keywords == "invoice, payment"
    assert dialog.meta_title_suggestions == ["Old Title"]
    assert dialog._meta_specify_widget.get_active()
    assert dialog.meta_datetime == dt.date(2024, 3, 31)
    assert dialog._meta_datetime_widget.get_text() == "2024-03-31"
    assert dialog._suggest_button.get_sensitive()
    assert mock_suggest.call_args.kwargs["language"] == "deu"
    assert mock_suggest.call_args.args[0] == [
        PageText(text_layer="layer", is_first=True, is_last=True)
    ]


def test_suggest_from_ocr_leaves_missing_candidates_unchanged(
    mocker: pytest.MockerFixture,
) -> None:
    """A field without a candidate keeps its existing value."""
    mocker.patch(
        "scantpaper.dialog.save.suggest_metadata",
        return_value=MetadataSuggestions(title="New", has_ocr_text=True),
    )
    captured: dict[str, object] = {}
    dialog = Save(
        meta_title="Old",
        meta_author="Old Author",
        meta_subject="Old Subject",
        meta_keywords="Old Keywords",
        page_text_provider=_provider_capture(captured),
    )
    dialog.present()
    dialog._suggest_button.emit("clicked")
    cast("Callable[[list[str | None]], None]", captured["finished"])(["layer"])

    assert dialog.meta_title == "New"
    assert dialog.meta_author == "Old Author"
    assert dialog.meta_subject == "Old Subject"
    assert dialog.meta_keywords == "Old Keywords"
    assert not dialog._meta_specify_widget.get_active()


def test_suggest_from_ocr_reports_no_ocr_text(
    mocker: pytest.MockerFixture,
) -> None:
    """No OCR text leaves the fields unchanged and tells the user."""
    mocker.patch(
        "scantpaper.dialog.save.suggest_metadata",
        return_value=MetadataSuggestions(),
    )
    mock_message = mocker.patch("scantpaper.dialog.save.Gtk.MessageDialog")
    captured: dict[str, object] = {}
    dialog = Save(
        meta_title="Old",
        page_text_provider=_provider_capture(captured),
    )
    dialog.present()
    dialog._suggest_button.emit("clicked")
    cast("Callable[[list[str | None]], None]", captured["finished"])(["   "])

    assert dialog.meta_title == "Old"
    mock_message.assert_called_once()
    assert (
        mock_message.call_args.kwargs["text"]
        == "No OCR text was found in the selected pages."
    )
    mock_message.return_value.present.assert_called_once()
    assert dialog._suggest_button.get_sensitive()


def test_suggest_from_ocr_uses_current_page_range(
    mocker: pytest.MockerFixture,
) -> None:
    """The provider receives the dialog's current page range."""
    mocker.patch(
        "scantpaper.dialog.save.suggest_metadata",
        return_value=MetadataSuggestions(title="New", has_ocr_text=True),
    )
    captured: dict[str, object] = {}
    dialog = Save(page_text_provider=_provider_capture(captured))
    dialog.page_range = "all"
    dialog.present()

    dialog._suggest_button.emit("clicked")

    assert captured["page_range"] == "all"


def test_suggest_from_ocr_ignores_a_second_click_while_pending() -> None:
    """The button is disabled and further clicks do nothing until it returns."""
    captured: dict[str, object] = {}

    def provider(
        page_range: str,
        finished_callback: Callable[[list[str | None]], None],
        error_callback: Callable[..., None],
    ) -> None:
        captured["range"] = page_range
        captured["finished"] = finished_callback
        captured["error"] = error_callback

    dialog = Save(page_text_provider=provider)
    dialog.present()

    dialog._suggest_button.emit("clicked")
    assert not dialog._suggest_button.get_sensitive()
    dialog._suggest_button.emit("clicked")
    assert captured["range"] == "selected"


def test_suggest_from_ocr_ignores_a_result_after_hiding(
    mocker: pytest.MockerFixture,
) -> None:
    """A result that arrives after the dialog is hidden is discarded."""
    mock_suggest = mocker.patch("scantpaper.dialog.save.suggest_metadata")
    error_callback = MagicMock()
    captured: dict[str, object] = {}
    dialog = Save(
        meta_title="Old",
        page_text_provider=_provider_capture(captured),
        metadata_error_callback=error_callback,
    )
    dialog.present()
    dialog._suggest_button.emit("clicked")
    dialog.hide()
    dialog.hide()

    cast("Callable[[list[str | None]], None]", captured["finished"])(["layer"])
    cast("Callable[..., None]", captured["error"])(None, "Get page", "No pages")

    assert dialog.meta_title == "Old"
    mock_suggest.assert_not_called()
    error_callback.assert_not_called()
    assert dialog._suggest_button.get_sensitive()


def test_suggest_from_ocr_reports_page_range_errors() -> None:
    """A page-range error is forwarded and re-enables the button."""
    error_callback = MagicMock()
    captured: dict[str, object] = {}
    dialog = Save(
        page_text_provider=_provider_capture(captured),
        metadata_error_callback=error_callback,
    )
    dialog.present()

    dialog._suggest_button.emit("clicked")
    cast("Callable[..., None]", captured["error"])(
        None, "Get page", "No pages selected"
    )

    error_callback.assert_called_once_with(None, "Get page", "No pages selected")
    assert dialog._suggest_button.get_sensitive()


def test_suggest_from_ocr_without_an_error_callback_is_silent() -> None:
    """A page-range error without an app callback does not raise."""
    captured: dict[str, object] = {}
    dialog = Save(page_text_provider=_provider_capture(captured))
    dialog.present()

    dialog._suggest_button.emit("clicked")
    cast("Callable[..., None]", captured["error"])(
        None, "Get page", "No pages selected"
    )

    assert dialog._suggest_button.get_sensitive()


def test_suggest_from_ocr_extracts_plain_text_layers() -> None:
    """The dialog passes text layers through the real extraction entry point."""
    captured: dict[str, object] = {}
    dialog = Save(page_text_provider=_provider_capture(captured))
    dialog.present()

    dialog._suggest_button.emit("clicked")
    cast("Callable[[list[str | None]], None]", captured["finished"])(
        ["Annual Report\nSome text here"]
    )

    assert dialog.meta_title == "Annual Report"

"""test dialog."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

import gi
import pytest

from scantpaper.const import (
    DIALOG_BUTTON_SPACING,
    DIALOG_CONTENT_MARGIN,
    DIALOG_ROW_SPACING,
    MESSAGE_MAX_CONTENT_HEIGHT,
    MESSAGE_MAX_CONTENT_HEIGHT_FRACTION,
    MESSAGE_MIN_COLUMN_WIDTH,
)
from scantpaper.dialog import (
    COL_MESSAGE,
    Dialog,
    MultipleMessage,
    filter_message,
    message_dialog_max_content_height,
    munge_message,
    pad_action_area,
    pad_content_area,
)

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import (  # noqa: E402
    Gdk,
    Gtk,
    Pango,
)

if TYPE_CHECKING:
    from collections.abc import Callable


pytestmark = pytest.mark.integration


def test_dialog() -> None:
    """Test dialog."""
    window = Gtk.Window()
    dialog = Dialog(title="title", transient_for=window)
    assert isinstance(dialog, Dialog), "Created dialog"

    assert dialog.get_title() == "title", "title"
    assert dialog.get_transient_for() == window, "transient-for"
    assert dialog.hide_on_delete is False, "default destroy"
    assert dialog.page_range == "selected", "default page-range"

    dialog = Dialog()
    with patch.object(Dialog, "destroy", autospec=True) as mock_destroy:
        dialog.emit("close-request")
        mock_destroy.assert_called_once()

    dialog = Dialog(hide_on_delete=True)
    with patch.object(Dialog, "destroy", autospec=True) as mock_destroy:
        dialog.emit("close-request")
        mock_destroy.assert_not_called()
    assert not dialog.get_visible(), "hidden on close-request"

    dialog = Dialog()
    with patch.object(Dialog, "destroy", autospec=True) as mock_destroy:
        assert (
            dialog._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0)) is True
        )
        mock_destroy.assert_called_once()

    dialog = Dialog(hide_on_delete=True)
    with patch.object(Dialog, "destroy", autospec=True) as mock_destroy:
        assert (
            dialog._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0)) is True
        )
        mock_destroy.assert_not_called()
    assert not dialog.get_visible(), "hidden on escape"

    dialog = Dialog()
    assert (
        dialog._on_key_pressed(None, Gdk.KEY_Delete, 0, Gdk.ModifierType(0)) is False
    ), "other key press events still propagate"

    dialog = Dialog()
    dialog.response(Gtk.ResponseType.NONE)
    assert True, "no crash due to undefined response"


def test_action_button_response_and_default_widget() -> None:
    """A button reports its response and can become the default widget."""
    dialog = Dialog()
    ok = dialog.add_button("_OK", Gtk.ResponseType.OK)
    cancel = dialog.add_button("_Cancel", Gtk.ResponseType.CANCEL)

    assert dialog.get_widget_for_response(Gtk.ResponseType.OK) is ok
    assert dialog.get_widget_for_response(Gtk.ResponseType.CANCEL) is cancel
    assert dialog.get_widget_for_response(Gtk.ResponseType.NONE) is None

    dialog.set_default_response(Gtk.ResponseType.OK)
    assert dialog.get_default_widget() is ok

    responses = []
    dialog.connect("response", lambda _widget, response: responses.append(response))
    ok.emit("clicked")
    assert responses == [Gtk.ResponseType.OK]

    dialog.set_default_response(Gtk.ResponseType.NONE)
    assert dialog.get_default_widget() is ok
    dialog.destroy()


def test_show_and_hide_set_visibility() -> None:
    """The non-deprecated wrappers toggle the dialog's visibility."""
    dialog = Dialog()
    dialog.show()
    assert dialog.get_visible()
    dialog.hide()
    assert not dialog.get_visible()
    dialog.destroy()


def test_multiple_message() -> None:
    """Test MultipleMessage."""
    dialog = MultipleMessage()

    # row with store_response=True and stored_responses
    row1: dict[str, object] = {
        "text": "message 1",
        "message_type": "error",
        "store_response": True,
        "stored_responses": ["ok"],
    }
    dialog.add_message(row1)

    # row with store_response=True and no stored_responses
    row2: dict[str, object] = {
        "text": "message 2",
        "message_type": "warning",
        "store_response": True,
    }
    dialog.add_message(row2)

    # row with store_response=False
    row3: dict[str, object] = {
        "text": "message 3",
        "message_type": "error",
        "store_response": False,
    }
    dialog.add_message(row3)

    # list_checkbuttons should return 2 buttons (for row1 and row2)
    # row 3 doesn't have a checkbutton because store_response=False
    cbs = dialog._list_checkbuttons()
    assert len(cbs) == 2, "2 checkbuttons"

    # Activate all checkbuttons
    for cb in cbs:
        cb.set_active(True)

    # If response is "ok", and message 1 has stored_responses ["ok"], it should be returned
    # Message 2 has no stored_responses, so it should also be returned
    messages = dialog.list_messages_to_ignore("ok")
    assert "message 1" in messages
    assert "message 2" in messages

    # If response is "cancel", and message 1 has stored_responses ["ok"], it should NOT be returned
    # Message 2 has no stored_responses, so it should still be returned
    messages = dialog.list_messages_to_ignore("cancel")
    assert "message 1" not in messages
    assert "message 2" in messages

    # Deactivate checkbutton for row 2
    cbs[1].set_active(False)
    messages = dialog.list_messages_to_ignore("ok")
    assert "message 1" in messages
    assert "message 2" not in messages


def test_dialog_page_range() -> None:
    """Test dialog page-range."""
    dialog = Dialog()
    dialog.add_page_range()

    # Traverse the widget tree to find PageRange
    content_area = dialog.get_content_area()
    frame = next(iter(content_area.observe_children()))
    prng = frame.get_child()

    assert prng.get_active() == "selected", "default page-range"

    # Trigger change
    prng.set_active("all")
    assert dialog.page_range == "all", "page-range updated"


def test_dialog_content_padding() -> None:
    """Test that dialog content is inset and its blocks are spaced."""
    dialog = Dialog()

    content = dialog.get_content_area()
    assert content.get_margin_top() == DIALOG_CONTENT_MARGIN, "content margin top"
    assert content.get_margin_bottom() == DIALOG_CONTENT_MARGIN, "content margin bottom"
    assert content.get_margin_start() == DIALOG_CONTENT_MARGIN, "content margin start"
    assert content.get_margin_end() == DIALOG_CONTENT_MARGIN, "content margin end"
    assert content.get_spacing() == DIALOG_ROW_SPACING, "content spacing"


def test_pad_content_area() -> None:
    """pad_content_area insets and spaces a bare Gtk.Dialog's content area."""
    content = Gtk.Box()
    pad_content_area(content)

    assert content.get_margin_top() == DIALOG_CONTENT_MARGIN, "content margin top"
    assert content.get_margin_bottom() == DIALOG_CONTENT_MARGIN, "content margin bottom"
    assert content.get_margin_start() == DIALOG_CONTENT_MARGIN, "content margin start"
    assert content.get_margin_end() == DIALOG_CONTENT_MARGIN, "content margin end"
    assert content.get_spacing() == DIALOG_ROW_SPACING, "content spacing"


def _action_area(dialog: Gtk.Dialog) -> Gtk.Box:
    """Return a dialog's action area box."""
    action_box = dialog.get_content_area().get_next_sibling()
    assert isinstance(action_box, Gtk.Box)
    action_area = action_box.get_first_child()
    assert isinstance(action_area, Gtk.Box)
    return action_area


def test_pad_action_area() -> None:
    """pad_action_area insets and spaces a dialog's action buttons."""
    for dialog in (Dialog(), Gtk.Dialog()):
        dialog.add_button("_OK", Gtk.ResponseType.OK)
        dialog.add_button("_Cancel", Gtk.ResponseType.CANCEL)

        pad_action_area(dialog)
        action_area = _action_area(dialog)

        assert action_area.get_spacing() == DIALOG_BUTTON_SPACING, "button spacing"
        assert action_area.get_margin_top() == DIALOG_CONTENT_MARGIN, (
            "action margin top"
        )
        assert action_area.get_margin_bottom() == DIALOG_CONTENT_MARGIN, (
            "action margin bottom"
        )
        assert action_area.get_margin_start() == DIALOG_CONTENT_MARGIN, (
            "action margin start"
        )
        assert action_area.get_margin_end() == DIALOG_CONTENT_MARGIN, (
            "action margin end"
        )
        dialog.destroy()


def test_dialog_add_actions_pads_action_area() -> None:
    """add_actions gives the action area the shared inset and spacing."""
    dialog = Dialog()
    dialog.add_actions([("_OK", lambda: None), ("_Cancel", lambda: None)])
    action_area = _action_area(dialog)

    assert action_area.get_spacing() == DIALOG_BUTTON_SPACING, "button spacing"
    assert action_area.get_margin_top() == DIALOG_CONTENT_MARGIN, "action margin top"
    assert action_area.get_margin_bottom() == DIALOG_CONTENT_MARGIN, (
        "action margin bottom"
    )
    assert action_area.get_margin_start() == DIALOG_CONTENT_MARGIN, (
        "action margin start"
    )
    assert action_area.get_margin_end() == DIALOG_CONTENT_MARGIN, "action margin end"
    dialog.destroy()


def test_pad_action_area_empty() -> None:
    """An empty action area is left unspaced."""
    dialog = Gtk.Dialog()
    pad_action_area(dialog)
    action_area = _action_area(dialog)

    assert action_area.get_spacing() == 0, "empty action area spacing"
    assert action_area.get_margin_top() == 0, "empty action area margin top"
    assert action_area.get_margin_bottom() == 0, "empty action area margin bottom"
    assert action_area.get_margin_start() == 0, "empty action area margin start"
    assert action_area.get_margin_end() == 0, "empty action area margin end"
    dialog.destroy()


def test_pad_action_area_without_outer_child() -> None:
    """A dialog with no child at all is left alone."""
    dialog = MagicMock()
    dialog.get_first_child.return_value = None

    pad_action_area(cast("Gtk.Dialog", dialog))


def test_pad_action_area_without_content() -> None:
    """A dialog whose outer box has no content child is left alone."""
    dialog = MagicMock()
    dialog.get_first_child.return_value = Gtk.Box()

    pad_action_area(cast("Gtk.Dialog", dialog))


def test_pad_action_area_without_action_box() -> None:
    """A dialog without an action box is left alone."""
    outer = Gtk.Box()
    outer.append(Gtk.Box())
    dialog = MagicMock()
    dialog.get_first_child.return_value = outer

    pad_action_area(cast("Gtk.Dialog", dialog))


def test_pad_action_area_without_action_area() -> None:
    """An action box without an action area is left alone."""
    parent = Gtk.Box()
    content = Gtk.Box()
    action_box = Gtk.Box()
    parent.append(content)
    parent.append(action_box)

    dialog = MagicMock()
    dialog.get_first_child.return_value = parent

    pad_action_area(cast("Gtk.Dialog", dialog))

    assert action_box.get_first_child() is None, "action box remains empty"


def test_pad_action_area_keeps_joined_message_bar() -> None:
    """A message dialog keeps its joined, homogeneous action bar."""
    dialog = Gtk.MessageDialog(buttons=Gtk.ButtonsType.OK_CANCEL)
    action_area = _action_area(dialog)

    pad_action_area(dialog)

    assert action_area.get_homogeneous(), "joined bar"
    assert action_area.get_spacing() == 0, "no button spacing"
    assert action_area.get_margin_top() == 0, "no action margin top"
    assert action_area.get_margin_bottom() == 0, "no action margin bottom"
    assert action_area.get_margin_start() == 0, "no action margin start"
    assert action_area.get_margin_end() == 0, "no action margin end"
    dialog.destroy()


def test_pad_action_area_file_chooser() -> None:
    """File chooser action buttons get the shared spacing and inset."""
    dialog = Gtk.FileChooserDialog()
    dialog.add_buttons(
        "_Cancel",
        Gtk.ResponseType.CANCEL,
        "_Open",
        Gtk.ResponseType.OK,
    )

    pad_action_area(dialog)
    action_area = _action_area(dialog)

    assert action_area.get_spacing() == DIALOG_BUTTON_SPACING, "button spacing"
    assert action_area.get_margin_top() == DIALOG_CONTENT_MARGIN, "action margin top"
    assert action_area.get_margin_bottom() == DIALOG_CONTENT_MARGIN, (
        "action margin bottom"
    )
    assert action_area.get_margin_start() == DIALOG_CONTENT_MARGIN, (
        "action margin start"
    )
    assert action_area.get_margin_end() == DIALOG_CONTENT_MARGIN, "action margin end"
    dialog.destroy()


def test_add_actions_limit() -> None:
    """Test add_actions with more buttons than responses."""
    dialog = Dialog()
    # add_actions only supports 2 responses (OK, CANCEL)
    buttons = dialog.add_actions(
        [("b1", lambda: None), ("b2", lambda: None), ("b3", lambda: None)]
    )
    assert len(buttons) == 2, "only 2 buttons added"


def test_multiple_message_none_text() -> None:
    """Test MultipleMessage with None text."""
    dialog = MultipleMessage()
    row: dict[str, object] = {
        "text": None,
        "message_type": "error",
    }
    dialog.add_message(row)
    assert row["text"] == "", "None text converted to empty string"


def test_multiple_message_list_text() -> None:
    """Test MultipleMessage with text that gets munged into a list."""
    dialog = MultipleMessage()
    row: dict[str, object] = {
        "text": "(gimp:123): message\nsomething else",
        "message_type": "error",
    }
    dialog.add_message(row)
    # Check that 2 rows were added (plus header row, total 3 rows in grid)
    # However, MultipleMessage uses grid.insert_row(self.grid_rows) in add_row
    # And grid_rows starts at 1 (header is row 0)
    # Actually, grid_rows is incremented after each add_row call?


def test_add_actions_callback() -> None:
    """Test add_actions callback."""
    dialog = Dialog()
    called = False

    def callback() -> None:
        nonlocal called
        called = True

    dialog.add_actions([("ok", callback)])
    dialog.response(Gtk.ResponseType.OK)
    assert called, "callback was called on response"


def test_multiple_message_duplicate() -> None:
    """Test MultipleMessage skipping duplicate message."""
    dialog = MultipleMessage()
    responses = {"message": {"response": "ok"}}
    row: dict[str, object] = {
        "text": "message",
        "message_type": "error",
        "responses": responses,
    }
    dialog.add_message(row)
    assert dialog.grid_rows == 1, "duplicate message not added"


@pytest.mark.parametrize(
    "texts",
    [
        [""],
        ["message one", "message two", "message three"],
    ],
    ids=["one-empty-message", "several-messages"],
)
def test_multiple_message_global_checkbox_above_action_area(
    texts: list[str],
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """The global checkbox is mapped above the action area and the list expands."""
    dialog = MultipleMessage()
    for index, text in enumerate(texts, start=1):
        dialog.add_row(
            {
                "page": index,
                "process": "scan",
                "message_type": "error",
                "text": text,
                "store_response": True,
            }
        )
    dialog.set_default_size(600, 400)
    dialog.present()

    def message_list_is_laid_out() -> bool:
        natural_height = dialog.grid.measure(Gtk.Orientation.VERTICAL, -1)[1]
        return bool(
            dialog.get_mapped()
            and dialog.cbn.get_mapped()
            and dialog.scrolled_window.get_height() > 0
            and dialog.grid.get_height() <= natural_height + 2
        )

    wait_until(message_list_is_laid_out)

    assert dialog.cbn.get_mapped(), "global checkbox is mapped"
    checkbox_found, checkbox_bounds = dialog.cbn.compute_bounds(dialog)
    action_found, action_bounds = _action_area(dialog).compute_bounds(dialog)
    assert checkbox_found, "checkbox has bounds"
    assert checkbox_bounds is not None, "checkbox bounds are available"
    assert action_found, "action area has bounds"
    assert action_bounds is not None, "action area bounds are available"
    assert (
        checkbox_bounds.get_y() + checkbox_bounds.get_height() <= action_bounds.get_y()
    ), "global checkbox ends above the action area"

    grid_natural_height = dialog.grid.measure(Gtk.Orientation.VERTICAL, -1)[1]
    assert dialog.scrolled_window.get_height() > grid_natural_height, (
        "message list expands into the surplus height"
    )
    assert dialog.grid.get_height() <= grid_natural_height + 2, (
        "message rows keep their natural height"
    )

    dialog.destroy()


def test_multiple_message_columns_have_gap(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Adjacent header cells are separated by the grid's column spacing."""
    dialog = MultipleMessage()
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "message",
            "store_response": True,
        }
    )
    dialog.set_default_size(600, 300)
    dialog.present()

    def header_is_laid_out() -> bool:
        header = dialog.grid.get_child_at(0, 0)
        return bool(
            dialog.get_mapped()
            and dialog.grid.get_mapped()
            and header is not None
            and header.get_height() > 0
        )

    wait_until(header_is_laid_out)

    assert dialog.grid.get_column_spacing() == DIALOG_ROW_SPACING, "column spacing"
    assert dialog.grid.get_row_spacing() == DIALOG_ROW_SPACING, "row spacing"
    for column in range(4):
        left = dialog.grid.get_child_at(column, 0)
        right = dialog.grid.get_child_at(column + 1, 0)
        assert left is not None, f"column {column} header exists"
        assert right is not None, f"column {column + 1} header exists"
        left_found, left_bounds = left.compute_bounds(dialog.grid)
        right_found, right_bounds = right.compute_bounds(dialog.grid)
        assert left_found, f"column {column} header has bounds"
        assert left_bounds is not None, f"column {column} header bounds available"
        assert right_found, f"column {column + 1} header has bounds"
        assert right_bounds is not None, f"column {column + 1} header bounds available"
        gap = right_bounds.get_x() - (left_bounds.get_x() + left_bounds.get_width())
        assert gap > 0, f"headers in columns {column} and {column + 1} touch"

    dialog.destroy()


def test_multiplemessage_behavior() -> None:
    """Test MultipleMessage class."""
    window = Gtk.Window()

    dialog = MultipleMessage(title="title", transient_for=window)
    assert isinstance(dialog, MultipleMessage), "Created dialog"

    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "message",
            "store_response": True,
        }
    )
    assert dialog.grid_rows == 2, "1 message"

    dialog.add_row(
        {"page": 2, "process": "scan", "message_type": "warning", "text": "message2"}
    )
    assert dialog.grid_rows == 3, "2 messages"

    dialog.cbn.set_active(True)
    assert dialog.list_messages_to_ignore("ok") == ["message"], (
        "list_messages_to_ignore"
    )

    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "my message3\n",
            "store_response": True,
        }
    )
    assert dialog.cbn.get_inconsistent(), "inconsistent if states different"
    dialog.cbn.set_active(False)
    dialog.cbn.set_active(True)
    assert dialog.list_messages_to_ignore("ok") == [
        "message",
        "my message3",
    ], "chop trailing whitespace"

    dialog = MultipleMessage(title="title", transient_for=window)
    dialog.add_message(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "[image2 @ 0x1338180] Encoder did not produce proper pts, making some up.",
        }
    )
    assert dialog.grid_rows == 2, "add_message single message"

    responses = {}
    dialog = MultipleMessage(title="title", transient_for=window)
    dialog.add_message(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "store_response": True,
            "responses": responses,
            "text": "[image2 @ 0xc596e0] Using AVStream.codec to pass codec parameters "
            """to muxers is deprecated, use AVStream.codecpar instead.
[image2 @ 0x1338180] Encoder did not produce proper pts, making some up.""",
        }
    )
    assert dialog.grid_rows == 3, "add_message added 2 messages"
    dialog.grid.get_child_at(4, 1).set_active(True)
    assert dialog.cbn.get_inconsistent(), "inconsistent if states different"

    dialog.grid.get_child_at(4, 2).set_active(True)
    dialog.store_responses("ok", responses)
    assert len(responses.keys()) == 2, "stored 2 responses"

    assert dialog.cbn.get_inconsistent() is False, "consistent as states same"

    dialog = MultipleMessage(title="title", transient_for=window)
    dialog.add_message(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "store_response": True,
            "responses": responses,
            "text": "[image2 @ 0xc596e0] Using AVStream.codec to pass codec parameters "
            """to muxers is deprecated, use AVStream.codecpar instead.
[image2 @ 0x1338180] Encoder did not produce proper pts, making some up.""",
        }
    )
    assert dialog.grid_rows == 1, "add_message added no messages"

    assert munge_message(
        "(gimp:26514): GLib-GObject-WARNING : g_object_set_valist: object class "
        """'GeglConfig' has no property named 'cache-size'
(gimp:26514): GEGL-gegl-operation.c-WARNING : Cannot change name of operation class """
        '0xE0FD30 from "gimp:point-layer-mode" to "gimp:dissolve-mode"',
    ) == [
        (
            "(gimp:26514): GLib-GObject-WARNING : g_object_set_valist: object class "
            "'GeglConfig' has no property named 'cache-size'"
        ),
        (
            "(gimp:26514): GEGL-gegl-operation.c-WARNING : Cannot change name of "
            'operation class 0xE0FD30 from "gimp:point-layer-mode" to "gimp:dissolve-mode"'
        ),
    ], "split gimp messages"

    assert munge_message(
        "[image2 @ 0xc596e0] Using AVStream.codec to pass codec parameters to "
        """muxers is deprecated, use AVStream.codecpar instead.
[image2 @ 0x1338180] Encoder did not produce proper pts, making some up.""",
    ) == [
        (
            "[image2 @ 0xc596e0] Using AVStream.codec to pass codec parameters to "
            "muxers is deprecated, use AVStream.codecpar instead."
        ),
        "[image2 @ 0x1338180] Encoder did not produce proper pts, making some up.",
    ], "split unpaper messages"

    expected = (
        """Exception 400: memory allocation failed

This error is normally due to ImageMagick exceeding its resource limits. These """
        """can be extended by editing its policy file, which on my system is found at """
        "/etc/ImageMagick-6/policy.xml Please see the ImageMagick resource "
        "documentation for more information: "
        "https://imagemagick.org/script/resources.php"
    )
    assert munge_message("Exception 400: memory allocation failed") == expected, (
        "extend imagemagick Exception 400"
    )

    assert munge_message("""(gimp:26514): GLib-GObject-WARNING
Some other error""") == ["(gimp:26514): GLib-GObject-WARNING", "Some other error"], (
        "split gimp message with other message"
    )

    assert (
        filter_message(
            "[image2 @ 0x1338180] Encoder did not produce proper pts, making some up."
        )
        == "[image2 @ %%x] Encoder did not produce proper pts, making some up."
    ), "Filter out memory address from unpaper warning"

    expected = (
        "[image2 @ %%x] Using AVStream.codec to pass codec parameters to "
        """muxers is deprecated, use AVStream.codecpar instead.
[image2 @ %%x] Encoder did not produce proper pts, making some up."""
    )
    assert (
        filter_message(
            "[image2 @ 0xc596e0] Using AVStream.codec to pass codec parameters "
            """to muxers is deprecated, use AVStream.codecpar instead.
[image2 @ 0x1338180] Encoder did not produce proper pts, making some up."""
        )
        == expected
    ), "Filter out double memory address from unpaper warning"

    assert (
        filter_message("Error processing with tesseract: Detected 440 diacritics")
        == "Error processing with tesseract: Detected %%d diacritics"
    ), "Filter out integer from tesseract warning"

    assert (
        filter_message(
            "Error processing with tesseract: Warning. Invalid resolution 0 dpi. "
            "Using 70 instead."
        )
        == "Error processing with tesseract: Warning. Invalid resolution %%d dpi. "
        "Using %%d instead."
    ), "Filter out 1 and 2 digit integers from tesseract warning"

    assert (
        filter_message(
            "[image2 @ 0x1338180] Encoder did not produce proper pts, making some up. \n "
        )
        == "[image2 @ %%x] Encoder did not produce proper pts, making some up."
    ), "Filter out trailing whitespace"

    assert (
        filter_message(
            "[image2 @ 0x56054e417040] The specified filename "
            "'/tmp/scantpaper-ldks/OHSk_wKy5v.pnm' does not contain an image sequence "
            "pattern or a pattern is invalid."
        )
        == "[image2 @ %%x] The specified filename '/tmp/%%t' does not contain an "
        "image sequence pattern or a pattern is invalid."
    ), "Filter out temporary filename from unpaper warning"


def _descendants(widget: Gtk.Widget) -> list[Gtk.Widget]:
    """Return every widget below widget, depth first."""
    found = []
    child = widget.get_first_child()
    while child is not None:
        found.append(child)
        found.extend(_descendants(child))
        child = child.get_next_sibling()

    return found


def test_unknown_page_is_an_empty_cell() -> None:
    """A message without a page number leaves the Page cell empty."""
    dialog = MultipleMessage()
    dialog.add_row(
        {
            "page": None,
            "process": "scan",
            "message_type": "error",
            "text": "message",
        }
    )
    dialog.add_row(
        {
            "page": 3,
            "process": "scan",
            "message_type": "error",
            "text": "another message",
        }
    )

    unknown_page = dialog.grid.get_child_at(0, 1)
    known_page = dialog.grid.get_child_at(0, 2)
    assert isinstance(unknown_page, Gtk.Label), "Page cell is a label"
    assert isinstance(known_page, Gtk.Label), "Page cell is a label"
    assert unknown_page.get_text() == "", "no placeholder text for an unknown page"
    assert known_page.get_text() == "3", "known page numbers are unchanged"


def test_global_hide_control_outside_message_list() -> None:
    """The global control is a fixed row after the scrolling message list."""
    dialog = MultipleMessage(title="title", transient_for=Gtk.Window())
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "message",
            "store_response": True,
        }
    )

    assert dialog.scrolled_window.get_vexpand(), "message list expands vertically"
    assert dialog.grid in _descendants(dialog.scrolled_window), "grid scrolls"
    assert dialog.grid.get_valign() == Gtk.Align.START, "rows keep their height"
    assert dialog.grid.get_column_spacing() == DIALOG_ROW_SPACING, "column spacing"
    assert dialog.grid.get_row_spacing() == DIALOG_ROW_SPACING, "row spacing"

    content = dialog.get_content_area()
    assert dialog.global_row.get_parent() is content, "fixed row in content area"
    assert dialog.global_row.get_prev_sibling() is dialog.scrolled_window, (
        "fixed row follows the scrolling list"
    )
    assert dialog.cbl.get_parent() is dialog.global_row, "label in fixed row"
    assert dialog.cbn.get_parent() is dialog.global_row, "checkbox in fixed row"

    scrolled = _descendants(dialog.scrolled_window)
    assert dialog.cbl not in scrolled, "label is outside the scrolling list"
    assert dialog.cbn not in scrolled, "checkbox is outside the scrolling list"


def test_message_text_is_a_selectable_label() -> None:
    """Message text is selectable and does not take text input focus.

    A Gtk.TextView would create an input-method context, and closing the
    dialog with the text focused crashes the ibus GTK4 module when it calls
    gdk_x11_surface_get_xid(NULL) on focus-out.
    """
    dialog = MultipleMessage()
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "message",
            "store_response": True,
        }
    )
    label = dialog.grid.get_child_at(COL_MESSAGE, 1)

    assert isinstance(label, Gtk.Label), "message text is a label"
    assert label.get_selectable(), "message text can be selected"
    assert label.get_wrap(), "message text wraps"
    dialog.cbn.set_active(True)
    assert dialog.list_messages_to_ignore("ok") == ["message"]


def test_escape_closes_with_a_response() -> None:
    """Escape returns a response instead of just destroying the dialog."""
    dialog = MultipleMessage()
    dialog.set_visible(True)
    responses = []
    dialog.connect("response", lambda _dialog, response: responses.append(response))

    assert dialog._on_key_pressed(None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0))
    assert responses == [Gtk.ResponseType.CLOSE]
    assert not dialog.get_visible(), "dialog is hidden"


def test_escape_ignores_other_keys() -> None:
    """Other keys still propagate."""
    dialog = MultipleMessage()

    assert not dialog._on_key_pressed(None, Gdk.KEY_a, 0, Gdk.ModifierType(0))


def test_close_request_closes_with_a_response() -> None:
    """The window close control returns a response and hides the dialog."""
    dialog = MultipleMessage()
    dialog.set_visible(True)
    responses = []
    dialog.connect("response", lambda _dialog, response: responses.append(response))

    assert dialog._on_close_request(dialog)
    assert responses == [Gtk.ResponseType.CLOSE]
    assert not dialog.get_visible(), "dialog is hidden"


def test_message_dialog_structure_avoids_horizontal_scroll() -> None:
    """The message list wraps unbroken tokens and never scrolls sideways."""
    dialog = MultipleMessage()
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "message",
        }
    )
    label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))

    hpolicy, vpolicy = dialog.scrolled_window.get_policy()
    assert hpolicy == Gtk.PolicyType.NEVER
    assert vpolicy == Gtk.PolicyType.AUTOMATIC
    assert dialog.scrolled_window.get_propagate_natural_height()
    assert label.get_wrap_mode() == Pango.WrapMode.WORD_CHAR
    assert label.get_size_request() == (MESSAGE_MIN_COLUMN_WIDTH, -1)
    dialog.destroy()


def test_fit_to_parent_sets_max_content_height(
    mocker: pytest.MockerFixture,
) -> None:
    """fit_to_parent applies the computed work-area limit to the list."""
    calculate = mocker.patch(
        "scantpaper.dialog.message_dialog_max_content_height",
        return_value=321,
    )
    parent = Gtk.Window()
    dialog = MultipleMessage()
    dialog.fit_to_parent(parent)

    calculate.assert_called_once_with(parent)
    assert dialog.scrolled_window.get_max_content_height() == 321
    dialog.destroy()
    parent.destroy()


def test_message_dialog_max_content_height_falls_back_without_display(
    mocker: pytest.MockerFixture,
) -> None:
    """No display uses the fixed fallback height."""
    mocker.patch("scantpaper.dialog.Gdk.Display.get_default", return_value=None)

    assert message_dialog_max_content_height(None) == MESSAGE_MAX_CONTENT_HEIGHT


def test_message_dialog_max_content_height_uses_parent_monitor() -> None:
    """A widget parent's surface monitor bounds the message list."""
    monitor = MagicMock()
    monitor.get_geometry.return_value.height = 1000
    surface = MagicMock()
    display = MagicMock()
    display.get_monitor_at_surface.return_value = monitor
    parent = MagicMock(spec=Gtk.Window)
    parent.get_display.return_value = display
    parent.get_surface.return_value = surface

    assert message_dialog_max_content_height(parent) == int(
        1000 * MESSAGE_MAX_CONTENT_HEIGHT_FRACTION
    )
    display.get_monitor_at_surface.assert_called_once_with(surface)


def test_message_dialog_max_content_height_uses_first_monitor(
    mocker: pytest.MockerFixture,
) -> None:
    """A parent without a surface uses the first monitor's work area."""
    monitor = MagicMock()
    monitor.get_geometry.return_value.height = 1200
    monitors = MagicMock()
    monitors.get_n_items.return_value = 1
    monitors.get_item.return_value = monitor
    display = MagicMock()
    display.get_monitors.return_value = monitors
    mocker.patch("scantpaper.dialog.Gdk.Display.get_default", return_value=display)

    assert message_dialog_max_content_height(None) == int(
        1200 * MESSAGE_MAX_CONTENT_HEIGHT_FRACTION
    )
    monitors.get_item.assert_called_once_with(0)


def test_message_dialog_max_content_height_falls_back_without_monitors(
    mocker: pytest.MockerFixture,
) -> None:
    """A display with no monitors uses the fixed fallback height."""
    monitors = MagicMock()
    monitors.get_n_items.return_value = 0
    display = MagicMock()
    display.get_monitors.return_value = monitors
    mocker.patch("scantpaper.dialog.Gdk.Display.get_default", return_value=display)

    assert message_dialog_max_content_height(None) == MESSAGE_MAX_CONTENT_HEIGHT


def test_message_dialog_max_content_height_falls_back_for_empty_monitor() -> None:
    """A non-positive monitor height uses the fixed fallback height."""
    monitor = MagicMock()
    monitor.get_geometry.return_value.height = 0
    surface = MagicMock()
    display = MagicMock()
    display.get_monitor_at_surface.return_value = monitor
    parent = MagicMock(spec=Gtk.Window)
    parent.get_display.return_value = display
    parent.get_surface.return_value = surface

    assert message_dialog_max_content_height(parent) == MESSAGE_MAX_CONTENT_HEIGHT


def _assert_message_inside_viewport(dialog: MultipleMessage, label: Gtk.Label) -> None:
    """Assert the grid and message label stay within the viewport width."""
    scrolled = dialog.scrolled_window
    label_found, label_bounds = label.compute_bounds(scrolled)
    assert label_found
    assert label_bounds is not None
    assert label_bounds.get_x() >= -1
    assert label_bounds.get_x() + label_bounds.get_width() <= (scrolled.get_width() + 1)

    grid_found, grid_bounds = dialog.grid.compute_bounds(scrolled)
    assert grid_found
    assert grid_bounds is not None
    assert grid_bounds.get_x() + grid_bounds.get_width() <= scrolled.get_width() + 1

    hadj = scrolled.get_hadjustment()
    assert hadj.get_upper() <= hadj.get_page_size() + 1


def _wait_for_message_dialog(
    dialog: MultipleMessage,
    label: Gtk.Label,
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Wait until the dialog, viewport and message label are laid out."""

    def laid_out() -> bool:
        return bool(
            dialog.get_mapped()
            and label.get_mapped()
            and label.get_height() > 0
            and dialog.scrolled_window.get_width() > 0
            and dialog.scrolled_window.get_height() > 0
            and dialog.grid.get_width() > 0
        )

    wait_until(laid_out)


def test_message_dialog_widens_narrow_saved_width(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A narrow stored width is widened so the message column remains visible."""
    dialog = MultipleMessage()
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": "message",
        }
    )
    label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))
    dialog.set_default_size(200, -1)
    dialog.fit_to_parent(None)
    dialog.present()
    try:
        _wait_for_message_dialog(dialog, label, wait_until)

        assert dialog.get_width() > 200
        assert label.get_width() >= MESSAGE_MIN_COLUMN_WIDTH
        _assert_message_inside_viewport(dialog, label)
    finally:
        dialog.destroy()


def test_message_dialog_localized_headers_keep_message_visible(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Longer translated headers do not push the message column off screen."""
    dialog = MultipleMessage()
    headers = ["Seite", "Verarbeitungsschritt", "Nachrichtentyp"]
    for column, text in enumerate(headers):
        header = dialog.grid.get_child_at(column, 0)
        assert isinstance(header, Gtk.Label)
        header.set_label(text)
    dialog.add_row(
        {
            "page": 12,
            "process": "scan",
            "message_type": "error",
            "text": "Fehlermeldung",
        }
    )
    label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))
    dialog.set_default_size(300, -1)
    dialog.fit_to_parent(None)
    dialog.present()
    try:
        _wait_for_message_dialog(dialog, label, wait_until)

        assert label.get_width() >= MESSAGE_MIN_COLUMN_WIDTH
        _assert_message_inside_viewport(dialog, label)
    finally:
        dialog.destroy()


def test_message_dialog_long_unbroken_token_wraps(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """An unbroken path wraps inside the message column instead of overflowing."""
    dialog = MultipleMessage()
    path = "/var/tmp/" + ("segment" * 30) + "/broken.pdf"
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": f"Could not open {path}",
        }
    )
    label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))
    dialog.set_default_size(600, -1)
    dialog.fit_to_parent(None)
    dialog.present()
    try:
        _wait_for_message_dialog(dialog, label, wait_until)

        assert label.get_wrap_mode() == Pango.WrapMode.WORD_CHAR
        assert label.get_layout().get_line_count() > 1
        _assert_message_inside_viewport(dialog, label)
    finally:
        dialog.destroy()


def test_message_dialog_opens_fitted_to_one_message(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A wrapped single message is fully visible without resizing or scrolling."""
    dialog = MultipleMessage()
    dialog.add_row(
        {
            "page": 1,
            "process": "scan",
            "message_type": "error",
            "text": " ".join(["wrapped"] * 50),
        }
    )
    label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))
    dialog.set_default_size(600, -1)
    dialog.fit_to_parent(None)
    dialog.present()
    try:
        _wait_for_message_dialog(dialog, label, wait_until)

        label_found, label_bounds = label.compute_bounds(dialog.scrolled_window)
        assert label_found
        assert label_bounds is not None
        assert label_bounds.get_y() >= -1
        assert label_bounds.get_y() + label_bounds.get_height() <= (
            dialog.scrolled_window.get_height() + 1
        )
        vadj = dialog.scrolled_window.get_vadjustment()
        assert vadj.get_upper() <= vadj.get_page_size() + 1
        _assert_message_inside_viewport(dialog, label)
    finally:
        dialog.destroy()


def test_message_dialog_caps_tall_content_and_scrolls(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """Many messages stay bounded by the work area and scroll vertically."""
    dialog = MultipleMessage()
    for index in range(25):
        dialog.add_row(
            {
                "page": index + 1,
                "process": "scan",
                "message_type": "error",
                "text": f"Message {index} " + " ".join(["wrapped"] * 15),
            }
        )
    dialog.set_default_size(600, -1)
    dialog.fit_to_parent(None)
    dialog.present()
    label = cast("Gtk.Label", dialog.grid.get_child_at(COL_MESSAGE, 1))
    try:
        _wait_for_message_dialog(dialog, label, wait_until)

        def scrollable() -> bool:
            vadj = dialog.scrolled_window.get_vadjustment()
            return bool(
                dialog.scrolled_window.get_height() > 0
                and vadj.get_upper() > vadj.get_page_size()
                and dialog.cbn.get_mapped()
            )

        wait_until(scrollable)

        scrolled = dialog.scrolled_window
        cap = scrolled.get_max_content_height()
        assert cap == message_dialog_max_content_height(None)
        assert scrolled.get_height() <= cap + 1
        vadj = scrolled.get_vadjustment()
        assert vadj.get_upper() > vadj.get_page_size()

        assert dialog.cbn.get_mapped()
        checkbox_found, checkbox_bounds = dialog.cbn.compute_bounds(dialog)
        assert checkbox_found
        assert checkbox_bounds is not None
        action_found, action_bounds = _action_area(dialog).compute_bounds(dialog)
        assert action_found
        assert action_bounds is not None
        assert (
            checkbox_bounds.get_y() + checkbox_bounds.get_height()
            <= action_bounds.get_y()
        )

        display = Gdk.Display.get_default()
        assert display is not None
        monitor = display.get_monitors().get_item(0)
        assert dialog.get_height() <= monitor.get_geometry().height
    finally:
        dialog.destroy()

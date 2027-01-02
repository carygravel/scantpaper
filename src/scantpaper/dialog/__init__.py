"""subclass Gtk.Dialog to add some boilerplate."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar, cast

import gi
from typing_extensions import override

from scantpaper.const import (
    DIALOG_BUTTON_SPACING,
    DIALOG_CONTENT_MARGIN,
    DIALOG_ROW_SPACING,
    MESSAGE_MAX_CONTENT_HEIGHT,
    MESSAGE_MAX_CONTENT_HEIGHT_FRACTION,
    MESSAGE_MIN_COLUMN_WIDTH,
)
from scantpaper.i18n import _
from scantpaper.pagerange import PageRange

if TYPE_CHECKING:
    from collections.abc import Callable

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GObject,
    Gtk,
    Pango,
)


def pad_content_area(content: Gtk.Box) -> None:
    """Inset a dialog's content from the window edge and space its blocks.

    Used by ``Dialog`` and by the few dialogs built on a bare ``Gtk.Dialog``.
    GTK3 took the inset from the theme; GTK4 does not, and a Gtk.Box spaces
    its children by 0, so both are set here.
    """
    content.set_spacing(DIALOG_ROW_SPACING)
    content.set_margin_top(DIALOG_CONTENT_MARGIN)
    content.set_margin_bottom(DIALOG_CONTENT_MARGIN)
    content.set_margin_start(DIALOG_CONTENT_MARGIN)
    content.set_margin_end(DIALOG_CONTENT_MARGIN)


def pad_action_area(dialog: Gtk.Dialog | Dialog) -> None:
    """Inset and space a dialog's action buttons.

    GTK3 took the action area's inset and the gap between its buttons from
    the theme. GTK4's action area is a plain GtkBox with spacing 0, so restore
    both here. The action area is the first child of the box that follows the
    content area.

    A joined, homogeneous action area - the bar a message dialog presents -
    keeps its presentation. An empty action area is left alone so a dialog
    without action buttons does not gain blank space.

    The action area is found from the window's first child rather than
    ``Gtk.Dialog.get_content_area``, which is deprecated.
    """
    outer = dialog.get_first_child()
    if outer is None:
        return
    content = outer.get_first_child()
    if content is None:
        return
    action_box = content.get_next_sibling()
    if action_box is None:
        return

    action_area = action_box.get_first_child()
    if action_area is None:
        return

    action_area = cast("Gtk.Box", action_area)
    if action_area.get_homogeneous():
        return

    if action_area.get_first_child() is None:
        return

    action_area.set_spacing(DIALOG_BUTTON_SPACING)
    action_area.set_margin_top(DIALOG_CONTENT_MARGIN)
    action_area.set_margin_bottom(DIALOG_CONTENT_MARGIN)
    action_area.set_margin_start(DIALOG_CONTENT_MARGIN)
    action_area.set_margin_end(DIALOG_CONTENT_MARGIN)


class Dialog(Gtk.Window):
    """A Gtk.Window with a content area and an action area."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "response": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    hide_on_delete = GObject.Property(
        type=bool,
        default=False,
        nick="Hide on delete",
        blurb="Whether to destroy or hide the dialog when it is dismissed",
    )
    page_range = GObject.Property(
        type=str, default="selected", nick="page-range", blurb="Either selected or all"
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Build the content area and the action area."""
        super().__init__(*args, **kwargs)
        self._content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._action_area = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self._action_area.set_halign(Gtk.Align.END)
        self._action_box.append(self._action_area)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.append(self._content)
        outer.append(self._action_box)
        self.set_child(outer)
        self._buttons: dict[int, Gtk.Button] = {}
        pad_content_area(self._content)

        self.connect("close-request", self._on_close_request)
        self._key_controller = Gtk.EventControllerKey()
        self._key_controller.connect("key-pressed", self._on_key_pressed)
        self.add_controller(self._key_controller)

    def get_content_area(self) -> Gtk.Box:
        """Return the box that holds the dialog's content."""
        return self._content

    def add_button(self, text: str, response_id: int) -> Gtk.Button:
        """Add an action button that emits *response_id* when clicked."""
        button = Gtk.Button(label=text)
        button.set_use_underline(True)
        button.set_receives_default(True)
        button.connect("clicked", lambda _button: self.response(response_id))
        self._action_area.append(button)
        self._buttons[response_id] = button
        return button

    def add_buttons(self, *args: object) -> None:
        """Add buttons from alternating label and response-id arguments."""
        for i in range(0, len(args), 2):
            self.add_button(cast("str", args[i]), cast("int", args[i + 1]))

    def set_default_response(self, response_id: int) -> None:
        """Activate the button for *response_id* when Enter is pressed."""
        button = self._buttons.get(response_id)
        if button is not None:
            self.set_default_widget(button)

    def get_widget_for_response(self, response_id: int) -> Gtk.Widget | None:
        """Return the button added for *response_id*, if any."""
        return self._buttons.get(response_id)

    def response(self, response_id: int) -> None:
        """Emit the ``response`` signal for *response_id*."""
        self.emit("response", response_id)

    def show(self) -> None:
        """Show the dialog without the deprecated ``Gtk.Widget.show``."""
        self.set_visible(True)

    def hide(self) -> None:
        """Hide the dialog without the deprecated ``Gtk.Widget.hide``."""
        self.set_visible(False)

    def _on_close_request(self, _widget: Gtk.Widget) -> bool:
        """Handle the close-request signal (replaces the GTK3 delete-event)."""
        if self.hide_on_delete:
            self.hide()
            return True  # prevent the dialog from being destroyed

        self.destroy()
        return False

    def _on_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        """Handle a key press via the GTK4 event controller."""
        if keyval == Gdk.KEY_Escape:
            if self.hide_on_delete:
                self.hide()
            else:
                self.destroy()
            return True
        return False

    def add_page_range(self) -> None:
        """Add a frame and radio buttons to content area."""
        frame = Gtk.Frame(label=_("Page Range"))
        self.get_content_area().append(frame)
        prng = PageRange()
        prng.set_active(self.page_range)

        def page_range_changed_callback(_widget: Gtk.Widget, data: str) -> None:
            self.page_range = data

        prng.connect("changed", page_range_changed_callback)
        frame.set_child(prng)

    def add_actions(
        self, button_list: list[tuple[str, Callable[[], object]]]
    ) -> list[Gtk.Button]:
        """Add buttons and link up their actions."""
        responses = [Gtk.ResponseType.OK, Gtk.ResponseType.CANCEL]
        buttons, callbacks = [], {}
        for button in button_list:
            text, callback = button
            if not responses:
                break
            response = responses.pop(0)
            callbacks[response] = callback
            buttons.append(self.add_button(text, response))

        self.set_default_response(Gtk.ResponseType.OK)
        pad_action_area(self)

        def on_response(_widget: Gtk.Widget, response: int) -> None:
            if response in callbacks:
                callbacks[response]()

        self.connect("response", on_response)
        return buttons


COL_MESSAGE = 3
COL_CHECKBUTTON = 4
MIN_ROWS_FOR_CHECKBOX = 2
TYPES = {
    "error": _("Error"),
    "warning": _("Warning"),
    "info": _("Info"),
}


def message_dialog_max_content_height(parent: object | None) -> int:
    """Return the permitted message-list height for the parent's monitor."""
    display = None
    surface = None
    if isinstance(parent, Gtk.Widget):
        display = parent.get_display()
        surface = parent.get_surface()
    if display is None:
        display = Gdk.Display.get_default()

    monitor = None
    if display is not None:
        if surface is not None:
            monitor = display.get_monitor_at_surface(surface)
        if monitor is None:
            monitors = display.get_monitors()
            if monitors.get_n_items() > 0:
                monitor = cast("Gdk.Monitor", monitors.get_item(0))

    if monitor is None:
        return MESSAGE_MAX_CONTENT_HEIGHT
    monitor_height = monitor.get_geometry().height
    if monitor_height <= 0:
        return MESSAGE_MAX_CONTENT_HEIGHT
    return int(monitor_height * MESSAGE_MAX_CONTENT_HEIGHT_FRACTION)


class MultipleMessage(Dialog):
    """Subclass of Dialog to display messages and let the user respond or ignore."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise MultipleMessage."""
        super().__init__(*args, **kwargs)

        # to ensure dialog can't grow too big if we have too many messages,
        # let the list use the height the dialog makes available, and fit its
        # natural height to the messages until the caller's monitor cap
        self.scrolled_window = Gtk.ScrolledWindow()
        self.scrolled_window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled_window.set_propagate_natural_height(True)
        self.scrolled_window.set_vexpand(True)
        self.get_content_area().append(self.scrolled_window)
        self.grid = Gtk.Grid()
        self.grid.set_column_spacing(DIALOG_ROW_SPACING)
        self.grid.set_row_spacing(DIALOG_ROW_SPACING)
        # keep rows at their natural height; the viewport supplies the surplus
        self.grid.set_valign(Gtk.Align.START)
        self.grid_rows = 0
        self.stored_responses = {}
        self.grid.attach(Gtk.Label(label=_("Page")), 0, self.grid_rows, 1, 1)
        self.grid.attach(Gtk.Label(label=_("Process")), 1, self.grid_rows, 1, 1)
        self.grid.attach(Gtk.Label(label=_("Message type")), 2, self.grid_rows, 1, 1)
        self.grid.attach(
            Gtk.Label(label=_("Message")), COL_MESSAGE, self.grid_rows, 1, 1
        )
        self.grid.attach(
            Gtk.Label(label=_("Hide")), COL_CHECKBUTTON, self.grid_rows, 1, 1
        )
        self.grid_rows += 1
        self.scrolled_window.set_child(self.grid)

        # the global control stays outside the scrolling list so that many
        # messages cannot scroll it out of view
        self.global_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.cbl = Gtk.Label(label=_("Don't show this message again"))
        self.cbl.set_halign(Gtk.Align.END)
        self.cbl.set_hexpand(True)
        self.global_row.append(self.cbl)
        self.cbn = Gtk.CheckButton()
        self.cbn.set_halign(Gtk.Align.CENTER)
        self.global_row.append(self.cbn)
        self.get_content_area().append(self.global_row)
        self.cbn.connect("toggled", self.on_toggled)
        self.add_actions([(_("_Close"), close_callback)])

    def fit_to_parent(self, parent: object | None) -> None:
        """Cap the message-list height to the parent display's monitor area."""
        self.scrolled_window.set_max_content_height(
            message_dialog_max_content_height(parent)
        )

    @override
    def _on_close_request(self, _widget: Gtk.Widget) -> bool:
        """Close via a response so a waiting run_dialog() loop returns."""
        self.response(Gtk.ResponseType.CLOSE)
        self.set_visible(False)
        return True

    @override
    def _on_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        """Close on Escape via a response so a waiting loop returns."""
        if keyval == Gdk.KEY_Escape:
            self.response(Gtk.ResponseType.CLOSE)
            self.set_visible(False)
            return True
        return False

    def on_toggled(self, _data: object | None = None) -> None:
        """Handle a checkbutton toggle."""
        state = self.cbn.get_active()
        for cbn in self._list_checkbuttons():
            cbn.set_active(state)

    def add_row(self, row: dict[str, object]) -> None:
        """Add a row with a new message."""
        self.grid.insert_row(self.grid_rows)
        if "page" in row:
            page = row["page"]
            page_text = "" if page is None else str(page)
            self.grid.attach(Gtk.Label(label=page_text), 0, self.grid_rows, 1, 1)
        if "process" in row:
            self.grid.attach(Gtk.Label(label=row["process"]), 1, self.grid_rows, 1, 1)
        self.grid.attach(
            Gtk.Label(label=TYPES[cast("str", row["message_type"])]),
            2,
            self.grid_rows,
            1,
            1,
        )
        # strip newlines from the end of the string, but not the end of the line
        row["text"] = re.sub(
            r"\s+\Z",
            r"",
            str(row["text"]),
            count=1,
            flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        view = Gtk.Label(label=row["text"])
        view.set_selectable(True)
        view.set_wrap(True)
        view.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        view.set_xalign(0.0)
        view.set_hexpand(True)
        view.set_size_request(MESSAGE_MIN_COLUMN_WIDTH, -1)
        self.grid.attach(view, COL_MESSAGE, self.grid_rows, 1, 1)
        self.grid_rows += 1
        if row.get("store_response"):
            button = Gtk.CheckButton()
            button.connect("toggled", self._checkbutton_consistency)
            button.set_halign(Gtk.Align.CENTER)
            self.grid.attach(button, COL_CHECKBUTTON, self.grid_rows - 1, 1, 1)
            if "stored_responses" in row:
                self.stored_responses[self.grid_rows - 1] = row["stored_responses"]

            self._checkbutton_consistency()

        if self.grid_rows > MIN_ROWS_FOR_CHECKBOX:
            self.cbl.set_label(_("Don't show these messages again"))

    def _checkbutton_consistency(self, _widget: Gtk.Widget | None = None) -> None:
        state = None
        for cbn in self._list_checkbuttons():
            if state is None:
                state = cbn.get_active()

            elif state != cbn.get_active():
                state = None
                break

        if state is not None:
            self.cbn.set_inconsistent(False)
            self.cbn.set_active(state)

        else:
            self.cbn.set_inconsistent(True)

    def add_message(self, row: dict[str, object]) -> None:
        """Possibly split messages or explain them."""
        if row["text"] is None:
            row["text"] = ""
        text = munge_message(cast("str", row["text"]))
        if isinstance(text, list):
            for line in text:
                row["text"] = filter_message(line)
                if "responses" not in row or not response_stored(
                    row["text"],
                    cast("dict[str, dict[str, object]]", row["responses"]),
                ):
                    self.add_row(row)
        elif "responses" not in row or not response_stored(
            filter_message(cast("str", row["text"])),
            cast("dict[str, dict[str, object]]", row["responses"]),
        ):
            self.add_row(row)

    def store_responses(
        self, response: str | int | None, responses: dict[str, dict[str, object]]
    ) -> None:
        """Store response in responses."""
        for raw_text in self.list_messages_to_ignore(response):
            text = filter_message(raw_text)
            responses[text] = {}
            responses[text]["response"] = response

    def _list_checkbuttons(self) -> list[Gtk.CheckButton]:
        cbs = []
        for row in range(1, self.grid_rows - 1 + 1):
            cbn = self.grid.get_child_at(COL_CHECKBUTTON, row)
            if cbn is not None:
                cbs.append(cbn)

        return cbs

    def list_messages_to_ignore(self, response: str | int | None) -> list[str]:
        """Return messages that can be ignored."""
        messages = []
        for row in range(1, self.grid_rows):
            cbn = self.grid.get_child_at(COL_CHECKBUTTON, row)
            if (cbn is not None) and cbn.get_active():
                filt = True
                if self.stored_responses.get(row):
                    filt = False
                    for i in self.stored_responses[row]:
                        if i == response:
                            filt = True
                            break

                if filt:
                    label = cast("Gtk.Label", self.grid.get_child_at(COL_MESSAGE, row))
                    messages.append(label.get_text())

        return cast("list[str]", (messages))


def response_stored(text: str, responses: dict[str, dict[str, object]]) -> bool:
    """Return whether there is a response stored for the message."""
    return bool(responses) and text in responses and "response" in responses[text]


def munge_message(messages: str) -> str | list[str]:
    """Separate from filter_message to show addresses, error numbers, etc."""
    out = []
    regex = re.findall(
        r"""^(
            (?: # either
                \(gimp:\d+\):[^\n]+ # gimp message
            )|(?: #or
                \[\S+\s@\s\b0[xX][0-9a-fA-F]+\b\][^\n]+ # hexadecimal + message
            )
        )""",
        messages,
        re.MULTILINE | re.DOTALL | re.VERBOSE,
    )
    for message in regex:
        out.append(message)
        messages = messages.replace(message, "")

    messages = messages.strip()
    if out:
        if not re.search(r"^\s*$", messages, re.MULTILINE | re.DOTALL | re.VERBOSE):
            out.append(messages)
        return cast("str | list[str]", (out))

    if re.search(
        r"Exception[ ](?:400|445):[ ]memory[ ]allocation[ ]failed",
        messages,
        re.MULTILINE | re.DOTALL | re.VERBOSE,
    ):
        messages += (
            "\n\n"
            + _(
                "This error is normally due to ImageMagick exceeding its resource limits."
            )
            + " "
            + _(
                "These can be extended by editing its policy file, which on my "
                "system is found at /etc/ImageMagick-6/policy.xml"
            )
            + " "
            + _(
                "Please see the ImageMagick resource documentation for more "
                "information: %(url)s"
            )
            % {"url": "https://imagemagick.org/script/resources.php"}
        )

    return messages


def filter_message(message: str) -> str:
    """External tools sometimes throw warning messages including a number.

    E.g. hex address. As the number is very rarely the same, although the message
    itself is, filter out the number from the message.
    """
    message = message.rstrip()

    # temp files -> %%t
    message = re.sub(r"scantpaper-[0-9a-zA-Z_/]+\.\w+", "%%t", message)

    # hex -> %%x
    message = re.sub(r"\b0[xX][0-9a-fA-F]+\b", "%%x", message)

    # int -> %%d
    return re.sub(r"\b\d+\b", "%%d", message)


def close_callback() -> None:
    """Close callback."""

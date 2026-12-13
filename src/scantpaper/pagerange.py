"""pagerange widget."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

from scantpaper.const import DIALOG_ROW_SPACING
from scantpaper.i18n import _

if TYPE_CHECKING:
    from typing import ClassVar

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    GObject,
    Gtk,
)

# `active` is a plain attribute: nothing observes it with notify or
# bind_property. A Python-registered GType enum needs PyGObject 3.52, above
# the supported floor (jammy 3.42, noble 3.48, trixie 3.50), and would add
# nothing to an internal widget.


class PageRange(Gtk.Box):
    """pagerange widget."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }
    active = "selected"
    widget_list: ClassVar[list[PageRange]] = []  # list of all PageRange widgets

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise PageRange."""
        super().__init__(*args, **kwargs)

        buttons = {
            "selected": _("Selected"),
            "all": _("All"),
        }
        self.set_orientation(orientation=Gtk.Orientation.VERTICAL)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING)
        self.append(vbox)

        # GTK4 has no Gtk.RadioButton: grouped Gtk.CheckButtons behave like
        # radio buttons. The first button sets the group leader.
        group = None
        self.button = {}

        def on_toggled_event(button: Gtk.CheckButton, active: str) -> None:
            if button.get_active():
                self.set_active(active)

        for nick in sorted(buttons.keys()):
            widget = Gtk.CheckButton.new_with_label(buttons[nick])
            if group is not None:
                widget.set_group(group)
            self.button[nick] = widget
            widget.connect("toggled", on_toggled_event, nick)
            vbox.append(widget)
            if group is None:
                group = widget

            # initial state
            if self.active == nick:
                widget.set_active(True)

        self.widget_list.append(self)

    def get_active(self) -> str:
        """Return active button."""
        return self.active

    def set_active(self, active: str) -> None:
        """Set active button."""
        if self.active == active:
            return
        for widget in self.widget_list:
            widget.active = active
            for nick in self.button:
                if active == nick and not widget.button[nick].get_active():
                    widget.button[nick].set_active(True)
        self.emit("changed", active)

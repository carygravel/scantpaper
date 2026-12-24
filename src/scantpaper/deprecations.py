"""The test suite's deprecation allowlist and warning classifier."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import cast

_DEPRECATED = re.compile(r"^(?P<api>[A-Za-z_][\w.]*) is deprecated")


@dataclass(frozen=True)
class DeprecationEntry:
    """One deprecation the suite may report, with its resolution."""

    api: str
    replacement: str | None = None
    since: str | None = None
    changes: tuple[str, ...] = ()


def _floor(api: str, replacement: str, since: str) -> DeprecationEntry:
    return DeprecationEntry(api, replacement=replacement, since=since)


def _deferred(api: str, *changes: str) -> DeprecationEntry:
    return DeprecationEntry(api, changes=changes)


#: A replacement newer than the supported floor keeps the call until the
#: floor rises.
_FLOOR_ENTRIES = [
    _floor("Gtk.FileChooser.add_filter", "Gtk.FileDialog.add_filter", "GTK 4.10"),
    _floor(
        "Gtk.FileChooser.get_current_folder",
        "Gtk.FileDialog",
        "GTK 4.10",
    ),
    _floor("Gtk.FileChooser.get_file", "Gtk.FileDialog", "GTK 4.10"),
    _floor("Gtk.FileChooser.get_files", "Gtk.FileDialog", "GTK 4.10"),
    _floor(
        "Gtk.FileChooser.set_current_folder",
        "Gtk.FileDialog",
        "GTK 4.10",
    ),
    _floor("Gtk.FileChooser.set_current_name", "Gtk.FileDialog", "GTK 4.10"),
    _floor("Gtk.Calendar.select_day", "Gtk.Calendar.set_date", "GTK 4.20"),
    _floor(
        "Gtk.CssProvider.load_from_data",
        "Gtk.CssProvider.load_from_string",
        "GTK 4.12",
    ),
    _floor("Gdk.Texture.new_for_pixbuf", "libglycin", "external"),
    # A CSS-styled rubberband needs the computed background and border
    # colours. Gtk.Widget.get_color arrives in GTK 4.10, and the pixbuf
    # source needs libglycin, so these stay floor-pinned.
    _floor("Gtk.Widget.get_style_context", "Gtk.Widget.get_color", "GTK 4.10"),
    # Temporary draw-time classes must use saved style-context state: the
    # GTK 4.10 widget-class API mutates the widget style during snapshot and
    # can free the style GTK is still rendering.
    _floor(
        "Gtk.StyleContext.save",
        "Gtk.Widget-owned CSS state",
        "GTK 4.10",
    ),
    _floor(
        "Gtk.StyleContext.add_class",
        "Gtk.Widget.add_css_class",
        "GTK 4.10",
    ),
    _floor(
        "Gtk.StyleContext.restore",
        "Gtk.Widget-owned CSS state",
        "GTK 4.10",
    ),
    _floor(
        "Gtk.render_background",
        "Gtk.Snapshot + Gtk.Widget.get_color",
        "GTK 4.10",
    ),
    _floor(
        "Gtk.render_frame",
        "Gtk.Snapshot + Gtk.Widget.get_color",
        "GTK 4.10",
    ),
    _floor("Gdk.cairo_set_source_pixbuf", "libglycin", "external"),
]

ALLOWED_DEPRECATIONS: dict[str, DeprecationEntry] = {
    entry.api: entry
    for entry in [
        *_FLOOR_ENTRIES,
    ]
}


def deprecated_symbol(message: str) -> str | None:
    """Return the API named by a deprecation message, or ``None``."""
    match = _DEPRECATED.match(message)
    return cast("str", match.group("api")) if match else None


def is_allowed(symbol: str) -> bool:
    """Return whether the suite may report ``symbol``."""
    return symbol in ALLOWED_DEPRECATIONS

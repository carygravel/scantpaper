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

_TREE_SYMBOLS = [
    "Gtk.CellLayout.get_cells",
    "Gtk.TreeCellDataFunc",
    "Gtk.TreeIter.copy",
    "Gtk.TreeModel.get_column_type",
    "Gtk.TreeModel.get_iter",
    "Gtk.TreeModel.get_iter_first",
    "Gtk.TreeModel.get_n_columns",
    "Gtk.TreeModel.get_path",
    "Gtk.TreeModel.get_value",
    "Gtk.TreeModel.iter_n_children",
    "Gtk.TreeModel.iter_next",
    "Gtk.TreeModel.iter_nth_child",
    "Gtk.TreePath.get_indices",
    "Gtk.TreePath.new_from_indices",
    "Gtk.TreePath.new_from_string",
    "Gtk.TreePath.to_string",
    "Gtk.TreeSelection.get_mode",
    "Gtk.TreeSelection.get_selected_rows",
    "Gtk.TreeSelection.select_iter",
    "Gtk.TreeSelection.set_mode",
    "Gtk.TreeSelection.unselect_all",
    "Gtk.TreeSelection.unselect_iter",
    "Gtk.TreeView.append_column",
    "Gtk.TreeView.get_column",
    "Gtk.TreeView.get_columns",
    "Gtk.TreeView.get_dest_row_at_pos",
    "Gtk.TreeView.get_drag_dest_row",
    "Gtk.TreeView.get_enable_search",
    "Gtk.TreeView.get_model",
    "Gtk.TreeView.get_selection",
    "Gtk.TreeView.insert_column_with_data_func",
    "Gtk.TreeView.set_enable_search",
    "Gtk.TreeView.set_headers_visible",
    "Gtk.TreeView.set_model",
    "Gtk.TreeViewColumn.add_attribute",
    "Gtk.TreeViewColumn.get_expand",
    "Gtk.TreeViewColumn.get_title",
    "Gtk.TreeViewColumn.pack_start",
    "Gtk.TreeViewColumn.set_expand",
    "Gtk.TreeViewColumn.set_resizable",
    "Gtk.TreeViewColumn.set_sort_column_id",
]

# A ListStore and TreeModel iteration remain in the tree/list wrapper.
_LIST_STORE_SYMBOLS = [
    "Gtk.ListStore.clear",
    "Gtk.ListStore.insert_with_values",
    "Gtk.ListStore.remove",
    "Gtk.ListStore.set_column_types",
    "Gtk.ListStore.set_value",
]

_FOREACH_SYMBOLS = [
    "Gtk.TreeModel.foreach",
    "Gtk.TreeModelForeachFunc",
]

ALLOWED_DEPRECATIONS: dict[str, DeprecationEntry] = {
    entry.api: entry
    for entry in [
        *_FLOOR_ENTRIES,
        *(_deferred(api, "tree-view-to-list-view") for api in _TREE_SYMBOLS),
        *(_deferred(api, "tree-view-to-list-view") for api in _LIST_STORE_SYMBOLS),
        *(_deferred(api, "tree-view-to-list-view") for api in _FOREACH_SYMBOLS),
    ]
}


def deprecated_symbol(message: str) -> str | None:
    """Return the API named by a deprecation message, or ``None``."""
    match = _DEPRECATED.match(message)
    return cast("str", match.group("api")) if match else None


def is_allowed(symbol: str) -> bool:
    """Return whether the suite may report ``symbol``."""
    return symbol in ALLOWED_DEPRECATIONS

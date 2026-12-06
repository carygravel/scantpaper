"""A list of paper sizes."""

from __future__ import annotations

import re
from typing import cast

import gi

from scantpaper.i18n import _
from scantpaper.simplelist import SimpleList, _Row

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402


class PaperList(SimpleList):
    """A list of paper sizes."""

    def __init__(self, formats: dict[str, dict[str, float]]) -> None:
        """Initialise PaperList."""
        columns = {
            _("Name"): "text",
            _("Width"): "mm",
            _("Height"): "mm",
            _("Left"): "mm",
            _("Top"): "mm",
            _("Units"): "text",
        }
        super().__init__(**columns)
        for name in formats:
            self.data.append(
                [
                    name,
                    formats[name]["x"],
                    formats[name]["y"],
                    formats[name]["l"],
                    formats[name]["t"],
                    "mm",
                ]
            )

        # Set everything to be editable except the units
        columns = self.get_columns()
        for col in range(len(columns) - 1):
            self.set_column_editable(col, editable=True)

        name_column = self.get_column(0)
        if name_column is not None:
            name_column.set_sorter(Gtk.CustomSorter.new(self._compare_names))

    @staticmethod
    def _compare_names(a: object, b: object, *_args: object) -> int:
        """Compare two paper rows by name for the column sorter."""
        left = cast("str", cast("_Row", a).get(0))
        right = cast("str", cast("_Row", b).get(0))
        return (left > right) - (left < right)

    def do_add_clicked(self, _widget: Gtk.Button) -> None:
        """Add button callback."""
        rows = self.get_selected_indices()
        if not rows and len(self.data) > 0:
            rows = [0]
        name = self.data[rows[0]][0]
        version = 2
        i = 0
        while i < len(self.data):
            if self.data[i][0] == f"{name} ({version})":
                version += 1
                i = 0
            else:
                i += 1

        line = [f"{name} ({version})"]
        columns = self.get_columns()
        line.extend(self.data[rows[0]][i] for i in range(1, len(columns)))

        self.data.insert(rows[0] + 1, line)

    def do_remove_clicked(self) -> None:
        """Remove button callback."""
        rows = self.get_selected_indices()
        if len(rows) == len(self.data):
            raise IndexError(_("Cannot delete all paper sizes"))

        while rows:
            del self.data[rows.pop(0)]

    def do_paper_sizes_row_changed(
        self, _model: object, position: int, _removed: int, _added: int
    ) -> None:
        """Check that no two names are the same."""
        path = position
        for index, row in enumerate(self.data):
            if index != path and self.data[path][0] == row[0]:
                name = cast("str", row[0])
                version = 2
                regex = re.search(
                    r"""
                    (.*) # name
                    [ ][(] # space, opening bracket
                    (\d+) # version
                    [)] # closing bracket
                """,
                    name,
                    re.MULTILINE | re.DOTALL | re.VERBOSE,
                )
                if regex:
                    name = regex.group(1)
                    version = int(regex.group(2)) + 1

                self.data[path][0] = f"{name} ({version})"
                return

    def do_remove_paper(self, _widget: Gtk.Button, window: Gtk.Window) -> None:
        """Remove paper button callback."""
        if self.data:
            self.do_remove_clicked()
        else:
            app = window.get_application()
            appwindow = app.get_windows()
            appwindow.show_message_dialog(
                parent=window,
                type="error",
                buttons="close",
                text=_("Cannot delete all paper sizes"),
            )

"""End-to-end test for clearing metadata when the last page is deleted."""

from __future__ import annotations

import datetime as dt
from datetime import date, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import gi
import pikepdf
import pytest

from scantpaper.dialog.save import Save
from scantpaper.edit_menu_mixins import EditMenuMixins
from scantpaper.file_menu_mixins import FileMenuMixins
from scantpaper.window_contract import WindowContract

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Generator

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo

pytestmark = pytest.mark.integration


class WorkflowWindow(Gtk.Window, FileMenuMixins, EditMenuMixins, WindowContract):
    """Window whose page list and dialogs stand in for a real session."""


@pytest.fixture
def window() -> Generator[WorkflowWindow, None, None]:
    """Return a window composed of the file and edit mixins."""
    result = WorkflowWindow()
    result.settings = cast(
        "dict[str, object]",
        {
            "clear-metadata-on-new-document": True,
            "title": "Old title",
            "author": "Old author",
            "subject": "Old subject",
            "keywords": "old, keywords",
            "datetime offset": timedelta(days=2),
            "title-suggestions": ["Old title", "Another title"],
            "author-suggestions": ["Old author"],
            "subject-suggestions": ["Old subject"],
            "keywords-suggestions": ["old, keywords"],
        },
    )
    result.slist = MagicMock()
    result.slist.data = [1]
    result.clipboard = SimpleNamespace(data=None)
    result._windowi = Save(
        meta_title="Old title",
        meta_author="Old author",
        meta_subject="Old subject",
        meta_keywords="old, keywords",
        meta_title_suggestions=["Old title", "Another title"],
        meta_author_suggestions=["Old author"],
        meta_subject_suggestions=["Old subject"],
        meta_keywords_suggestions=["old, keywords"],
        meta_datetime=date(2017, 1, 1),
        select_datetime=True,
    )
    result._windowe = None
    result._update_uimanager = MagicMock()
    yield result
    result.destroy()
    result._windowi.destroy()


def test_delete_last_page_resets_next_dialog_and_keeps_saved_metadata(
    window: WorkflowWindow, tmp_path: pathlib.Path
) -> None:
    """The next dialog starts empty while history and saved files survive."""
    saved_pdf = tmp_path / "saved.pdf"
    with pikepdf.Pdf.new() as pdf:
        pdf.docinfo["/Title"] = "Old title"
        pdf.save(saved_pdf)

    window.slist.delete_selection_extra = MagicMock()
    window.delete_selection(None, None)
    callback = window.slist.delete_selection_extra.call_args.kwargs["finished_callback"]
    window.slist.data = []
    callback()

    for name in ("title", "author", "subject", "keywords"):
        assert window.settings[name] is None
    assert window.settings["datetime offset"] == timedelta(0)
    assert window.settings["title-suggestions"] == [
        "Old title",
        "Another title",
    ]

    dialog = window._windowi
    assert dialog.meta_title == ""
    assert dialog.meta_author == ""
    assert dialog.meta_subject == ""
    assert dialog.meta_keywords == ""
    assert dialog.meta_title_suggestions == ["Old title", "Another title"]
    assert dialog.meta_now_widget.get_active() is True
    assert dialog.select_datetime is False
    assert dialog.meta_datetime.date() == dt.datetime.now(_LOCAL_TZ).date()

    with pikepdf.open(saved_pdf) as pdf:
        assert str(pdf.docinfo["/Title"]) == "Old title"

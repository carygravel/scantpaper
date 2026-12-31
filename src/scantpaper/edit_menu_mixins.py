"""provide methods called from edit menu."""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import TYPE_CHECKING, cast

import gi

from scantpaper.const import _LOCAL_TZ, DIALOG_ROW_SPACING, MAX_DPI
from scantpaper.dialog import Dialog
from scantpaper.dialog.preferences import PreferencesDialog
from scantpaper.helpers import configure_fractional_spinbutton
from scantpaper.i18n import _, d_sane
from scantpaper.window_contract import WindowContract
from scantpaper.window_state import clear_metadata_if_empty

if TYPE_CHECKING:
    from gi.repository import Gio, GLib

    from scantpaper.basethread import Response
    from scantpaper.dialog.sane import SaneScanDialog
    from scantpaper.dropdown import DropDown
    from scantpaper.window_state import MetadataDialogLike

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

logger = logging.getLogger(__name__)


def _select_displayed_udt(
    combobox_array: list[DropDown | None], stored: object
) -> None:
    """Make the displayed user-defined tool the active row in each selector."""
    for combobox in combobox_array:
        if combobox is None:
            continue
        combobox.set_active(0)
    if stored is not None:
        for combobox in combobox_array:
            if combobox is not None:
                combobox.set_active_by_text(stored)


class EditMenuMixins(WindowContract):
    """provide methods called from edit menu."""

    def undo(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Restore previous snapshot."""
        logger.info("Undoing")
        self._actions["undo"].set_enabled(enabled=False)
        self.slist.undo(
            finished_callback=self._update_uimanager,
            error_callback=self._error_callback,
        )

    def unundo(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Restore next snapshot."""
        logger.info("Redoing")
        self._actions["redo"].set_enabled(enabled=False)
        self.slist.unundo(
            finished_callback=self._update_uimanager,
            error_callback=self._error_callback,
        )

    def properties(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display and manage the properties dialog for setting X and Y resolution."""
        if self._windowp is not None:
            self._windowp.present()
            return

        self._windowp = Dialog(
            transient_for=self,
            title=_("Properties"),
            hide_on_delete=True,
        )
        vbox = self._windowp.get_content_area()
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        hbox.set_vexpand(True)
        label = Gtk.Label(label=d_sane("X Resolution"))
        hbox.append(label)
        xspinbutton = Gtk.SpinButton.new_with_range(0, MAX_DPI, 1)
        hbox.append(xspinbutton)
        xspinbutton.set_hexpand(True)
        label = Gtk.Label(label=_("dpi"))
        hbox.append(label)
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        hbox.set_vexpand(True)
        label = Gtk.Label(label=d_sane("Y Resolution"))
        hbox.append(label)
        yspinbutton = Gtk.SpinButton.new_with_range(0, MAX_DPI, 1)
        hbox.append(yspinbutton)
        yspinbutton.set_hexpand(True)
        label = Gtk.Label(label=_("dpi"))
        hbox.append(label)
        xresolution, yresolution = self.slist.get_selected_properties()
        xspinbutton.set_value(xresolution)
        yspinbutton.set_value(yresolution)
        configure_fractional_spinbutton(xspinbutton)
        configure_fractional_spinbutton(yspinbutton)

        def selection_changed_callback(_selection: Gtk.TreeSelection) -> None:
            xresolution, yresolution = self.slist.get_selected_properties()
            xspinbutton.set_value(xresolution)
            yspinbutton.set_value(yresolution)

        self.slist.get_selection().connect("changed", selection_changed_callback)

        def properties_apply_callback() -> None:
            self._windowp.set_visible(False)
            xresolution = xspinbutton.get_value()
            yresolution = yspinbutton.get_value()
            # All selected pages change in one undo step.
            self.slist.begin_undo_batch()
            try:
                self.slist.get_model().handler_block(self.slist.row_changed_signal)
                for i in self.slist.get_selected_indices():
                    logger.debug(
                        "setting resolution %s,%s for page %s",
                        xresolution,
                        yresolution,
                        self.slist.data[i][0],
                    )
                    self.slist.thread.send(
                        "set_resolution",
                        self.slist.data[i][2],
                        xresolution,
                        yresolution,
                    )
            finally:
                self.slist.get_model().handler_unblock(self.slist.row_changed_signal)
                self.slist.end_undo_batch()

        self._windowp.add_actions(
            [(_("_OK"), properties_apply_callback), (_("_Cancel"), self._windowp.hide)]
        )
        self._windowp.present()

    def _clear_metadata_if_no_pages(self, *, had_pages: bool) -> None:
        """Clear metadata after a page-removal action emptied the document."""
        if had_pages:
            clear_metadata_if_empty(
                self.settings,
                cast(
                    "tuple[MetadataDialogLike | None, ...]",
                    (self._windowi, self._windowe),
                ),
                has_pages=bool(self.slist.data),
            )

    def cut_selection(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Cut the selection."""
        had_pages = bool(self.slist.data)
        self.clipboard.data = self.slist.cut_selection(
            finished_callback=lambda: self._clear_metadata_if_no_pages(
                had_pages=had_pages
            )
        )
        self._update_uimanager()

    def copy_selection(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Copy the selection."""
        self.clipboard.data = self.slist.copy_selection()
        self._update_uimanager()

    def paste_selection(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Paste the selection."""
        if self.clipboard.data is None:
            return
        pages = self.slist.get_selected_indices()
        if pages:
            self.slist.paste_selection(
                data=self.clipboard.data,
                dest=pages[-1],
                how="after",
                select_new_pages=True,
            )
        else:
            self.slist.paste_selection(data=self.clipboard.data, select_new_pages=True)
        self._update_uimanager()

    def delete_selection(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Delete the selected scans."""
        had_pages = bool(self.slist.data)
        self.slist.delete_selection_extra(
            finished_callback=lambda: self._clear_metadata_if_no_pages(
                had_pages=had_pages
            )
        )
        self._update_uimanager()

    def select_all(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Select all scans."""
        self.slist.get_selection().select_all()

    def select_odd_even(self, odd: int) -> None:
        """Select all odd(0) or even(1) scans."""
        selection = []
        for i, row in enumerate(self.slist.data):
            if row[0] % 2 ^ odd:
                selection.append(i)

        self.slist.get_selection().unselect_all()
        self.slist.select(selection)

    def select_invert(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Invert selection."""
        selection = self.slist.get_selected_indices()
        inverted = [i for i in range(len(self.slist.data)) if i not in selection]
        self.slist.get_selection().unselect_all()
        self.slist.select(inverted)

    def select_modified_since_ocr(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Select pages that have been modified since the last OCR process."""
        selection = []
        for i, row in enumerate(self.slist.data):
            page = row[2]
            dirty_time = (
                page.dirty_time
                if hasattr(page, "dirty_time")
                else dt.datetime(1970, 1, 1, tzinfo=_LOCAL_TZ)
            )
            ocr_time = (
                page.ocr_time
                if hasattr(page, "ocr_time")
                else dt.datetime(1970, 1, 1, tzinfo=_LOCAL_TZ)
            )
            ocr_flag = page.ocr_flag if hasattr(page, "ocr_flag") else False
            if ocr_flag and (ocr_time <= dirty_time):
                selection.append(i)

        self.slist.get_selection().unselect_all()
        self.slist.select(selection)

    def select_no_ocr(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Select pages with no ocr output."""
        selection = []
        for i, row in enumerate(self.slist.data):
            if not hasattr(row[2], "text_layer") or row[2].text_layer is None:
                selection.append(i)

        self.slist.get_selection().unselect_all()
        self.slist.select(selection)

    def clear_ocr(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Clear the OCR output from selected pages."""
        # Clear the existing canvas
        self.t_canvas.clear_text()
        selection = self.slist.get_selected_indices()
        if not selection:
            return
        # All selected pages change in one undo step.
        self.slist.begin_undo_batch()
        try:
            for i in selection:
                self.slist.thread.send("set_text", self.slist.data[i][2], "[]")
        finally:
            self.slist.end_undo_batch()

    def select_blank(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Analyse and select blank pages."""
        self.analyse(select_blank=True, select_dark=False)

    def _select_odd(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Select odd-numbered pages."""
        self.select_odd_even(0)

    def _select_even(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Select even-numbered pages."""
        self.select_odd_even(1)

    def select_blank_pages(self) -> None:
        """Select blank pages."""
        for page in self.slist.data:
            # compare Std Dev to threshold
            # std_dev is a list -- 1 value per channel
            if (
                sum(page[2].std_dev) / len(page[2].std_dev)
                <= self.settings["Blank threshold"]
            ):
                self.slist.select(page)
                logger.info("Selecting blank page")
            else:
                self.slist.unselect(page)
                logger.info("Unselecting non-blank page")

            logger.info(
                "StdDev: %s threshold: %s",
                page[2].std_dev,
                self.settings["Blank threshold"],
            )

    def select_dark(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Analyse and select dark pages."""
        self.analyse(select_blank=False, select_dark=True)

    def select_dark_pages(self) -> None:
        """Select dark pages."""
        for page in self.slist.data:
            # compare Mean to threshold
            # mean is a list -- 1 value per channel
            if (
                sum(page[2].mean) / len(page[2].std_dev)
                <= self.settings["Dark threshold"]
            ):
                self.slist.select(page)
                logger.info("Selecting dark page")
            else:
                self.slist.unselect(page)
                logger.info("Unselecting non-dark page")

            logger.info(
                "mean: %s threshold: %s",
                page[2].mean,
                self.settings["Dark threshold"],
            )

    def analyse(self, *, select_blank: bool, select_dark: bool) -> None:
        """Analyse selected images."""
        pages_to_analyse = []
        for row in self.slist.data:
            page = row[2]
            dirty_time = (
                page.dirty_time
                if hasattr(page, "dirty_time")
                else dt.datetime(1970, 1, 1, tzinfo=_LOCAL_TZ)
            )
            analyse_time = (
                page.analyse_time
                if hasattr(page, "analyse_time")
                else dt.datetime(1970, 1, 1, tzinfo=_LOCAL_TZ)
            )
            if analyse_time <= dirty_time:
                logger.info(
                    "Updating: %s analyse_time: %s dirty_time: %s",
                    row[0],
                    analyse_time,
                    dirty_time,
                )
                pages_to_analyse.append(page.uuid)

        if len(pages_to_analyse) > 0:

            def analyse_finished_callback(response: Response) -> None:
                self.post_process_progress.finish(response)
                if select_blank:
                    self.select_blank_pages()
                if select_dark:
                    self.select_dark_pages()

            self.slist.analyse(
                list_of_pages=pages_to_analyse,
                queued_callback=self.post_process_progress.queued,
                started_callback=self.post_process_progress.update,
                running_callback=self.post_process_progress.update,
                finished_callback=analyse_finished_callback,
                error_callback=self._error_callback,
            )

        else:
            if select_blank:
                self.select_blank_pages()
            if select_dark:
                self.select_dark_pages()

    def preferences(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Preferences dialog."""
        if self._windowr is not None:
            self._windowr.present()
            return

        self._windowr = PreferencesDialog(transient_for=self, settings=self.settings)
        self._windowr.connect("changed-preferences", self._changed_preferences)
        self._windowr.present()

    def _changed_preferences(
        self, _widget: Gtk.Widget, settings: dict[str, object]
    ) -> None:
        logger.debug("Preferences changed %s", settings)

        if settings["device blacklist"] != self.settings["device blacklist"]:
            try:
                re.search(str(settings["device blacklist"]), "dummy_device")
            except re.error:
                msg = _("Invalid regex. Try without special characters such as '*'")
                logger.warning(msg)
                self._show_message_dialog(
                    parent=self,
                    message_type="error",
                    buttons=Gtk.ButtonsType.CLOSE,
                    text=msg,
                    store_response=True,
                )
                settings["device blacklist"] = self.settings["device blacklist"]

        old_tmpdir = self.settings["TMPDIR"]
        self.settings = settings

        if self._windows:
            cast("SaneScanDialog", self._windows).cycle_sane_handle = self.settings[
                "cycle sane handle"
            ]
            cast("SaneScanDialog", self._windows).cancel_between_pages = self.settings[
                "cancel-between-pages"
            ]
            cast("SaneScanDialog", self._windows).allow_batch_flatbed = self.settings[
                "allow-batch-flatbed"
            ]
            cast("SaneScanDialog", self._windows).flatbed_scan_delay = self.settings[
                "delay-between-flatbed-scans"
            ]
            cast(
                "SaneScanDialog", self._windows
            ).ignore_duplex_capabilities = self.settings["ignore-duplex-capabilities"]

        if self._windowi:
            cast("SaneScanDialog", self._windowi).include_time = self.settings[
                "use_time"
            ]

        self._update_list_user_defined_tools(
            cast(
                "list[DropDown | None]",
                cast("object", [self._pref_udt_cmbx, self._scan_udt_cmbx]),
            )
        )

        if settings["TMPDIR"] != old_tmpdir:
            response = self._ask_question(
                parent=self,
                type="question",
                buttons=Gtk.ButtonsType.OK_CANCEL,
                text=_("Changes will only take effect after restarting scantpaper.")
                + " "
                + _("Restart scantpaper now?"),
            )
            if response == Gtk.ResponseType.OK:
                self._restart()

    def _clear_combobox(self, combobox: DropDown | None) -> None:
        if combobox is not None:
            while combobox.get_num_rows() > 0:
                combobox.remove(0)

    def _update_list_user_defined_tools(
        self, combobox_array: list[DropDown | None]
    ) -> None:
        for combobox in combobox_array:
            self._clear_combobox(combobox)

        tools = cast("list[str]", self.settings["user_defined_tools"])
        for tool in tools:
            for combobox in combobox_array:
                if combobox is not None:
                    combobox.append_text(tool)

        self._update_post_save_hooks()
        if tools:
            _select_displayed_udt(combobox_array, self.settings.get("current_udt"))
        else:
            self.settings["current_udt"] = None

        self._set_scan_udt_sensitivity()

    def _set_scan_udt_sensitivity(self) -> None:
        if self._scan_udt_hbox is not None and self._scan_udt_button is not None:
            if self.settings["user_defined_tools"]:
                self._scan_udt_hbox.set_sensitive(sensitive=True)
            else:
                self._scan_udt_hbox.set_sensitive(sensitive=False)
                self._scan_udt_button.set_active(False)

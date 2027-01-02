"""provide methods called from tools menu."""

from __future__ import annotations

import datetime as dt
import logging
import re
import unicodedata
from functools import partial
from typing import TYPE_CHECKING, cast

import gi

from scantpaper.const import (
    _90_DEGREES,
    _100_PERCENT,
    _180_DEGREES,
    _LOCAL_TZ,
    DIALOG_ROW_SPACING,
    PALETTE_MAX_COLOURS,
    PERCENT,
    SELECTOR_TOOL,
    SELECTORDRAGGER_TOOL,
    VERSION,
)
from scantpaper.dialog import Dialog
from scantpaper.dialog.crop import Crop
from scantpaper.dialog.save import Save as SaveDialog
from scantpaper.dropdown import DropDown
from scantpaper.file_menu_mixins import launch_default_for_file
from scantpaper.helpers import (
    collate_metadata,
    exec_command,
    expand_metadata_pattern,
)
from scantpaper.i18n import _
from scantpaper.postprocess_controls import OCRControls
from scantpaper.tesseract import osd_available
from scantpaper.window_contract import WindowContract

if TYPE_CHECKING:
    from collections.abc import Iterator

    from gi.repository import Gio

    from scantpaper.basethread import Response

gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GLib,
    GObject,
    Gtk,
)

logger = logging.getLogger(__name__)


def _translator_sort_key(name: str) -> str:
    """Return a case- and accent-insensitive alphabetical key."""
    ascii_name = (
        unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    )
    return ascii_name.casefold()


class ToolsMenuMixins(WindowContract):
    """provide methods called from tools menu."""

    def rotate_90(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Rotates the selected pages by 90 degrees."""
        self._rotate(
            -_90_DEGREES,
            self.slist.indices2pages(self.slist.get_selected_indices()),
        )

    def rotate_180(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Rotates the selected pages by 180 degrees."""
        self._rotate(
            _180_DEGREES,
            self.slist.indices2pages(self.slist.get_selected_indices()),
        )

    def rotate_270(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Rotates the selected pages by 270 degrees."""
        self._rotate(
            _90_DEGREES,
            self.slist.indices2pages(self.slist.get_selected_indices()),
        )

    def _rotate(self, angle: int, pagelist: Iterator[object]) -> None:
        """Rotate selected images."""
        self.slist.begin_undo_batch()
        try:
            for page in pagelist:
                self.slist.rotate(
                    angle=angle,
                    page=page,
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=self.post_process_progress.finish,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )
        finally:
            self.slist.end_undo_batch()

    def auto_rotate(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Detect and correct the orientation of the selected pages."""
        pages = list(self.slist.indices2pages(self.slist.get_selected_indices()))
        if not pages:
            return
        summary = {"rotated": 0, "unchanged": 0}

        def summary_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict):
                summary["rotated"] = int(cast("int", info.get("rotated", 0)))
                summary["unchanged"] = int(cast("int", info.get("unchanged", 0)))

        def finished_callback(response: Response) -> None:
            self.post_process_progress.finish(response)
            self._show_message_dialog(
                parent=self,
                message_type="info",
                buttons=Gtk.ButtonsType.CLOSE,
                process="auto_rotate",
                text=_("Auto-rotate: %(rotated)i rotated, %(unchanged)i left unchanged")
                % summary,
                page=None,
            )

        self.slist.begin_undo_batch()
        try:
            self.slist.auto_rotate(
                pages=pages,
                tessdata_dir=self.settings.get("tessdata directory", ""),
                queued_callback=self.post_process_progress.queued,
                started_callback=self.post_process_progress.update,
                running_callback=self.post_process_progress.update,
                finished_callback=finished_callback,
                error_callback=self._error_callback,
                display_callback=self._display_callback,
                summary_callback=summary_callback,
            )
        finally:
            self.slist.end_undo_batch()

    def threshold(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Display page selector and on apply threshold accordingly."""
        windowt = Dialog(
            transient_for=self,
            title=_("Threshold"),
        )

        # Frame for page range
        windowt.add_page_range()

        # SpinButton for threshold
        hboxt = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox = windowt.get_content_area()
        vbox.append(hboxt)
        label = Gtk.Label(label=_("Ink strength"))
        hboxt.append(label)
        labelp = Gtk.Label(label=PERCENT)
        spinbutton = Gtk.SpinButton.new_with_range(0, _100_PERCENT, 1)
        spinbutton.set_value(self.settings["threshold tool"])
        spinbutton.set_tooltip_text(
            _(
                "Pixels that differ from the paper colour by more than this "
                "percentage are rendered black. Higher values only keep "
                "stronger marks."
            )
        )
        hboxt.append(spinbutton)
        hboxt.append(labelp)

        def threshold_apply_callback() -> None:
            self.settings["threshold tool"] = spinbutton.get_value()
            self.settings["Page range"] = windowt.page_range
            pagelist = self.slist.get_page_index(
                self.settings["Page range"], self._error_callback
            )
            if pagelist is None or len(pagelist) == 0:
                return
            for i in pagelist:

                def threshold_finished_callback(response: Response) -> None:
                    self.post_process_progress.finish(response)

                self.slist.threshold(
                    threshold=self.settings["threshold tool"],
                    page=self.slist.data[i][2],
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=threshold_finished_callback,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )

        windowt.add_actions(
            [
                (_("_Apply"), threshold_apply_callback),
                (_("_Cancel"), windowt.destroy),
            ]
        )
        windowt.present()

    def reduce_colours(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display page selector and reduce the colours of the pages."""
        window = Dialog(
            transient_for=self,
            title=_("Reduce Colours"),
        )

        window.add_page_range()

        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox = window.get_content_area()
        vbox.append(hbox)
        label = Gtk.Label(label=_("Colours"))
        hbox.append(label)
        spinbutton = Gtk.SpinButton.new_with_range(2, PALETTE_MAX_COLOURS, 1)
        spinbutton.set_value(self.settings["quantize colours"])
        spinbutton.set_tooltip_text(
            _(
                "Reduce each page to at most this many colours. Fewer colours "
                "make smaller PDFs; 2, 4 and 16 colours are the most efficient "
                "choices."
            )
        )
        hbox.append(spinbutton)

        def reduce_colours_callback() -> None:
            colours = int(spinbutton.get_value())
            self.settings["quantize colours"] = colours
            self.settings["Page range"] = window.page_range
            pagelist = self.slist.get_page_index(
                self.settings["Page range"], self._error_callback
            )
            if pagelist is None or len(pagelist) == 0:
                return
            self.slist.begin_undo_batch()
            try:
                for i in pagelist:

                    def reduce_colours_finished_callback(
                        response: Response,
                    ) -> None:
                        self.post_process_progress.finish(response)

                    self.slist.reduce_colours(
                        colours=colours,
                        page=self.slist.data[i][2],
                        queued_callback=self.post_process_progress.queued,
                        started_callback=self.post_process_progress.update,
                        running_callback=self.post_process_progress.update,
                        finished_callback=reduce_colours_finished_callback,
                        error_callback=self._error_callback,
                        display_callback=self._display_callback,
                    )
            finally:
                self.slist.end_undo_batch()

        window.add_actions(
            [
                (_("_Apply"), reduce_colours_callback),
                (_("_Cancel"), window.destroy),
            ]
        )
        window.present()

    def brightness_contrast(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display page selector and on apply brightness & contrast accordingly."""
        windowt = Dialog(
            transient_for=self,
            title=_("Brightness / Contrast"),
        )
        hbox, label = None, None

        # Frame for page range
        windowt.add_page_range()

        # SpinButton for brightness
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox = windowt.get_content_area()
        vbox.append(hbox)
        label = Gtk.Label(label=_("Brightness"))
        hbox.append(label)
        label = Gtk.Label(label=PERCENT)
        spinbuttonb = Gtk.SpinButton.new_with_range(0, _100_PERCENT, 1)
        spinbuttonb.set_value(self.settings["brightness tool"])
        hbox.append(spinbuttonb)
        hbox.append(label)

        # SpinButton for contrast
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        label = Gtk.Label(label=_("Contrast"))
        hbox.append(label)
        label = Gtk.Label(label=PERCENT)
        spinbuttonc = Gtk.SpinButton.new_with_range(0, _100_PERCENT, 1)
        spinbuttonc.set_value(self.settings["contrast tool"])
        hbox.append(spinbuttonc)
        hbox.append(label)

        def brightness_contrast_callback() -> None:
            self.settings["brightness tool"] = spinbuttonb.get_value()
            self.settings["contrast tool"] = spinbuttonc.get_value()
            self.settings["Page range"] = windowt.page_range
            pagelist = self.slist.get_page_index(
                self.settings["Page range"], self._error_callback
            )
            if pagelist is None or len(pagelist) == 0:
                return
            for i in pagelist:

                def brightness_contrast_finished_callback(response: Response) -> None:
                    self.post_process_progress.finish(response)

                self.slist.brightness_contrast(
                    brightness=self.settings["brightness tool"],
                    contrast=self.settings["contrast tool"],
                    page=self.slist.data[i][2],
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=brightness_contrast_finished_callback,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )

        windowt.add_actions(
            [
                (_("_Apply"), brightness_contrast_callback),
                (_("_Cancel"), windowt.destroy),
            ]
        )
        windowt.present()

    def negate(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Display page selector and on apply negate accordingly."""
        windowt = Dialog(
            transient_for=self,
            title=_("Negate"),
        )

        # Frame for page range
        windowt.add_page_range()

        def negate_callback() -> None:
            self.settings["Page range"] = windowt.page_range
            pagelist = self.slist.get_page_index(
                self.settings["Page range"], self._error_callback
            )
            if pagelist is None or len(pagelist) == 0:
                return
            for i in pagelist:

                def negate_finished_callback(response: Response) -> None:
                    self.post_process_progress.finish(response)

                self.slist.negate(
                    page=self.slist.data[i][2],
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=negate_finished_callback,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )

        windowt.add_actions(
            [(_("_Apply"), negate_callback), (_("_Cancel"), windowt.destroy)]
        )
        windowt.present()

    def unsharp(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Display page selector and on apply unsharp accordingly."""
        windowum = Dialog(
            transient_for=self,
            title=_("Unsharp mask"),
        )

        # Frame for page range

        windowum.add_page_range()
        spinbuttonr = Gtk.SpinButton.new_with_range(0, _100_PERCENT, 1)
        spinbuttons = Gtk.SpinButton.new_with_range(0, 2 * _100_PERCENT, 1)
        spinbuttont = Gtk.SpinButton.new_with_range(0, _100_PERCENT, 1)
        layout = [
            [
                _("Radius"),
                spinbuttonr,
                _("pixels"),
                self.settings["unsharp radius"],
                _("Blur Radius."),
            ],
            [
                _("Percentage"),
                spinbuttons,
                PERCENT,
                self.settings["unsharp percentage"],
                _("Unsharp strength, in percent."),
            ],
            [
                _("Threshold"),
                spinbuttont,
                None,
                self.settings["unsharp threshold"],
                _(
                    "Threshold controls the minimum brightness change that will be sharpened."
                ),
            ],
        ]

        # grid for layout
        grid = Gtk.Grid()
        vbox = windowum.get_content_area()
        vbox.append(grid)
        grid.set_vexpand(True)
        for i, row in enumerate(layout):
            col = 0
            hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
            label = Gtk.Label(label=row[col])
            grid.attach(hbox, col, i, 1, 1)
            col += 1
            hbox.append(label)
            hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
            hbox.append(row[col])
            hbox.set_hexpand(True)
            grid.attach(hbox, col, i, 1, 1)
            col += 1
            if len(row) > col and row[col] is not None:
                hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
                grid.attach(hbox, col, i, 1, 1)
                label = Gtk.Label(label=row[col])
                hbox.append(label)

            col += 1
            if len(row) > col and row[col] is not None:
                row[1].set_value(row[col])

            col += 1
            if len(row) > col and row[col] is not None:
                row[1].set_tooltip_text(row[col])

        def unsharp_callback() -> None:
            self.settings["unsharp radius"] = spinbuttonr.get_value()
            self.settings["unsharp percentage"] = int(spinbuttons.get_value())
            self.settings["unsharp threshold"] = int(spinbuttont.get_value())
            self.settings["Page range"] = windowum.page_range
            pagelist = self.slist.get_page_index(
                self.settings["Page range"], self._error_callback
            )
            if pagelist is None or len(pagelist) == 0:
                return
            for i in pagelist:

                def unsharp_finished_callback(response: Response) -> None:
                    self.post_process_progress.finish(response)

                self.slist.unsharp(
                    page=self.slist.data[i][2],
                    radius=self.settings["unsharp radius"],
                    percent=self.settings["unsharp percentage"],
                    threshold=self.settings["unsharp threshold"],
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=unsharp_finished_callback,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )

        windowum.add_actions(
            [(_("_Apply"), unsharp_callback), (_("_Cancel"), windowum.destroy)]
        )
        windowum.present()

    def crop_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display page selector and on apply crop accordingly."""
        if self._windowc is not None:
            self._windowc.present()
            return

        if self.settings["image_control_tool"] not in [
            SELECTOR_TOOL,
            SELECTORDRAGGER_TOOL,
        ]:
            self.activate_action("tooltype", GLib.Variant("s", SELECTORDRAGGER_TOOL))

        width, height = self._current_page.get_size()
        self._windowc = Crop(transient_for=self, page_width=width, page_height=height)

        self.view.bind_property(
            "selection",
            self._windowc,
            "selection",
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )

        if self.settings["selection"]:
            self._windowc.selection = self.settings["selection"]

        def crop_callback() -> None:
            self.settings["Page range"] = self._windowc.page_range
            self.crop_selection(
                None,  # action
                None,  # param
                self.slist.get_page_index(
                    self.settings["Page range"], self._error_callback
                ),
            )

        self._windowc.add_actions(
            [(_("_Apply"), crop_callback), (_("_Cancel"), self._windowc.hide)]
        )
        self._windowc.present()

    def crop_selection(
        self,
        _action: Gio.SimpleAction,
        _param: GLib.Variant | None,
        pagelist: list[int] | None = None,
    ) -> None:
        """Crop the selected area of the specified pages."""
        if not self.settings["selection"]:
            return

        if pagelist is None or len(pagelist) == 0:
            pagelist = cast("list[int] | None", self.slist.get_selected_indices())

        if pagelist is None or len(pagelist) == 0:
            return

        self.slist.begin_undo_batch()
        try:
            for i in pagelist:

                def crop_finished_callback(response: Response) -> None:
                    self.post_process_progress.finish(response)

                self.slist.crop(
                    page=self.slist.data[i][2],
                    x=self.settings["selection"].x,
                    y=self.settings["selection"].y,
                    w=self.settings["selection"].width,
                    h=self.settings["selection"].height,
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=crop_finished_callback,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )
        finally:
            self.slist.end_undo_batch()

    def split_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display page selector and on apply crop accordingly."""
        windowsp = Dialog(
            transient_for=self,
            title=_("Split"),
            hide_on_delete=True,
        )

        # Frame for page range
        windowsp.add_page_range()
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox = windowsp.get_content_area()
        vbox.append(hbox)
        label = Gtk.Label(label=_("Direction"))
        hbox.append(label)
        direction = [
            [
                "v",
                _("Vertically"),
                _("Split the page vertically into left and right pages."),
            ],
            [
                "h",
                _("Horizontally"),
                _("Split the page horizontally into top and bottom pages."),
            ],
        ]
        combob = DropDown(data=direction)
        width, height = self._current_page.get_size()
        sb_pos = Gtk.SpinButton.new_with_range(0, width, 1)

        def changed_split_direction(_widget: Gtk.Widget) -> None:
            if direction[combob.get_active()][0] == "v":
                sb_pos.set_range(0, width)
            else:
                sb_pos.set_range(0, height)
            self._update_view_position(
                direction[combob.get_active()][0], sb_pos.get_value(), width, height
            )

        combob.connect("changed", changed_split_direction)
        combob.set_active_index("v")
        hbox.append(combob)

        # SpinButton for position
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        label = Gtk.Label(label=_("Position"))
        hbox.append(label)
        hbox.append(sb_pos)
        sb_pos.connect(
            "value-changed",
            lambda _: self._update_view_position(
                direction[combob.get_active()][0], sb_pos.get_value(), width, height
            ),
        )
        sb_pos.set_value(width / 2)

        def changed_split_position_selection(
            _widget: Gtk.Widget, sel: Gdk.Rectangle | None
        ) -> None:
            if sel:
                if direction[combob.get_active()][0] == "v":
                    sb_pos.set_value(sel.x + sel.width)
                else:
                    sb_pos.set_value(sel.y + sel.height)

        self.view.position_changed_signal = self.view.connect(
            "selection-changed", changed_split_position_selection
        )

        def split_cancel_callback() -> None:
            self.view.disconnect(self.view.position_changed_signal)
            windowsp.destroy()

        windowsp.add_actions(
            [
                (
                    _("_Apply"),
                    partial(
                        self._split_apply_callback,
                        windowsp,
                        combob,
                        sb_pos,
                        direction,
                    ),
                ),
                (
                    _("_Cancel"),
                    split_cancel_callback,
                ),
            ]
        )
        windowsp.present()

    def _split_apply_callback(
        self,
        windowsp: Dialog,
        combob: DropDown,
        sb_pos: Gtk.SpinButton,
        direction: list[list[str]],
    ) -> None:
        """Apply the split to the selected pages."""
        self.settings["split-direction"] = direction[combob.get_active()][0]
        self.settings["split-position"] = sb_pos.get_value()
        self.settings["Page range"] = windowsp.page_range
        pagelist = self.slist.get_page_index(
            self.settings["Page range"], self._error_callback
        )
        if pagelist is None or len(pagelist) == 0:
            return
        for i in pagelist:
            self.slist.split_page(
                direction=self.settings["split-direction"],
                position=self.settings["split-position"],
                page=self.slist.data[i][2],
                queued_callback=self.post_process_progress.queued,
                started_callback=self.post_process_progress.update,
                running_callback=self.post_process_progress.update,
                finished_callback=self._split_finished_callback,
                error_callback=self._error_callback,
                display_callback=self._display_callback,
            )

    def _split_finished_callback(self, response: Response) -> None:
        self.post_process_progress.finish(response)

    def _update_view_position(
        self, direction: str, position: float, width: int, height: int
    ) -> None:
        """Update the view's selection rectangle based on the given direction and dimensions."""
        selection = Gdk.Rectangle()
        if direction == "v":
            selection.width = position
            selection.height = height
        else:
            selection.width = width
            selection.height = position
        self.view.set_selection(selection)

    def unpaper_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Run unpaper to clean up scan."""
        if self._windowu is not None:
            self._windowu.present()
            return

        self._windowu = Dialog(
            transient_for=self,
            title=_("unpaper"),
            hide_on_delete=True,
        )

        # Frame for page range
        self._windowu.add_page_range()

        # add unpaper options
        vbox = self._windowu.get_content_area()
        self._unpaper.add_options(vbox)

        def unpaper_apply_callback() -> None:

            # Update $self.settings
            self.settings["unpaper options"] = self._unpaper.get_options()
            self.settings["Page range"] = self._windowu.page_range

            pagelist = self.slist.indices2pages(
                self.slist.get_page_index(
                    self.settings["Page range"], self._error_callback
                )
            )

            # run unpaper
            for pageobject in pagelist:

                def unpaper_finished_callback(response: Response) -> None:
                    self.post_process_progress.finish(response)

                self.slist.unpaper(
                    page=pageobject,
                    options={
                        "command": self._unpaper.get_cmdline(),
                        "direction": self._unpaper.get_option("direction"),
                    },
                    queued_callback=self.post_process_progress.queued,
                    started_callback=self.post_process_progress.update,
                    running_callback=self.post_process_progress.update,
                    finished_callback=unpaper_finished_callback,
                    error_callback=self._error_callback,
                    display_callback=self._display_callback,
                )
            self._windowu.set_visible(False)

        self._windowu.add_actions(
            [(_("_OK"), unpaper_apply_callback), (_("_Cancel"), self._windowu.hide)]
        )
        self._windowu.present()

    def ocr_dialog(
        self, _action: Gio.SimpleAction, _parma: GLib.Variant | None
    ) -> None:
        """Run OCR on current page and display result."""
        if self._windowo is not None:
            self._windowo.present()
            return

        self._windowo = Dialog(
            transient_for=self,
            title=_("OCR"),
            hide_on_delete=True,
        )

        # Frame for page range
        self._windowo.add_page_range()

        # OCR engine selection
        ocr_controls = OCRControls(
            available_engines=self._ocr_engine,
            engine=self.settings["ocr engine"],
            language=self.settings["ocr language"],
            variables=self.settings.get("tesseract variables", ""),
            psm=self.settings.get("ocr psm", ""),
            engine_mode=self.settings.get("ocr engine mode"),
            tessdata_dir=self.settings.get("tessdata directory", ""),
            active=self.settings["OCR on scan"],
            threshold=self.settings["threshold-before-ocr"],
            threshold_value=self.settings["threshold tool"],
        )
        vbox = self._windowo.get_content_area()
        vbox.append(ocr_controls)

        dialog = self._windowo
        advanced_height: int | None = None

        def on_advanced_toggled(
            expander: Gtk.Expander, _pspec: GObject.ParamSpec
        ) -> None:
            nonlocal advanced_height
            surface = dialog.get_surface()
            if surface is None:
                return
            if expander.get_expanded():
                advanced_height = cast("int", surface.get_height())
            elif advanced_height is not None:
                dialog.set_default_size(surface.get_width(), advanced_height)
                advanced_height = None

        if (advanced_expander := ocr_controls.advanced_expander) is not None:
            advanced_expander.connect("notify::expanded", on_advanced_toggled)

        def ocr_apply_callback() -> None:
            validation_error = ocr_controls.validation_error
            if validation_error is not None:
                self._show_message_dialog(
                    parent=self,
                    message_type="error",
                    buttons=Gtk.ButtonsType.CLOSE,
                    process="ocr",
                    text=validation_error,
                    page=None,
                )
                return
            self._run_ocr(ocr_controls=ocr_controls)

        self._windowo.add_actions(
            [(_("_OK"), ocr_apply_callback), (_("_Cancel"), self._windowo.hide)]
        )
        self._windowo.present()

    def _run_ocr(self, *, ocr_controls: OCRControls) -> None:
        """Run OCR on a set of pages."""
        engine = cast("str", ocr_controls.engine)
        if engine == "tesseract":
            self.settings["ocr language"] = ocr_controls.language
            self.settings["tesseract variables"] = ocr_controls.variables
            self.settings["ocr psm"] = ocr_controls.psm
            self.settings["ocr engine mode"] = ocr_controls.engine_mode
            self.settings["tessdata directory"] = ocr_controls.tessdata_dir
            self._dependencies["osd"] = osd_available(ocr_controls.tessdata_dir)
            self._update_uimanager()

        kwargs = {
            "queued_callback": self.post_process_progress.queued,
            "started_callback": self.post_process_progress.update,
            "running_callback": self.post_process_progress.update,
            "finished_callback": self.post_process_progress.finish,
            "error_callback": self._error_callback,
            # No need for a display_callback, as BaseDocument.add_page()
            # (triggered when OCR data returns) internally calls unselect_all()
            # and select(). This triggers the selection-changed signal, which
            # ApplicationWindow handles by calling _display_image().
            "engine": engine,
            "language": self.settings["ocr language"],
            "variables": self.settings.get("tesseract variables", ""),
            "psm": self.settings.get("ocr psm", ""),
            "engine_mode": self.settings.get("ocr engine mode"),
            "tessdata_dir": self.settings.get("tessdata directory", ""),
        }
        self.settings["ocr engine"] = engine
        self.settings["threshold-before-ocr"] = ocr_controls.threshold
        if ocr_controls.threshold:
            self.settings["threshold tool"] = ocr_controls.threshold_value
            kwargs["threshold"] = ocr_controls.threshold_value

        # fill pagelist with filenames
        # depending on which radiobutton is active
        self.settings["Page range"] = self._windowo.page_range
        index = self.slist.get_page_index(
            self.settings["Page range"], self._error_callback
        )
        if not index:
            return
        pagelist = self.slist.indices2pages(index)
        kwargs["pages"] = pagelist
        self.slist.ocr_pages(**kwargs)
        self._windowo.set_visible(False)

    def user_defined_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display a dialog for selecting and applying user-defined tools."""
        windowudt = Dialog(
            transient_for=self,
            title=_("User-defined tools"),
            hide_on_delete=True,
        )

        # Frame for page range
        windowudt.add_page_range()
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox = windowudt.get_content_area()
        vbox.append(hbox)
        label = Gtk.Label(label=_("Selected tool"))
        hbox.append(label)
        self._pref_udt_cmbx = self._add_udt_combobox(hbox)

        batch_button = Gtk.CheckButton(label=_("Process selected pages at once"))
        batch_button.set_active(False)
        vbox.append(batch_button)

        def udt_apply_callback() -> None:
            self.settings["Page range"] = windowudt.page_range
            pagelist = self.slist.indices2pages(
                self.slist.get_page_index(
                    self.settings["Page range"], self._error_callback
                )
            )
            self.settings["current_udt"] = self._pref_udt_cmbx.get_active_text()

            if batch_button.get_active():
                self._apply_udt_batch(pagelist, self.settings["current_udt"])
            else:
                for page in pagelist:

                    def user_defined_finished_callback(response: Response) -> None:
                        self.post_process_progress.finish(response)

                    self.slist.user_defined(
                        page=page,
                        command=self.settings["current_udt"],
                        queued_callback=self.post_process_progress.queued,
                        started_callback=self.post_process_progress.update,
                        running_callback=self.post_process_progress.update,
                        finished_callback=user_defined_finished_callback,
                        error_callback=self._error_callback,
                        display_callback=self._display_callback,
                    )
            windowudt.set_visible(False)

        windowudt.add_actions(
            [(_("_OK"), udt_apply_callback), (_("_Cancel"), windowudt.hide)]
        )
        windowudt.present()

    def _apply_udt_batch(self, pagelist: Iterator[object], command: str | None) -> None:
        """Run a user-defined tool on all selected pages at once."""
        if command is None:
            return
        if re.search("%o|%r", command):
            variable = "%o" if re.search("%o", command) else "%r"
            self._show_message_dialog(
                parent=self,
                message_type="error",
                buttons=Gtk.ButtonsType.CLOSE,
                process="user_defined",
                text=_(
                    "Batch mode cannot be used with '%(tool)s' because it "
                    "uses %(variable)s. Run it one page at a time instead."
                )
                % {"tool": command, "variable": variable},
                page=None,
            )
            return

        pages = list(pagelist)

        def user_defined_finished_callback(response: Response) -> None:
            self.post_process_progress.finish(response)

        self.slist.begin_undo_batch()
        try:
            self.slist.user_defined(
                pages=pages,
                command=command,
                queued_callback=self.post_process_progress.queued,
                started_callback=self.post_process_progress.update,
                running_callback=self.post_process_progress.update,
                finished_callback=user_defined_finished_callback,
                error_callback=self._error_callback,
                display_callback=self._display_callback,
                message_callback=self._udt_message_callback,
            )
        finally:
            self.slist.end_undo_batch()

    def _udt_message_callback(self, response: Response) -> None:
        """Show a user-facing message from a batch user-defined tool run."""
        info = response.info
        if not isinstance(info, dict) or "info" not in info:
            return
        self._show_message_dialog(
            parent=self,
            message_type="info",
            buttons=Gtk.ButtonsType.CLOSE,
            process="user_defined",
            text=cast("str", info["info"]),
            page=None,
        )

    def email(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Display page selector and email."""
        if self._windowe is not None:
            self._windowe.present()
            return

        self._windowe = SaveDialog(
            transient_for=self,
            title=_("Email as PDF"),
            hide_on_delete=True,
            page_range=self.settings["Page range"],
            include_time=self.settings["use_time"],
            meta_datetime=dt.datetime.now(_LOCAL_TZ)
            + cast("dt.timedelta", self.settings["datetime offset"]),
            select_datetime=bool(self.settings["datetime offset"]),
            meta_title=self.settings["title"],
            meta_title_suggestions=self.settings["title-suggestions"],
            meta_author=self.settings["author"],
            meta_author_suggestions=self.settings["author-suggestions"],
            meta_subject=self.settings["subject"],
            meta_subject_suggestions=self.settings["subject-suggestions"],
            meta_keywords=self.settings["keywords"],
            meta_keywords_suggestions=self.settings["keywords-suggestions"],
            jpeg_quality=self.settings["quality"],
            downsample_dpi=self.settings["downsample dpi"],
            downsample=self.settings["downsample"],
            pdf_compression=self.settings["pdf compression"],
            can_encrypt_pdf="qpdf" in self._dependencies,
            page_text_provider=self.slist.get_page_text_layers,
            ocr_language=self.settings["ocr language"],
            metadata_error_callback=self._error_callback,
        )

        # Frame for page range
        self._windowe.add_page_range()

        # PDF options
        self._windowe.add_pdf_options()

        def email_callback() -> None:

            # Set options
            self._windowe.update_config_dict(self.settings)

            # Compile list of pages
            self.settings["Page range"] = self._windowe.page_range
            uuids = self._list_of_page_uuids()

            # dig out the compression
            self.settings["downsample"] = self._windowe.downsample
            self.settings["downsample dpi"] = self._windowe.downsample_dpi
            self.settings["pdf compression"] = self._windowe.pdf_compression
            self.settings["quality"] = self._windowe.jpeg_quality

            # Compile options
            options = {
                "compression": self.settings["pdf compression"],
                "bilevel compression": self.settings["bilevel compression"],
                "downsample": self.settings["downsample"],
                "downsample dpi": self.settings["downsample dpi"],
                "quality": self.settings["quality"],
                "user-password": self._windowe.pdf_user_password,
            }
            filename = expand_metadata_pattern(
                template=self.settings["default filename"],
                convert_whitespace=self.settings["convert whitespace to underscores"],
                author=self.settings["author"],
                title=self.settings["title"],
                docdate=self._windowe.meta_datetime,
                today_and_now=dt.datetime.now(_LOCAL_TZ),
                extension="pdf",
                subject=self.settings["subject"],
                keywords=self.settings["keywords"],
            )
            if re.search(r"^\s+$", filename, re.MULTILINE | re.DOTALL | re.VERBOSE):
                filename = "document"
            self._pdf_email = f"{self.session.name}/{filename}.pdf"

            # Create the PDF
            def email_finished_callback(response: Response) -> None:
                self.post_process_progress.finish(response)
                self.slist.thread.send("set_saved", uuids)
                if self.settings.get("view files toggle"):
                    launch_default_for_file(self._pdf_email)

                status = exec_command(["xdg-email", "--attach", self._pdf_email, "x@y"])
                if status.returncode:
                    self._show_message_dialog(
                        parent=self,
                        message_type="error",
                        buttons=Gtk.ButtonsType.CLOSE,
                        text=_("Error creating email"),
                    )

            self.slist.save_pdf(
                path=self._pdf_email,
                list_of_pages=uuids,
                metadata=collate_metadata(
                    self.settings,
                    dt.datetime.now(_LOCAL_TZ),
                ),
                options=options,
                queued_callback=self.post_process_progress.queued,
                started_callback=self.post_process_progress.update,
                running_callback=self.post_process_progress.update,
                finished_callback=email_finished_callback,
                error_callback=self._error_callback,
            )
            self._windowe.set_visible(False)

        self._windowe.add_actions(
            [(_("_OK"), email_callback), (_("_Cancel"), self._windowe.hide)]
        )
        self._windowe.present()

    def about(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Display about dialog."""
        about = Gtk.AboutDialog()

        about.set_program_name(GLib.get_application_name())
        about.set_version(VERSION)
        authors = [
            "Sean Dreilinger",
            "Frederik Elwert",
            "Klaus Ethgen",
            "Andy Fingerhut",
            "Leon Fisk",
            "John Goerzen",
            "Alistair Grant",
            "David Hampton",
            "Sascha Hunold",
            "Jason Kankiewicz",
            "Matthijs Kooijman",
            "Peter Marschall",
            "Chris Mayo",
            "Hiroshi Miura",
            "Christoph Moench-Tegeder",
            "Petr Písař",
            "Pablo Saratxaga",
            "Torsten Schönfeld",
            "Roy Shahbazian",
            "Jarl Stefansson",
            "Wikinaut",
            "Jakub Wilk",
        ]
        about.set_authors(["Jeff Ratcliffe"])
        about.add_credit_section("Patches gratefully received from", authors)
        about.set_comments(_("To aid the scan-to-PDF process"))
        about.set_copyright(_("Copyright 2006--2027 Jeffrey Ratcliffe"))
        licence = """scantpaper --- to aid the scan to PDF or DjVu process
    Copyright 2006 -- 2027 Jeffrey Ratcliffe <jffry@posteo.net>

    This program is free software: you can redistribute it and/or modify
    it under the terms of the version 3 GNU General Public License as
    published by the Free Software Foundation.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program.  If not, see <https://www.gnu.org/licenses/>.
    """
        about.set_license(licence)
        about.set_website("https://github.com/carygravel/scantpaper")
        translators = "\n".join(
            sorted(
                (
                    "Yuri Chornoivan",
                    "Davidmp",
                    "Whistle",
                    "Dušan Kazik",
                    "Cédric VALMARY (Tot en òc)",
                    "Eric Spierings",
                    "Milo Casagrande",
                    "Raúl González Duque",
                    "R120X",
                    "NSV",
                    "Alexandre Prokoudine",
                    "Aputsiaĸ Niels Janussen",
                    "Paul Wohlhart",
                    "Pierre Slamich",
                    "Tiago Silva",
                    "Igor Zubarev",
                    "Jarosław Ogrodnik",
                    "liorda",
                    "Clopy",
                    "Daniel Nylander",
                    "csola",
                    "dopais",
                    "Po-Hsu Lin",
                    "Tobias Bannert",
                    "Ettore Atalan",
                    "Eric Brandwein",
                    "Mikhail Novosyolov",
                    "rodroes",
                    "morodan",
                    "Hugues Drolet",
                    "Martin Butter",
                    "Albano Battistella",
                    "Olesya Gerasimenko",
                    "Pavel Borecki",
                    "Stephan Woidowski",
                    "Jonatan Nyberg",
                    "Berov",
                    "Utku BERBEROĞLU",
                    "Arthur Rodrigues",
                    "Matthias Sprau",
                    "Buckethead",
                    "Eugen Artus",
                    "Quentin PAGÈS",
                    "Alexandre NICOLADIE",
                    "Aleksandr Proklov",
                    "Silvio Brera",
                    "papoteur",
                    "Silvara",
                ),
                key=_translator_sort_key,
            )
        )
        about.set_translator_credits(translators)
        about.set_artists(["lodp, Andreas E."])
        about.set_logo_icon_name("scantpaper")
        about.set_transient_for(self)
        about.present()

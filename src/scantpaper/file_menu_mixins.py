"""provide methods called from file menu."""

from __future__ import annotations

import datetime as dt
import fcntl
import logging
import os
import pathlib
import re
import sqlite3
import sys
import tempfile
from typing import TYPE_CHECKING, cast

import gi
from typing_extensions import override

from scantpaper import config
from scantpaper.const import _LOCAL_TZ, ASTERISK, DIALOG_ROW_SPACING, EMPTY
from scantpaper.dialog import Dialog, pad_action_area, pad_content_area
from scantpaper.dialog.importhocr import ImportHocrDialog
from scantpaper.dialog.save import Save as SaveDialog
from scantpaper.dropdown import DropDown
from scantpaper.helpers import (
    add_filter,
    chooser_path,
    chooser_paths,
    collate_metadata,
    expand_metadata_pattern,
    run_dialog,
)
from scantpaper.i18n import _
from scantpaper.print_operation import PrintOperation
from scantpaper.window_contract import WindowContract
from scantpaper.window_state import (
    clear_metadata_if_empty,
    clear_metadata_if_enabled,
)

if TYPE_CHECKING:
    from typing import TextIO

    from scantpaper.basethread import Response
    from scantpaper.config import ConfigDict
    from scantpaper.payload import SaveOptions
    from scantpaper.window_state import MetadataDialogLike

gi.require_version("Gtk", "4.0")

from gi.repository import (  # noqa: E402
    Gio,
    GLib,
    Gtk,
)

logger = logging.getLogger(__name__)


def file_exists(chooser: Gtk.FileChooser, filename: str) -> bool:
    """Check if a file exists and prompt the user for confirmation if it does."""
    if pathlib.Path(filename).is_file():
        # File exists; get the file chooser to ask the user to confirm.
        chooser.set_file(Gio.File.new_for_path(filename))

        # Give the name change a chance to take effect
        GLib.idle_add(lambda: chooser.emit("response", Gtk.ResponseType.OK))
        return True

    return False


def launch_default_for_file(filename: str) -> None:
    """Launch default viewer for file."""
    uri = GLib.filename_to_uri(str(pathlib.Path(filename).resolve()), None)
    logger.info("Opening %s via default launcher", uri)
    context = Gio.AppLaunchContext()
    try:
        Gio.AppInfo.launch_default_for_uri(uri, context)
    except GLib.Error:
        logger.exception("Unable to launch viewer")


class FileMenuMixins(WindowContract):
    """provide methods called from file menu."""

    def _chdir_cwd(self) -> None:
        """Change directory to settings['cwd'], falling back to HOME if it doesn't exist."""
        try:
            os.chdir(cast("str", self.settings["cwd"]))
        except FileNotFoundError:
            self.settings["cwd"] = str(pathlib.Path("~").expanduser())
            os.chdir(self.settings["cwd"])

    def new_(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Delete all scans after warning."""
        if not self._pages_saved(
            _("Some pages have not been saved.\nDo you really want to clear all pages?")
        ):
            return

        # Starting a new file with an empty document is a no-op: don't send a
        # request or create an undo step
        if not self.slist.data:
            clear_metadata_if_enabled(
                self.settings,
                cast(
                    "tuple[MetadataDialogLike | None, ...]",
                    (self._windowi, self._windowe),
                ),
            )
            return

        # Reset the view immediately; the page list is cleared via the thread
        # so that the deletion is an ordinary undoable step (issue #74)
        self.view.set_pixbuf(None)
        self.t_canvas.clear_text()
        self.a_canvas.clear_text()
        self._current_page = None

        self.slist.delete_all_pages(
            finished_callback=lambda: clear_metadata_if_empty(
                self.settings,
                cast(
                    "tuple[MetadataDialogLike | None, ...]",
                    (self._windowi, self._windowe),
                ),
                has_pages=bool(self.slist.data),
            )
        )

    def open_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Throw up file selector and open selected file."""
        # cd back to cwd to get filename
        self._chdir_cwd()
        file_chooser = Gtk.FileChooserDialog(
            title=_("Open image"),
            transient_for=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        file_chooser.add_buttons(
            _("Cancel"),
            Gtk.ResponseType.CANCEL,
            _("Open"),
            Gtk.ResponseType.OK,
        )
        pad_action_area(file_chooser)
        file_chooser.set_select_multiple(True)
        file_chooser.set_default_response(Gtk.ResponseType.OK)
        file_chooser.set_current_folder(Gio.File.new_for_path(self.settings["cwd"]))
        add_filter(
            file_chooser,
            _("Image files"),
            [
                "jpg",
                "png",
                "pnm",
                "ppm",
                "pbm",
                "gif",
                "tif",
                "tiff",
                "pdf",
                "djvu",
                "ps",
                "sdb",
            ],
        )
        if run_dialog(file_chooser) == Gtk.ResponseType.OK:
            # cd back to tempdir to import
            os.chdir(self.session.name)

            filenames = chooser_paths(file_chooser)
            file_chooser.destroy()

            # Update cwd
            self.settings["cwd"] = str(pathlib.Path(filenames[0]).parent)
            self._import_files(filenames)
        else:
            file_chooser.destroy()

        # cd back to tempdir
        os.chdir(self.session.name)

    def _select_pagerange_callback(
        self, info: dict[str, object]
    ) -> tuple[int, int] | tuple[None, None]:
        dialog = Dialog(
            title=_("Pages to extract"),
            transient_for=self,
            modal=True,
            destroy_with_parent=True,
        )
        dialog.add_buttons(
            _("OK"),
            Gtk.ResponseType.OK,
            _("Cancel"),
            Gtk.ResponseType.CANCEL,
        )
        pad_action_area(dialog)
        vbox = dialog.get_content_area()
        pad_content_area(vbox)
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        hbox.set_vexpand(True)
        label = Gtk.Label(label=_("First page to extract"))
        hbox.append(label)
        spinbuttonf = Gtk.SpinButton.new_with_range(1, info["pages"], 1)
        hbox.append(spinbuttonf)
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        hbox.set_vexpand(True)
        label = Gtk.Label(label=_("Last page to extract"))
        hbox.append(label)
        spinbuttonl = Gtk.SpinButton.new_with_range(1, info["pages"], 1)
        spinbuttonl.set_value(info["pages"])
        hbox.append(spinbuttonl)
        response = run_dialog(dialog)
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            return int(spinbuttonf.get_value()), int(spinbuttonl.get_value())
        return None, None

    def _import_files_password_callback(self, filename: str) -> str | None:
        """Ask for password for encrypted PDF."""
        text = _("Enter user password for PDF %s") % (filename)
        dialog = Gtk.MessageDialog(
            transient_for=self,
            destroy_with_parent=True,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            title=text,
            text=text,
        )
        vbox = dialog.get_content_area()
        entry = Gtk.Entry()
        entry.set_visibility(False)
        entry.set_invisible_char(ASTERISK)
        vbox.append(entry)
        response = run_dialog(dialog)
        text = entry.get_text()
        dialog.destroy()
        if response == Gtk.ResponseType.OK and text != EMPTY:
            return cast("str | None", (text))
        return None

    def _import_files_finished_callback(self, response: Response | None) -> None:
        """import_files finished callback."""
        self.post_process_progress.finish(response)
        # Resume full-resolution loading and show the final imported page.
        self._suppress_full_display = False
        indices = self.slist.get_selected_indices()
        if indices:
            self._display_image(self.slist.data[indices[0]][2])

    def _import_files_metadata_callback(self, metadata: dict[str, object]) -> None:
        """Update the metadata from the imported file."""
        logger.debug("import_files_metadata_callback(%s)", metadata)
        for dialog in (self._windowi, self._windowe):
            if dialog is not None:
                dialog.update_from_import_metadata(metadata)
        config.update_config_from_imported_metadata(
            cast("ConfigDict", self.settings), metadata
        )

    def _import_files(self, filenames: list[str], *, all_pages: bool = False) -> None:
        """Import given files."""
        # During a bulk import only show thumbnails; the final page is loaded
        # full-res once the import finishes (see _import_files_finished_callback).
        self._suppress_full_display = True
        options = {
            "paths": filenames,
            "password_callback": self._import_files_password_callback,
            "queued_callback": self.post_process_progress.queued,
            "started_callback": self.post_process_progress.update,
            "running_callback": self.post_process_progress.update,
            "finished_callback": self._import_files_finished_callback,
            "metadata_callback": self._import_files_metadata_callback,
            "error_callback": self._error_callback,
        }
        if all_pages:
            options["pagerange_callback"] = lambda info: (1, info["pages"])
        else:
            options["pagerange_callback"] = self._select_pagerange_callback

        self.slist.import_files(**options)

    def import_hocr_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display the hOCR import dialog."""
        ImportHocrDialog(
            transient_for=self,
            title=_("Import hOCR"),
            page_range=cast("str", self.settings["Page range"]),
            cwd=cast("str", self.settings["cwd"]),
            on_accept=self._import_hocr,
        ).present()

    def _import_hocr(self, path: str, page_range: str) -> None:
        """Import the chosen hOCR file into the selected pages."""
        self.settings["Page range"] = page_range
        self.settings["cwd"] = str(pathlib.Path(path).parent)
        page_indices = self.slist.get_page_index(page_range, self._error_callback)
        if not page_indices:
            return
        page_ids = [self.slist.data[i][2] for i in page_indices]

        def import_hocr_finished_callback(response: Response) -> None:
            self.post_process_progress.finish(response)
            if self._current_page is not None:
                self._display_image(self._current_page.id)

        self.slist.import_hocr(
            path=path,
            list_of_pages=page_ids,
            queued_callback=self.post_process_progress.queued,
            started_callback=self.post_process_progress.update,
            running_callback=self.post_process_progress.update,
            finished_callback=import_hocr_finished_callback,
            cancelled_callback=self.post_process_progress.finish,
            error_callback=self._error_callback,
            progress_callback=self.post_process_progress.update,
        )

    def _open_session_action(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Open the crashed-session picker."""
        self._show_crashed_sessions(report_empty=True)

    def _open_session(self, db: str) -> None:
        """Open session."""
        logger.info("Restoring session in %s", self.session)
        self.slist.open_session(db=db, error_callback=self._error_callback)

    def save_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Display page selector and on save a fileselector."""
        if self._windowi is not None:
            self._windowi.present()
            return

        image_types = [
            "pdf",
            "gif",
            "jpg",
            "png",
            "pnm",
            "ps",
            "tif",
            "txt",
            "hocr",
            "sdb",
        ]
        if bool(self._dependencies["pdfunite"]):
            image_types.extend(["prependpdf", "appendpdf"])

        if bool(self._dependencies["djvu"]):
            image_types.append("djvu")
        ps_backends = [
            backend
            for backend in ["libtiff", "pdf2ps", "pdftops"]
            if bool(self._dependencies[backend])
        ]

        self._windowi = SaveDialog(
            transient_for=self,
            title=_("Save"),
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
            image_types=image_types,
            image_type=self.settings["image type"],
            ps_backends=ps_backends,
            jpeg_quality=self.settings["quality"],
            downsample_dpi=self.settings["downsample dpi"],
            downsample=self.settings["downsample"],
            pdf_compression=self.settings["pdf compression"],
            can_encrypt_pdf="qpdf" in self._dependencies,
            tiff_compression=self.settings["tiff compression"],
            page_text_provider=self.slist.get_page_text_layers,
            ocr_language=self.settings["ocr language"],
            metadata_error_callback=self._error_callback,
        )

        # Frame for page range
        self._windowi.add_page_range()
        self._windowi.add_image_type()

        # Post-save hook
        pshbutton = Gtk.CheckButton(label=_("Post-save hook"))
        pshbutton.set_tooltip_text(
            _(
                "Run command on saved file. The available commands are those "
                "user-defined tools that do not specify %o"
            )
        )
        vbox = self._windowi.get_content_area()
        vbox.append(pshbutton)
        self._update_post_save_hooks()
        # Wrap combobox in a scrolled window to avoid the dialog becoming
        # excessively wide for users with long tool names.
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        sw.set_propagate_natural_width(False)
        sw.set_child(self._windowi.comboboxpsh)
        vbox.append(sw)
        pshbutton.connect(
            "toggled",
            lambda _action: self._windowi.comboboxpsh.set_sensitive(
                pshbutton.get_active()
            ),
        )
        pshbutton.set_active(self.settings["post_save_hook"])
        self._windowi.comboboxpsh.set_sensitive(pshbutton.get_active())
        kbutton = Gtk.CheckButton(label=_("Close dialog on save"))
        kbutton.set_tooltip_text(_("Close dialog on save"))
        kbutton.set_active(self.settings["close_dialog_on_save"])
        vbox.append(kbutton)

        self._windowi.add_actions(
            [
                (
                    _("_Save"),
                    lambda: self._save_button_clicked_callback(kbutton, pshbutton),
                ),
                (_("_Cancel"), self._windowi.hide),
            ]
        )
        self._windowi.present()

    def _save_button_clicked_callback(
        self, kbutton: Gtk.CheckButton, pshbutton: Gtk.CheckButton
    ) -> None:
        """Save selected pages."""
        # Compile list of pages
        self.settings["Page range"] = self._windowi.page_range
        uuids = self._list_of_page_uuids()

        # dig out the image type, compression and quality
        self.settings["image type"] = self._windowi.image_type
        self.settings["close_dialog_on_save"] = kbutton.get_active()
        self.settings["post_save_hook"] = pshbutton.get_active()
        if self.settings["post_save_hook"]:
            self.settings["current_psh"] = self._windowi.comboboxpsh.get_active_text()

        if re.search(r"pdf", self.settings["image type"]):
            if self.settings["image type"] == "pdf":  # not for pre/append or email
                self._windowi.update_config_dict(self.settings)

            # dig out the compression
            self.settings["downsample"] = self._windowi.downsample
            self.settings["downsample dpi"] = self._windowi.downsample_dpi
            self.settings["pdf compression"] = self._windowi.pdf_compression
            self.settings["quality"] = self._windowi.jpeg_quality
            self._save_file_chooser(uuids)
        elif self.settings["image type"] == "djvu":
            self._windowi.update_config_dict(self.settings)
            self._save_file_chooser(uuids)
        elif self.settings["image type"] == "tif":
            self.settings["tiff compression"] = self._windowi.tiff_compression
            self.settings["quality"] = self._windowi.jpeg_quality
            self._save_file_chooser(uuids)
        elif (
            self.settings["image type"] == "txt"
            or self.settings["image type"] == "hocr"
        ):
            self._save_file_chooser(uuids)
        elif self.settings["image type"] == "ps":
            self.settings["ps_backend"] = self._windowi.ps_backend
            logger.info("Selected '%s' as ps backend", self.settings["ps_backend"])
            self._save_file_chooser(uuids)
        elif self.settings["image type"] == "sdb":
            self._save_file_chooser(uuids)
        else:
            if self.settings["image type"] == "jpg":
                self.settings["quality"] = self._windowi.jpeg_quality
            self._save_image(uuids)

    def _save_file_chooser(self, uuids: list[str]) -> None:

        # cd back to cwd to save
        self._chdir_cwd()

        title = _("PDF filename")  # pdf, append, prepend
        filter_desc = _("PDF files")
        filter_list = ["pdf"]
        if self.settings["image type"] == "djvu":
            title = _("DjVu filename")
            filter_desc = _("DjVu files")
            filter_list = [cast("str", self.settings["image type"])]
        elif self.settings["image type"] == "tif":
            title = _("TIFF filename")
            filter_desc = _("Image files")
            filter_list = [cast("str", self.settings["image type"])]
        elif self.settings["image type"] == "txt":
            title = _("Text filename")
            filter_desc = _("Text files")
            filter_list = [cast("str", self.settings["image type"])]
        elif self.settings["image type"] == "hocr":
            title = _("hOCR filename")
            filter_desc = _("hOCR files")
            filter_list = [cast("str", self.settings["image type"])]
        elif self.settings["image type"] == "ps":
            title = _("PS filename")
            filter_desc = _("Postscript files")
            filter_list = [cast("str", self.settings["image type"])]
        elif self.settings["image type"] == "sdb":
            title = _("scantpaper session filename")
            filter_desc = _("scantpaper session files")
            filter_list = [cast("str", self.settings["image type"])]
        file_chooser = Gtk.FileChooserDialog(
            title=title,
            transient_for=self._windowi,
            action=Gtk.FileChooserAction.SAVE,
        )
        file_chooser.add_buttons(
            _("Cancel"),
            Gtk.ResponseType.CANCEL,
            _("OK"),
            Gtk.ResponseType.OK,
        )
        pad_action_area(file_chooser)
        if self.settings["image type"] in ["pdf", "djvu"]:
            filename = expand_metadata_pattern(
                template=self.settings["default filename"],
                convert_whitespace=self.settings["convert whitespace to underscores"],
                author=self.settings["author"],
                title=self.settings["title"],
                docdate=self._windowi.meta_datetime,
                today_and_now=dt.datetime.now(_LOCAL_TZ),
                extension=self.settings["image type"],
                subject=self.settings["subject"],
                keywords=self.settings["keywords"],
            )
            file_chooser.set_current_name(filename)
        add_filter(file_chooser, filter_desc, filter_list)
        file_chooser.set_current_folder(Gio.File.new_for_path(self.settings["cwd"]))
        file_chooser.set_default_response(Gtk.ResponseType.OK)
        file_chooser.connect(
            "response",
            self._file_chooser_response_callback,
            [self.settings["image type"], uuids],
        )
        file_chooser.set_visible(True)

        # cd back to tempdir
        os.chdir(self.session.name)

    @override
    def _list_of_page_uuids(self) -> list[str]:
        """Compile list of pages."""
        pagelist = self.slist.get_page_index(
            self.settings["Page range"], self._error_callback
        )
        if not pagelist:
            return []
        return [self.slist.data[i][2] for i in pagelist]

    def _normalize_filetype_suffix(self, filetype: str) -> str:
        if re.search(r"pdf", filetype, re.IGNORECASE):
            return "pdf"
        if filetype == "sdb":
            return "sdb"
        return filetype

    def _save_with_filetype(
        self, filetype: str, filename: str, uuids: list[str]
    ) -> None:
        """Save the selected pages according to the file type."""
        if re.search(r"pdf", filetype, re.IGNORECASE):
            self._save_pdf(filename, uuids, filetype)

        elif filetype == "ps":
            if self.settings["ps_backend"] == "libtiff":
                # SIM115: cross-scope file handle used intentionally
                tif = tempfile.TemporaryFile(  # noqa: SIM115
                    dir=cast("str | None", self.session), suffix=".tif"
                )
                self._save_tif(tif.filename(), uuids, filename)
            else:
                self._save_pdf(filename, uuids, "ps")

        elif filetype == "sdb":
            self.slist.save_session(filename)

        elif filetype in ["djvu", "tif", "txt", "hocr"]:
            method = getattr(self, f"_save_{filetype}")
            method(filename, uuids)

    def _file_chooser_response_callback(
        self, dialog: Gtk.FileChooserDialog, response: int, data: list[object]
    ) -> None:
        """Handle file chooser dialog response."""
        filetype = cast("str", data[0])
        uuids = cast("list[str]", data[1])
        suffix = self._normalize_filetype_suffix(filetype)
        if response == Gtk.ResponseType.OK:
            filename = chooser_path(dialog)
            logger.debug("FileChooserDialog returned %s", filename)
            if not re.search(rf"[.]{suffix}$", filename, re.IGNORECASE):
                filename = f"{filename}.{filetype}"
                if file_exists(dialog, filename):
                    return

            if not self._file_writable(dialog, filename):
                return

            # Update cwd
            self.settings["cwd"] = str(pathlib.Path(filename).parent)
            try:
                self._save_with_filetype(filetype, filename, uuids)
            except (OSError, sqlite3.Error) as exc:
                logger.exception("Error saving %s", filename)
                self._show_message_dialog(
                    parent=dialog,
                    message_type="error",
                    buttons=Gtk.ButtonsType.CLOSE,
                    text=_("Error saving %(filename)s: %(error)s")
                    % {"filename": filename, "error": exc},
                )
            else:
                if (
                    cast("SaveDialog | None", self._windowi) is not None
                    and self.settings["close_dialog_on_save"]
                ):
                    self._windowi.set_visible(False)

        dialog.destroy()

    def _file_writable(self, chooser: Gtk.FileChooserDialog, filename: str) -> bool:
        """Check if a file or its directory is writable and show an error dialog if not."""
        if not os.access(pathlib.Path(filename).parent, os.W_OK):
            text = _("Directory %s is read-only") % (pathlib.Path(filename).parent)
            self._show_message_dialog(
                parent=chooser,
                message_type="error",
                buttons=Gtk.ButtonsType.CLOSE,
                text=text,
            )
            return False

        if pathlib.Path(filename).is_file() and not os.access(filename, os.W_OK):
            text = _("File %s is read-only") % (filename)
            self._show_message_dialog(
                parent=chooser,
                message_type="error",
                buttons=Gtk.ButtonsType.CLOSE,
                text=text,
            )
            return False

        return True

    def _post_save_hook_option(self) -> dict[str, str]:
        """Return the post-save hook option when a usable command is stored."""
        if not self.settings["post_save_hook"]:
            return {}
        command: object = self.settings["current_psh"]
        if isinstance(command, str) and command:
            return {"post_save_hook": command}
        return {}

    def _save_pdf(
        self, filename: str, list_of_page_uuids: list[str], option: str
    ) -> None:
        """Save selected pages as PDF under given name."""
        # Compile options
        options = {
            "compression": self.settings["pdf compression"],
            "bilevel compression": self.settings["bilevel compression"],
            "downsample": self.settings["downsample"],
            "downsample dpi": self.settings["downsample dpi"],
            "quality": self.settings["quality"],
            "user-password": self._windowi.pdf_user_password,
            "set_timestamp": self.settings["set_timestamp"],
            "convert whitespace to underscores": self.settings[
                "convert whitespace to underscores"
            ],
        }
        if option == "prependpdf":
            options["prepend"] = filename

        elif option == "appendpdf":
            options["append"] = filename

        elif option == "ps":
            options["ps"] = filename
            options["pstool"] = self.settings["ps_backend"]

        options.update(self._post_save_hook_option())

        # Create the PDF
        logger.debug("Started saving %s", filename)

        def save_pdf_finished_callback(response: Response) -> None:
            self.post_process_progress.finish(response)
            self.slist.thread.send("set_saved", list_of_page_uuids)
            if self.settings.get("view files toggle"):
                if "ps" in options:
                    launch_default_for_file(cast("str", options["ps"]))
                else:
                    launch_default_for_file(filename)

            logger.debug("Finished saving %s", filename)

        self.slist.save_pdf(
            path=filename,
            list_of_pages=list_of_page_uuids,
            metadata=collate_metadata(self.settings, dt.datetime.now(_LOCAL_TZ)),
            options=options,
            queued_callback=self.post_process_progress.queued,
            started_callback=self.post_process_progress.update,
            running_callback=self.post_process_progress.update,
            data_callback=self.post_process_progress.update,
            finished_callback=save_pdf_finished_callback,
            error_callback=self._error_callback,
        )

    def _save_djvu(self, filename: str, uuids: list[str]) -> None:
        """Save a list of pages as a DjVu file."""
        # cd back to tempdir
        os.chdir(self.session.name)

        # Create the DjVu
        logger.debug("Started saving %s", filename)
        options = {
            "set_timestamp": self.settings["set_timestamp"],
            "convert whitespace to underscores": self.settings[
                "convert whitespace to underscores"
            ],
        }
        options.update(self._post_save_hook_option())

        def save_djvu_finished_callback(response: Response) -> None:
            filename = cast("SaveOptions", response.request.args[0])["path"]
            self.post_process_progress.finish(response)
            self.slist.thread.send("set_saved", uuids)
            if self.settings.get("view files toggle"):
                launch_default_for_file(filename)
            logger.debug("Finished saving %s", filename)

        self.slist.save_djvu(
            path=filename,
            list_of_pages=uuids,
            options=options,
            metadata=collate_metadata(self.settings, dt.datetime.now(_LOCAL_TZ)),
            queued_callback=self.post_process_progress.queued,
            started_callback=self.post_process_progress.update,
            running_callback=self.post_process_progress.update,
            finished_callback=save_djvu_finished_callback,
            error_callback=self._error_callback,
        )

    def _save_tif(self, filename: str, uuids: list[str], ps: str | None = None) -> None:
        """Save a list of pages as a TIFF file with specified options."""
        options = {
            "compression": self.settings["tiff compression"],
            "quality": self.settings["quality"],
            "ps": ps,
        }
        options.update(self._post_save_hook_option())

        def save_tiff_finished_callback(response: Response) -> None:
            filename = cast("SaveOptions", response.request.args[0])["path"]
            self.post_process_progress.finish(response)
            self.slist.thread.send("set_saved", uuids)
            file = ps if ps is not None else filename
            if self.settings.get("view files toggle"):
                launch_default_for_file(file)

            logger.debug("Finished saving %s", file)

        self.slist.save_tiff(
            path=filename,
            list_of_pages=uuids,
            options=options,
            queued_callback=self.post_process_progress.queued,
            started_callback=self.post_process_progress.update,
            running_callback=self.post_process_progress.update,
            finished_callback=save_tiff_finished_callback,
            error_callback=self._error_callback,
        )

    def _save_txt(self, filename: str, uuids: list[str]) -> None:
        """Save OCR text."""
        options = {}
        options.update(self._post_save_hook_option())

        def save_text_finished_callback(response: Response) -> None:
            self.post_process_progress.finish(response)
            self.slist.thread.send("set_saved", uuids)
            if self.settings.get("view files toggle"):
                launch_default_for_file(filename)

            logger.debug("Finished saving %s", filename)

        self.slist.save_text(
            path=filename,
            list_of_pages=uuids,
            options=options,
            queued_callback=self.post_process_progress.queued,
            started_callback=self.post_process_progress.update,
            running_callback=self.post_process_progress.update,
            finished_callback=save_text_finished_callback,
            error_callback=self._error_callback,
        )

    def _save_hocr(self, filename: str, uuids: list[str]) -> None:
        """Save HOCR (HTML OCR) data to a file."""
        options = {}
        options.update(self._post_save_hook_option())

        def save_hocr_finished_callback(response: Response) -> None:
            self.slist.thread.send("set_saved", uuids)
            self.post_process_progress.finish(response)
            if self.settings.get("view files toggle"):
                launch_default_for_file(filename)

            logger.debug("Finished saving %s", filename)

        self.slist.save_hocr(
            path=filename,
            list_of_pages=uuids,
            options=options,
            queued_callback=self.post_process_progress.queued,
            started_callback=self.post_process_progress.update,
            running_callback=self.post_process_progress.update,
            finished_callback=save_hocr_finished_callback,
            error_callback=self._error_callback,
        )

    def _save_image(self, uuids: list[str]) -> None:
        """Save selected pages as image under given name."""
        # cd back to cwd to save
        self._chdir_cwd()

        # Set up file selector
        file_chooser = Gtk.FileChooserDialog(
            title=_("Image filename"),
            transient_for=self._windowi,
            action=Gtk.FileChooserAction.SAVE,
        )
        file_chooser.add_buttons(
            _("Cancel"),
            Gtk.ResponseType.CANCEL,
            _("Save"),
            Gtk.ResponseType.OK,
        )
        pad_action_area(file_chooser)
        file_chooser.set_default_response(Gtk.ResponseType.OK)
        file_chooser.set_current_folder(Gio.File.new_for_path(self.settings["cwd"]))
        add_filter(
            file_chooser,
            _("Image files"),
            ["jpg", "png", "pnm", "gif", "tif", "tiff", "pdf", "djvu", "ps"],
        )
        if run_dialog(file_chooser) == Gtk.ResponseType.OK:
            filename = chooser_path(file_chooser)

            # Update cwd
            self.settings["cwd"] = str(pathlib.Path(filename).parent)

            # cd back to tempdir
            os.chdir(self.session.name)
            if len(uuids) > 1:
                filename = self._multi_image_filename(file_chooser, uuids, filename)
            else:
                filename = self._single_image_filename(file_chooser, filename)
            if filename is None:
                return

            # Create the image
            logger.debug("Started saving %s", filename)

            self.slist.save_image(
                path=filename,
                list_of_pages=uuids,
                queued_callback=self.post_process_progress.queued,
                started_callback=self.post_process_progress.update,
                running_callback=self.post_process_progress.update,
                finished_callback=lambda response: self._save_image_finished_callback(
                    response, uuids
                ),
                error_callback=self._error_callback,
            )
            if cast("SaveDialog | None", self._windowi) is not None:
                self._windowi.set_visible(False)

        file_chooser.destroy()

    def _multi_image_filename(
        self, file_chooser: Gtk.FileChooserDialog, uuids: list[str], filename: str
    ) -> str | None:
        """Return the numbered template filename, or None if it would overwrite."""
        w = len(uuids)
        for i in range(1, w + 1):
            current_filename = f"{filename}_%0{w}d.{self.settings['image type']}" % (i)
            if pathlib.Path(current_filename).is_file():
                text = _("This operation would overwrite %s") % (current_filename)
                self._show_message_dialog(
                    parent=file_chooser,
                    message_type="error",
                    buttons=Gtk.ButtonsType.CLOSE,
                    text=text,
                )
                file_chooser.destroy()
                return None

        return f"${filename}_%0${w}d.{self.settings['image type']}"

    def _single_image_filename(
        self, file_chooser: Gtk.FileChooserDialog, filename: str
    ) -> str | None:
        """Return the single image filename, or None if not writable."""
        if not re.search(
            rf"[.]{self.settings['image type']}$",
            filename,
            re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE,
        ):
            filename = f"{filename}.{self.settings['image type']}"
            if file_exists(file_chooser, filename):
                return None

        if not self._file_writable(file_chooser, filename):
            return None
        return filename

    def _save_image_finished_callback(
        self, response: Response, uuids: list[str]
    ) -> None:
        filename = cast("SaveOptions", response.request.args[0])["path"]
        self.post_process_progress.finish(response)
        self.slist.thread.send("set_saved", uuids)
        if self.settings.get("view files toggle"):
            w = len(uuids)
            if w > 1:
                for i in range(1, w + 1):
                    launch_default_for_file(filename % (i))
            else:
                launch_default_for_file(filename)

        logger.debug("Finished saving %s", filename)

    @override
    def _update_post_save_hooks(self) -> None:
        """Update the post-save hooks."""
        if cast("SaveDialog | None", self._windowi) is not None:
            if hasattr(self._windowi, "comboboxpsh"):
                # empty combobox
                for _i in range(1, self._windowi.comboboxpsh.get_num_rows() + 1):
                    self._windowi.comboboxpsh.remove(0)

            else:
                # create it
                cast(
                    "SaveDialog", cast("object", self._windowi)
                ).comboboxpsh = DropDown()

            # fill it again
            for tool in cast("list[str]", self.settings["user_defined_tools"]):
                if not re.search(r"%o", tool, re.MULTILINE | re.DOTALL | re.VERBOSE):
                    self._windowi.comboboxpsh.append_text(tool)

            # Gtk.DropDown shows the first tool when none is active, so make the
            # displayed tool the active one.
            if self._windowi.comboboxpsh.get_num_rows() > 0:
                self._windowi.comboboxpsh.set_active(0)
                if self.settings["current_psh"] is not None:
                    self._windowi.comboboxpsh.set_active_by_text(
                        self.settings["current_psh"]
                    )
            else:
                self.settings["current_psh"] = None

    def print_dialog(
        self, _action: Gio.SimpleAction, _param: GLib.Variant | None
    ) -> None:
        """Print."""
        self._chdir_cwd()
        print_op = PrintOperation(settings=self.print_settings, slist=self.slist)
        res = print_op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)
        if res == Gtk.PrintOperationResult.APPLY:
            self.print_settings = print_op.get_print_settings()
        os.chdir(self.session.name)

    def quit_app(self, _action: Gio.SimpleAction, _param: GLib.Variant | None) -> None:
        """Handle the quit action for the application."""
        if self._can_quit():
            self.get_application().quit()

    def _can_quit(self) -> bool:
        """Remove temporary files, note window state, save settings and quit."""
        if not self._pages_saved(
            _("Some pages have not been saved.\nDo you really want to quit?")
        ):
            return False

        # Make sure that we are back in the start directory,
        # otherwise we can't delete the temp dir.
        self._chdir_cwd()

        # Remove temporary files and session db
        self._remove_session_files()
        # Write window state to settings. GTK4's get_size() takes an
        # orientation, so use get_width()/get_height() instead; windows cannot
        # be positioned in GTK4, so no position is stored. A hidden window
        # reports width/height as 0 once it is hidden, so the scan dialog
        # persists the size it captured in hide(), falls back to a live read
        # when it is still open, and never overwrites a saved size with zeros.
        self.settings["window_width"] = self.get_width()
        self.settings["window_height"] = self.get_height()
        self.settings["thumb panel"] = self._hpaned.get_position()
        if self.settings.get("viewer_tools") == "horizontal":
            self.settings["split panel h"] = self._hpanei.get_position()
        elif self.settings.get("viewer_tools") == "vertical":
            self.settings["split panel v"] = self._vpanei.get_position()
        if self._windows:
            size = getattr(self._windows, "_last_window_size", None)
            if size is None:  # dialog still open: read its live size
                size = (self._windows.get_width(), self._windows.get_height())
            if size[0] and size[1]:  # never clobber a saved size with a zero
                self.settings["scan_window_width"] = size[0]
                self.settings["scan_window_height"] = size[1]
            logger.info("Killing Sane thread(s)")
            self._windows.thread.quit()

        # Write config file
        if not (
            getattr(self, "_config_load_warnings", None)
            and not getattr(self, "_config_warnings_acknowledged", True)
        ):
            config.write_config(cast("str", self._configfile), self.settings)
        logger.info("Killing document thread(s)")
        self.slist.thread.quit()
        logger.debug("Quitting")

        # remove lock
        fcntl.lockf(cast("TextIO", self._lockfd), fcntl.LOCK_UN)

        return True

    def _remove_session_files(self) -> None:
        """Remove the current temporary session directory and database."""
        session_path = pathlib.Path(self.session.name)
        for file in list(session_path.glob("*")) + list(
            session_path.parent.glob(session_path.name + ".sdb*")
        ):
            # SQLite may remove a -wal or -shm file as it closes, so a file
            # listed by glob can already be gone by the time it is removed.
            file.unlink(missing_ok=True)
        session_path.rmdir()

    @override
    def _restart(self) -> None:
        """Restart the application."""
        self._can_quit()
        os.execv(  # noqa: S606 - execv replaces this process; no shell is involved
            sys.executable, ["python", *sys.argv]
        )

    @override
    def _pages_saved(self, message: str) -> bool:
        """Check that all pages have been saved."""
        if not self.slist.thread.pages_saved():
            response = self._ask_question(
                parent=self,
                type="question",
                buttons=Gtk.ButtonsType.OK_CANCEL,
                text=message,
                store_response=True,
                stored_responses=[Gtk.ResponseType.OK],
            )
            if response != Gtk.ResponseType.OK:
                return False
        return True

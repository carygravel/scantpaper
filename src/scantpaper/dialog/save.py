"""subclass dialog for save options."""

from __future__ import annotations

import datetime as dt
import re
from typing import cast

import gi

from scantpaper.const import _LOCAL_TZ, DIALOG_ROW_SPACING, MAX_DPI
from scantpaper.dependencies import jbig2_available
from scantpaper.dialog import Dialog
from scantpaper.dropdown import DropDown
from scantpaper.entry_completion import EntryCompletion
from scantpaper.gobject import property_
from scantpaper.helpers import icon_button, pack_box
from scantpaper.i18n import _
from scantpaper.metadata import SUGGESTION_KEYS, PageText, suggest_metadata

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GLib,
    GObject,
    Gtk,
)

ENTRY_WIDTH_DATE = 10
DOUBLE_CLICK_PRESSES = 2
ENTRY_WIDTH_DATETIME = 19
_DATETIME = dt.datetime
IMAGE_TYPES = [
    ("pdf", _("PDF"), _("Portable Document Format")),
    ("gif", _("GIF"), _("CompuServe graphics interchange format")),
    ("jpg", _("JPEG"), _("Joint Photographic Experts Group JFIF format")),
    ("png", _("PNG"), _("Portable Network Graphics")),
    ("pnm", _("PNM"), _("Portable anymap")),
    ("ps", _("PS"), _("Postscript")),
    ("tif", _("TIFF"), _("Tagged Image File Format")),
    ("txt", _("Text"), _("Plain text")),
    ("hocr", _("hOCR"), _("hOCR markup language")),
    ("sdb", _("Session"), _("scantpaper session database")),
    ("prependpdf", _("Prepend to PDF"), _("Prepend to an existing PDF")),
    ("appendpdf", _("Append to PDF"), _("Append to an existing PDF")),
    ("djvu", _("DjVu"), _("Deja Vu")),
]
PDF_COMPRESSION_ALGS = [
    (
        "auto",
        _("Automatic"),
        _("Let scantpaper which type of compression to use."),
    ),
    ("g4", _("G4"), _("Compress output with CCITT Group 4 encoding.")),
    ("png", _("Flate"), _("Compress output with flate encoding.")),
    ("jpg", _("JPEG"), _("Compress output with JPEG (DCT) encoding.")),
    ("jp2", _("JPEG 2000"), _("Compress output with JPEG 2000 encoding.")),
]
# Row before which the availability-gated JBIG2 entry is inserted.
_JBIG2_ALG_INDEX = 2


def pdf_compression_algs() -> list[tuple[str, str, str]]:
    """Return the PDF compression choices for this system.

    The JBIG2 entry is added after Group 4 only when its encoder is
    installed; without it the option cannot be honoured.
    """
    algs = list(PDF_COMPRESSION_ALGS)
    if jbig2_available():
        algs.insert(
            _JBIG2_ALG_INDEX,
            ("jb2", _("JBIG2"), _("Compress output with JBIG2 encoding.")),
        )
    return algs


PS_BACKENDS = [
    (
        "libtiff",
        _("LibTIFF"),
        _("Use LibTIFF (tiff2ps) to create Postscript files from TIFF."),
    ),
    (
        "pdf2ps",
        _("Ghostscript"),
        _("Use Ghostscript (pdf2ps) to create Postscript files from PDF."),
    ),
    (
        "pdftops",
        _("Poppler"),
        _("Use Poppler (pdftops) to create Postscript files from PDF."),
    ),
]
TIFF_COMPRESSION_ALGS = [
    ("lzw", _("LZW"), _("Compress output with Lempel-Ziv & Welch encoding.")),
    (
        "zip",
        _("Zip"),
        _("Compress output with deflate encoding."),
    ),  # jpeg rather than jpg needed here because tiffcp uses -c jpeg
    ("jpeg", _("JPEG"), _("Compress output with JPEG encoding.")),
    ("packbits", _("Packbits"), _("Compress output with Packbits encoding.")),
    ("g3", _("G3"), _("Compress output with CCITT Group 3 encoding.")),
    ("g4", _("G4"), _("Compress output with CCITT Group 4 encoding.")),
    ("none", _("None"), _("Use no compression algorithm on output.")),
]


class Save(Dialog):
    """subclass dialog for save options."""

    _meta_datetime = None
    _meta_datetime_widget = None
    _ocr_pending = False
    _ocr_request_id = 0

    @property_(type=object)
    def meta_datetime(self) -> dt.datetime | dt.date | None:
        """Datetime object for document date."""
        if self.meta_now_widget.get_active():
            return dt.datetime.now(_LOCAL_TZ)
        if (
            self._meta_datetime_widget is not None
            and self._meta_specify_widget.get_active()
        ):
            text = self._meta_datetime_widget.get_text()
            if text:
                try:
                    return self._resolve_meta_datetime(dt.datetime.fromisoformat(text))
                except (ValueError, TypeError):
                    pass
        return cast("dt.date | None", (self._meta_datetime))

    def _resolve_meta_datetime(self, parsed: dt.datetime) -> dt.datetime | dt.date:
        """Resolve parsed text against the existing metadata datetime."""
        existing = self._meta_datetime
        result = parsed if self.include_time else parsed.date()
        if existing is not None:
            if self.include_time:
                result = existing
            else:
                old_date = existing.date() if hasattr(existing, "hour") else existing
                if parsed.date() == old_date:
                    result = existing
                elif hasattr(existing, "hour"):
                    result = parsed
                elif hasattr(existing, "day"):
                    result = parsed.date()
        return cast("dt.date", (result))

    @meta_datetime.setter
    def meta_datetime(self, newval: dt.datetime | dt.date | None) -> None:
        if newval != self._meta_datetime:
            self._meta_datetime = newval
            if self._meta_datetime_widget is not None:
                self._meta_datetime_widget.get_buffer().set_text(
                    newval.isoformat(sep=" ")
                    if isinstance(newval, _DATETIME)
                    else newval.isoformat(),
                    -1,
                )

    select_datetime = GObject.Property(
        type=bool,
        default=False,
        nick="Select datetime",
        blurb="TRUE = show datetime entry, FALSE = now/today",
    )
    _include_time = False

    @property_(type=bool, default=False)
    def include_time(self) -> bool:
        """Whether to allow the time, as well as the date, to be entered."""
        return self._include_time

    @include_time.setter
    def include_time(self, newval: bool) -> None:
        if newval != self._include_time:
            self._on_toggle_include_time(newval=newval)
            self._include_time = newval

    _meta_title: str = ""
    _meta_title_widget = None
    _meta_title_suggestions = None

    @property_(type=str, default="")
    def meta_title(self) -> str:
        """Title metadata."""
        if self._meta_title_widget is None:
            return self._meta_title
        return cast("str", (self._meta_title_widget.get_text()))

    @meta_title.setter
    def meta_title(self, newval: str) -> None:
        self._meta_title = newval
        if self._meta_title_widget is not None:
            self._meta_title_widget.set_text(newval)
            self._meta_title_widget.add_to_suggestions([newval])

    @property_(type=object)
    def meta_title_suggestions(self) -> list[str]:
        """Array of title metadata suggestions, used by entry completion widget."""
        if self._meta_title_widget is None:
            return cast("list[str]", (self._meta_title_suggestions or []))
        return cast("list[str]", (self._meta_title_widget.get_suggestions()))

    @meta_title_suggestions.setter
    def meta_title_suggestions(self, newval: list[str]) -> None:
        self._meta_title_suggestions = newval
        if self._meta_title_widget is not None:
            self._meta_title_widget.set_suggestions(newval)

    _meta_author: str = ""
    _meta_author_widget = None
    _meta_author_suggestions = None

    @property_(type=str, default="")
    def meta_author(self) -> str:
        """Return the author metadata."""
        if self._meta_author_widget is None:
            return self._meta_author
        return cast("str", (self._meta_author_widget.get_text()))

    @meta_author.setter
    def meta_author(self, newval: str) -> None:
        self._meta_author = newval
        if self._meta_author_widget is not None:
            self._meta_author_widget.set_text(newval)
            self._meta_author_widget.add_to_suggestions([newval])

    @property_(type=object)
    def meta_author_suggestions(self) -> list[str]:
        """Array of author metadata suggestions, used by entry completion widget."""
        if self._meta_author_widget is None:
            return cast("list[str]", (self._meta_author_suggestions or []))
        return cast("list[str]", (self._meta_author_widget.get_suggestions()))

    @meta_author_suggestions.setter
    def meta_author_suggestions(self, newval: list[str]) -> None:
        self._meta_author_suggestions = newval
        if self._meta_author_widget is not None:
            self._meta_author_widget.set_suggestions(newval)

    _meta_subject: str = ""
    _meta_subject_widget = None
    _meta_subject_suggestions = None

    @property_(type=str, default="")
    def meta_subject(self) -> str:
        """Subject metadata."""
        if self._meta_subject_widget is None:
            return self._meta_subject
        return cast("str", (self._meta_subject_widget.get_text()))

    @meta_subject.setter
    def meta_subject(self, newval: str) -> None:
        self._meta_subject = newval
        if self._meta_subject_widget is not None:
            self._meta_subject_widget.set_text(newval)
            self._meta_subject_widget.add_to_suggestions([newval])

    @property_(type=object)
    def meta_subject_suggestions(self) -> list[str]:
        """Array of subject metadata suggestions, used by entry completion widget."""
        if self._meta_subject_widget is None:
            return cast("list[str]", (self._meta_subject_suggestions or []))
        return cast("list[str]", (self._meta_subject_widget.get_suggestions()))

    @meta_subject_suggestions.setter
    def meta_subject_suggestions(self, newval: list[str]) -> None:
        self._meta_subject_suggestions = newval
        if self._meta_subject_widget is not None:
            self._meta_subject_widget.set_suggestions(newval)

    _meta_keywords: str = ""
    _meta_keywords_widget = None
    _meta_keywords_suggestions = None

    @property_(type=str, default="")
    def meta_keywords(self) -> str:
        """Keyword metadata."""
        if self._meta_keywords_widget is None:
            return self._meta_keywords
        return cast("str", (self._meta_keywords_widget.get_text()))

    @meta_keywords.setter
    def meta_keywords(self, newval: str) -> None:
        self._meta_keywords = newval
        if self._meta_keywords_widget is not None:
            self._meta_keywords_widget.set_text(newval)
            self._meta_keywords_widget.add_to_suggestions([newval])

    @property_(type=object)
    def meta_keywords_suggestions(self) -> list[str]:
        """Array of keyword metadata suggestions, used by entry completion widget."""
        if self._meta_keywords_widget is None:
            return cast("list[str]", (self._meta_keywords_suggestions or []))
        return cast("list[str]", (self._meta_keywords_widget.get_suggestions()))

    @meta_keywords_suggestions.setter
    def meta_keywords_suggestions(self, newval: list[str]) -> None:
        self._meta_keywords_suggestions = newval
        if self._meta_keywords_widget is not None:
            self._meta_keywords_widget.set_suggestions(newval)

    image_types = GObject.Property(
        type=object,
        nick="Array of available image types",
        blurb="To allow djvu, pdfunite dependencies to be optional",
    )
    image_type = GObject.Property(
        type=str,
        default="pdf",
        nick="Image type",
        blurb="Currently selected image type",
    )
    ps_backends = GObject.Property(
        type=object, nick="PS backends", blurb="Array of available postscript backends"
    )
    ps_backend = GObject.Property(
        type=str,
        default="pdftops",
        nick="PS backend",
        blurb="Currently selected postscript backend",
    )
    tiff_compression = GObject.Property(
        type=str,
        default=None,
        nick="TIFF compression",
        blurb="Currently selected TIFF compression method",
    )
    jpeg_quality = GObject.Property(
        type=int,
        minimum=1,
        maximum=100,
        default=75,
        nick="JPEG quality",
        blurb="Affects the compression level of JPEG encoding",
    )
    downsample_dpi = GObject.Property(
        type=float,
        minimum=1,
        maximum=MAX_DPI,
        default=150,
        nick="Downsample DPI",
        blurb="Resolution to use when downsampling",
    )
    downsample = GObject.Property(
        type=bool, default=False, nick="Downsample", blurb="Whether to downsample"
    )
    pdf_compression = GObject.Property(
        type=str,
        default="auto",
        nick="PDF compression",
        blurb="Currently selected PDF compression method",
    )
    can_encrypt_pdf = GObject.Property(
        type=bool,
        default=False,
        nick="Can encrypt PDF",
        blurb="Backend is capable of encrypting the PDF",
    )
    pdf_user_password = GObject.Property(
        type=str, default=None, nick="PDF user password", blurb="PDF user password"
    )
    page_text_provider = GObject.Property(
        type=object,
        default=None,
        nick="Page text provider",
        blurb="Callable returning the current page range's text layers",
    )
    ocr_language = GObject.Property(
        type=str,
        default=None,
        nick="OCR language",
        blurb="Tesseract language specification used for date parsing",
    )
    metadata_error_callback = GObject.Property(
        type=object,
        default=None,
        nick="Metadata error callback",
        blurb="Callback for errors raised while suggesting metadata",
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise ."""
        super().__init__(*args, **kwargs)
        box = self.get_content_area()

        # it needs its own box to be able to hide it if necessary
        self._meta_box_widget = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        box.append(self._meta_box_widget)

        # Frame for metadata
        frame = Gtk.Frame(label=_("Document Metadata"))
        pack_box(self._meta_box_widget, frame, expand=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING)
        frame.set_child(box)

        # grid to align widgets
        grid = Gtk.Grid()
        row = 0
        pack_box(box, grid, expand=True)

        # Date/time
        frame = Gtk.Frame(label=_("Date/Time"))
        grid.attach(frame, 0, row, 2, 1)
        row += 1
        frame.set_hexpand(True)
        vboxdt = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        frame.set_child(vboxdt)

        # GTK4 has no Gtk.RadioButton: grouped Gtk.CheckButtons behave like
        # radio buttons. The first button sets the group leader.
        # Now button
        self.meta_now_widget = Gtk.CheckButton.new_with_label(_("Now"))
        self.meta_now_widget.set_tooltip_text(_("Use current date and time"))
        pack_box(vboxdt, self.meta_now_widget, expand=True)
        # GTK3 made the first radio button of a group active by default;
        # grouped check buttons in GTK4 do not, so activate it explicitly.
        self.meta_now_widget.set_active(True)

        # Specify button
        self._meta_specify_widget = Gtk.CheckButton.new_with_label(_("Specify"))
        self._meta_specify_widget.set_group(self.meta_now_widget)
        self._meta_specify_widget.set_tooltip_text(_("Specify date and time"))
        pack_box(vboxdt, self._meta_specify_widget, expand=True)
        hboxe = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        self._meta_specify_widget.connect(
            "toggled", self._clicked_specify_date_button, hboxe
        )
        self._meta_datetime_widget = Gtk.Entry()
        self._meta_datetime_widget.set_activates_default(True)
        self._meta_datetime_widget.set_tooltip_text(_("Year-Month-Day"))
        self._meta_datetime_widget.set_alignment(1.0)  # Right justify
        self._meta_datetime_widget.get_buffer().connect(
            "inserted-text", self._inserted_text_handler
        )
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self._datetime_focus_out_callback)
        self._meta_datetime_widget.add_controller(focus_controller)
        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self._date_key_pressed)
        self._meta_datetime_widget.add_controller(key_controller)
        button = icon_button(
            "document-properties-symbolic", _("Select date with calendar")
        )
        button.connect("clicked", self._clicked_edit_date_button)
        pack_box(vboxdt, hboxe, expand=True)
        hboxe.prepend(button)
        hboxe.prepend(self._meta_datetime_widget)

        # Don't show these widgets when the window is shown
        hboxe.set_visible(False)
        self._meta_specify_widget.set_active(self.select_datetime)
        self._add_metadata_widgets(grid, row)
        self._on_toggle_include_time(newval=self.include_time)

        # set this after self._meta_specify_widget.set_active() to prevent
        # meta_now_widget overwriting it
        if self.meta_datetime is not None and self.meta_datetime != "":
            self._meta_datetime_widget.get_buffer().set_text(
                (
                    cast("dt.datetime", self.meta_datetime).isoformat(sep=" ")
                    if hasattr(self.meta_datetime, "hour")
                    else self.meta_datetime.isoformat()
                ),
                -1,
            )

    def _clicked_specify_date_button(
        self, widget: Gtk.CheckButton, hboxe: Gtk.Box
    ) -> None:
        if widget.get_active():
            hboxe.set_visible(True)
            self.select_datetime = True
        else:
            hboxe.set_visible(False)
            self.select_datetime = False

    def _datetime_focus_out_callback(
        self, _controller: Gtk.EventControllerFocus
    ) -> None:
        text = self._meta_datetime_widget.get_text()
        if text not in [None, ""]:
            self.meta_datetime = dt.datetime.fromisoformat(text)

    def _clicked_edit_date_button(self, _widget: Gtk.Button) -> None:
        window_date = Dialog(
            transient_for=self,
            title=_("Select Date"),
        )
        vbox_date = window_date.get_content_area()
        window_date.set_resizable(False)
        calendar = Gtk.Calendar()

        # Update the date from the entry before showing the calendar
        # This uses the property getter which reads from the widget
        current_date = self.meta_datetime
        if current_date:
            calendar.select_day(
                GLib.DateTime.new_local(
                    current_date.year, current_date.month, current_date.day, 0, 0, 0
                )
            )
        calendar_s = None

        def calendar_day_selected_callback(_widget: Gtk.Calendar) -> None:
            gdate = calendar.get_date()
            self.meta_datetime = dt.datetime(
                gdate.get_year(),
                gdate.get_month(),
                gdate.get_day_of_month(),
                tzinfo=_LOCAL_TZ,
            )

        calendar_s = calendar.connect("day-selected", calendar_day_selected_callback)

        # GTK4 removed the "day-selected-double-click" signal; use a click
        # gesture instead and close the dialog on a second click.
        def calendar_double_click_callback(
            _gesture: Gtk.GestureClick, n_press: int, _x: float, _y: float
        ) -> None:
            if n_press == DOUBLE_CLICK_PRESSES:
                calendar_day_selected_callback(calendar)
                window_date.destroy()

        double_click = Gtk.GestureClick()
        double_click.connect("pressed", calendar_double_click_callback)
        calendar.add_controller(double_click)
        vbox_date.append(calendar)
        calendar.set_vexpand(True)
        today_b = Gtk.Button(label=_("Today"))

        def today_clicked_callback(_widget: Gtk.Button) -> None:
            today = dt.datetime.now(_LOCAL_TZ).date()

            # block and unblock signal, and update entry manually
            # to remove possibility of race conditions
            calendar.handler_block(calendar_s)
            calendar.select_day(
                GLib.DateTime.new_local(today.year, today.month, today.day, 0, 0, 0)
            )
            calendar.handler_unblock(calendar_s)
            self._meta_datetime_widget.get_buffer().set_text(today.isoformat(), -1)

        today_b.connect("clicked", today_clicked_callback)
        vbox_date.append(today_b)
        today_b.set_vexpand(True)
        window_date.present()

    def _inserted_text_handler(
        self, buffer: Gtk.EntryBuffer, position: int, string: str, _length: int
    ) -> None:
        """Keep only date characters in the date entry.

        Connected to ``Gtk.EntryBuffer::inserted-text`` rather than
        ``Gtk.Editable::insert-text``: PyGObject's marshalling of the latter
        raises a GLib critical when the entry is changed programmatically.
        """
        if self.include_time:
            allowed = re.search(r"^[\d\-: ]+$", string, re.ASCII)
        else:
            allowed = re.search(r"^[\d\-]+$", string[:ENTRY_WIDTH_DATE], re.ASCII)
        widget = self._meta_datetime_widget
        if allowed:
            widget.set_position(position + len(string))
        else:
            buffer.delete_text(position, len(string))
            widget.set_position(position)

    def _date_key_pressed(
        self,
        _controller: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        """Step the date forward or back when ``+`` or ``-`` is pressed."""
        if keyval not in (
            Gdk.KEY_plus,
            Gdk.KEY_KP_Add,
            Gdk.KEY_minus,
            Gdk.KEY_KP_Subtract,
        ):
            return False
        text = self._meta_datetime_widget.get_text()
        width = ENTRY_WIDTH_DATETIME if self.include_time else ENTRY_WIDTH_DATE
        if len(text) != width:
            return False
        day_offset = 1 if keyval in (Gdk.KEY_plus, Gdk.KEY_KP_Add) else -1
        try:
            date = dt.datetime.fromisoformat(text) + dt.timedelta(days=day_offset)
        except ValueError:
            return False
        self._meta_datetime_widget.set_text(date.isoformat(sep=" "))
        return True

    def _add_metadata_widgets(self, grid: Gtk.Grid, row: int) -> None:
        for name, label_text in [
            ("title", _("Title")),
            ("author", _("Author")),
            ("subject", _("Subject")),
            ("keywords", _("Keywords")),
        ]:
            hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
            grid.attach(hbox, 0, row, 1, 1)
            label = Gtk.Label(label=label_text)
            hbox.append(label)
            hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
            grid.attach(hbox, 1, row, 1, 1)
            row += 1
            setattr(
                self,
                f"_meta_{name}_widget",
                EntryCompletion(
                    getattr(self, f"meta_{name}"),
                    getattr(self, f"meta_{name}_suggestions"),
                ),
            )
            hbox.append(getattr(self, f"_meta_{name}_widget"))
            getattr(self, f"_meta_{name}_widget").set_hexpand(True)

        self._suggest_button = Gtk.Button(label=_("Suggest from OCR"))
        self._suggest_button.set_tooltip_text(
            _("Fill the metadata fields from the selected pages' OCR text")
        )
        self._suggest_button.connect("clicked", self._suggest_from_ocr_clicked)
        self._suggest_button.set_sensitive(self.page_text_provider is not None)
        grid.attach(self._suggest_button, 0, row, 2, 1)
        self.connect("notify::visible", self._ocr_visibility_changed)

    def _set_metadata_without_suggestion(self, name: str, value: str) -> None:
        """Set a metadata field without adding the value to its suggestions."""
        setattr(self, f"_meta_{name}", value)
        getattr(self, f"_meta_{name}_widget").set_text(value)

    def clear_metadata(self) -> None:
        """Clear pre-filled metadata without changing completion history."""
        for name in SUGGESTION_KEYS:
            self._set_metadata_without_suggestion(name, "")
        now = dt.datetime.now(_LOCAL_TZ)
        self._meta_datetime = now
        self._meta_datetime_widget.get_buffer().set_text(
            now.isoformat(sep=" ") if self.include_time else now.date().isoformat(),
            -1,
        )
        self.meta_now_widget.set_active(True)
        self.select_datetime = False

    def _suggest_from_ocr_clicked(self, _button: Gtk.Button) -> None:
        """Request the page text and fill the metadata fields from it."""
        provider = self.page_text_provider
        if provider is None or self._ocr_pending:
            return
        self._ocr_pending = True
        self._suggest_button.set_sensitive(False)
        self._ocr_request_id += 1
        request_id = self._ocr_request_id

        def _finish() -> None:
            self._ocr_pending = False
            self._suggest_button.set_sensitive(True)

        def _finished(layers: list[str | None]) -> None:
            # Hiding the dialog advances the id, so a late result is discarded.
            if request_id != self._ocr_request_id:
                return
            _finish()
            self._apply_ocr_suggestions(layers)

        def _error(*args: object) -> None:
            if request_id != self._ocr_request_id:
                return
            _finish()
            if self.metadata_error_callback is not None:
                self.metadata_error_callback(*args)

        provider(
            self.page_range,
            finished_callback=_finished,
            error_callback=_error,
        )

    def _apply_ocr_suggestions(self, layers: list[str | None]) -> None:
        """Apply the extraction result to the metadata widgets."""
        pages = [
            PageText(
                text_layer=layer,
                is_first=index == 0,
                is_last=index == len(layers) - 1,
            )
            for index, layer in enumerate(layers)
        ]
        suggestions = suggest_metadata(
            pages,
            language=self.ocr_language,
            suggestions={
                "title-suggestions": self.meta_title_suggestions,
                "author-suggestions": self.meta_author_suggestions,
                "subject-suggestions": self.meta_subject_suggestions,
                "keywords-suggestions": self.meta_keywords_suggestions,
            },
        )
        if not suggestions.has_ocr_text:
            self._show_no_ocr_message()
            return
        for name in SUGGESTION_KEYS:
            value = getattr(suggestions, name)
            if value:
                self._set_metadata_without_suggestion(name, value)
        if suggestions.date is not None:
            self._meta_specify_widget.set_active(True)
            self.meta_datetime = suggestions.date
            self._meta_datetime_widget.get_buffer().set_text(
                suggestions.date.isoformat(), -1
            )

    def _show_no_ocr_message(self) -> None:
        """Tell the user that the selected pages have no OCR text."""
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            destroy_with_parent=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text=_("No OCR text was found in the selected pages."),
        )
        dialog.connect("response", lambda widget, _response: widget.destroy())
        dialog.present()

    def _ocr_visibility_changed(
        self, _dialog: Gtk.Widget, _param: GObject.ParamSpec
    ) -> None:
        """Invalidate a pending request when the dialog is hidden."""
        if not self.get_visible():
            self._ocr_request_id += 1
            self._ocr_pending = False
            self._suggest_button.set_sensitive(True)

    def _on_toggle_include_time(self, *, newval: bool) -> None:
        if hasattr(self, "_meta_box_widget"):
            if newval:
                self.meta_now_widget.set_label(_("Now"))
                self.meta_now_widget.set_tooltip_text(_("Use current date and time"))
                self._meta_datetime_widget.set_max_length(ENTRY_WIDTH_DATETIME)
                self._meta_datetime_widget.get_buffer().set_text(
                    self._meta_datetime_widget.get_text() + " 00:00:00", -1
                )
            else:
                self.meta_now_widget.set_label(_("Today"))
                self.meta_now_widget.set_tooltip_text(_("Use today's date"))
                self._meta_datetime_widget.set_max_length(ENTRY_WIDTH_DATE)

    def add_image_type(self) -> None:
        """Add image type dropdown."""
        vbox = self.get_content_area()

        # Image type ComboBox
        hboxi = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hboxi)
        label = Gtk.Label(label=_("Document type"))
        hboxi.append(label)
        combobi = DropDown(data=filter_table(IMAGE_TYPES, self.image_types))
        hboxi.append(combobi)

        # Postscript backend
        hboxps = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hboxps)
        hboxps.set_vexpand(True)
        label = Gtk.Label(label=_("Postscript backend"))
        hboxps.append(label)
        combops = DropDown(data=filter_table(PS_BACKENDS, self.ps_backends))

        def ps_backend_changed_callback(_widget: DropDown) -> None:
            self.ps_backend = combops.get_active_index()

        combops.connect("changed", ps_backend_changed_callback)
        combops.set_active_index(
            "pdftops" if self.ps_backend is None else self.ps_backend
        )
        hboxps.append(combops)
        combops.set_hexpand(True)

        # Compression ComboBox
        hboxc = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hboxc)
        label = Gtk.Label(label=_("Compression"))
        hboxc.append(label)

        # Set up quality spinbutton here
        # so that it can be shown or hidden by callback
        hboxtq, _spinbuttontq = self.add_quality_spinbutton(vbox)

        # Fill compression ComboBox
        combobtc = DropDown(data=TIFF_COMPRESSION_ALGS)

        def tiff_compression_changed_callback(_widget: DropDown) -> None:
            self.tiff_compression = combobtc.get_active_index()
            if self.tiff_compression == "jpeg":
                hboxtq.set_visible(True)
            else:
                hboxtq.set_visible(False)

        combobtc.connect("changed", tiff_compression_changed_callback)
        combobtc.set_active_index(self.tiff_compression)
        hboxc.append(combobtc)

        # PDF options
        vboxp, hboxpq = self.add_pdf_options()
        combobi.connect(
            "changed",
            self._image_type_changed_callback,
            [
                vboxp,
                hboxpq,
                hboxc,
                hboxtq,
                hboxps,
            ],
        )
        self.present()
        hboxc.set_visible(False)
        hboxtq.set_visible(False)
        hboxps.set_visible(False)
        combobi.set_active_index(self.image_type)

    def _image_type_changed_callback(
        self, widget: DropDown, data: list[Gtk.Widget]
    ) -> None:
        (
            vboxp,
            hboxpq,
            hboxc,
            hboxtq,
            hboxps,
        ) = data
        self.image_type = cast("str", widget.get_active_index())
        if re.search(r"pdf", self.image_type):
            self._pdf_selected_callback(data)
        elif self.image_type == "djvu":
            self._meta_box_widget.set_visible(True)
            hboxc.set_visible(False)
            vboxp.set_visible(False)
            hboxpq.set_visible(False)
            hboxtq.set_visible(False)
            hboxps.set_visible(False)
        elif self.image_type == "tif":
            hboxc.set_visible(True)
            self._meta_box_widget.set_visible(False)
            vboxp.set_visible(False)
            hboxpq.set_visible(False)
            if self.tiff_compression == "jpeg":
                hboxtq.set_visible(True)
            else:
                hboxtq.set_visible(False)
            hboxps.set_visible(False)
        elif self.image_type == "ps":
            hboxc.set_visible(False)
            self._meta_box_widget.set_visible(False)
            vboxp.set_visible(False)
            hboxpq.set_visible(False)
            hboxtq.set_visible(False)
            hboxps.set_visible(True)
        elif self.image_type == "jpg":
            self._meta_box_widget.set_visible(False)
            hboxc.set_visible(False)
            vboxp.set_visible(False)
            hboxpq.set_visible(False)
            hboxtq.set_visible(True)
            hboxps.set_visible(False)
        else:
            self._meta_box_widget.set_visible(False)
            vboxp.set_visible(False)
            hboxc.set_visible(False)
            hboxpq.set_visible(False)
            hboxtq.set_visible(False)
            hboxps.set_visible(False)

    def _pdf_selected_callback(self, data: list[Gtk.Widget]) -> None:
        (
            vboxp,
            hboxpq,
            hboxc,
            hboxtq,
            hboxps,
        ) = data
        vboxp.set_visible(True)
        hboxc.set_visible(False)
        hboxtq.set_visible(False)
        hboxps.set_visible(False)
        if self.image_type == "pdf":
            self._meta_box_widget.set_visible(True)
        else:  # don't show metadata for pre-/append to pdf
            self._meta_box_widget.set_visible(False)

        if self.pdf_compression in ("jpg", "jp2"):
            hboxpq.set_visible(True)
        else:
            hboxpq.set_visible(False)

    def add_quality_spinbutton(self, vbox: Gtk.Box) -> tuple[Gtk.Box, Gtk.SpinButton]:
        """Set up quality spinbutton here so that it can be shown or hidden by callback."""
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        hbox.set_vexpand(True)
        label = Gtk.Label(label=_("Quality"))
        hbox.append(label)
        spinbutton = Gtk.SpinButton.new_with_range(1, 100, 1)
        spinbutton.set_value(self.jpeg_quality)
        hbox.append(spinbutton)
        return hbox, spinbutton

    def add_pdf_options(self) -> tuple[Gtk.Box, Gtk.Box]:
        """Add pdf options."""
        # pack everything in one vbox to be able to show/hide them all at once
        vboxp = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        vbox = self.get_content_area()
        vbox.append(vboxp)

        self._add_pdf_downsample_options(vboxp)

        # Compression ComboBox
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vboxp.append(hbox)
        hbox.set_vexpand(True)
        label = Gtk.Label(label=_("Compression"))
        hbox.append(label)

        # Set up quality spinbutton here so that it can be shown or hidden by callback
        hboxq, spinbuttonq = self.add_quality_spinbutton(vboxp)
        combob = DropDown(data=pdf_compression_algs())
        combob.connect("changed", self._pdf_compression_changed_callback, hboxq)

        def jpg_quality_changed_callback(_widget: Gtk.SpinButton) -> None:
            self.jpeg_quality = int(spinbuttonq.get_value())

        spinbuttonq.connect("value-changed", jpg_quality_changed_callback)
        hbox.append(combob)

        if self.can_encrypt_pdf:
            passb = Gtk.Button(label=_("Encrypt PDF"))
            vboxp.append(passb)
            passb.set_vexpand(True)
            passb.connect("clicked", self._encrypt_clicked_callback)

        vboxp.set_visible(True)
        hboxq.set_visible(False)
        vboxp.set_visible(False)

        # do this after the widgets are built to make sure child widgets are
        # shown when the parent is re-shown.
        combob.set_active_index(self.pdf_compression)
        return vboxp, hboxq

    def _add_pdf_downsample_options(self, vboxp: Gtk.Box) -> None:
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vboxp.append(hbox)
        button = Gtk.CheckButton(label=_("Downsample to"))
        hbox.append(button)
        spinbutton = Gtk.SpinButton.new_with_range(1, MAX_DPI, 1)
        spinbutton.set_value(self.downsample_dpi)
        label = Gtk.Label(label=_("ppi"))
        hbox.append(spinbutton)
        hbox.append(label)

        def downsample_toggled_callback(_widget: Gtk.CheckButton) -> None:
            self.downsample = button.get_active()
            spinbutton.set_sensitive(self.downsample)

        button.connect("toggled", downsample_toggled_callback)

        def downsample_dpi_changed_callback(_widget: Gtk.SpinButton) -> None:
            self.downsample_dpi = spinbutton.get_value()

        spinbutton.connect("value-changed", downsample_dpi_changed_callback)
        spinbutton.set_sensitive(self.downsample)
        button.set_active(self.downsample)

    def _pdf_compression_changed_callback(
        self, widget: DropDown, hboxq: Gtk.Box
    ) -> None:
        self.pdf_compression = widget.get_active_index()
        if self.pdf_compression in ("jpg", "jp2"):
            hboxq.set_visible(True)
        else:
            hboxq.set_visible(False)

    def _encrypt_clicked_callback(self, _widget: Gtk.Button) -> None:
        passwin = Dialog(
            transient_for=self,
            title=_("Set password"),
        )
        passwin.set_modal(True)
        passvbox = passwin.get_content_area()
        grid = Gtk.Grid()
        row = 0
        passvbox.append(grid)
        grid.set_vexpand(True)
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        label = Gtk.Label(label=_("User password"))
        hbox.append(label)
        grid.attach(hbox, 0, row, 1, 1)
        userentry = Gtk.Entry()
        if self.pdf_user_password:
            userentry.set_text(self.pdf_user_password)

        grid.attach(userentry, 1, row, 1, 1)
        row += 1

        def clicked_ok_callback() -> None:
            self.pdf_user_password = userentry.get_text()
            passwin.destroy()

        def clicked_cancel_callback() -> None:
            passwin.destroy()

        passwin.add_actions(
            [
                (_("_OK"), clicked_ok_callback),
                (_("_Cancel"), clicked_cancel_callback),
            ]
        )
        passwin.present()

    def update_config_dict(self, config: dict[str, object]) -> None:
        """Update config based from instance metadata."""
        for name in ["author", "title", "subject", "keywords"]:
            value = getattr(self, f"meta_{name}")
            config[name] = value
            suggestions = list(getattr(self, f"meta_{name}_suggestions"))
            if value and value not in suggestions:
                setattr(self, f"meta_{name}_suggestions", [*suggestions, value])
                suggestions = list(getattr(self, f"meta_{name}_suggestions"))
            config[f"{name}-suggestions"] = suggestions

        if self.meta_datetime is not None:
            # convert from date to datetime if necessary
            args = self.meta_datetime.timetuple()[:6]
            doc_datetime = dt.datetime(*args, tzinfo=_LOCAL_TZ)

            config["datetime offset"] = doc_datetime - dt.datetime.now(_LOCAL_TZ)

    def update_from_import_metadata(self, metadata: dict[str, object]) -> None:
        """Update instance from imported metadata."""
        for name in ["author", "title", "subject", "keywords", "datetime"]:
            if name in metadata:
                setattr(self, f"meta_{name}", metadata[name])


def filter_table(
    table: list[tuple[str, str, str]], types: list[str]
) -> list[tuple[str, str, str]]:
    """Filter table list by types."""
    return [row for row in table if row[0] in types]

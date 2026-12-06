"""The page controls for the Scan dialog."""

from __future__ import annotations

import contextlib
import logging
from typing import ClassVar

from gi.repository import GObject, Gtk

from scantpaper.comboboxtext import ComboBoxText
from scantpaper.const import DIALOG_ROW_SPACING
from scantpaper.dialog import Dialog
from scantpaper.gobject import property_
from scantpaper.helpers import pack_box, set_margins
from scantpaper.i18n import _
from scantpaper.scanner.options import Options
from scantpaper.scanner.profile import Profile

MAX_PAGES = 9999
MAX_INCREMENT = 99

logger = logging.getLogger(__name__)


class PageControls(Dialog):
    """The page controls for the Scan dialog."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "changed-num-pages": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "changed-page-number-start": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "changed-page-number-increment": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "changed-side-to-scan": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }
    _num_pages = 1
    max_pages = GObject.Property(
        type=int,
        minimum=-1,
        maximum=MAX_PAGES,
        default=0,
        nick="Maximum number of pages",
        blurb="Maximum number of pages that can be scanned before the "
        "last page of the document",
    )
    _batch_start = None  # page number the current facing batch starts at
    _batch_n = 0  # number of pages scanned in the current facing batch
    _page_number_start = 1
    _page_number_increment = 1
    _sided = "single"
    _side_to_scan = "facing"
    _document = None
    thread = None  # set by subclasses such as SaneScanDialog
    available_scan_options = Options([])
    allow_batch_flatbed = False
    ignore_duplex_capabilities = False
    # Whether the user explicitly chose All while the flatbed was selected.
    # It gates an unbounded flatbed batch, not a finite count.
    _flatbed_page_count_explicit = False
    # Last known source selection. None means "not read yet"; the safe
    # default for the page-count guard is flatbed.
    _flatbed_source_cached: bool | None = None
    adf_defaults_scan_all_pages = GObject.Property(
        type=bool,
        default=True,
        nick="Select # pages = all on selecting ADF",
        blurb="Select # pages = all on selecting ADF",
    )

    def flatbed_source_selected(self) -> bool:
        """Return the last known source selection, defaulting to flatbed."""
        return self._flatbed_source_cached is not False

    def _refresh_flatbed_source(self) -> bool:
        """Read the source once and cache it, keeping the last value on error."""
        options = self.available_scan_options
        if self.thread is None:
            return self.flatbed_source_selected()

        selected: bool | None = None
        with contextlib.suppress(Exception):
            selected = options.flatbed_selected(self.thread.get_option_value)
        if selected is None:
            logger.warning(
                "Could not read the scan source; keeping the last known value"
            )
            selected = self.flatbed_source_selected()

        self._flatbed_source_cached = selected
        return selected

    def _can_set_num_pages(self, newval: int) -> bool:
        """Return whether the page count is safe for the current source."""
        if newval == 1:
            return True
        # The facing pass of a double-sided workflow is deliberately open
        # ended; the reverse pass is bounded by the facing batch.
        if newval == 0 and self.sided == "double" and self.side_to_scan == "facing":
            return True
        if self.allow_batch_flatbed:
            return not (
                newval == 0
                and self._flatbed_source_cached is True
                and not self._flatbed_page_count_explicit
            )
        if self.thread is None or self.thread.device_handle is None:
            return False
        return not self.flatbed_source_selected()

    @property_(
        type=int,
        minimum=0,
        maximum=MAX_PAGES,
        default=1,
        nick="Number of pages",
        blurb="Number of pages to be scanned",
    )
    def num_pages(self) -> int:
        """Getter for num_pages attribute."""
        return self._num_pages

    @num_pages.setter
    def num_pages(self, newval: int) -> None:
        if newval == self._num_pages:
            return
        if self._can_set_num_pages(newval):
            self._num_pages = newval
            self.current_scan_options.add_frontend_option("num_pages", newval)
            self.emit("changed-num-pages", newval)

    @property_(
        type=int,
        minimum=1,
        maximum=MAX_PAGES,
        default=1,
        nick="Starting page number",
        blurb="Page number of first page to be scanned",
    )
    def page_number_start(self) -> int:
        """Getter for page_number_start attribute."""
        return self._page_number_start

    @page_number_start.setter
    def page_number_start(self, newval: int) -> None:
        self._page_number_start = newval
        self.emit("changed-page-number-start", newval)

    @property_(
        type=int,
        minimum=-MAX_INCREMENT,
        maximum=MAX_INCREMENT,
        default=1,
        nick="Page number increment",
        blurb="Amount to increment page number when scanning multiple pages",
    )
    def page_number_increment(self) -> int:
        """Getter for page_number_increment attribute."""
        return self._page_number_increment

    @page_number_increment.setter
    def page_number_increment(self, newval: int) -> None:
        self._page_number_increment = newval
        self.emit("changed-page-number-increment", newval)

    # TODO: now we can use an enum here, now supported by the python bindings
    # GObject.TypeModule.register_enum( 'Scantpaper::Dialog::Scan::Sided',
    #         ["single","double"] )
    @property_(
        type=str, default="single", nick="Sided", blurb="Either single or double"
    )
    def sided(self) -> str:
        """Getter for sided attribute."""
        return self._sided

    @sided.setter
    def sided(self, newval: str) -> None:
        self._sided = newval
        widget = self.buttons
        if newval == "double":
            widget = self.buttond
        else:
            # selecting single-sided also selects facing page.
            self.side_to_scan = "facing"
        widget.set_active(True)

    # TODO: now we can use an enum here, now supported by the python bindings
    # GObject.TypeModule.register_enum( 'Scantpaper::Dialog::Scan::Side',
    #         ["facing","reverse"] )
    @property_(type=object, nick="Side to scan", blurb="Either facing or reverse")
    def side_to_scan(self) -> str:
        """Getter for side_to_scan attribute."""
        return self._side_to_scan

    @side_to_scan.setter
    def side_to_scan(self, newval: str) -> None:
        if newval not in ["facing", "reverse"]:
            msg = f"Invalid value for side-to-scan: {newval}"
            raise ValueError(msg)
        self._side_to_scan = newval
        self.combobs.set_active(0 if newval == "facing" else 1)
        self.emit("changed-side-to-scan", newval)
        if newval == "facing":
            self._reset_batch()
        else:
            self._fix_batch()

    @property_(type=object, nick="Document", blurb="Document object for new scans")
    def document(self) -> object:
        """Getter for document attribute."""
        return self._document

    @document.setter
    def document(self, newval: object) -> None:
        self._document = newval

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise ."""
        super().__init__(*args, **kwargs)

        self.current_scan_options = Profile()

        # Notebook to collate options
        self.notebook = Gtk.Notebook()
        self.notebook.set_scrollable(True)
        pack_box(self.get_content_area(), self.notebook, expand=True)

        # Notebook page 1
        scwin = Gtk.ScrolledWindow()
        self.notebook.append_page(
            child=scwin, tab_label=Gtk.Label(label=_("Page Options"))
        )
        scwin.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self._notebook_pages = [
            Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                spacing=DIALOG_ROW_SPACING,
                valign=Gtk.Align.START,
            )
        ]
        set_margins(self._notebook_pages[0], 0)
        scwin.set_child(self._notebook_pages[0])

        # Frame for # pages
        self.framen = Gtk.Frame(label=_("# Pages"))
        self._notebook_pages[0].append(self.framen)
        vboxn = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        set_margins(vboxn, 0)
        self.framen.set_child(vboxn)

        # GTK4 has no Gtk.RadioButton: grouped Gtk.CheckButtons behave like
        # radio buttons. The first button sets the group leader.
        # All button
        bscanall = Gtk.CheckButton.new_with_label(_("All"))
        bscanall.set_tooltip_text(_("Scan all pages"))
        vboxn.append(bscanall)
        # GTK3 made the first radio button of a group active by default;
        # grouped check buttons in GTK4 do not, so activate it explicitly.
        bscanall.set_active(True)

        # Entry button
        hboxn = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vboxn.append(hboxn)
        self._bscannum = Gtk.CheckButton.new_with_label("#:")
        self._bscannum.set_group(bscanall)
        self._bscannum.set_tooltip_text(_("Set number of pages to scan"))
        hboxn.append(self._bscannum)

        # Number of pages
        spin_buttonn = Gtk.SpinButton.new_with_range(1, MAX_PAGES, 1)
        spin_buttonn.set_tooltip_text(_("Set number of pages to scan"))
        hboxn.append(spin_buttonn)

        self._unbounded_label = Gtk.Label(
            label=_("No page limit: scanning continues until you cancel."),
            xalign=0,
        )
        self._unbounded_label.set_wrap(True)
        self._unbounded_label.add_css_class("dim-label")
        self._unbounded_label.set_visible(False)
        vboxn.append(self._unbounded_label)

        self.connect(
            "changed-num-pages",
            self._do_changed_num_pages,
            bscanall,
            self._bscannum,
            spin_buttonn,
        )

        # Actively set a radio button to synchronise GUI and properties
        self._bscannum.set_active(True)

        # Connect the toggled handlers only now that the initial widget
        # state is in place: in GTK4 a programmatic set_active() emits
        # toggled, and the handlers must only react to user-driven changes.
        bscanall.connect("toggled", self._do_clicked_scan_all, bscanall)
        self._bscannum.connect("toggled", self._do_clicked_scan_number, spin_buttonn)

        # vbox for duplex/simplex page numbering in order to be able to show/hide
        # them together.
        self._vboxx = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        self._notebook_pages[0].append(self._vboxx)

        # Switch between basic and extended modes
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        label = Gtk.Label(label=_("Extended page numbering"))
        hbox.append(label)
        self.checkx = Gtk.Switch()
        hbox.append(self.checkx)
        self._vboxx.append(hbox)

        self._create_extended_mode(spin_buttonn, self._bscannum)

    def _create_extended_mode(
        self, spin_buttonn: Gtk.SpinButton, bscannum: Gtk.CheckButton
    ) -> None:

        # Frame for extended mode
        self.framex = Gtk.Frame(label=_("Page number"))
        self._vboxx.append(self.framex)
        vboxx = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        set_margins(vboxx, 0)
        self.framex.set_child(vboxx)

        # SpinButton for starting page number
        spin_buttons = spinbutton_in_hbox(
            vboxx, _("Insert before page N"), 1, MAX_PAGES, 1
        )
        spin_buttons.set_tooltip_text(
            _("Page number before which scans will be inserted")
        )
        spin_buttons.connect("value-changed", self._do_start_page_changed)
        self.connect(
            "changed-page-number-start",
            self._do_changed_page_number_start,
            spin_buttons,
        )

        # SpinButton for page number increment
        spin_buttoni = spinbutton_in_hbox(
            vboxx, _("Position advance"), -MAX_INCREMENT, MAX_INCREMENT, 1
        )
        spin_buttoni.set_tooltip_text(
            _(
                "Position advance for each subsequent scan "
                "(0 = keep inserting before the same page)"
            )
        )
        spin_buttoni.connect("value-changed", self._do_spin_buttoni_value_changed)
        self.connect(
            "changed-page-number-increment",
            self._do_changed_page_number_increment,
            spin_buttoni,
        )

        # Setting this here to fire callback running update_start
        spin_buttons.set_value(self.page_number_start)
        spin_buttonn.connect("value-changed", self._do_num_pages_changed, bscannum)

        # Frame for standard mode
        self.frames = Gtk.Frame(label=_("Source document"))
        self._vboxx.append(self.frames)
        vboxs = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        set_margins(vboxs, 0)
        self.frames.set_child(vboxs)

        # Single sided button
        self.buttons = Gtk.CheckButton.new_with_label(_("Single sided"))
        self.buttons.set_tooltip_text(_("Source document is single-sided"))
        vboxs.append(self.buttons)
        # GTK3 made the first radio button of a group active by default;
        # grouped check buttons in GTK4 do not, so activate it explicitly.
        self.buttons.set_active(True)

        # Double sided button
        self.buttond = Gtk.CheckButton.new_with_label(_("Double sided"))
        self.buttond.set_group(self.buttons)
        self.buttond.set_tooltip_text(_("Source document is double-sided"))
        vboxs.append(self.buttond)

        # Facing/reverse page button
        hboxs = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vboxs.append(hboxs)
        labels = Gtk.Label(label=_("Side to scan"))
        hboxs.append(labels)
        self.combobs = ComboBoxText()
        for text in (_("Facing"), _("Reverse")):
            self.combobs.append_text(text)
        self.combobs.connect("changed", self._do_side_to_scan_combo_changed)
        self.connect("changed-side-to-scan", self._do_side_to_scan_changed)
        self.combobs.set_tooltip_text(
            _("Sets which side of a double-sided document is scanned")
        )
        self.combobs.set_active(0)

        # Have to do this here because setting the facing combobox switches it
        self.buttons.set_active(True)
        self.num_pages = 1
        hboxs.append(self.combobs)

        # Connect the toggled handler only now that every widget the sided
        # property setter touches exists: in GTK4 a programmatic set_active()
        # emits toggled, and the handler must only react to user changes.
        self.buttons.connect("toggled", self._do_buttons_clicked)

        # Have to put the extended pagenumber checkbox here
        # to reference simple controls
        self.checkx.connect(
            "notify::active",
            _extended_pagenumber_checkbox_callback,
            [self],
        )

    def _do_clicked_scan_all(
        self, bscanall: Gtk.CheckButton, _value: object | None
    ) -> None:
        if bscanall.get_active():
            if self.flatbed_source_selected():
                self._flatbed_page_count_explicit = True
            self.num_pages = 0

    def _do_start_page_changed(self, spin_buttons: Gtk.SpinButton) -> None:
        self.page_number_start = spin_buttons.get_value()

    def _do_changed_page_number_start(
        self, _self: Gtk.Widget, value: int, spin_buttons: Gtk.SpinButton
    ) -> None:
        spin_buttons.set_value(value)

    def _do_spin_buttoni_value_changed(self, spin_buttoni: Gtk.SpinButton) -> None:
        self.page_number_increment = spin_buttoni.get_value()

    def _do_changed_page_number_increment(
        self, _self: Gtk.Widget, value: int, spin_buttoni: Gtk.SpinButton
    ) -> None:
        spin_buttoni.set_value(value)

    def _do_clicked_scan_number(
        self, bscannum: Gtk.CheckButton, spin_buttonn: Gtk.SpinButton
    ) -> None:
        if bscannum.get_active():
            self.num_pages = spin_buttonn.get_value()

    def _do_changed_num_pages(
        self,
        _self: Gtk.Widget,
        value: int,
        bscanall: Gtk.CheckButton,
        bscannum: Gtk.CheckButton,
        spin_buttonn: Gtk.SpinButton,
    ) -> None:
        if value == 0:
            bscanall.set_active(True)
        else:
            # if spin button is already $value, but pages = all is selected,
            # then the callback will not fire to activate # pages, so doing
            # it here
            bscannum.set_active(True)
            spin_buttonn.set_value(value)
        self._update_unbounded_label()

    def _do_num_pages_changed(
        self, spin_buttonn: Gtk.SpinButton, bscannum: Gtk.CheckButton
    ) -> None:
        """React to a change in the number of pages."""
        self.num_pages = spin_buttonn.get_value()
        bscannum.set_active(True)  # Set the radiobutton active

    def _do_buttons_clicked(self, buttons: Gtk.CheckButton) -> None:
        self.sided = "single" if buttons.get_active() == 1 else "double"

    def _do_side_to_scan_combo_changed(self, combobs: ComboBoxText) -> None:
        self.buttond.set_active(True)  # Set the radiobutton active
        self.side_to_scan = "facing" if combobs.get_active() == 0 else "reverse"

    def _do_side_to_scan_changed(self, _self: Gtk.Widget, value: str) -> None:
        if self.sided != "double":
            return
        if value == "facing":
            self.num_pages = 0

    def _reset_batch(self) -> None:
        """Start tracking a new facing batch for the reverse pass."""
        self._batch_start = None
        self._batch_n = 0
        self.max_pages = 0

    def _fix_batch(self) -> None:
        """Freeze the current facing batch as the limit for the reverse pass."""
        self.max_pages = self._batch_n
        if self._batch_n > 0 and (
            self.num_pages == 0 or self.num_pages > self._batch_n
        ):
            self.num_pages = self._batch_n

    def _update_unbounded_label(self) -> None:
        """Show the unbounded-batch warning for an open-ended flatbed batch."""
        if not hasattr(self, "_unbounded_label"):
            return
        self._unbounded_label.set_visible(
            self.flatbed_source_selected() and self.num_pages == 0
        )

    def _flatbed_or_duplex_callback(self) -> None:
        options = self.available_scan_options
        if self.thread is not None and hasattr(self, "_vboxx"):
            if self.flatbed_source_selected() or (
                options.can_duplex() and not self.ignore_duplex_capabilities
            ):
                self._vboxx.set_visible(False)
            else:
                self._vboxx.set_visible(True)


def spinbutton_in_hbox(
    vbox: Gtk.Box, label: str, vmin: int, vmax: int, step: int
) -> Gtk.SpinButton:
    """Pack a label and a spinbutton in an hbox."""
    hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
    vbox.append(hbox)
    hbox.append(Gtk.Label(label=label))
    spin_button = Gtk.SpinButton.new_with_range(vmin, vmax, step)
    hbox.append(spin_button)
    return spin_button


def _extended_pagenumber_checkbox_callback(
    widget: Gtk.Switch, _param: object | None, data: list[object]
) -> None:
    dialog = data[0]
    if widget.get_active():
        dialog.frames.set_visible(False)
        dialog.framex.set_visible(True)
    else:
        dialog.frames.set_visible(True)
        dialog.framex.set_visible(False)

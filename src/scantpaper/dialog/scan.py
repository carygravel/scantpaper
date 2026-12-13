"""Scan dialog."""

from __future__ import annotations

import logging
import re
import weakref
from copy import copy
from typing import TYPE_CHECKING, Any, ClassVar, cast

from gi.repository import Gdk, GLib, GObject, Gtk, Pango
from typing_extensions import override

from scantpaper.comboboxtext import ComboBoxText
from scantpaper.const import (
    DIALOG_ROW_SPACING,
    PERCENT,
    POINTS_PER_INCH,
    Sided,
    SideToScan,
)
from scantpaper.dialog import Dialog, pad_action_area, pad_content_area
from scantpaper.dialog.pagecontrols import MAX_PAGES, PageControls
from scantpaper.dialog.paperlist import PaperList
from scantpaper.docthread import INSERT_AT_START
from scantpaper.frontend import enums
from scantpaper.gobject import property_
from scantpaper.helpers import (
    _weak_callback,
    format_number_precise,
    icon_button,
    labelled_icon_button,
    pack_box,
    parse_number,
    run_dialog,
    show_message_dialog,
    spin_step,
)
from scantpaper.i18n import _, d_sane, ngettext
from scantpaper.scanner.options import Options, within_tolerance
from scantpaper.scanner.profile import Profile

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import SimpleNamespace

    from scantpaper.frontend.image_sane import SaneThread
    from scantpaper.scanner.options import Option

PAPER_TOLERANCE = 1
OPTION_TOLERANCE = 0.001
CANVAS_SIZE = 200
CANVAS_BORDER = 10
CANVAS_POINT_SIZE = 10
CANVAS_MIN_WIDTH = 1
NO_INDEX = -1
MAX_REVERTED_OPTION_COUNT = 2
FIXED_PAPER_SIZES = 2
PROFILE_VALUE_MAX_WIDTH_CHARS = 40

logger = logging.getLogger(__name__)


def _resolution_value(thread: SaneThread, name: str) -> float:
    """Return the value of the named resolution option, or 0 if unavailable."""
    try:
        value = thread.get_option_value(name)
    except AttributeError:
        return 0
    if not isinstance(value, (int, float)):
        return 0
    return float(value)


def _dedupe_unique_names(device_list: list[SimpleNamespace]) -> None:
    """Delete duplicate device names from the list in place."""
    seen = {}
    i = 0
    while i < len(device_list):
        name = device_list[i].name
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            del device_list[i]
        else:
            i += 1


def _label_duplicate_models(device_list: list[SimpleNamespace]) -> None:
    """Set each device's model and label, disambiguating duplicate models."""
    seen = {}
    for dev in device_list:
        if not hasattr(dev, "model") or dev.model in [None, ""]:
            dev.model = dev.name
        seen[dev.model] = seen.get(dev.model, 0) + 1

    for dev in device_list:
        if hasattr(dev, "vendor") and dev.vendor not in [None, ""]:
            dev.label = f"{dev.vendor} {dev.model}"
        else:
            dev.label = dev.model

        if seen[dev.model] > 1:
            dev.label += f" on {dev.name}"


def _coerce_option_value(opt: Option, val: object) -> object:
    """Force the value's type to match the option type from a pre-v3 config."""
    if opt.type == enums.TYPE_INT:
        if isinstance(val, str):
            return parse_number(val, int, strict=False)
        return int(cast("int", val))
    if opt.type == enums.TYPE_FIXED:
        if isinstance(val, str):
            return parse_number(val, strict=False)
        return float(cast("float", val))
    if opt.type == enums.TYPE_BOOL:
        return bool(val)
    return val


def _vector_count_text(count: int) -> str:
    """Return the translated label for a vector option's value count."""
    return ngettext(
        "%(count)d value",
        "%(count)d values",
        count,
    ) % {"count": count}


class Scan(PageControls):
    """Scan dialog."""

    __gsignals__: ClassVar[
        dict[str, tuple[GObject.SignalFlags, object, tuple[object, ...]]]
    ] = {
        "new-scan": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                object,  # Image object
                object,  # insert_after - page id, INSERT_AT_START, or None to append
                str,  # side to scan - "facing" or "reverse"
                float,  # x-resolution
                float,  # y-resolution
                bool,  # enforce requested 1-bit depth - device delivered deeper
            ),
        ),
        "changed-device": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "changed-device-list": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "blacklist-device": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "changed-scan-option": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                object,
                object,
                object,
            ),
        ),
        "changed-option-visibility": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "changed-current-scan-options": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                object,
                str,
            ),
        ),
        "reloaded-scan-options": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "changed-profile": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "added-profile": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                object,
                object,
            ),
        ),
        "removed-profile": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "changed-paper": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "changed-paper-sizes": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "started-process": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "changed-progress": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                object,
                object,
            ),
        ),
        "finished-process": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "process-error": (
            GObject.SignalFlags.RUN_FIRST,
            None,
            (
                str,
                str,
            ),
        ),
        "clicked-scan-button": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }
    _device: str | None = ""
    dir = GObject.Property(
        type=object, nick="Directory", blurb="Directory in which to store scans"
    )
    _profile = None
    _last_window_size: tuple[int, int] | None = None
    # Number of option-related jobs that are currently preparing the dialog.
    _busy_depth = 0
    # At most one Scan activation is remembered while those jobs run.
    _scan_pending = False
    _scan_running = False
    _scan_available = False
    _pending_scan_source: int | None = None

    @property_(type=object, nick="Profile", blurb="Name of current profile")
    def profile(self) -> str | None:
        """Getter for profile attribute."""
        return cast("str | None", (self._profile))

    @profile.setter
    def profile(self, newval: str | None) -> None:
        if newval == self._profile:
            return
        signal = None

        def do_changed_profile(_arg1: object, _arg2: object) -> None:
            self.disconnect(signal)
            self.combobsp.set_active_by_text(newval)

        signal = self.connect("changed-profile", do_changed_profile)
        self.set_profile(newval)

    _paper: str | None = ""

    @property_(
        type=str,
        default="",
        nick="Paper",
        blurb="Name of currently selected paper format",
    )
    def paper(self) -> str | None:
        """Getter for paper attribute."""
        return self._paper

    @paper.setter
    def paper(self, newval: str | None) -> None:
        if newval == self._paper:
            return
        if newval is not None:
            for fmt in self.ignored_paper_sizes:
                if fmt == newval:
                    logger.info("Ignoring unsupported paper %s", newval)
                    return

        signal = None

        def do_changed_paper(_arg1: object, _arg2: object) -> None:
            nonlocal signal
            self.disconnect(signal)
            paper = _("Manual") if newval is None else newval
            self.combobp.set_active_by_text(paper)

        signal = self.connect("changed-paper", do_changed_paper)
        self._set_paper(newval)

    @property_(
        type=object,
        nick="Paper formats",
        blurb="Hash of arrays defining paper formats, e.g. A4, Letter, etc.",
    )
    def paper_sizes(self) -> dict[str, dict[str, float]]:
        """Getter for paper_sizes attribute."""
        return cast("dict[str, dict[str, float]]", (self._paper_sizes))

    @paper_sizes.setter
    def paper_sizes(self, newval: dict[str, dict[str, float]]) -> None:
        self._paper_sizes = newval
        self._set_paper_sizes(newval)
        self.emit("changed-paper-sizes", newval)

    _available_scan_options = Options([])
    _current_scan_options = Profile()

    progress_pulse_step = GObject.Property(
        type=float,
        minimum=0.0,
        maximum=1.0,
        default=0.1,
        nick="Progress pulse step",
        blurb="Pulse step of progress bar",
    )
    _allow_batch_flatbed = False
    reload_recursion_limit = GObject.Property(
        type=int,
        minimum=0,
        maximum=MAX_PAGES,
        default=0,
        nick="Reload recursion limit",
        blurb="More reloads than this are considered infinite loop",
    )
    num_reloads = GObject.Property(
        type=int,
        minimum=0,
        maximum=MAX_PAGES,
        default=0,
        nick="Number of reloads",
        blurb="To compare against reload-recursion-limit",
    )
    _cursor = "default"
    _ignore_duplex_capabilities = False

    @property_(type=str, default="", nick="Device", blurb="Device name")
    def device(self) -> str | None:
        """Getter for device attribute."""
        return self._device

    @device.setter
    def device(self, newval: str | None) -> None:
        if self._device != newval:
            self._device = newval
            self.set_device(newval)
            self.emit("changed-device", newval)

    @property_(
        type=object, nick="Device list", blurb="Array of hashes of available devices"
    )
    def device_list(self) -> list[SimpleNamespace]:
        """Getter for device_list attribute."""
        return cast("list[SimpleNamespace]", (self._device_list))

    @device_list.setter
    def device_list(self, newval: list[SimpleNamespace]) -> None:
        self._device_list = newval
        self.set_device_list(newval)
        self.emit("changed-device-list", newval)

    @property_(
        type=bool,
        default=False,
        nick="Allow batch scanning from flatbed",
        blurb="Allow batch scanning from flatbed",
    )
    def allow_batch_flatbed(self) -> bool:
        """Getter for allow_batch_flatbed attribute."""
        return self._allow_batch_flatbed

    @allow_batch_flatbed.setter
    @override
    def allow_batch_flatbed(self, newval: bool) -> None:
        self._allow_batch_flatbed = newval
        if not hasattr(self, "framen"):
            return
        if newval:
            self.framen.set_sensitive(sensitive=True)
        # on startup, self.thread doesn't get set until later
        elif self.thread is not None and self.flatbed_source_selected():
            self.framen.set_sensitive(sensitive=False)
            self._flatbed_page_count_explicit = False
            self.num_pages = 1
        self._update_unbounded_label()

    @property_(
        type=bool,
        default=False,
        nick="Ignore duplex capabilities",
        blurb="Ignore duplex capabilities",
    )
    def ignore_duplex_capabilities(self) -> bool:
        """Getter for ignore_duplex_capabilities attribute."""
        return self._ignore_duplex_capabilities

    @ignore_duplex_capabilities.setter
    @override
    def ignore_duplex_capabilities(self, newval: bool) -> None:
        self._ignore_duplex_capabilities = newval
        self._flatbed_or_duplex_callback()

    @property_(
        type=object,
        nick="Scan options available",
        blurb="Scan options currently available, whether active, selected, or not",
    )
    def available_scan_options(self) -> Options:
        """Getter for available_scan_options attribute."""
        return self._available_scan_options

    @available_scan_options.setter
    @override
    def available_scan_options(self, newval: Options) -> None:
        self._available_scan_options = newval
        if hasattr(self, "framen") and self.thread is not None:
            was_flatbed = self._flatbed_source_cached
            is_flatbed = self._refresh_flatbed_source()
            if is_flatbed and was_flatbed is not True:
                self._flatbed_page_count_explicit = False
                if self.num_pages != 1:
                    self.num_pages = 1
            elif not is_flatbed:
                self._flatbed_page_count_explicit = False
            self.framen.set_sensitive(
                sensitive=not (is_flatbed and not self.allow_batch_flatbed)
            )

        self._flatbed_or_duplex_callback()
        self._update_unbounded_label()

        # reload-recursion-limit is read-only
        # Each option is set at most MAX_REVERTED_OPTION_COUNT times during
        # an apply, and each set costs at most one reload, so total reloads
        # are bounded linearly with the option count (3 per option allows one
        # extra for the initial fetch and paper/geometry side effects).
        num = newval.num_options()
        self.reload_recursion_limit = 3 * num
        self.emit("reloaded-scan-options")

    @property_(type=object, nick="Cursor", blurb="name of current cursor")
    def cursor(self) -> str:
        """Getter for cursor attribute."""
        return self._cursor

    @cursor.setter
    def cursor(self, newval: str | None) -> None:
        """Set the cursor."""
        if newval is None:
            return
        self._cursor = newval

        # GTK4: set the cursor on the widget itself; cursors are created
        # without a display argument. This is only a busy indication; it must
        # not make the Scan action insensitive, or GTK drops the click.
        self.set_cursor(Gdk.Cursor.new_from_name(newval, None))

    @property_(
        type=object,
        nick="Current scan options",
        blurb="Scan options making up current profile",
    )
    def current_scan_options(self) -> Profile:
        """Getter for current_scan_options attribute."""
        return self._current_scan_options

    @current_scan_options.setter
    @override
    def current_scan_options(self, newval: Profile) -> None:
        self._current_scan_options = newval

    combobp = None

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise ."""
        profiles = {}
        if "profiles" in kwargs:
            profiles = cast("dict[str, object]", kwargs.pop("profiles"))

        self._paper_sizes: dict[str, dict[str, float]] = {}
        self._device_list: list[SimpleNamespace] = []

        super().__init__(*args, **kwargs)

        self.ignored_paper_sizes = []
        self.option_widgets = {}
        self._geometry_boxes = {}
        self._option_info = {}
        self._reverted_option_counts = {}

        self.connect("show", self.show)
        self._add_device_combobox()

        # Scan profiles
        self.profiles = {}
        framesp = Gtk.Frame(label=_("Scan profiles"))
        self._notebook_pages[0].append(framesp)
        vboxsp = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        framesp.set_child(vboxsp)
        self.combobsp = ComboBoxText(placeholder=_("No profile"))
        for profile in profiles:
            self._add_profile(
                profile,
                Profile(
                    frontend=profiles[profile].get("frontend", {}),
                    backend=profiles[profile].get("backend", []),
                ),
            )
        self.combobsp_changed_signal = self.combobsp.connect(
            "changed", _weak_callback(self, "_do_profile_changed")
        )
        vboxsp.append(self.combobsp)
        hboxsp = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vboxsp.append(hboxsp)

        # Save button
        ref = weakref.ref(self)
        vbutton = labelled_icon_button("document-save-symbolic", _("Save"))
        vbutton.connect(
            "clicked", lambda w: _save_profile_callback(w, cast("Scan", ref()))
        )
        pack_box(hboxsp, vbutton, expand=True)

        # Edit button
        ebutton = labelled_icon_button("document-properties-symbolic", _("Edit"))
        ebutton.connect(
            "clicked", lambda w: _edit_profile_callback(w, cast("Scan", ref()))
        )
        hboxsp.append(ebutton)

        # Delete button
        dbutton = labelled_icon_button("edit-delete-symbolic", _("Delete"))
        dbutton.connect(
            "clicked",
            lambda _x: ref() and ref().remove_profile(ref().combobsp.get_active_text()),
        )
        hboxsp.append(dbutton)

        self.scan_button = self.add_actions(
            [(_("Scan"), self._do_scan), (_("_Close"), self.hide)]
        )[0]

        # initialise stack of uuids - needed for cases where setting a profile
        # requires several reloads, and therefore reapplying the same profile
        # several times. Tested by t/06198_Dialog_Scan_Image_Sane.t
        self.setting_profile = []
        self.setting_current_scan_options = []
        self.connect("process-error", self._abort_busy_on_error)
        self._update_scan_button_sensitivity()
        self.connect(
            "changed-scan-option", self._changed_scan_option_callback, self._bscannum
        )

    @override
    def hide(self) -> None:
        """Hide the dialog, recording its size before GTK4 zeroes it.

        GTK4 reports the width/height of a toplevel window as 0 once it is
        hidden, so capture the allocation here while it is still valid; the
        recorded size is persisted on quit by ``file_menu_mixins._can_quit``.
        """
        self._last_window_size = (self.get_width(), self.get_height())
        self._scan_pending = False
        self._cancel_pending_scan_source()
        super().hide()

    def _add_device_combobox(self) -> None:
        self.hboxd = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        labeld = Gtk.Label(label=_("Device"))
        self.hboxd.append(labeld)
        self.combobd = ComboBoxText()
        self.combobd.append_text(_("Rescan for devices"))

        ref = weakref.ref(self)

        def do_device_dropdown_changed(_arg: ComboBoxText) -> None:
            self = ref()
            if self is None:
                return
            index = self.combobd.get_active()
            device_list = self.device_list
            self._update_blacklist_button_sensitivity()
            if index > len(device_list) - 1:
                self.combobd.set_visible(False)
                labeld.set_visible(False)
                self.blacklist_button.set_visible(False)
                self.device = None  # to make sure that the device is reloaded
                self.get_devices()

            elif index > NO_INDEX:
                self.device = device_list[index].name

        self.combobd_changed_signal = self.combobd.connect(
            "changed", do_device_dropdown_changed
        )
        self.connect("changed-device", self._on_changed_device)
        self.combobd.set_tooltip_text(_("Sets the device to be used for the scan"))
        self.hboxd.append(self.combobd)

        self.blacklist_button = Gtk.Button(label=_("Blacklist this device"))
        self.blacklist_button.set_tooltip_text(
            _("Hide the selected device from the device list")
        )
        self.blacklist_button.connect("clicked", self._on_blacklist_clicked)
        self.hboxd.append(self.blacklist_button)
        self._update_blacklist_button_sensitivity()
        # The PageControls initialiser appended the options notebook to the
        # content area first, so prepend the device row to keep the device
        # selector as the first (top) control of the dialog.
        self.get_content_area().prepend(self.hboxd)

    def _on_changed_device(self, _widget: Scan, device: str) -> None:
        """Select the matching label when the device changes."""
        device_list = self.device_list
        if device not in [None, ""]:
            for dev in device_list:
                if dev.name == device:
                    self.combobd.set_active_by_text(dev.label)
                    self.scan_options(device)
                    return
        else:
            self.combobd.set_active(NO_INDEX)

    def _on_blacklist_clicked(self, _button: Gtk.Button) -> None:
        """Emit the selected device for blacklisting."""
        index = self.combobd.get_active()
        if NO_INDEX < index < len(self.device_list):
            self.emit("blacklist-device", self.device_list[index].name)

    def _update_blacklist_button_sensitivity(self) -> None:
        """Enable blacklisting only for a selected device, not the rescan row."""
        index = self.combobd.get_active()
        self.blacklist_button.set_sensitive(NO_INDEX < index < len(self.device_list))

    def _do_scan(self) -> None:
        self.emit("clicked-scan-button")
        if self._busy_depth > 0:
            # Keep at most one activation and run it when the option work
            # settles, instead of letting GTK discard the click.
            self._scan_pending = True
            return
        if self._scan_running:
            return
        self.scan()

    def _begin_busy(self) -> None:
        """Mark the start of work that prepares scan options."""
        self._busy_depth += 1

    def _end_busy(self) -> None:
        """Mark option preparation finished and run a pending scan once."""
        if self._busy_depth > 0:
            self._busy_depth -= 1
        if self._busy_depth == 0:
            self._settle_pending_scan()

    def _abort_busy(self) -> None:
        """Forget outstanding option work after an error."""
        self._busy_depth = 0
        self._scan_pending = False
        self._cancel_pending_scan_source()

    def _abort_busy_on_error(
        self, _widget: Gtk.Widget, process: str, _message: str
    ) -> None:
        """Clear pending work when option or device preparation fails."""
        if process in {
            "open_device",
            "find_scan_options",
            "set_option",
            "update_options",
        }:
            self._abort_busy()

    def _settle_pending_scan(self) -> None:
        """Run a queued Scan activation after the current callback unwinds."""
        if not self._scan_pending:
            return
        self._scan_pending = False
        self._pending_scan_source = GLib.idle_add(self._start_pending_scan)

    def _cancel_pending_scan_source(self) -> None:
        """Drop a scheduled pending scan, for example on close."""
        if self._pending_scan_source is not None:
            GLib.source_remove(self._pending_scan_source)
            self._pending_scan_source = None

    def _start_pending_scan(self) -> bool:
        """Run the queued scan unless one is already running."""
        self._pending_scan_source = None
        if not self._scan_running:
            self.scan()
        return False  # GLib.SOURCE_REMOVE

    def _update_scan_button_sensitivity(self) -> None:
        """Show whether the Scan action can run now."""
        self.scan_button.set_sensitive(self._scan_available and not self._scan_running)

    def _do_profile_changed(self, combobsp: ComboBoxText) -> None:
        self.num_reloads = 0  # num-reloads is read-only
        self.profile = combobsp.get_active_text()

    @override
    def show(self, _widget: Gtk.Widget | None = None) -> None:
        """Respond to the show signal."""
        self.framex.set_visible(False)
        self._flatbed_or_duplex_callback()
        self._update_unbounded_label()
        if (
            self.combobp is not None
            and self.combobp.get_active_text() is not None
            and self.combobp.get_active_text() != _("Manual")
        ):
            self._hide_geometry(self.available_scan_options)
        self.cursor = "default"

    def set_device(self, device: str | None) -> None:
        """Set the active device."""
        self._flatbed_page_count_explicit = False
        self._flatbed_source_cached = None
        if device not in [None, ""]:
            self._scan_available = True
            self._update_scan_button_sensitivity()
            idev = None
            device_list = self.device_list
            if device_list:
                for i, dev in enumerate(device_list):
                    if device == dev.name:
                        idev = i

                # Set the device dependent options after the number of pages
                #  to scan so that the source button callback can ghost the
                #  all button.
                # This then fires the callback, updating the options,
                #  so no need to do it further down.
                if idev is not None:
                    self.combobd.set_active(idev)
                else:
                    self._scan_available = False
                    self._update_scan_button_sensitivity()
                    self.emit(
                        "process-error",
                        "open_device",
                        _("Error: unknown device: %s") % (device),
                    )
        else:
            self._scan_available = False
            self._update_scan_button_sensitivity()

    def set_device_list(self, device_list: list[SimpleNamespace]) -> None:
        """Fill the combobox with the list of devices."""
        _dedupe_unique_names(device_list)
        _label_duplicate_models(device_list)

        self.combobd.handler_block(self.combobd_changed_signal)

        # Remove all entries apart from rescan
        num_rows = self.combobd.get_num_rows()
        while num_rows > 1:
            num_rows -= 1
            self.combobd.remove(0)

        # read the model names into the combobox
        for i, dev in enumerate(device_list):
            self.combobd.insert_text(i, dev.label)

        self.combobd.handler_unblock(self.combobd_changed_signal)
        self.blacklist_button.set_visible(True)
        self._update_blacklist_button_sensitivity()

    def _pack_widget(
        self,
        widget: Gtk.Widget | None,
        data: list[Options | Option | Gtk.Box | None],
    ) -> None:
        """Pack the given widget in the dialog."""
        options, opt, hbox, hboxp = data
        if widget is not None:
            if opt.type == enums.TYPE_BUTTON:
                pack_box(hbox, widget, expand=True)

            else:
                hbox.append(widget)

            self.option_widgets[opt.name] = widget

            widget.set_tooltip_text(d_sane(opt.desc))

            if cast("Option", opt).is_vector:
                hbox.set_tooltip_text(d_sane(opt.desc))
                return

            # Add label for units
            unit_text = self._unit_text(opt.unit)
            if unit_text is not None:
                hbox.append(Gtk.Label(label=unit_text))

            # Look-up to hide/show the box if necessary
            if _geometry_option(cast("Option", opt)):
                self._geometry_boxes[opt.name] = hbox

            self._create_paper_widget(cast("Options", options), hboxp)

        else:
            logger.warning("Unknown type %s", opt.type)

    def _unit_text(self, unit: str) -> str | None:
        """Return the translated label for the given unit."""
        return _unit_label(unit)

    def _can_create_paper_widget(self, options: Options, hboxp: Gtk.Box | None) -> bool:
        """Return True once the geometry widgets are ready for the paper list."""
        return (
            all(key in self._geometry_boxes for key in ["br-x", "br-y", "tl-x", "tl-y"])
            and all(
                (options.by_name(key) is None or key in self._geometry_boxes)
                for key in ["page-height", "page-width"]
            )
            and (not hasattr(self, "combobp") or self.combobp is None)
            and hboxp is not None
        )

    def _create_paper_widget(self, options: Options, hboxp: Gtk.Box | None) -> None:
        """Create the paper widget."""
        # Only define the paper size once the rest of the geometry widgets
        # have been created
        if not self._can_create_paper_widget(options, hboxp):
            return

        # Paper list
        label = Gtk.Label(label=_("Paper size"))
        hboxp.append(label)
        self.combobp = ComboBoxText()
        self.combobp.append_text(_("Manual"))
        self.combobp.append_text(_("Edit"))
        self.combobp.set_tooltip_text(_("Selects or edits the paper size"))
        hboxp.append(self.combobp)
        self.combobp.set_active(0)
        self.combobp.connect("changed", self._do_paper_size_changed)

        # If the geometry is changed and we are not setting a profile,
        # unset the paper size,
        for option in ("tl-x", "tl-y", "br-x", "br-y", "page-height", "page-width"):
            if option in self.option_widgets:
                widget = self.option_widgets[option]
                widget.connect("changed", self._do_paper_dimension_changed)

    def _do_paper_size_changed(self, _arg: Gtk.Widget | None) -> None:
        combobp_active_text = self.combobp.get_active_text()
        if not combobp_active_text:
            return
        if combobp_active_text == _("Edit"):
            self._edit_paper()
        elif combobp_active_text == _("Manual"):
            for option in (
                "tl-x",
                "tl-y",
                "br-x",
                "br-y",
                "page-height",
                "page-width",
            ):
                if option in self._geometry_boxes:
                    self._geometry_boxes[option].set_visible(True)

            self.paper = None
        else:
            self.paper = combobp_active_text

    def _do_paper_dimension_changed(self, _data: Gtk.Widget) -> None:
        if not (self.setting_current_scan_options or self.paper is None):
            self.paper = None

    def _hide_geometry(self, _options: Options) -> None:
        """Hide geometry options."""
        for option in ("tl-x", "tl-y", "br-x", "br-y", "page-height", "page-width"):
            if option in self._geometry_boxes:
                self._geometry_boxes[option].set_visible(False)

    def _get_paper_by_geometry(self) -> str | None:
        """Return the paper size that matches the current geometry settings."""
        formats = cast("dict[str, dict[str, float]] | None", self.paper_sizes)
        if formats is None:
            return None
        current = {
            "l": self.thread.get_option_value("tl-x"),
            "t": self.thread.get_option_value("tl-y"),
        }
        current["x"] = current["l"] + self.thread.get_option_value("br-x")
        current["y"] = current["t"] + self.thread.get_option_value("br-y")
        for name, value in formats.items():
            match = True
            for edge in ["l", "t", "x", "y"]:
                if value[edge] != current[edge]:
                    match = False
                    break

            if match:
                return name
        return None

    def _update_options(self, new_options: Options) -> None:
        """Update widgets to reflect new options when a reload is triggered."""
        logger.debug("Sane.get_option_descriptor() returned: %s", new_options)
        loops = self.num_reloads
        loops += 1
        self.num_reloads = loops  # num-reloads is read-only
        limit = self.reload_recursion_limit
        if self.num_reloads > limit:
            logger.error("reload-recursion-limit (%s) exceeded.", limit)
            self.emit(
                "process-error",
                "update_options",
                _(
                    "Reload recursion limit (%(limit)d) exceeded: "
                    "%(reloads)d reloads for %(options)d scan options. Please "
                    "file a bug, attaching a log file reproducing the problem."
                )
                % {
                    "limit": limit,
                    "reloads": self.num_reloads,
                    "options": self.available_scan_options.num_options(),
                },
            )
            return

        # Clone the current scan options in case they are changed by the reload,
        # so that we can reapply it afterwards to ensure the same values are still
        # set.
        current_scan_options = copy(self.current_scan_options)

        # walk the widget tree and update them from the hash
        num_dev_options = new_options.num_options()
        options = self.available_scan_options
        for i in range(1, num_dev_options):
            if self._update_option(options.by_index(i), new_options.by_index(i)):
                return

        # This fires the reloaded-scan-options signal,
        # so don't set this until we have finished
        self.available_scan_options = new_options

        # Remove buttons from $current_scan_options to prevent buttons which cause
        # reloads from setting off infinite loops
        buttons = []
        for i in current_scan_options.each_backend_option():
            name, _val = current_scan_options.get_backend_option_by_index(i)
            opt = options.by_name(name)
            if opt.type == enums.TYPE_BUTTON:
                buttons.append(name)

        for button in buttons:
            current_scan_options.remove_backend_option_by_name(button)

        # Reapply current options to ensure the same values are still set.
        self._add_current_scan_options(current_scan_options)

        # In case the geometry values have changed,
        # update the available paper formats
        self._set_paper_sizes(self.paper_sizes)

    def _update_single_option(self, opt: Option) -> None:
        if opt.cap & enums.CAP_INACTIVE:
            return

        widget = self.option_widgets[opt.name]
        value = None
        if opt.type != enums.TYPE_BUTTON:
            value = self.thread.get_option_value(opt.name)

        if opt.type == enums.TYPE_BOOL:
            self._set_switch_widget(widget, value, opt)
        elif isinstance(opt.constraint, tuple):
            self._set_spinbutton_widget(widget, value, opt)
        elif isinstance(opt.constraint, list):
            self._set_combobox_widget(widget, value, opt)
        elif opt.type != enums.TYPE_BUTTON:
            self._set_entry_widget(widget, value, opt)

    def _set_vector_widget(self, widget: Gtk.Widget, opt: Option) -> None:
        """Refresh the count label of a disabled vector-valued option."""
        if isinstance(widget, Gtk.Label):
            widget.set_text(_vector_count_text(opt.num_values))

    def _set_switch_widget(
        self, widget: Gtk.Switch, value: object, opt: Option
    ) -> None:
        if _value_for_active_option(value, opt):
            widget.set_active(is_active=value)

    def _set_spinbutton_widget(
        self, widget: Gtk.SpinButton, value: object, opt: Option
    ) -> None:
        constraint = cast("tuple[float, float, float]", opt.constraint)
        step = spin_step(constraint)
        _, page = widget.get_increments()

        widget.set_range(constraint[0], constraint[1])
        widget.set_increments(step, page)
        if _value_for_active_option(value, opt):
            widget.set_value(value)

    def _set_combobox_widget(
        self, widget: ComboBoxText, value: object, opt: Option
    ) -> None:
        widget.remove_all()
        index = 0
        for i, entry in enumerate(cast("list[Any]", opt.constraint)):
            if isinstance(entry, (int, float)):
                widget.append_text(format_number_precise(entry))
            else:
                widget.append_text(d_sane(str(entry)))
            if entry == value:
                index = i

        widget.set_active(index_=index)

    def _set_entry_widget(self, widget: Gtk.Entry, value: object, opt: Option) -> None:
        if _value_for_active_option(value, opt):
            if opt.type in (enums.TYPE_INT, enums.TYPE_FIXED):
                widget.set_text(format_number_precise(cast("float", value)))
            else:
                widget.set_text(str(value))

    def _update_option(self, opt: Option, new_opt: Option) -> bool:

        # could be undefined for !(new_opt.cap & SANE_CAP_SOFT_DETECT)
        # or where opt.name is not defined
        if opt.type == enums.TYPE_GROUP or opt.name not in self.option_widgets:
            return False

        widget = self.option_widgets[opt.name]
        if new_opt.name != opt.name:
            logger.error(
                "Error updating options: reloaded options are numbered differently"
            )
            return True

        if opt.type != new_opt.type:
            logger.error(
                "Error updating options: reloaded options have different types"
            )
            return True

        if opt.is_vector != new_opt.is_vector:
            logger.error(
                "Error updating options: option '%s' changed between scalar and vector",
                opt.name,
            )
            return True

        # Block the signal handler for the widget to prevent infinite
        # loops of the widget updating the option, updating the widget, etc.
        blocked = widget.signal is not None and widget.handler_is_connected(
            widget.signal
        )
        if blocked:
            widget.handler_block(widget.signal)
        opt = new_opt

        # HBox for option
        hbox = widget.get_parent()
        if opt.is_vector:
            hbox.set_sensitive(False)
            self._set_vector_widget(widget, opt)
        else:
            hbox.set_sensitive(
                (not opt.cap & enums.CAP_INACTIVE) and opt.cap & enums.CAP_SOFT_SELECT
            )
            self._update_single_option(opt)

        if blocked:
            widget.handler_unblock(widget.signal)
        return False

    def _set_paper_sizes(self, formats: dict[str, dict[str, float]]) -> None:
        """Add paper size to combobox if scanner large enough."""
        if self.combobp is not None:
            # Remove all formats, leaving Manual and Edit
            num = self.combobp.get_num_rows()
            while num > FIXED_PAPER_SIZES:
                num -= 1
                self.combobp.remove(0)
            self.ignored_paper_sizes = []
            options = self.available_scan_options
            for fmt, size in formats.items():
                if options.supports_paper(size, PAPER_TOLERANCE):
                    logger.debug("Options support paper size '%s'.", fmt)
                    self.combobp.prepend_text(fmt)

                else:
                    logger.debug("Options do not support paper size '%s'.", fmt)
                    self.ignored_paper_sizes.append(fmt)

            # Set the combobox back from Edit to the previous value
            paper = self.paper
            if paper is None:
                paper = _("Manual")
            self.combobp.set_active_by_text(paper)

    def _set_paper(self, paper: str | None) -> None:
        """Treat a paper size as a profile: build and apply the required geometry settings."""
        if not self.setting_profile:
            self.profile = None
        if paper is None:
            self._paper = paper
            self.current_scan_options.remove_frontend_option("paper")
            self.emit("changed-paper", paper)
            return

        for name in self.ignored_paper_sizes:
            if name == paper:
                logger.info("Ignoring unsupported paper %s", paper)
                return

        formats = self.paper_sizes
        options = self.available_scan_options
        paper_profile = Profile()
        if (
            (options.by_name("page-height") is not None)
            and not options.by_name("page-height").cap & enums.CAP_INACTIVE
            and (options.by_name("page-width") is not None)
            and not options.by_name("page-width").cap & enums.CAP_INACTIVE
        ):
            paper_profile.add_backend_option(
                "page-height",
                formats[paper]["y"] + formats[paper]["t"],
                self.thread.get_option_value("page-height"),
            )
            paper_profile.add_backend_option(
                "page-width",
                formats[paper]["x"] + formats[paper]["l"],
                self.thread.get_option_value("page-width"),
            )

        paper_profile.add_backend_option(
            "tl-x", formats[paper]["l"], self.thread.get_option_value("tl-x")
        )
        paper_profile.add_backend_option(
            "tl-y", formats[paper]["t"], self.thread.get_option_value("tl-y")
        )
        paper_profile.add_backend_option(
            "br-x",
            formats[paper]["x"] + formats[paper]["l"],
            self.thread.get_option_value("br-x"),
        )
        paper_profile.add_backend_option(
            "br-y",
            formats[paper]["y"] + formats[paper]["t"],
            self.thread.get_option_value("br-y"),
        )

        # forget the previous option info calls, as these are only interesting
        # *whilst* setting a profile, and now we are starting from scratch
        self._option_info = {}
        self._reverted_option_counts = {}
        if not paper_profile.num_backend_options():
            self._hide_geometry(options)
            self._paper = paper
            self.current_scan_options.add_frontend_option("paper", paper)
            self.emit("changed-paper", paper)
            return

        signal = None

        def do_changed_current_scan_options(
            _dialog: object, _profile: Profile, uuid: str
        ) -> None:
            if paper_profile.uuid == uuid:
                self.disconnect(signal)
                self._hide_geometry(options)
                self._paper = paper
                self.current_scan_options.add_frontend_option("paper", paper)
                self.emit("changed-paper", paper)

        signal = self.connect(
            "changed-current-scan-options", do_changed_current_scan_options
        )

        # Don't trigger the changed-paper signal
        # until we have finished setting the profile
        self._add_current_scan_options(paper_profile)

    def _edit_paper(self) -> None:
        """Paper editor."""
        combobp = self.combobp
        window = Dialog(
            transient_for=self,
            title=_("Edit paper size"),
        )
        vbox = window.get_content_area()

        hboxl = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hboxl)
        vboxb = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        hboxl.append(vboxb)
        dbutton = icon_button("list-add-symbolic", _("Add a paper size"))
        pack_box(vboxb, dbutton, expand=True)
        dbutton.set_halign(Gtk.Align.START)
        rbutton = icon_button(
            "list-remove-symbolic", _("Remove the selected paper size")
        )
        pack_box(vboxb, rbutton, expand=True)
        rbutton.set_halign(Gtk.Align.START)

        slist = PaperList(self.paper_sizes)
        dbutton.connect("clicked", slist.do_add_clicked)
        rbutton.connect("clicked", slist.do_remove_paper, self)
        slist.get_model().connect("items-changed", slist.do_paper_sizes_row_changed)

        hboxl.append(slist)

        # Buttons
        hboxb = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hboxb)
        abutton = Gtk.Button.new_with_label(_("Apply"))

        def do_apply_paper_sizes(_widget: Gtk.Button) -> None:
            formats = {}
            for row in slist.data:
                if row[0] not in formats:
                    formats[row[0]] = {}
                for j, _side in enumerate(["x", "y", "l", "t"], start=1):
                    formats[row[0]][_side] = row[j]

            # Add new definitions
            self.paper_sizes = formats
            if self.ignored_paper_sizes:
                show_message_dialog(
                    parent=window,
                    type="warning",
                    buttons="close",
                    text=_(
                        "The following paper sizes are too big to be scanned by"
                        " the selected device:"
                    )
                    + " "
                    + ", ".join(self.ignored_paper_sizes),
                )

            window.destroy()

        abutton.connect("clicked", do_apply_paper_sizes)
        pack_box(hboxb, abutton, expand=True)
        abutton.set_valign(Gtk.Align.START)
        cbutton = Gtk.Button.new_with_label(_("Cancel"))

        def do_cancel_paper_sizes(_widget: Gtk.Button) -> None:
            # Set the combobox back from Edit to the previous value
            combobp.set_active_by_text(self.paper)
            window.destroy()

        cbutton.connect("clicked", do_cancel_paper_sizes)
        pack_box(hboxb, cbutton, expand=True)
        cbutton.set_valign(Gtk.Align.START)
        window.present()

    def save_current_profile(self, name: str) -> None:
        """Save the current profile for testing as a separate sub."""
        self._add_profile(name, self.current_scan_options)

        # Block signal or else we fire another round of profile loads
        self.combobsp.handler_block(self.combobsp_changed_signal)
        self.combobsp.set_active(self.combobsp.get_num_rows() - 1)
        self.combobsp.handler_unblock(self.combobsp_changed_signal)
        self._profile = name

    def _add_profile(self, name: str | None, profile: Profile | None) -> None:
        """Apply the given profile without resetting the current one."""
        if name is None:
            logger.error("Cannot add profile with no name")
            return

        if profile is None:
            logger.error("Cannot add undefined profile")
            return

        if not isinstance(cast("object", profile), Profile):
            logger.error("%s is not a Profile object", type(profile))
            return

        # if we don't clone the profile,
        # we get strange action-at-a-distance problems
        self.profiles[name] = copy(profile)
        self.combobsp.remove_item_by_text(name)
        self.combobsp.append_text(name)
        logger.debug("Saved profile '%s': %s", name, self.profiles[name])
        self.emit("added-profile", name, self.profiles[name])

    def set_option(
        self, option: Option | None, value: object, uuid: str | None = None
    ) -> None:
        """Provide a placeholder to be overridden by a subclass."""

    def scan_options(self, device: str | None = None) -> None:
        """Provide a placeholder to be overridden by a subclass."""

    def get_devices(self) -> None:
        """Provide a placeholder to be overridden by a subclass."""

    def scan(self) -> None:
        """Provide a placeholder to be overridden by a subclass."""

    def _insert_target(self, k: int) -> tuple[str | None, str]:
        """Return (insert_after, side) for the k-th page scanned in this pass."""
        side = self.side_to_scan
        if self.checkx.get_active():
            position = self.page_number_start + (k - 1) * self.page_number_increment
            return self._uuid_before_position(position), side.value
        if self.sided == Sided.SINGLE:
            return None, "facing"
        if side == SideToScan.FACING:
            if self._batch_start is None:
                slist = self.document
                self._batch_start = len(slist.data) + 1 if slist else 1
            self._batch_n += 1
            return None, "facing"
        if self._batch_n == 0:
            return None, "reverse"
        position = cast("int", self._batch_start) + self._batch_n - k
        return self._uuid_at_position(position), "reverse"

    def _uuid_at_position(self, position: int) -> str | None:
        """Return the page id at the given 1-based position, or None."""
        slist = self.document
        if slist is None or cast("int | None", position) is None:
            return None
        if position < 1 or position > len(slist.data):
            return None
        return cast("str | None", (slist.data[position - 1][2]))

    def _uuid_before_position(self, position: int) -> str | None:
        """Return the page id to insert after for a 1-based position, or None to append."""
        if cast("int | None", position) is None or position < 1:
            return None
        if position == 1:
            return INSERT_AT_START
        return self._uuid_at_position(position - 1)

    def set_profile(self, name: str | None) -> None:
        """Apply the give profile."""
        if name is not None and name != "":
            # Only emit the changed-profile signal when the GUI has caught up
            signal = None

            def do_changed_current_scan_options(
                _1: object, _2: object, uuid_found: str
            ) -> None:
                # A re-entrant or duplicate completion emit can reach this
                # handler when no set_profile is pending, so tolerate an empty
                # stack instead of raising. Only consume the entry we matched,
                # so an unrelated completion (e.g. an option reload emitted
                # with an empty uuid) cannot clear the stack for a still-pending
                # apply, and a duplicate emit cannot commit twice (the handler
                # is disconnected on match).
                if not self.setting_profile:
                    return
                if self.setting_profile[0] == uuid_found:
                    self.disconnect(signal)
                    self.setting_profile.pop(0)

                    # set property before emitting signal to ensure callbacks
                    # receive correct value
                    self._profile = name
                    self.emit("changed-profile", name)

            signal = self.connect(
                "changed-current-scan-options", do_changed_current_scan_options
            )

            # Add UUID to the stack and therefore don't unset the profile name
            self.setting_profile.append(self.profiles[name].uuid)
            self.set_current_scan_options(self.profiles[name])

        # no need to wait - nothing to do
        else:
            # set property before emitting signal to ensure callbacks
            # receive correct value
            self._profile = name
            self.emit("changed-profile", name)

    def remove_profile(self, name: str | None) -> None:
        """Remove the profile. If it is active, deselect it first."""
        if (name is not None) and name in self.profiles:
            self.combobsp.remove_item_by_text(name)
            self.emit("removed-profile", name)
            del self.profiles[name]

    def set_current_scan_options(self, profile: Profile | None) -> None:
        """Set options to given profile."""
        if profile is None:
            logger.error("Cannot add undefined profile")
            return

        if not isinstance(cast("object", profile), Profile):
            logger.error("%s is not a Profile object", type(profile))
            return

        # forget the previous option info calls, as these are only interesting
        # *whilst* setting a profile, and now we are starting from scratch
        self._option_info = {}
        self._reverted_option_counts = {}

        # If we have no options set, no need to reset to defaults
        if self.current_scan_options.num_backend_options() == 0:
            self._add_current_scan_options(profile)
            return

        # reload to get defaults before applying profile
        signal = None
        self.current_scan_options = copy(profile)

        def do_reloaded_scan_options(_widget: object) -> None:
            nonlocal signal
            self.disconnect(signal)
            self._add_current_scan_options(profile)

        signal = self.connect("reloaded-scan-options", do_reloaded_scan_options)
        self.scan_options(self.device)

    def _add_current_scan_options(self, profile: Profile | None) -> None:
        """Apply options referenced by hashref without resetting existing options."""
        if profile is None:
            logger.error("Cannot add undefined profile")
            return

        if not isinstance(cast("object", profile), Profile):
            logger.error("%s is not a Profile object", type(profile))
            return

        # First clone the profile, as otherwise it would be self-modifying
        clone = copy(profile)
        self._begin_busy()
        self.setting_current_scan_options.append(clone.uuid)

        # Give the GUI a chance to catch up between settings,
        # in case they have to be reloaded.
        # Use the callback to trigger the next loop
        self._set_option_profile(clone, profile.each_backend_option())

    def _set_option_profile(self, profile: Profile, itr: Iterator[int]) -> None:
        self.cursor = "wait"
        try:
            name, val, opt = self._next_backend_option(profile, itr)
        except StopIteration:
            self._finalize_profile(profile)
            return

        if opt is None or opt.cap & enums.CAP_INACTIVE or opt.is_vector:
            if opt is not None and opt.is_vector:
                logger.warning(
                    "Ignoring option '%s' with %d values: this scanner binding"
                    " cannot read or set vector-valued options.",
                    name,
                    opt.num_values,
                )
            else:
                logger.warning("Ignoring inactive option '%s'.", name)
            self._set_option_profile(profile, itr)
            return

        # if we have a profile from a pre-v3 gscan2pdf config, the types
        # are likely wrong, so force the conversion
        val = _coerce_option_value(opt, val)

        if self._skip_backend_option(opt, name, val):
            self._set_option_profile(profile, itr)
            return

        # Avoid a race condition where device_handle is None after a reload
        # Tested by test_race_condition_device_switching and
        # test_infinite_loop_reproduction
        if self.thread.device_handle is None:
            logger.warning("Device handle is None. Skipping option '%s'.", name)

            # Cleanup logic similar to StopIteration block
            if not self.setting_profile:
                self.profile = None
            self._complete_profile_setting(profile)
            return

        # Ignore option if value already within tolerance
        curval = self.thread.get_option_value(opt.name)
        if within_tolerance(
            opt, cast("float", curval), cast("float", val), OPTION_TOLERANCE
        ):
            logger.info("No need to set option '%s': already within tolerance.", name)
            self._set_option_profile(profile, itr)
            return

        # Give up on options the backend keeps reverting: set each option
        # at most MAX_REVERTED_OPTION_COUNT times per top-level apply, then
        # drop it from current_scan_options so later reloads and saved
        # defaults no longer carry it.
        if self._reverted_option_exhausted(name):
            logger.warning(
                "Option '%s' reverted %d times, so it has been dropped from the"
                " current scan options.",
                name,
                self._reverted_option_counts[name],
            )
            if self.current_scan_options.get_option_by_name(name) is not None:
                self.current_scan_options.remove_backend_option_by_name(name)
            self._set_option_profile(profile, itr)
            return

        logger.debug(
            "Setting option '%s'%s", name, _option_value_message(opt, curval, val)
        )
        self._set_option_with_hook(profile, itr, opt, val)

    def _reverted_option_exhausted(self, name: str) -> bool:
        """Return whether the option may no longer be re-applied.

        Counts how often the option has been set during this top-level apply;
        once it reaches MAX_REVERTED_OPTION_COUNT, further sets are refused.
        """
        if self._reverted_option_counts.get(name, 0) >= MAX_REVERTED_OPTION_COUNT:
            return True
        self._reverted_option_counts[name] = (
            self._reverted_option_counts.get(name, 0) + 1
        )
        return False

    def _next_backend_option(
        self, profile: Profile, itr: Iterator[int]
    ) -> tuple[str, object, Option | None]:
        """Return the next backend option from the profile iterator."""
        i = next(itr)
        name, val = profile.get_backend_option_by_index(i)
        options = self.available_scan_options
        opt = options.by_name(name)
        return name, val, opt

    def _skip_backend_option(self, opt: Option, name: str, val: object) -> bool:
        """Return True if the option should not be applied."""
        # Don't try to set invalid option
        if isinstance(opt.constraint, list) and val not in opt.constraint:
            logger.warning("Ignoring invalid argument '%s' for option '%s'.", val, name)
            return True

        # Ignore option if info from previous set_option() reported SANE_INFO_INEXACT
        if (
            opt.name in self._option_info
            and self._option_info[opt.name] & enums.INFO_INEXACT
        ):
            logger.warning(
                "Skip setting option '%s' to '%s', as previous call"
                " set SANE_INFO_INEXACT",
                name,
                val,
            )
            return True
        return False

    def _set_option_with_hook(
        self, profile: Profile, itr: Iterator[int], opt: Option, val: object
    ) -> None:
        """Set the option, continuing with the profile once the backend confirms it."""
        signal = None

        def do_changed_scan_option(
            _widget: object, _optname: object, _optval: object, uuid: str
        ) -> None:
            # With multiple reloads, this can get called several times,
            # so only react to signal from the correct profile
            if uuid == profile.uuid:
                self.disconnect(signal)
                self._set_option_profile(profile, itr)

        signal = self.connect("changed-scan-option", do_changed_scan_option)
        self.set_option(opt, val, profile.uuid)

    def _complete_profile_setting(self, profile: Profile) -> None:
        """Mark the current scan options as set for the given profile."""
        self._prune_vector_options()
        if self.setting_current_scan_options:
            self.setting_current_scan_options.pop()
        self.emit(
            "changed-current-scan-options", self.current_scan_options, profile.uuid
        )
        self.cursor = "default"
        self._end_busy()

    def _prune_vector_options(self) -> None:
        """Drop vector-valued options this binding cannot read or set."""
        options = self.available_scan_options
        names = []
        for i in self.current_scan_options.each_backend_option():
            name, _val = self.current_scan_options.get_backend_option_by_index(i)
            opt = options.by_name(name)
            if opt is not None and opt.is_vector:
                names.append(name)
        for name in names:
            logger.warning(
                "Removing option '%s' from the current scan options: this"
                " scanner binding cannot read or set vector-valued options.",
                name,
            )
            self.current_scan_options.remove_backend_option_by_name(name)

    def _finalize_profile(self, profile: Profile) -> None:
        # Having set all backend options, set the frontend options
        # Set paper formats first to make sure that any paper required is
        # available
        self._set_paper_sizes(self.paper_sizes)
        for key in profile.each_frontend_option():
            setattr(self, key, profile.get_frontend_option(key))
        self._complete_profile_setting(profile)

    def _update_widget_value(self, opt: Option, val: object) -> None:
        """Update widget with value."""
        if opt.name not in self.option_widgets:
            logger.warning("Widget for option '%s' undefined.", opt.name)
            return
        widget = self.option_widgets[opt.name]
        logger.debug(
            "Setting widget '%s'%s",
            opt.name,
            "" if opt.type == enums.TYPE_BUTTON else f" to '{val}'.",
        )
        blocked = widget.signal is not None and widget.handler_is_connected(
            widget.signal
        )
        if blocked:
            widget.handler_block(widget.signal)
        if isinstance(widget, (Gtk.CheckButton, Gtk.Switch)):
            self._set_checkbutton_active(widget, val)
        elif isinstance(widget, Gtk.SpinButton):
            self._set_spinbutton_value(widget, val)
        elif isinstance(widget, (Gtk.ComboBox, Gtk.DropDown)):
            self._set_combobox_value(widget, opt, val)
        elif isinstance(widget, Gtk.Entry):
            self._set_entry_value(widget, val)

        if blocked:
            widget.handler_unblock(widget.signal)

    def _set_checkbutton_active(
        self, widget: Gtk.CheckButton | Gtk.Switch, val: object
    ) -> None:
        if widget.get_active() != val:
            widget.set_active(val)

    def _set_spinbutton_value(self, widget: Gtk.SpinButton, val: object) -> None:
        if widget.get_value() != val:
            widget.set_value(val)

    def _set_combobox_value(
        self, widget: Gtk.ComboBoxText | ComboBoxText, opt: Option, val: object
    ) -> None:
        constraint = cast("list[Any]", opt.constraint)
        if constraint[widget.get_active()] != val:
            index = constraint.index(val)
            if index > NO_INDEX:
                widget.set_active(index_=index)

    def _set_entry_value(self, widget: Gtk.Entry, val: object) -> None:
        if widget.get_text() != val:
            widget.set_text(val)

    def _get_xy_resolution(self) -> tuple[float | None, float | None]:
        """Return x and y values for resolution."""
        options = self.available_scan_options
        if not options:
            return None, None
        resolution, xres, yres = [
            _resolution_value(cast("SaneThread", self.thread), name)
            for name in ("resolution", "x-resolution", "y-resolution")
        ]

        # Potentially, a scanner could offer all three options, but then unset
        # resolution once the other two have been set.
        if resolution:
            # The resolution option, plus one of the other two, is defined.
            # Most sensibly, we should look at the order they were set.
            # However, if none of them are in current-scan-options, they still have
            # their default setting, and which of those gets priority is certainly
            # scanner specific.
            if xres == 0 and yres == 0:
                return resolution, resolution
            current_scan_options = self.current_scan_options
            for i in current_scan_options.each_backend_option():
                name, val = current_scan_options.get_backend_option_by_index(i)
                if name == "resolution":
                    xres = cast("float", val)
                    yres = cast("float", val)
                elif name == "x-resolution":
                    xres = cast("float", val)
                elif name == "y-resolution":
                    yres = cast("float", val)

        if xres == 0:
            xres = POINTS_PER_INCH
        if yres == 0:
            yres = POINTS_PER_INCH
        return xres, yres

    def _get_label_for_option(self, name: str) -> str | None:
        """Return the label text of the option."""
        widget = self.option_widgets[name]
        # Option widgets are always packed into their hbox before being
        # recorded in option_widgets and are never re-parented.
        hbox = cast("Gtk.Widget", widget.get_parent())
        for child in list(hbox.observe_children()):
            if isinstance(child, Gtk.Label):
                return cast("str | None", (child.get_text()))
        return None

    def _changed_scan_option_callback(
        self,
        _dialog: object,
        name: str,
        value: object,
        _uuid: object,
        bscannum: Gtk.CheckButton,
    ) -> None:
        options = self.available_scan_options
        opt = options.by_name("source")
        if opt is not None and name == opt.name:
            was_flatbed = self._flatbed_source_cached
            is_flatbed = options.flatbed_value_selected(value)
            self._flatbed_source_cached = is_flatbed

            if is_flatbed and was_flatbed is not True:
                self._flatbed_page_count_explicit = False
                bscannum.set_active(True)
                self.num_pages = 1
                if not self.allow_batch_flatbed:
                    self.sided = Sided.SINGLE

            if is_flatbed:
                self.framen.set_sensitive(sensitive=self.allow_batch_flatbed)
            else:
                self._flatbed_page_count_explicit = False
                self.framen.set_sensitive(sensitive=True)
                if self.adf_defaults_scan_all_pages and re.search(
                    r"(ADF|Automatic[ ]Document[ ]Feeder)",
                    str(value),
                    re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE,
                ):
                    self.num_pages = 0

        self._flatbed_or_duplex_callback()
        self._update_unbounded_label()


def _geometry_option(opt: Option) -> bool:
    """Return true if we have a valid geometry option."""
    return (
        opt.type in [enums.TYPE_FIXED, enums.TYPE_INT]
        and opt.unit in [enums.UNIT_MM, enums.UNIT_PIXEL]
        and opt.name in ["tl-x", "tl-y", "br-x", "br-y", "page-height", "page-width"]
    )


def _value_for_active_option(value: object, opt: Option) -> bool:
    """Return if the value is defined and the option is active."""
    return value is not None and not opt.cap & enums.CAP_INACTIVE


def _option_value_message(opt: Option, curval: object, val: object) -> str:
    """Return the value description for the change log message."""
    if opt.type == enums.TYPE_BUTTON:
        return ""
    return f" from '{curval}' to '{val}'."


def _save_profile_callback(_widget: Gtk.Button, parent: Scan) -> None:
    dialog = Dialog(
        title=_("Name of scan profile"),
        transient_for=parent,
        destroy_with_parent=True,
    )
    dialog.add_buttons(
        _("OK"), Gtk.ResponseType.OK, _("Cancel"), Gtk.ResponseType.CANCEL
    )
    pad_action_area(dialog)
    pad_content_area(dialog.get_content_area())
    hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
    label = Gtk.Label(label=_("Name of scan profile"))
    hbox.append(label)
    entry = Gtk.Entry()
    entry.set_activates_default(True)
    pack_box(hbox, entry, expand=True)
    dialog.get_content_area().append(hbox)
    dialog.set_default_response(Gtk.ResponseType.OK)
    flag = True
    while flag:
        if run_dialog(dialog) == Gtk.ResponseType.OK:
            name = entry.get_text()
            if not re.search(r"^\s*$", name, re.MULTILINE | re.DOTALL | re.VERBOSE):
                if name in parent.profiles:
                    warning = _("Profile '%s' exists. Overwrite?") % (name)
                    dialog2 = Dialog(
                        title=warning,
                        transient_for=dialog,
                        destroy_with_parent=True,
                    )
                    dialog2.add_buttons(
                        _("OK"),
                        Gtk.ResponseType.OK,
                        _("Cancel"),
                        Gtk.ResponseType.CANCEL,
                    )
                    pad_action_area(dialog2)
                    pad_content_area(dialog2.get_content_area())
                    label = Gtk.Label(label=warning)
                    dialog2.get_content_area().append(label)
                    if run_dialog(dialog2) == Gtk.ResponseType.OK:
                        parent.save_current_profile(entry.get_text())
                        flag = False

                    dialog2.destroy()

                else:
                    parent.save_current_profile(entry.get_text())
                    flag = False

        else:
            flag = False

    dialog.destroy()


def _edit_profile_callback(_widget: Gtk.Button, parent: Scan) -> None:

    name = parent.profile
    msg, profile = None, None
    if name is None or name == "":
        msg = _("Editing current scan options")
        profile = parent.current_scan_options

    else:
        msg = _('Editing scan profile "%s"') % (name)
        profile = parent.profiles[name]

    dialog = Dialog(
        title=msg,
        transient_for=parent,
        destroy_with_parent=True,
    )
    dialog.add_buttons(
        _("OK"), Gtk.ResponseType.OK, _("Cancel"), Gtk.ResponseType.CANCEL
    )
    pad_action_area(dialog)
    pad_content_area(dialog.get_content_area())
    label = Gtk.Label(label=msg)
    pack_box(dialog.get_content_area(), label, expand=True)

    # Clone so that we can cancel the changes, if necessary
    profile = copy(profile)
    _build_profile_table(
        profile, parent.available_scan_options, dialog.get_content_area()
    )
    dialog.set_default_response(Gtk.ResponseType.OK)

    # save the profile and reload
    if run_dialog(dialog) == Gtk.ResponseType.OK:
        if (name is None) or name == "":
            parent.set_current_scan_options(profile)

        else:
            parent.profiles[name] = profile

            # unset profile to allow us to set it again on reload
            parent.profile = None

            # emit signal to update settings
            parent.emit("added-profile", name, parent.profiles[name])
            signal = None

            def do_parent_reloaded_scan_options(_widget: object) -> None:
                parent.disconnect(signal)
                parent.set_profile(name)

            signal = parent.connect(
                "reloaded-scan-options", do_parent_reloaded_scan_options
            )
            parent.scan_options(parent.device)

    dialog.destroy()


def _unit_label(unit: str) -> str | None:
    """Return the translated label for the given unit."""
    labels = {
        enums.UNIT_PIXEL: _("pel"),
        enums.UNIT_BIT: _("bit"),
        enums.UNIT_MM: _("mm"),
        enums.UNIT_DPI: _("ppi"),
        enums.UNIT_PERCENT: PERCENT,
        enums.UNIT_MICROSECOND: _("μs"),
    }
    return labels.get(unit)


def _backend_title(opt: Option | None, name: str) -> str:
    """Return the display title for a backend profile option."""
    if opt is None:
        return name
    title = opt.title
    if not title:
        title = opt.name
    return d_sane(title)


def _format_number_value(value: object) -> str:
    """Return a locale-formatted number without a superfluous decimal part."""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else format_number_precise(value)
    return str(value)


def _format_scalar_value(value: object) -> str:
    """Return a single stored value formatted for display."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return _("On") if value else _("Off")
    if isinstance(value, (int, float)):
        return _format_number_value(value)
    return d_sane(str(value))


def _format_backend_value(opt: Option | None, value: object) -> str:
    """Return the display value for a backend profile option."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        text = ", ".join(_format_scalar_value(item) for item in value)
        unit = _unit_label(opt.unit) if opt is not None else None
        return f"{text} {unit}" if unit is not None else text
    if opt is not None and opt.type == enums.TYPE_BOOL:
        return _("On") if value else _("Off")
    if opt is not None and opt.type == enums.TYPE_BUTTON:
        return ""
    if opt is not None and opt.type in (enums.TYPE_INT, enums.TYPE_FIXED):
        text = _format_number_value(value)
        unit = _unit_label(opt.unit)
        return f"{text} {unit}" if unit is not None else text
    return _format_scalar_value(value)


def _frontend_label(name: str) -> str:
    """Return a translated label for a frontend profile option."""
    labels = {
        "paper": _("Paper size"),
        "num_pages": _("Number of pages"),
    }
    if name in labels:
        return labels[name]
    label = name.replace("_", " ").strip()
    return label[:1].upper() + label[1:]


def _format_frontend_value(name: str, value: object) -> str:
    """Return the display value for a frontend profile option."""
    if name == "paper":
        return _("Manual") if value in (None, "") else str(value)
    if value is None:
        return ""
    if name == "num_pages":
        return _("Scan all pages") if value == 0 else str(value)
    return str(value)


def _new_profile_grid() -> Gtk.Grid:
    """Return a grid that aligns the profile option columns."""
    grid = Gtk.Grid()
    grid.set_column_spacing(DIALOG_ROW_SPACING)
    grid.set_row_spacing(DIALOG_ROW_SPACING)
    grid.set_hexpand(True)
    grid.set_valign(Gtk.Align.START)
    return grid


def _attach_profile_row(
    grid: Gtk.Grid,
    row: int,
    title: str,
    value: str,
    button: Gtk.Button,
) -> None:
    """Attach one option title, value and remove button to the grid."""
    label = Gtk.Label(label=title)
    label.set_xalign(0)
    grid.attach(label, 0, row, 1, 1)

    value_label = Gtk.Label(label=value)
    value_label.set_xalign(0)
    value_label.set_hexpand(True)
    value_label.set_ellipsize(Pango.EllipsizeMode.END)
    value_label.set_max_width_chars(PROFILE_VALUE_MAX_WIDTH_CHARS)
    if value:
        value_label.set_tooltip_text(value)
    grid.attach(value_label, 1, row, 1, 1)

    button.set_halign(Gtk.Align.END)
    button.set_valign(Gtk.Align.CENTER)
    grid.attach(button, 2, row, 1, 1)


def do_delete_profile_backend_item(_widget: Gtk.Button, data: list[object]) -> None:
    """Handle a delete profile button click."""
    profile, options, vbox, frameb, framef, name, i = data
    logger.debug("removing option '%s' from profile", name)
    profile.remove_backend_option_by_index(i)
    frameb.unparent()
    framef.unparent()
    _build_profile_table(cast("Profile", profile), cast("Options", options), vbox)


def _build_profile_table(profile: Profile, options: Options, vbox: Gtk.Box) -> None:

    frameb = Gtk.Frame(label=_("Backend options"))
    framef = Gtk.Frame(label=_("Frontend options"))
    pack_box(vbox, frameb)
    pack_box(vbox, framef)

    grid = _new_profile_grid()
    frameb.set_child(grid)
    for row, i in enumerate(profile.each_backend_option()):
        name, val = profile.get_backend_option_by_index(i)
        opt = options.by_name(name)
        title = _backend_title(opt, name)
        button = icon_button(
            "edit-delete-symbolic",
            _("Remove %(option)s from the profile") % {"option": title},
        )
        button.connect(
            "clicked",
            do_delete_profile_backend_item,
            [profile, options, vbox, frameb, framef, name, i],
        )
        _attach_profile_row(grid, row, title, _format_backend_value(opt, val), button)

    grid = _new_profile_grid()
    framef.set_child(grid)

    def do_delete_profile_frontend_item(_widget: Gtk.Button, _name: str) -> None:
        logger.debug("removing option '%s' from profile", _name)
        profile.remove_frontend_option(_name)
        frameb.unparent()
        framef.unparent()
        _build_profile_table(profile, options, vbox)

    for row, name in enumerate(profile.each_frontend_option()):
        title = _frontend_label(name)
        button = icon_button(
            "edit-delete-symbolic",
            _("Remove %(option)s from the profile") % {"option": title},
        )
        button.connect("clicked", do_delete_profile_frontend_item, name)
        value = profile.get_frontend_option(name)
        _attach_profile_row(
            grid, row, title, _format_frontend_value(name, value), button
        )

    vbox.set_visible(True)


def _new_val(oldval: object, newval: object) -> bool:
    return ((newval is not None) and (oldval is not None) and newval != oldval) or (
        (newval is not None) ^ (oldval is not None)
    )


def make_progress_string(i: int, num_pages: int) -> str:
    """Return a progress string."""
    if num_pages > 0:
        return _("Scanning page %(current)d of %(total)d") % {
            "current": i,
            "total": num_pages,
        }
    return _("Scanning page %(current)d") % {"current": i}

"""Scan dialog for SANE backend."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

from gi.repository import GLib, GObject, Gtk
from typing_extensions import override

from scantpaper.const import (
    DIALOG_ROW_SPACING,
    EMPTY,
    MAX_FLATBED_SCAN_DELAY_SECONDS,
)
from scantpaper.dialog.scan import (
    Scan,
    _geometry_option,
    _vector_count_text,
    make_progress_string,
)
from scantpaper.dropdown import DropDown
from scantpaper.frontend import enums
from scantpaper.frontend.image_sane import SaneThread
from scantpaper.helpers import (
    _weak_callback,
    configure_fractional_spinbutton,
    format_number_precise,
    parse_number,
    spin_step,
)
from scantpaper.i18n import _, d_sane, ngettext
from scantpaper.scanner.options import Options
from scantpaper.scanner.policy import (
    SourceLimits,
    clamp_option_value,
    depth_mismatch,
    must_force_single_flatbed_page,
    requires_facing_first,
    resolve_requested_pages,
    should_clear_profile,
)

if TYPE_CHECKING:
    from scantpaper.basethread import Response
    from scantpaper.scanner.options import Option

LAST_PAGE = -1
FIRST_OPTIONS_PAGE = 2
CANCEL_RECOVERY_TIMEOUT_MS = 5000
logger = logging.getLogger(__name__)


class SaneScanDialog(Scan):
    """Scan dialog for SANE backend."""

    cycle_sane_handle = GObject.Property(
        type=bool,
        default=False,
        nick="Cycle SANE handle after scan",
        blurb="In some scanners, this allows the ADF to eject the last page",
    )
    cancel_between_pages = GObject.Property(
        type=bool,
        default=False,
        nick="Cancel previous page when starting new one",
        blurb="Otherwise, some Brother scanners report out of documents, "
        "despite scanning from flatbed.",
    )
    flatbed_scan_delay = GObject.Property(
        type=int,
        default=0,
        nick="Delay between flatbed scans",
        blurb="Seconds to wait between pages of an automatic flatbed batch",
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise SaneScanDialog."""
        super().__init__(*args, **kwargs)
        self.thread = SaneThread()
        self.thread.start()
        self.geometry_boxes = None
        self._option_info = {}
        self._cancel_watchdog_id: int | None = None
        self._destroyed = False

    @override
    def destroy(self) -> None:
        """Mark the dialog destroyed and stop pending recovery timers."""
        self._destroyed = True
        self._stop_cancel_watchdog()
        super().destroy()

    @override
    def get_devices(self) -> None:
        """Run Sane.get_devices()."""
        self.cursor = "wait"
        pbar = None
        hboxd = self.hboxd

        def started_callback(_data: object) -> None:
            """Set up ProgressBar."""
            nonlocal pbar
            pbar = Gtk.ProgressBar()
            pbar.set_show_text(True)
            pbar.set_pulse_step(self.progress_pulse_step)
            pbar.set_text(_("Fetching list of devices"))
            hboxd.append(pbar)
            pbar.set_hexpand(True)
            hboxd.set_visible(False)
            hboxd.set_visible(True)
            pbar.set_visible(True)

        def running_callback(_data: object) -> None:
            nonlocal pbar
            pbar.pulse()

        def finished_callback(response: Response) -> None:
            nonlocal self
            nonlocal pbar
            pbar.unparent()
            device_list = response.info
            logger.info("sane.get_devices() returned: %s", device_list)
            self.device_list = device_list
            if len(cast("list[object]", device_list)) == 0:
                self.emit("process-error", "get_devices", _("No devices found"))
                self.destroy()

            hboxd.set_visible(True)
            self.cursor = "default"

        self.thread.get_devices(
            started_callback=started_callback,
            running_callback=running_callback,
            finished_callback=finished_callback,
        )

    @override
    def scan_options(self, device: str | None = None) -> None:
        """Retrieve device-dependent scan options."""
        if device is None:
            device = self.device

        # Remove any existing pages
        while self.notebook.get_n_pages() > FIRST_OPTIONS_PAGE:
            self.notebook.remove_page(LAST_PAGE)

        # Remove lookups to geometry boxes and option widgets
        self.geometry_boxes = None
        self.option_widgets = {}
        self._option_info = {}

        # The device open and the option retrieval that follows it are one
        # busy unit. Start it synchronously so a click between the request and
        # the thread starting is remembered rather than starting a scan early.
        self._begin_busy()
        self.thread.open_device(
            device_name=self.device,
            started_callback=self._device_opening_started,
            running_callback=self._running_callback,
            finished_callback=self._device_opened,
            error_callback=self._device_open_error,
        )

    def _running_callback(self, _data: object) -> None:
        self.emit("changed-progress", None, None)

    def _device_opening_started(self, _data: object) -> None:
        self.cursor = "wait"
        self.emit("started-process", _("Opening device"))

        # Options are being prepared, but the Scan action stays available so
        # an activation can be remembered instead of dropped by GTK.
        self._update_scan_button_sensitivity()

    def _device_opened(self, _data: object) -> None:
        self.emit("finished-process", "open_device")
        self._request_scan_options()

    def _device_open_error(self, response: Response) -> None:
        self.emit(
            "process-error",
            "open_device",
            _("Error opening device: ") + cast("str", response.status),
        )
        self.cursor = "default"
        self._scan_available = False
        self._end_busy()
        self._update_scan_button_sensitivity()

    def _request_scan_options(self) -> None:
        def started_callback(_data: object) -> None:
            self.emit("started-process", _("Retrieving options"))

        def finished_callback(response: Response) -> None:
            options = Options(cast("list[Option] | None", response.info))
            self._initialise_options(options)
            self.emit("finished-process", "find_scan_options")

            # This fires the reloaded-scan-options signal,
            # so don't set this until we have finished
            self.available_scan_options = options
            self._set_paper_sizes(self.paper_sizes)
            self.cursor = "default"
            self._scan_available = True
            self._end_busy()
            self._update_scan_button_sensitivity()

        def error_callback(response: Response) -> None:
            self.emit(
                "process-error",
                "find_scan_options",
                _("Error retrieving scanner options: ") + cast("str", response.status),
            )
            self.cursor = "default"
            self._scan_available = False
            self._update_scan_button_sensitivity()

        self.thread.get_options(
            started_callback=started_callback,
            running_callback=self._running_callback,
            finished_callback=finished_callback,
            error_callback=error_callback,
        )

    def _initialise_options(self, options: Options) -> None:
        logger.debug("sane.get_option_descriptor() returned: %s", options)
        vbox, hboxp = None, None
        num_dev_options = options.num_options()

        # We have hereby removed the active profile and paper,
        # so update the properties without triggering the signals
        self._profile = None
        self.combobsp.set_active(-1)
        self._paper = None
        self.combobp = None  # So we don't carry over from one device to another
        for i in range(1, num_dev_options):
            opt = options.by_index(i)
            vbox, hboxp = self._initialise_option(vbox, hboxp, options, opt)

        # Show new pages
        for i in range(2, self.notebook.get_n_pages()):
            self.notebook.get_nth_page(i).set_visible(True)

        self._scan_available = True
        self._end_busy()
        self._update_scan_button_sensitivity()

    def _new_group_page(self, opt: Option) -> Gtk.Box:
        vbox = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=DIALOG_ROW_SPACING,
            valign=Gtk.Align.START,
        )
        text = (
            d_sane(opt.title)
            if (
                opt.type == enums.TYPE_GROUP
                # A brother scanner used an empty string as a group title,
                # which then results in a tab with no title, which is
                # confusing and can be missed, so set to the default.
                and opt.title != EMPTY
            )
            else _("Scan Options")
        )
        scwin = Gtk.ScrolledWindow()
        self.notebook.append_page(scwin, Gtk.Label(label=text))
        scwin.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scwin.set_child(vbox)
        return vbox

    def _initialise_option(
        self,
        vbox: Gtk.Box | None,
        hboxp: Gtk.Box | None,
        options: Options,
        opt: Option,
    ) -> tuple[Gtk.Box | None, Gtk.Box | None]:
        # Notebook page for group
        if opt.type == enums.TYPE_GROUP or vbox is None:
            vbox = self._new_group_page(opt)
            if opt.type == enums.TYPE_GROUP:
                return vbox, hboxp

        if not opt.cap & enums.CAP_SOFT_DETECT:
            return vbox, hboxp

        # Define HBox for paper size here
        # so that it can be put before first geometry option
        if hboxp is None and _geometry_option(opt):
            hboxp = Gtk.Box(spacing=DIALOG_ROW_SPACING)
            vbox.append(hboxp)

        # HBox for option
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        if opt.cap & enums.CAP_INACTIVE or not opt.cap & enums.CAP_SOFT_SELECT:
            hbox.set_sensitive(False)

        if opt.is_vector:
            # The binding cannot read the values, so do not fetch one.
            widget = self._create_widget_vector(opt, hbox)
        else:
            try:
                val = self.thread.get_option_value(opt.name)
            except (KeyError, AttributeError):
                val = None
            widget = self._create_widget(opt, val, hbox)
            if widget is None:
                return vbox, hboxp

        self._pack_widget(widget, [options, opt, hbox, hboxp])
        return vbox, hboxp

    def _create_widget_switch(self, opt: Option, val: object) -> Gtk.Switch:
        widget = Gtk.Switch()
        if val:
            widget.set_active(True)

        def activate_switch_cb(_widget: Gtk.Switch, _arg2: object) -> None:
            self.num_reloads = 0  # num-reloads is read-only
            self._reverted_option_counts.pop(opt.name, None)
            value = widget.get_active()
            self.set_option(opt, value=value)

        widget.signal = widget.connect("notify::active", activate_switch_cb)
        return widget

    def _create_widget_button(self, opt: Option) -> Gtk.Button:
        widget = Gtk.Button(label=d_sane(opt.title))

        def clicked_button_cb(_widget: Gtk.Button) -> None:
            self.num_reloads = 0  # num-reloads is read-only
            self._reverted_option_counts.pop(opt.name, None)
            self.set_option(opt, value=None)

        widget.signal = widget.connect("clicked", clicked_button_cb)
        return widget

    def _create_widget_spinbutton(
        self, opt: Option, val: object
    ) -> Gtk.SpinButton | None:
        constraint = cast("tuple[float, float, float]", opt.constraint)
        if constraint[0] > constraint[1]:
            logger.error(
                _(
                    "Ignoring scan option '%(name)s', minimum range "
                    "(%(minimum)s) > maximum (%(maximum)s)"
                ),
                {
                    "name": opt.name,
                    "minimum": constraint[0],
                    "maximum": constraint[1],
                },
            )
            return None
        step = spin_step(constraint)

        widget = Gtk.SpinButton.new_with_range(constraint[0], constraint[1], step)

        # Set the default
        if val is not None and not opt.cap & enums.CAP_INACTIVE:
            widget.set_value(val)

        # Size fields take fractional values, with the locale's decimal
        # separator, trimmed display and strict commit-time input.
        if opt.type == enums.TYPE_FIXED:
            configure_fractional_spinbutton(widget)

        last_forwarded: list[object] = [None]

        def value_changed_spinbutton_cb(_widget: Gtk.SpinButton) -> None:
            self.num_reloads = 0  # num-reloads is read-only
            self._reverted_option_counts.pop(opt.name, None)
            value = widget.get_value()
            if opt.type == enums.TYPE_INT:
                value = int(value)
            if last_forwarded[0] != value:
                last_forwarded[0] = value
                self.set_option(opt, value=value)

        widget.signal = widget.connect("value-changed", value_changed_spinbutton_cb)
        return widget

    def _create_widget_combobox(self, opt: Option, val: object) -> DropDown:
        widget = DropDown()
        index = 0
        for i, constraint in enumerate(cast("list[object]", opt.constraint)):
            if isinstance(constraint, (int, float)):
                widget.append_text(format_number_precise(constraint))
            else:
                widget.append_text(d_sane(str(constraint)))
            if val is not None and constraint == val:
                index = i

        # Set the default
        widget.set_active(index)

        def changed_combobox_cb(_arg: DropDown) -> None:
            self.num_reloads = 0  # num-reloads is read-only
            self._reverted_option_counts.pop(opt.name, None)
            i = widget.get_active()

            # refetch options in case they have changed.
            # tested by 06197_Dialog_Scan_Image_Sane
            options = self.available_scan_options
            updated_opt = options.by_name(opt.name)
            self.set_option(
                updated_opt, value=cast("list[object]", updated_opt.constraint)[i]
            )

        widget.signal = widget.connect("changed", changed_combobox_cb)
        return widget

    def _create_widget_entry(self, opt: Option, val: object) -> Gtk.Entry:
        widget = Gtk.Entry()

        # Set the default

        if val is not None and not opt.cap & enums.CAP_INACTIVE:
            if opt.type in (enums.TYPE_INT, enums.TYPE_FIXED):
                widget.set_text(format_number_precise(cast("float", val)))
            else:
                widget.set_text(str(val))

        def activate_entry_cb(_widget: Gtk.Entry) -> None:
            self.num_reloads = 0  # num-reloads is read-only
            self._reverted_option_counts.pop(opt.name, None)
            if opt.type == enums.TYPE_FIXED:
                try:
                    value = parse_number(widget.get_text())
                except ValueError:
                    return
            elif opt.type == enums.TYPE_INT:
                try:
                    value = parse_number(widget.get_text(), int)
                except ValueError:
                    return
            else:
                value = widget.get_text()
            self.set_option(opt, value=value)

        widget.signal = widget.connect("activate", activate_entry_cb)
        return widget

    def _create_widget(
        self, opt: Option, val: object, hbox: Gtk.Box
    ) -> Gtk.Widget | None:

        self._create_widget_title(opt, hbox)

        widget = None
        if opt.type == enums.TYPE_BOOL:
            widget = self._create_widget_switch(opt, val)
        elif opt.type == enums.TYPE_BUTTON:
            widget = self._create_widget_button(opt)
        elif isinstance(opt.constraint, tuple):
            widget = self._create_widget_spinbutton(opt, val)
        elif isinstance(opt.constraint, list):
            widget = self._create_widget_combobox(opt, val)
        else:
            widget = self._create_widget_entry(opt, val)
        return widget

    def _create_widget_title(self, opt: Option, hbox: Gtk.Box) -> None:
        """Append the option's translated title as a label."""
        if opt.type == enums.TYPE_BUTTON:
            return
        text = opt.title
        if text == EMPTY:
            text = opt.name
        hbox.append(Gtk.Label(label=d_sane(text)))

    def _create_widget_vector(self, opt: Option, hbox: Gtk.Box) -> Gtk.Label:
        """Return a disabled count label for a vector-valued option."""
        self._create_widget_title(opt, hbox)
        widget = Gtk.Label(label=_vector_count_text(opt.num_values))
        widget.signal = None
        hbox.set_sensitive(False)
        hbox.set_tooltip_text(d_sane(opt.desc))
        return widget

    def _post_set_option_hook(
        self, option: Option, val: object, uuid: object | None
    ) -> None:

        # We can carry on applying defaults now, if necessary.
        self.emit(
            "finished-process",
            f"set_option {option.name}"
            + (EMPTY if option.type == enums.TYPE_BUTTON else f" to {val}"),
        )

        # Emit the changed-current-scan-options signal
        # unless we are actively setting it.
        # Clear the named profile only when the user manually changes an option
        # (uuid is None). Options set as part of a profile application carry a
        # non-None uuid and must NOT clear the profile, even if setting_profile
        # has already been cleared.
        if should_clear_profile(uuid, self.setting_current_scan_options):
            self.emit("changed-current-scan-options", self.current_scan_options, EMPTY)
            self.profile = None

        self._update_widget_value(option, val)
        self.emit("changed-scan-option", option.name, val, uuid)

    @override
    def set_option(
        self, option: Option | None, value: object, uuid: object | None = None
    ) -> None:
        """Update the sane option in the thread.

        If necessary, reload the options,
        and walking the options tree, update the widgets.
        """
        if option is None:
            return

        if option.is_vector:
            logger.warning(
                "Ignoring option '%s' with %d values: this scanner binding"
                " cannot read or set vector-valued options.",
                option.name,
                option.num_values,
            )
            return

        value = self._clamp_option_value(option, value)

        def started_callback(_data: object) -> None:
            self.emit("started-process", _("Setting option %s") % (option.name))

        def running_callback(_data: object) -> None:
            self.emit("changed-progress", None, None)

        def finished_callback(response: Response) -> None:
            if response.status != "STATUS_INVAL":
                self.current_scan_options.add_backend_option(option.name, value)

            self._option_info[option.name] = response.info
            if response.info & enums.INFO_RELOAD_OPTIONS:
                self._reload_options_after_set(option, value, uuid)
            else:
                self._post_set_option_hook(option, value, uuid)

        def error_callback(response: Response) -> None:
            self.emit(
                "process-error",
                "set_option",
                _("Error setting option: ") + cast("str", response.status),
            )

        self.thread.set_option(
            name=option.name,
            value=value,
            started_callback=started_callback,
            running_callback=running_callback,
            finished_callback=finished_callback,
            error_callback=error_callback,
        )

    def _clamp_option_value(self, option: Option, value: object) -> object:
        """Ensure value is within max-min range of constraint."""
        return clamp_option_value(option, value)

    def _reload_options_after_set(
        self, option: Option, value: object, uuid: object | None
    ) -> None:
        self._begin_busy()

        def started_callback(_data: object) -> None:
            self.emit("started-process", _("Retrieving options"))

        def running_callback(_data: object) -> None:
            self.emit("changed-progress", None, None)

        def finished_callback(data: Response) -> None:
            self._update_options(Options(cast("list[Option] | None", data.info)))
            self._post_set_option_hook(option, value, uuid)
            self._end_busy()

        def error_callback(response: Response) -> None:
            self.emit(
                "process-error",
                "find_scan_options",
                _("Error retrieving scanner options: ") + cast("str", response.status),
            )

        self.thread.get_options(
            started_callback=started_callback,
            running_callback=running_callback,
            finished_callback=finished_callback,
            error_callback=error_callback,
        )

    @override
    def scan(self) -> None:
        """Scan."""
        self._scan_running = True
        self._update_scan_button_sensitivity()
        self.cursor = "progress"

        limits = SourceLimits(
            sided=self.sided,
            side_to_scan=self.side_to_scan,
            allow_batch_flatbed=self.allow_batch_flatbed,
            flatbed_cached=self._flatbed_source_cached,
            flatbed_explicit=self._flatbed_page_count_explicit,
        )
        if must_force_single_flatbed_page(
            self.num_pages,
            self.max_pages,
            limits,
            flatbed_selected=self.flatbed_source_selected(),
        ):
            logger.warning(
                "Refusing an unbounded flatbed batch without an explicit choice"
            )
            self.num_pages = 1

        # Get selected number of pages
        num_pages = resolve_requested_pages(self.num_pages, self.max_pages)
        if requires_facing_first(self.sided, self.side_to_scan, self._batch_n):
            self.emit("process-error", "scan", _("Must scan facing pages first"))

        xresolution, yresolution = self._get_xy_resolution()
        # Capture the effective scan mode and depth once at batch start: they
        # cannot change mid-batch, and reading them here (like resolution)
        # avoids a blocking read from the worker while a page is transferring.
        effective_depth = self._effective_option_value("depth")
        effective_mode = self._effective_option_value("mode")
        i = 1
        self._depth_notice_emitted = False

        def started_callback(_data: object) -> None:
            logger.info("Scanning %s pages", num_pages)
            self.emit("started-process", make_progress_string(i, num_pages))

        def new_page_callback(image_ob: object) -> None:
            nonlocal i
            insert_after, side = self._insert_target(i)
            enforce_depth = self._depth_mismatch(
                image_ob, effective_depth, effective_mode
            )
            if enforce_depth:
                logger.warning(
                    "Device delivered %s data although 1-bit output was "
                    "requested; converting the page to black-and-white",
                    getattr(image_ob, "mode", None),
                )
            self.emit(
                "new-scan",
                image_ob,
                insert_after,
                side,
                xresolution,
                yresolution,
                enforce_depth,
            )
            i += 1
            self.emit(
                "changed-progress",
                None,
                make_progress_string(i, num_pages),
            )
            if enforce_depth and not self._depth_notice_emitted:
                self._depth_notice_emitted = True
                self.emit(
                    "changed-progress",
                    None,
                    _(
                        "Scanner did not deliver the requested 1-bit output;"
                        " the page has been converted to black-and-white"
                    ),
                )

        flatbed_selected = self.available_scan_options.flatbed_selected(
            self.thread.get_option_value
        )
        flatbed_scan_delay = (
            max(0, min(MAX_FLATBED_SCAN_DELAY_SECONDS, self.flatbed_scan_delay))
            if flatbed_selected
            else 0
        )

        def waiting_callback(delay: int) -> None:
            self.emit(
                "changed-progress",
                None,
                ngettext(
                    "Waiting %(delay)d second before the next scan",
                    "Waiting %(delay)d seconds before the next scan",
                    delay,
                )
                % {"delay": delay},
            )

        self.thread.scan_pages(
            dir=self.dir,
            num_pages=num_pages,
            cancel_between_pages=(self.cancel_between_pages and flatbed_selected),
            flatbed_scan_delay=flatbed_scan_delay,
            waiting_callback=waiting_callback,
            started_callback=started_callback,
            running_callback=self._running_callback,
            finished_callback=self._scan_finished_callback,
            new_page_callback=new_page_callback,
            error_callback=self._scan_error_callback,
        )

    def _scan_finished_callback(self, _response: Response) -> None:
        self._stop_cancel_watchdog()
        self.emit("finished-process", "scan_pages")
        self.cursor = "default"
        self._scan_running = False
        self._update_scan_button_sensitivity()
        if self.cycle_sane_handle:
            current = self.current_scan_options
            signal = None

            def reloaded_scan_options_cb(_widget: object) -> None:
                self.disconnect(signal)
                self.set_current_scan_options(current)

            signal = self.connect("reloaded-scan-options", reloaded_scan_options_cb)
            self.scan_options(self.device)

    def _effective_option_value(self, name: str) -> object | None:
        """Return the backend's current value of a scan option, or None.

        A missing or unreadable option (a backend without that option, or an
        inactive one) yields None, which callers treat as "not requested".
        """
        try:
            return self.thread.get_option_value(name)
        except AttributeError:
            return None

    def _depth_mismatch(
        self,
        image_ob: object,
        effective_depth: object | None,
        effective_mode: object | None,
    ) -> bool:
        """Return True when 1-bit output was requested but the frame is deeper.

        Some backends deliver 8-bit frames despite a 1-bit request, for
        example when a hardware compression option is active. The request
        is an effective depth of 1 bit, or an effective bilevel scan mode
        such as Lineart - whether chosen explicitly or the backend default.
        """
        delivered = getattr(image_ob, "mode", None)
        return depth_mismatch(delivered, effective_depth, effective_mode)

    def _scan_error_callback(self, response: Response) -> None:
        self._stop_cancel_watchdog()
        self.emit("process-error", "scan_pages", response.status)
        self.cursor = "default"
        self._scan_running = False
        self._update_scan_button_sensitivity()

    def cancel_scan(self, _widget: Gtk.Widget) -> None:
        """Cancel any running or queued scan processes."""
        self.thread.cancel()
        if self.thread.has_active_batch():
            self._start_cancel_watchdog()
        logger.info("Cancelled scan")

    def _start_cancel_watchdog(self) -> None:
        """Start the bounded recovery timer for a cancelled batch."""
        self._stop_cancel_watchdog()
        self._cancel_watchdog_id = GLib.timeout_add(
            CANCEL_RECOVERY_TIMEOUT_MS, self._cancel_watchdog
        )

    def _stop_cancel_watchdog(self) -> None:
        """Stop the recovery timer if it is running."""
        if self._cancel_watchdog_id is not None:
            GLib.source_remove(self._cancel_watchdog_id)
            self._cancel_watchdog_id = None

    def _cancel_watchdog(self) -> bool:
        """Retire a worker whose backend did not stop after a cancel."""
        self._cancel_watchdog_id = None
        thread = self.thread
        if thread is None or not thread.has_active_batch():
            return False
        logger.error("Scan cancel did not complete; retiring the worker")
        self.cursor = "default"
        self._scan_running = False
        self._scan_available = False
        self._update_scan_button_sensitivity()
        thread.abandon_batch(
            retired_callback=_weak_callback(self, "_recover_after_cancel")
        )
        self.emit(
            "process-error",
            "scan_pages",
            _(
                "The scanner did not respond to cancel. Reconnect the scanner "
                "or choose another device."
            ),
        )
        return False

    def _recover_after_cancel(self, _response: Response | None = None) -> None:
        """Replace the retired worker and reopen the device session."""
        if self._destroyed:
            return
        self.thread = SaneThread()
        self.thread.start()
        if self.device not in [None, ""]:
            self.scan_options(self.device)

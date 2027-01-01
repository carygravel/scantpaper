"""GUI for unpaper."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, cast

import gi

from scantpaper.const import DIALOG_ROW_SPACING
from scantpaper.dependencies import probe_unpaper
from scantpaper.dropdown import DropDown
from scantpaper.helpers import configure_fractional_spinbutton
from scantpaper.i18n import _

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TypedDict

    class UnpaperOption(TypedDict, total=False):
        """One entry in the unpaper options table."""

        type: str
        string: str
        tooltip: str
        options: dict[str, UnpaperOption]
        default: object
        min: int | float
        max: int | float
        step: int | float
        fractional: bool
        export: bool
        widget: object
        order: int
        index: int | None


gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

logger = logging.getLogger(__name__)

OUTPAGES_DUPLEX = 2


class Unpaper:
    """GUI for unpaper."""

    _version = None

    def __init__(self, default: dict[str, object] | None = None) -> None:
        """Initialise unpaper options from the defaults dict."""
        self.default = default if default is not None else {}

        # Set up hash for options
        self.options: dict[str, UnpaperOption] = {
            "layout": {
                "type": "ComboBox",
                "string": _("Layout"),
                "options": {
                    "single": {
                        "string": _("Single"),
                        "tooltip": _(
                            "One page per sheet, oriented upwards without rotation."
                        ),
                    },
                    "double": {
                        "string": _("Double"),
                        "tooltip": _(
                            "Two pages per sheet, landscape orientation "
                            "(one page on the left half, one page on the right half)."
                        ),
                    },
                },
                "default": "single",
            },
            "output-pages": {
                "type": "SpinButton",
                "string": _("# Output pages"),
                "tooltip": _("Number of pages to output."),
                "min": 1,
                "max": 2,
                "step": 1,
                "default": 1,
            },
            "direction": {
                "type": "ComboBox",
                "string": _("Writing system"),
                "options": {
                    "ltr": {
                        "string": _("Left-to-right"),
                        "tooltip": _(
                            "Most writings systems, e.g. Latin, Greek, Cyrillic."
                        ),
                    },
                    "rtl": {
                        "string": _("Right-to-left"),
                        "tooltip": _("Scripts like Arabic or Hebrew."),
                    },
                },
                "default": "ltr",
                "export": False,
            },
            "no-deskew": {
                "type": "CheckButton",
                "string": _("No deskew"),
                "tooltip": _("Disable deskewing."),
                "default": False,
            },
            "no-mask-scan": {
                "type": "CheckButton",
                "string": _("No mask scan"),
                "tooltip": _("Disable mask detection."),
                "default": False,
            },
            "no-mask-center": {
                "type": "CheckButton",
                "string": _("No mask centering"),
                "tooltip": _("Disable mask centering."),
                "default": False,
            },
            "no-blackfilter": {
                "type": "CheckButton",
                "string": _("No black filter"),
                "tooltip": _("Disable black area scan."),
                "default": False,
            },
            "no-grayfilter": {
                "type": "CheckButton",
                "string": _("No gray filter"),
                "tooltip": _("Disable gray area scan."),
                "default": False,
            },
            "no-noisefilter": {
                "type": "CheckButton",
                "string": _("No noise filter"),
                "tooltip": _("Disable noise filter."),
                "default": False,
            },
            "no-blurfilter": {
                "type": "CheckButton",
                "string": _("No blur filter"),
                "tooltip": _("Disable blur filter."),
                "default": False,
            },
            "no-border-scan": {
                "type": "CheckButton",
                "string": _("No border scan"),
                "tooltip": _("Disable border scanning."),
                "default": False,
            },
            "no-border-align": {
                "type": "CheckButton",
                "string": _("No border align"),
                "tooltip": _(
                    "Disable aligning of the area detected by border scanning."
                ),
                "default": False,
            },
            "deskew-scan-direction": {
                "type": "CheckButtonGroup",
                "string": _("Deskew to edge"),
                "tooltip": _(
                    "Edges from which to scan for rotation. Each edge of a mask"
                    " can be used to detect the mask's rotation. If multiple "
                    "edges are specified, the average value will be used, "
                    "unless the statistical deviation exceeds --deskew-scan-deviation."
                ),
                "options": {
                    "left": {
                        "type": "CheckButton",
                        "string": _("Left"),
                        "tooltip": _("Use 'left' for scanning from the left edge."),
                    },
                    "top": {
                        "type": "CheckButton",
                        "string": _("Top"),
                        "tooltip": _("Use 'top' for scanning from the top edge."),
                    },
                    "right": {
                        "type": "CheckButton",
                        "string": _("Right"),
                        "tooltip": _("Use 'right' for scanning from the right edge."),
                    },
                    "bottom": {
                        "type": "CheckButton",
                        "string": _("Bottom"),
                        "tooltip": _("Use 'bottom' for scanning from the bottom."),
                    },
                },
                "default": "left,right",
            },
            "border-align": {
                "type": "CheckButtonGroup",
                "string": _("Align to edge"),
                "tooltip": _("Edge to which to align the page."),
                "options": {
                    "left": {
                        "type": "CheckButton",
                        "string": _("Left"),
                        "tooltip": _("Use 'left' to align to the left edge."),
                    },
                    "top": {
                        "type": "CheckButton",
                        "string": _("Top"),
                        "tooltip": _("Use 'top' to align to the top edge."),
                    },
                    "right": {
                        "type": "CheckButton",
                        "string": _("Right"),
                        "tooltip": _("Use 'right' to align to the right edge."),
                    },
                    "bottom": {
                        "type": "CheckButton",
                        "string": _("Bottom"),
                        "tooltip": _("Use 'bottom' to align to the bottom."),
                    },
                },
            },
            "border-margin": {
                "type": "SpinButtonGroup",
                "string": _("Border margin"),
                "options": {
                    "vertical": {
                        "type": "SpinButton",
                        "string": _("Vertical margin"),
                        "tooltip": _(
                            "Vertical distance to keep from the sheet edge when"
                            " aligning a border area."
                        ),
                        "min": 0,
                        "max": 1000,
                        "step": 1,
                        "order": 0,
                    },
                    "horizontal": {
                        "type": "SpinButton",
                        "string": _("Horizontal margin"),
                        "tooltip": _(
                            "Horizontal distance to keep from the sheet edge "
                            "when aligning a border area."
                        ),
                        "min": 0,
                        "max": 1000,
                        "step": 1,
                        "order": 1,
                    },
                },
            },
            "white-threshold": {
                "type": "SpinButton",
                "string": _("White threshold"),
                "tooltip": _(
                    "Brightness ratio above which a pixel is considered white."
                ),
                "min": 0,
                "max": 1,
                "step": 0.01,
                "default": 0.9,
                "fractional": True,
            },
            "black-threshold": {
                "type": "SpinButton",
                "string": _("Black threshold"),
                "tooltip": _(
                    "Brightness ratio below which a pixel is considered black "
                    "(non-gray). This is used by the gray-filter. This value is"
                    " also used when converting a grayscale image to black-and-white mode."
                ),
                "min": 0,
                "max": 1,
                "step": 0.01,
                "default": 0.33,
                "fractional": True,
            },
        }

    def _add_notebook_page_1(
        self, vbox: Gtk.Box, options: dict[str, UnpaperOption]
    ) -> Gtk.Box:
        vbox1 = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        margin = vbox.get_margin_top()
        vbox1.set_margin_top(margin)
        vbox1.set_margin_bottom(margin)
        vbox1.set_margin_start(margin)
        vbox1.set_margin_end(margin)
        dsbutton = self.add_widget(vbox1, options, "no-deskew")

        # Frame for Deskew Scan Direction
        dframe = self.add_widget(vbox1, options, "deskew-scan-direction")

        def dsbutton_toggled_cb(_widget: Gtk.CheckButton) -> None:
            if dsbutton.get_active():
                dframe.set_sensitive(False)
            else:
                dframe.set_sensitive(True)

        def deskew_scan_direction_button_cb(widget: Gtk.CheckButton) -> None:
            """Ensure that at least one checkbutton stays active."""
            if count_active_children(dframe) == 0:
                widget.set_active(True)

        dsbutton.connect("toggled", dsbutton_toggled_cb)
        for key in options["deskew-scan-direction"]["options"]:
            button = options["deskew-scan-direction"]["options"][key]["widget"]
            button.connect("toggled", deskew_scan_direction_button_cb)

        return vbox1

    def _add_notebook_page_2(
        self, vbox: Gtk.Box, options: dict[str, UnpaperOption]
    ) -> Gtk.Box:
        vbox2 = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        margin = vbox.get_margin_top()
        vbox2.set_margin_top(margin)
        vbox2.set_margin_bottom(margin)
        vbox2.set_margin_start(margin)
        vbox2.set_margin_end(margin)
        bsbutton = self.add_widget(vbox2, options, "no-border-scan")
        babutton = self.add_widget(vbox2, options, "no-border-align")

        # Frame for Align Border
        bframe = self.add_widget(vbox2, options, "border-align")

        def bsbutton_toggled_cb(_widget: Gtk.CheckButton) -> None:
            if bsbutton.get_active():
                bframe.set_sensitive(False)
                babutton.set_sensitive(False)
            else:
                babutton.set_sensitive(True)
                if not babutton.get_active():
                    bframe.set_sensitive(True)

        bsbutton.connect("toggled", bsbutton_toggled_cb)

        def babutton_toggled_cb(_widget: Gtk.CheckButton) -> None:
            if babutton.get_active():
                bframe.set_sensitive(False)
            else:
                bframe.set_sensitive(True)

        babutton.connect("toggled", babutton_toggled_cb)

        # Define margins here to reference them below
        bmframe = self.add_widget(vbox2, options, "border-margin")

        def border_align_button_cb(_widget: Gtk.CheckButton) -> None:
            """Ghost margin if nothing selected."""
            bmframe.set_sensitive(count_active_children(bframe) > 0)

        for key in options["border-align"]["options"]:
            button = options["border-align"]["options"][key]["widget"]
            button.connect("toggled", border_align_button_cb)

        # add_options reapplies the defaults afterwards and the toggle
        # callbacks overwrite this value, so the comparison is unobservable.
        # gremlin: pardon[equivalent] value is overwritten
        bmframe.set_sensitive(count_active_children(bframe) > 0)
        return vbox2

    def add_options(self, vbox: Gtk.Box) -> None:
        """Add options to given vbox."""
        options = self.options

        # Layout ComboBox
        combobl = self.add_widget(vbox, options, "layout")
        outpages = self.add_widget(vbox, options, "output-pages")

        def combobl_changed_cb(_widget: DropDown) -> None:
            if self.get_option("layout") == "double":
                outpages.set_range(1, 2)
            else:
                outpages.set_range(1, 1)

        combobl.connect("changed", combobl_changed_cb)
        combobw = self.add_widget(vbox, options, "direction")

        def outpages_changed_cb(_widget: Gtk.SpinButton) -> None:
            combobw.get_parent().set_sensitive(
                outpages.get_value_as_int() == OUTPAGES_DUPLEX
            )

        outpages.connect("value-changed", outpages_changed_cb)
        combobw.get_parent().set_sensitive(False)

        # Notebook to collate options
        notebook = Gtk.Notebook()
        vbox.append(notebook)
        notebook.set_vexpand(True)

        vbox1 = self._add_notebook_page_1(vbox, options)
        notebook.append_page(vbox1, Gtk.Label(label=_("Deskew")))

        # Notebook page 2
        vbox2 = self._add_notebook_page_2(vbox, options)
        notebook.append_page(vbox2, Gtk.Label(label=_("Border")))

        # Notebook page 3
        vbox3 = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        margin = vbox.get_margin_top()
        vbox3.set_margin_top(margin)
        vbox3.set_margin_bottom(margin)
        vbox3.set_margin_start(margin)
        vbox3.set_margin_end(margin)
        notebook.append_page(vbox3, Gtk.Label(label=_("Filters")))
        self.add_widget(vbox3, options, "white-threshold")
        self.add_widget(vbox3, options, "black-threshold")
        msbutton = self.add_widget(vbox3, options, "no-mask-scan")
        mcbutton = self.add_widget(vbox3, options, "no-mask-center")
        self.add_widget(vbox3, options, "no-blackfilter")
        self.add_widget(vbox3, options, "no-grayfilter")
        self.add_widget(vbox3, options, "no-noisefilter")
        self.add_widget(vbox3, options, "no-blurfilter")

        def msbutton_toggled_cb(_widget: Gtk.CheckButton) -> None:
            """Make no-mask-center depend on no-mask-scan."""
            if msbutton.get_active():
                mcbutton.set_sensitive(False)
            else:
                mcbutton.set_sensitive(True)

        msbutton.connect("toggled", msbutton_toggled_cb)

        # Having added the widgets with callbacks if necessary, set the defaults
        self.set_options(self.default)

    def _add_combobox(
        self, vbox: Gtk.Box, hashref: dict[str, UnpaperOption], option: str
    ) -> DropDown:
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        label = Gtk.Label(label=hashref[option]["string"])
        hbox.append(label)
        widget = DropDown()
        hbox.append(widget)

        # Add text and tooltips
        tooltip = []
        for i, key in enumerate(hashref[option]["options"]):
            widget.append_text(hashref[option]["options"][key]["string"])
            tooltip.append(hashref[option]["options"][key]["tooltip"])
            hashref[option]["options"][key]["index"] = i

        def combobox_changed_cb(_widget: DropDown) -> None:
            if 0 <= widget.get_active() < len(tooltip):
                widget.set_tooltip_text(tooltip[widget.get_active()])

        widget.connect("changed", combobox_changed_cb)
        return widget

    def _add_checkbutton(
        self, vbox: Gtk.Box, hashref: dict[str, UnpaperOption], option: str
    ) -> Gtk.CheckButton:
        widget = Gtk.CheckButton(label=hashref[option]["string"])
        widget.set_tooltip_text(hashref[option]["tooltip"])
        vbox.append(widget)
        return widget

    def _add_checkbuttongroup(
        self, vbox: Gtk.Box, hashref: dict[str, UnpaperOption], option: str
    ) -> Gtk.Frame:
        widget = Gtk.Frame(label=hashref[option]["string"])
        vbox.append(widget)
        vboxf = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        margin = vbox.get_margin_top()
        vboxf.set_margin_top(margin)
        vboxf.set_margin_bottom(margin)
        vboxf.set_margin_start(margin)
        vboxf.set_margin_end(margin)
        widget.set_child(vboxf)
        widget.set_tooltip_text(hashref[option]["tooltip"])
        for key in hashref[option]["options"]:
            self.add_widget(vboxf, hashref[option]["options"], key)
        return widget

    def _add_spinbutton(
        self, vbox: Gtk.Box, hashref: dict[str, UnpaperOption], option: str
    ) -> Gtk.SpinButton:
        default = self.default
        hbox = Gtk.Box(spacing=DIALOG_ROW_SPACING)
        vbox.append(hbox)
        label = Gtk.Label(label=hashref[option]["string"])
        hbox.append(label)
        widget = Gtk.SpinButton.new_with_range(
            hashref[option]["min"], hashref[option]["max"], hashref[option]["step"]
        )
        hbox.append(widget)
        widget.set_tooltip_text(hashref[option]["tooltip"])
        if option in default:
            widget.set_value(default[option])
        if bool(hashref[option].get("fractional", False)):
            configure_fractional_spinbutton(widget)
        return widget

    def _add_spinbuttongroup(
        self, vbox: Gtk.Box, hashref: dict[str, UnpaperOption], option: str
    ) -> Gtk.Frame:
        widget = Gtk.Frame(label=hashref[option]["string"])
        vbox.append(widget)
        vboxf = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING
        )
        margin = vbox.get_margin_top()
        vboxf.set_margin_top(margin)
        vboxf.set_margin_bottom(margin)
        vboxf.set_margin_start(margin)
        vboxf.set_margin_end(margin)
        widget.set_child(vboxf)
        for key in sorted(hashref[option]["options"].keys()):
            self.add_widget(vboxf, hashref[option]["options"], key)
        return widget

    def add_widget(
        self, vbox: Gtk.Box, hashref: dict[str, UnpaperOption], option: str
    ) -> Gtk.Widget | None:
        """Add widget to unpaper dialog."""
        default = self.default
        widget = None
        if (
            "default" in cast("dict[str, object]", hashref[option])
            and option not in default
        ):
            default[option] = hashref[option]["default"]

        if hashref[option]["type"] in [
            "ComboBox",
            "CheckButton",
            "CheckButtonGroup",
            "SpinButton",
            "SpinButtonGroup",
        ]:
            method_name = "_add_" + hashref[option]["type"].lower()
            method = cast("Callable[..., object]", getattr(self, method_name, None))
            widget = method(vbox, hashref, option)

        cast("dict[str, object]", hashref[option])["widget"] = widget
        return widget

    def _combobox_get_option(self, option: str) -> str | None:
        """Get option for combobox."""
        hashref = self.options
        i = hashref[option]["widget"].get_active()
        for key in hashref[option]["options"]:
            if hashref[option]["options"][key]["index"] == i:
                return str(key)
        return None

    def _checkbutton_get_option(self, option: str) -> bool:
        """Get option for checkbutton."""
        return cast("bool", (self.options[option]["widget"].get_active()))

    def _checkbuttongroup_get_option(self, option: str) -> str | None:
        """Get option for checkbuttongroup."""
        hashref = self.options
        items = [
            key
            for key in sorted(hashref[option]["options"])
            if hashref[option]["options"][key]["widget"].get_active()
        ]

        if items:
            return cast("str | None", (",".join(items)))
        return None

    def _spinbutton_get_option(self, option: str) -> int | float:
        """Get option for spinbutton."""
        if self.options[option]["step"] >= 1:
            return cast("float", (self.options[option]["widget"].get_value_as_int()))
        return cast("float", (self.options[option]["widget"].get_value()))

    def _spinbuttongroup_get_option(self, option: str) -> str:
        """Get option for spinbuttongroup."""
        options = self.options[option]["options"]
        items = [str(options[key]["widget"].get_value()) for key in options]
        return ",".join(items) if items else ""

    def get_option(self, option: str) -> object:
        """Return given option."""
        options = self.options
        default = self.default
        if "widget" in options[option] and options[option]["type"] in [
            "ComboBox",
            "CheckButton",
            "CheckButtonGroup",
            "SpinButton",
            "SpinButtonGroup",
        ]:
            method_name = "_" + options[option]["type"].lower() + "_get_option"
            method = cast("Callable[..., object]", getattr(self, method_name, None))
            return method(option)

        if option in default:
            return default[option]
        if option in options and "default" in options[option]:
            return options[option]["default"]
        return None

    def get_options(self) -> dict[str, object]:
        """Return all options."""
        options = self.options
        default = self.default
        for option in options:
            value = self.get_option(option)
            if value is not None:
                default[option] = value

        return default

    def _combobox_set_option(self, option: str, options: dict[str, object]) -> None:
        """Set option for combobox."""
        hashref = self.options
        i = hashref[option]["options"][cast("str", options[option])]["index"]
        if i is not None:
            hashref[option]["widget"].set_active(i)

    def _checkbutton_set_option(self, option: str, options: dict[str, object]) -> None:
        """Set option for checkbutton."""
        self.options[option]["widget"].set_active(options[option])

    def _checkbuttongroup_set_option(
        self, option: str, options: dict[str, object]
    ) -> None:
        """Set option for checkbuttongroup."""
        hashref = self.options
        default = {}
        if option in options:
            for key in re.split(r",", str(options[option])):
                # Only membership in default is ever tested.
                default[key] = True  # gremlin: pardon[equivalent] value is unused

        for key in hashref[option]["options"]:
            hashref[option]["options"][key]["widget"].set_active(key in default)

    def _spinbutton_set_option(self, option: str, options: dict[str, object]) -> None:
        """Set option for spinbutton."""
        self.options[option]["widget"].set_value(options[option])

    def _spinbuttongroup_set_option(
        self, option: str, options: dict[str, object]
    ) -> None:
        """Set option for spinbuttongroup."""
        hashref = self.options
        default = []
        if option in options:
            default = re.split(r",", str(options[option]))

        for key in sorted(hashref[option]["options"].keys()):
            if default:
                hashref[option]["options"][key]["widget"].set_value(
                    float(default.pop(0))
                )

    def set_options(self, options: dict[str, object]) -> None:
        """Set options."""
        hashref = self.options
        for option in options:
            if "widget" in hashref[option] and hashref[option]["type"] in [
                "ComboBox",
                "CheckButton",
                "CheckButtonGroup",
                "SpinButton",
                "SpinButtonGroup",
            ]:
                method_name = "_" + hashref[option]["type"].lower() + "_set_option"
                method = cast("Callable[..., object]", getattr(self, method_name, None))
                method(option, options)

    def get_cmdline(self) -> list[str]:
        """Return list for unpaper subprocess call."""
        hashref = self.options
        options = self.get_options()
        items = ["unpaper"]
        for option in sorted(hashref.keys()):
            if "export" in hashref[option] and not hashref[option]["export"]:
                continue

            if hashref[option]["type"] == "CheckButton":
                if options.get(option):
                    items.append(f"--{option}")
            # The fallback branch emits the same --option value pair because
            # get_options() already snapshotted get_option() for every entry.
            # gremlin: pardon[equivalent] fallback prints the same value
            elif hashref[option]["type"] == "SpinButton":
                if option in options:
                    items += [f"--{option}", f"{self.get_option(option)}"]
            elif option in options:
                items += [f"--{option}", f"{options[option]}"]
        return [*items, "--overwrite", "%s", "%s", "%s"]

    def program_version(self) -> str | None:
        """Return program version."""
        if self._version is None:
            version = probe_unpaper().version
            if version is not None:
                self._version = version
        return cast("str | None", (self._version))


def count_active_children(frame: Gtk.Frame) -> int:
    """Count active children in the frame."""
    num = 0
    child_widget = frame.get_child()
    if child_widget is None:
        return num
    for child in list(child_widget.observe_children()):
        if child.get_active():
            num += 1
    return num

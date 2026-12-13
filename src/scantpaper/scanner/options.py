"""object and helper methods to manipulate scan options."""

from __future__ import annotations

import contextlib
import re
from typing import TYPE_CHECKING, Any, NamedTuple, cast

from gi.repository import GObject
from typing_extensions import override

from scantpaper.const import EMPTY
from scantpaper.frontend import enums

if TYPE_CHECKING:
    from collections.abc import Callable


class Option(NamedTuple):
    """A single SANE scan option with index, name, type, and constraint.

    ``size`` follows SANE's definition and is measured in bytes. For integer
    and fixed-point options it spans the whole value vector; for a string it
    is the maximum length, and for a boolean it is one word.
    """

    index: int
    name: str
    title: str
    desc: str
    type: int
    unit: str
    size: int
    cap: int
    constraint: list[Any] | tuple[Any, ...] | None

    @property
    def num_values(self) -> int:
        """Return the number of values the descriptor declares."""
        if self.type in (enums.TYPE_INT, enums.TYPE_FIXED):
            return max(1, self.size // enums.SANE_WORD_SIZE)
        return 1

    @property
    def is_vector(self) -> bool:
        """Return whether the option holds more than one value."""
        return self.num_values > 1


class Options(GObject.Object):
    """Object to manipulate scan options.

    Have to subclass Glib::Object to be able to name it as an object in
    Glib.ParamSpec object in Scantpaper.Dialog.Scan.
    """

    def __init__(self, options: list[Option] | None) -> None:
        """Initialise the options hash and geometry from a SANE options list."""
        GObject.Object.__init__(self)
        self.hash = {}
        self.geometry = {}
        if options is None:
            msg = "Error: no options supplied"
            raise ValueError(msg)
        if isinstance(options, list):
            for i, option in enumerate(options):
                opt = Option(*option)
                if cast("str | None", opt.name) is None:
                    opt = opt._replace(cap=0)
                options[i] = opt
            self.array = options
        else:
            msg = "Error: options must be a list"
            raise TypeError(msg)

        # add hash for easy retrieval
        for option in self.array:
            if option.name != EMPTY:
                self.hash[option.name] = option

        # find source option
        self.source = None
        if self.by_name("source") is not None:
            self.source = self.by_name("source")
        else:
            for option in self.array:
                if cast("str | None", option.name) is not None and re.search(
                    r"source", option.name, re.MULTILINE | re.DOTALL | re.VERBOSE
                ):
                    self.source = option
                    break

        self.parse_geometry()

    @override
    def __str__(self) -> str:
        """Return a string representation of the options array."""
        return f"Options({self.array})"

    def by_index(self, i: int) -> Option:
        """Return option by index."""
        return cast("Option", (self.array[i]))

    def by_name(self, name: str | None) -> Option | None:
        """Return option by name."""
        return cast(
            "Option | None",
            (self.hash[name] if name is not None and name in self.hash else None),
        )

    def num_options(self) -> int:
        """Return number of options."""
        return len(self.array) - 1 + 1

    def parse_geometry(self) -> None:
        """Parse out the geometry from libimage-sane-perl or scanimage option names."""
        for key in ("page-height", "pageheight"):
            if key in self.hash:
                self.geometry["h"] = self.hash[key].constraint[1]
                break

        for key in ("page-width", "pagewidth"):
            if key in self.hash:
                self.geometry["w"] = self.hash[key].constraint[1]
                break

        if "tl-x" in self.hash and "br-x" in self.hash:
            self.geometry["l"] = self.hash["tl-x"].constraint[0]
            self.geometry["x"] = self.hash["br-x"].constraint[1] - self.geometry["l"]

        if "tl-y" in self.hash and "br-y" in self.hash:
            self.geometry["t"] = self.hash["tl-y"].constraint[0]
            self.geometry["y"] = self.hash["br-y"].constraint[1] - self.geometry["t"]

    def supports_paper(self, paper: dict[str, float], tolerance: float) -> bool:
        """Check the geometry against the paper size."""
        if not (
            "l" in self.geometry
            and "x" in self.geometry
            and "t" in self.geometry
            and "y" in self.geometry
            and self.geometry["l"] <= paper["l"] + tolerance
            and self.geometry["t"] <= paper["t"] + tolerance
        ):
            return False

        if "h" in self.geometry and "w" in self.geometry:
            return bool(
                self.geometry["h"] + tolerance >= paper["y"] + paper["t"]
                and self.geometry["w"] + tolerance >= paper["x"] + paper["l"]
            )
        return bool(
            self.geometry["x"] + self.geometry["l"] + tolerance
            >= paper["x"] + paper["l"]
            and self.geometry["y"] + self.geometry["t"] + tolerance
            >= paper["y"] + paper["t"]
        )

    def can_duplex(self) -> bool:
        """Return whether the current options support duplex, even if not currently selected.

        Alternatively expressed, return False if the scanner is not capable
        of duplex scanning, or if the capability is inactive.
        """
        for option in self.array:
            if not enums.CAP_INACTIVE & option.cap:
                if option.name is not None and re.search(
                    r"duplex",
                    option.name,
                    re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE,
                ):
                    return True

                if (
                    isinstance(option.constraint, list)
                    and option.type == enums.TYPE_STRING
                ):
                    for item in option.constraint:
                        if re.search(
                            r"duplex",
                            item,
                            re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE,
                        ):
                            return True

        return False

    def flatbed_value_selected(self, source: object) -> bool:
        """Return whether a source value names a flatbed."""
        if source is None:
            return True
        if re.search(
            r"(flatbed|Document[ ]Table)",
            str(source),
            re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE,
        ):
            return True
        return bool(
            self.source is not None
            and isinstance(self.source.constraint, list)
            and len(self.source.constraint) == 1
            and re.search(
                r"flatbed",
                str(self.source.constraint[0]),
                re.IGNORECASE | re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
        )

    def flatbed_selected(self, get_value: Callable[[str], str | None]) -> bool:
        """Return whether the flatbed is selected."""
        source = None
        if self.source is not None:
            with contextlib.suppress(AttributeError):
                source = get_value(self.source.name)
        return self.flatbed_value_selected(source)


def within_tolerance(
    option: Option,
    current_value: float,
    new_value: float,
    tolerance: float = 0,
) -> bool:
    """Return whether new_value is within the tolerance of current_value."""
    if isinstance(option.constraint, tuple):
        return bool(
            abs(new_value - current_value) <= option.constraint[2] / 2 + tolerance
        )

    if isinstance(option.constraint, list) or option.type in [
        enums.TYPE_BOOL,
        enums.TYPE_STRING,
    ]:
        return new_value == current_value

    if option.type in [enums.TYPE_INT, enums.TYPE_FIXED]:
        return abs(new_value - current_value) <= tolerance

    return False

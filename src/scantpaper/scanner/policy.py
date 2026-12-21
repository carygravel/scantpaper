"""Plain-Python scan policy shared by the scan dialog and page controls.

This module deliberately has no GTK imports so the rules can be unit-tested
without a display, dialogs, or a live worker thread.
"""

from __future__ import annotations

import locale
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, cast

from scantpaper.const import INSERT_AT_START, Sided, SideToScan
from scantpaper.frontend import enums
from scantpaper.i18n import ngettext

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, MutableMapping, Sequence
    from types import SimpleNamespace
    from typing import Protocol

PAPER_TOLERANCE = 1
OPTION_TOLERANCE = 0.001
NO_INDEX = -1
MAX_REVERTED_OPTION_COUNT = 2
FIXED_PAPER_SIZES = 2
PROFILE_VALUE_MAX_WIDTH_CHARS = 40

DocumentPage = tuple[object, object, str | None]
PaperFormats = Mapping[str, dict[str, float]]

_BILEVEL_MODE_RE = re.compile(
    r"""line[ ]?-?art
        | binary(?:[ ]mode)?
        | black[ ]*(?:&|and)[ ]*white
        | halftone
        | error[ ]diffusion""",
    re.IGNORECASE | re.VERBOSE,
)


if TYPE_CHECKING:

    class OptionLike(Protocol):
        """The option fields used by scan policy."""

        @property
        def name(self) -> str:
            """Return the option name."""
            ...

        @property
        def type(self) -> int:
            """Return the SANE option type."""
            ...

        @property
        def unit(self) -> str:
            """Return the SANE option unit."""
            ...

        @property
        def cap(self) -> int:
            """Return the SANE option capability flags."""
            ...

        @property
        def constraint(self) -> list[object] | tuple[object, ...] | None:
            """Return the option constraint."""
            ...

        @property
        def num_values(self) -> int:
            """Return the number of values the descriptor declares."""
            ...

        @property
        def is_vector(self) -> bool:
            """Return whether the option holds more than one value."""
            ...

    class OptionsLike(Protocol):
        """The option collection fields used by scan policy."""

        def by_name(self, name: str) -> OptionLike | None:
            """Return the option with the given name."""
            ...

        def supports_paper(self, paper: dict[str, float], tolerance: float) -> bool:
            """Return whether the option geometry supports the paper size."""
            ...


def decimal_separator() -> str:
    """Return the configured locale's decimal separator."""
    previous = locale.setlocale(locale.LC_NUMERIC, None)
    try:
        locale.setlocale(locale.LC_NUMERIC, "")
        return locale.localeconv()["decimal_point"]
    finally:
        locale.setlocale(locale.LC_NUMERIC, previous)


def parse_number(
    text: str, number_type: type[int | float] = float, *, strict: bool = True
) -> int | float:
    """Parse a number using the configured locale's decimal separator."""
    del strict
    sep = decimal_separator()
    if sep not in (".", ""):
        text = text.replace(sep, ".", 1)
    return number_type(text)


def dedupe_unique_names(device_list: list[SimpleNamespace]) -> None:
    """Delete duplicate device names from the list in place."""
    seen: dict[object, int] = {}
    i = 0
    while i < len(device_list):
        name = device_list[i].name
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            del device_list[i]
        else:
            i += 1


def label_duplicate_models(device_list: list[SimpleNamespace]) -> None:
    """Set each device's model and label, disambiguating duplicate models."""
    seen: dict[object, int] = {}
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


def coerce_option_value(opt: OptionLike, val: object) -> object:
    """Force a value's type to match the option type from a pre-v3 config."""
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


def vector_count_text(count: int) -> str:
    """Return the translated label for a vector option's value count."""
    return ngettext(
        "%(count)d value",
        "%(count)d values",
        count,
    ) % {"count": count}


def geometry_option(opt: OptionLike) -> bool:
    """Return true if we have a valid geometry option."""
    return (
        opt.type in [enums.TYPE_FIXED, enums.TYPE_INT]
        and opt.unit in [enums.UNIT_MM, enums.UNIT_PIXEL]
        and opt.name in ["tl-x", "tl-y", "br-x", "br-y", "page-height", "page-width"]
    )


def value_for_active_option(value: object, opt: OptionLike) -> bool:
    """Return whether the value is defined and the option is active."""
    return value is not None and not opt.cap & enums.CAP_INACTIVE


def option_value_message(opt: OptionLike, curval: object, val: object) -> str:
    """Return the value description for the change log message."""
    if opt.type == enums.TYPE_BUTTON:
        return ""
    return f" from '{curval}' to '{val}'."


def clamp_option_value(option: OptionLike, value: object) -> object:
    """Ensure a numeric value is within the option's constraint range."""
    constraint = option.constraint
    if isinstance(constraint, tuple):
        numeric = cast("float", value)
        if numeric < cast("float", constraint[0]):
            value = constraint[0]
        elif numeric > cast("float", constraint[1]):
            value = constraint[1]
    return value


def resolution_value(value: object) -> float:
    """Return a numeric resolution value, or 0 when unavailable."""
    if not isinstance(value, (int, float)):
        return 0
    return float(value)


@dataclass(frozen=True)
class ResolutionInputs:
    """Backend resolution values and whether options are available."""

    has_options: bool
    resolution: float
    xres: float
    yres: float
    points_per_inch: float


def resolve_xy_resolution(
    inputs: ResolutionInputs,
    current_options: Iterable[tuple[str, object]],
) -> tuple[float | None, float | None]:
    """Resolve effective x/y resolution from backend and selected options."""
    if not inputs.has_options:
        return None, None
    xres = inputs.xres
    yres = inputs.yres
    if inputs.resolution:
        if xres == 0 and yres == 0:
            return inputs.resolution, inputs.resolution
        for name, val in current_options:
            if name == "resolution":
                xres = cast("float", val)
                yres = cast("float", val)
            elif name == "x-resolution":
                xres = cast("float", val)
            elif name == "y-resolution":
                yres = cast("float", val)
    if xres == 0:
        xres = inputs.points_per_inch
    if yres == 0:
        yres = inputs.points_per_inch
    return xres, yres


def depth_mismatch(
    delivered: object,
    effective_depth: object | None,
    effective_mode: object | None,
) -> bool:
    """Return True when 1-bit output was requested but the frame is deeper."""
    if delivered == "1":
        return False
    if effective_depth == 1:
        return True
    return bool(
        isinstance(effective_mode, str) and _BILEVEL_MODE_RE.fullmatch(effective_mode)
    )


def split_paper_formats(
    formats: PaperFormats, options: OptionsLike
) -> tuple[list[str], list[str]]:
    """Return the supported and ignored paper formats for the options."""
    supported: list[str] = []
    ignored: list[str] = []
    for fmt, size in formats.items():
        if options.supports_paper(size, PAPER_TOLERANCE):
            supported.append(fmt)
        else:
            ignored.append(fmt)
    return supported, ignored


def paper_profile_options(
    formats: PaperFormats,
    paper: str,
    options: OptionsLike,
    get_value: Callable[[str], object],
) -> list[tuple[str, float, object]]:
    """Build the geometry backend options for a paper size."""
    size = formats[paper]
    entries: list[tuple[str, float, object]] = []
    height = options.by_name("page-height")
    width = options.by_name("page-width")
    if (
        height is not None
        and not height.cap & enums.CAP_INACTIVE
        and width is not None
        and not width.cap & enums.CAP_INACTIVE
    ):
        entries.append(("page-height", size["y"] + size["t"], get_value("page-height")))
        entries.append(("page-width", size["x"] + size["l"], get_value("page-width")))
    entries.extend(
        [
            ("tl-x", size["l"], get_value("tl-x")),
            ("tl-y", size["t"], get_value("tl-y")),
            ("br-x", size["x"] + size["l"], get_value("br-x")),
            ("br-y", size["y"] + size["t"], get_value("br-y")),
        ]
    )
    return entries


def paper_matches_geometry(
    formats: PaperFormats | None,
    geometry: Mapping[str, float],
) -> str | None:
    """Return the paper name matching the geometry, or None."""
    if formats is None:
        return None
    for name, value in formats.items():
        if all(value[edge] == geometry[edge] for edge in ("l", "t", "x", "y")):
            return name
    return None


@dataclass
class BatchState:
    """State tracked while a double-sided batch is collected."""

    batch_start: int | None = None
    batch_n: int = 0

    def reset(self) -> None:
        """Start tracking a new facing batch."""
        self.batch_start = None
        self.batch_n = 0


@dataclass(frozen=True)
class InsertTargetRequest:
    """Inputs describing where the next scanned page should be inserted."""

    checkx_active: bool
    page_number_start: int
    page_number_increment: int
    sided: Sided | str
    side_to_scan: SideToScan | str
    batch: BatchState


def insert_target(
    k: int,
    request: InsertTargetRequest,
    document_data: Sequence[DocumentPage],
) -> tuple[str | None, str]:
    """Return (insert_after, side) for the k-th page scanned in this pass."""
    side = SideToScan(request.side_to_scan)
    sided = Sided(request.sided)
    if request.checkx_active:
        position = request.page_number_start + (k - 1) * request.page_number_increment
        return uuid_before_position(document_data, position), side.value
    if sided == Sided.SINGLE:
        return None, "facing"
    if side == SideToScan.FACING:
        if request.batch.batch_start is None:
            request.batch.batch_start = len(document_data) + 1 if document_data else 1
        request.batch.batch_n += 1
        return None, "facing"
    if request.batch.batch_n == 0:
        return None, "reverse"
    position = cast("int", request.batch.batch_start) + request.batch.batch_n - k
    return uuid_at_position(document_data, position), "reverse"


def uuid_at_position(
    document_data: Sequence[DocumentPage] | None, position: int | None
) -> str | None:
    """Return the page id at the given 1-based position, or None."""
    if document_data is None or position is None:
        return None
    if position < 1 or position > len(document_data):
        return None
    return document_data[position - 1][2]


def uuid_before_position(
    document_data: Sequence[DocumentPage] | None, position: int | None
) -> str | None:
    """Return the page id to insert after for a 1-based position, or None."""
    if position is None or position < 1:
        return None
    if position == 1:
        return INSERT_AT_START
    return uuid_at_position(document_data, position - 1)


@dataclass
class BusyState:
    """Track option preparation work and queued Scan activations."""

    depth: int = 0
    pending: bool = False
    running: bool = False
    available: bool = False

    def begin(self) -> None:
        """Mark the start of option preparation work."""
        self.depth += 1

    def end(self) -> bool:
        """End one unit of work and report whether a queued scan can run."""
        if self.depth > 0:
            self.depth -= 1
        return self.depth == 0 and self.pending

    def abort(self) -> None:
        """Forget outstanding option work after an error."""
        self.depth = 0
        self.pending = False

    def request_scan(self) -> bool:
        """Record a Scan activation and report whether it can start now."""
        if self.depth > 0:
            self.pending = True
            return False
        return not self.running

    def take_pending(self) -> bool:
        """Consume a queued activation, returning whether there was one."""
        if not self.pending:
            return False
        self.pending = False
        return True

    def start_pending(self) -> bool:
        """Report whether a queued scan can start now."""
        return not self.running

    def scan_sensitive(self) -> bool:
        """Return whether the Scan action should be sensitive."""
        return self.available and not self.running


@dataclass(frozen=True)
class SourceLimits:
    """Current source and workflow constraints for page-count decisions."""

    sided: Sided | str
    side_to_scan: SideToScan | str
    allow_batch_flatbed: bool = False
    flatbed_cached: bool | None = None
    flatbed_explicit: bool = False
    thread_available: bool = True


def can_set_num_pages(newval: int, limits: SourceLimits) -> bool:
    """Return whether a new page count is safe for the current source."""
    if newval == 1:
        return True
    if (
        newval == 0
        and Sided(limits.sided) == Sided.DOUBLE
        and SideToScan(limits.side_to_scan) == SideToScan.FACING
    ):
        return True
    if limits.allow_batch_flatbed:
        return not (
            newval == 0
            and limits.flatbed_cached is True
            and not limits.flatbed_explicit
        )
    if not limits.thread_available:
        return False
    return limits.flatbed_cached is False


def must_force_single_flatbed_page(
    num_pages: int,
    max_pages: int,
    limits: SourceLimits,
    *,
    flatbed_selected: bool,
) -> bool:
    """Return whether an unbounded flatbed batch must be limited to one page."""
    return (
        num_pages == 0
        and max_pages == 0
        and flatbed_selected
        and not limits.flatbed_explicit
        and not (
            Sided(limits.sided) == Sided.DOUBLE
            and SideToScan(limits.side_to_scan) == SideToScan.FACING
        )
    )


def resolve_requested_pages(num_pages: int, max_pages: int) -> int:
    """Resolve an all-pages request to the batch maximum when available."""
    if num_pages == 0 and max_pages > 0:
        return max_pages
    return num_pages


def requires_facing_first(
    sided: Sided | str, side_to_scan: SideToScan | str, batch_n: int
) -> bool:
    """Return whether a reverse pass was requested before the facing pass."""
    return (
        Sided(sided) == Sided.DOUBLE
        and SideToScan(side_to_scan) == SideToScan.REVERSE
        and batch_n == 0
    )


@dataclass
class ProfileApplyState:
    """Track pending named-profile and current-profile applications."""

    pending_profiles: list[str] = field(default_factory=list)
    pending_current: list[str] = field(default_factory=list)

    def select_profile(self, profile_uuid: str) -> None:
        """Record a named profile application waiting for completion."""
        self.pending_profiles.append(profile_uuid)

    def match_profile(self, uuid_found: str) -> bool:
        """Consume the matching pending profile and report whether it matched."""
        if not self.pending_profiles or self.pending_profiles[0] != uuid_found:
            return False
        self.pending_profiles.pop(0)
        return True

    def begin_current(self, profile_uuid: str) -> None:
        """Record that options from a cloned profile are being applied."""
        self.pending_current.append(profile_uuid)

    def finish_current(self) -> None:
        """Drop the most recently started current-profile application."""
        if self.pending_current:
            self.pending_current.pop()


def should_clear_profile(uuid: object | None, pending_current: Sequence[str]) -> bool:
    """Return whether an option change clears the named profile."""
    return uuid is None and not pending_current


class OptionAction(str, Enum):
    """Outcome of applying one backend option from a profile."""

    SET = "set"
    SKIP_MISSING = "skip_missing"
    SKIP_VECTOR = "skip_vector"
    SKIP_INACTIVE = "skip_inactive"
    SKIP_INVALID = "skip_invalid"
    SKIP_INEXACT = "skip_inexact"
    SKIP_NO_HANDLE = "skip_no_handle"
    SKIP_TOLERANCE = "skip_tolerance"
    DROP_REVERTED = "drop_reverted"


@dataclass(frozen=True)
class OptionDecision:
    """The decision for one option plus its coerced value."""

    action: OptionAction
    value: object = None
    reverted_count: int = 0


def within_tolerance(
    option: OptionLike,
    current_value: float,
    new_value: float,
    tolerance: float = 0,
) -> bool:
    """Return whether new_value is within the tolerance of current_value."""
    if isinstance(option.constraint, tuple):
        resolution = cast("float", option.constraint[2])
        return bool(abs(new_value - current_value) <= resolution / 2 + tolerance)
    if isinstance(option.constraint, list) or option.type in [
        enums.TYPE_BOOL,
        enums.TYPE_STRING,
    ]:
        return new_value == current_value
    if option.type in [enums.TYPE_INT, enums.TYPE_FIXED]:
        return abs(new_value - current_value) <= tolerance
    return False


@dataclass(frozen=True)
class ApplyContext:
    """State used to decide how a profile option should be applied."""

    option_info: Mapping[str, int]
    current_value: Callable[[], float]
    device_handle_present: bool
    tolerance: float = OPTION_TOLERANCE


@dataclass
class OptionApplyPolicy:
    """Track attempts and decide how each profile option should be applied."""

    reverted_counts: MutableMapping[str, int] = field(default_factory=dict)

    def reset(self) -> None:
        """Forget per-apply reverted counts."""
        self.reverted_counts.clear()

    def reverted_option_exhausted(self, name: str) -> bool:
        """Return whether the option may no longer be re-applied."""
        if self.reverted_counts.get(name, 0) >= MAX_REVERTED_OPTION_COUNT:
            return True
        self.reverted_counts[name] = self.reverted_counts.get(name, 0) + 1
        return False

    def _initial_decision(
        self,
        opt: OptionLike | None,
        val: object,
        context: ApplyContext,
    ) -> OptionDecision:
        """Apply the checks that do not depend on the backend's current value."""
        if opt is None:
            return OptionDecision(OptionAction.SKIP_MISSING)
        if opt.is_vector:
            return OptionDecision(OptionAction.SKIP_VECTOR)
        if opt.cap & enums.CAP_INACTIVE:
            return OptionDecision(OptionAction.SKIP_INACTIVE)

        coerced = coerce_option_value(opt, val)
        action = OptionAction.SET
        if isinstance(opt.constraint, list) and coerced not in opt.constraint:
            action = OptionAction.SKIP_INVALID
        elif (
            opt.name in context.option_info
            and context.option_info[opt.name] & enums.INFO_INEXACT
        ):
            action = OptionAction.SKIP_INEXACT
        elif not context.device_handle_present:
            action = OptionAction.SKIP_NO_HANDLE
        return OptionDecision(action, coerced)

    def decide(
        self,
        opt: OptionLike | None,
        name: str,
        val: object,
        context: ApplyContext,
    ) -> OptionDecision:
        """Decide the next action for one profile option."""
        initial = self._initial_decision(opt, val, context)
        if initial.action is not OptionAction.SET:
            return initial
        if within_tolerance(
            cast("OptionLike", opt),
            context.current_value(),
            cast("float", initial.value),
            context.tolerance,
        ):
            return OptionDecision(OptionAction.SKIP_TOLERANCE, initial.value)
        if self.reverted_option_exhausted(name):
            return OptionDecision(
                OptionAction.DROP_REVERTED,
                initial.value,
                self.reverted_counts[name],
            )
        return initial

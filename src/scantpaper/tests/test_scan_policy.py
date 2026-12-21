"""Unit tests for plain-Python scan policy."""

from __future__ import annotations

import ast
import pathlib
from types import SimpleNamespace

import pytest

from scantpaper.const import INSERT_AT_START, Sided, SideToScan
from scantpaper.frontend import enums
from scantpaper.scanner.options import Option
from scantpaper.scanner.policy import (
    ApplyContext,
    BatchState,
    BusyState,
    InsertTargetRequest,
    OptionAction,
    OptionApplyPolicy,
    OptionDecision,
    ProfileApplyState,
    ResolutionInputs,
    SourceLimits,
    can_set_num_pages,
    clamp_option_value,
    coerce_option_value,
    dedupe_unique_names,
    depth_mismatch,
    geometry_option,
    insert_target,
    label_duplicate_models,
    must_force_single_flatbed_page,
    option_value_message,
    paper_matches_geometry,
    paper_profile_options,
    requires_facing_first,
    resolution_value,
    resolve_requested_pages,
    resolve_xy_resolution,
    should_clear_profile,
    split_paper_formats,
    uuid_at_position,
    uuid_before_position,
    value_for_active_option,
    vector_count_text,
    within_tolerance,
)


def _opt(
    name: str,
    type_: int = enums.TYPE_INT,
    *,
    constraint: list[object] | tuple[object, ...] | None = None,
    cap: int = 0,
    unit: str = enums.UNIT_NONE,
    size: int = 4,
) -> Option:
    return Option(0, name, name, "", type_, unit, size, cap, constraint)


def _devices(*items: tuple[str, object, object]) -> list[SimpleNamespace]:
    result = []
    for name, vendor, model in items:
        dev = SimpleNamespace(name=name, vendor=vendor, model=model)
        result.append(dev)
    return result


def _pages(*ids: str) -> list[tuple[object, object, str | None]]:
    return [(0, 0, page_id) for page_id in ids]


def test_policy_module_has_no_gtk_dependency() -> None:
    """The policy module imports no GTK or dialog modules."""
    source = (
        pathlib.Path(__file__).resolve().parents[1] / "scanner" / "policy.py"
    ).read_text()
    tree = ast.parse(source)
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.append(node.module)
    assert imported, "the policy module should declare its imports"
    assert not any(
        name == "gi" or name.startswith(("gi.", "scantpaper.dialog"))
        for name in imported
    ), imported


def test_dedupe_unique_names_removes_later_duplicates() -> None:
    """Duplicate device names are deleted while keeping the first."""
    devices = _devices(("a", "v", "m"), ("b", "v", "m"), ("a", "v", "m"))
    dedupe_unique_names(devices)
    assert [d.name for d in devices] == ["a", "b"]


def test_label_duplicate_models_disambiguates_and_defaults() -> None:
    """Duplicate models get device suffixes and missing models use the name."""
    devices = _devices(("dev1", "Acme", "same"), ("dev2", None, "same"))
    devices.append(SimpleNamespace(name="dev3"))
    label_duplicate_models(devices)
    assert devices[0].label == "Acme same on dev1"
    assert devices[1].label == "same on dev2"
    assert devices[2].model == "dev3"
    assert devices[2].label == "dev3"

    devices = _devices(("dev1", "", "unique"))
    label_duplicate_models(devices)
    assert devices[0].label == "unique"


def test_coerce_option_values(dot_locale: str) -> None:
    """Pre-v3 option values are coerced to the option type."""
    assert dot_locale == "."
    assert coerce_option_value(_opt("x", enums.TYPE_INT), "150") == 150
    assert coerce_option_value(_opt("x", enums.TYPE_INT), 150) == 150
    assert coerce_option_value(_opt("x", enums.TYPE_FIXED), "1.5") == 1.5
    assert coerce_option_value(_opt("x", enums.TYPE_FIXED), 1.5) == 1.5
    assert coerce_option_value(_opt("x", enums.TYPE_BOOL), 0) is False
    assert coerce_option_value(_opt("x", enums.TYPE_STRING), "text") == "text"


def test_coerce_option_value_uses_comma_locale(comma_locale: str) -> None:
    """A decimal comma in a stored FIXED value is parsed in a comma locale."""
    assert comma_locale == ","
    assert coerce_option_value(_opt("x", enums.TYPE_FIXED), "115,2") == 115.2


def test_vector_count_text_plurals() -> None:
    """Vector value counts use singular and plural forms."""
    assert vector_count_text(1) == "1 value"
    assert vector_count_text(6) == "6 values"


def test_geometry_option_rules() -> None:
    """Only numeric geometry units and names qualify as geometry options."""
    assert geometry_option(_opt("tl-x", enums.TYPE_FIXED, unit=enums.UNIT_MM))
    assert not geometry_option(_opt("tl-x", enums.TYPE_STRING, unit=enums.UNIT_MM))
    assert not geometry_option(_opt("mode", enums.TYPE_INT, unit=enums.UNIT_MM))
    assert not geometry_option(_opt("tl-x", enums.TYPE_INT, unit=enums.UNIT_DPI))


def test_value_for_active_option_and_message() -> None:
    """Inactive options and unset values are ignored; messages omit buttons."""
    active = _opt("a", enums.TYPE_BOOL)
    inactive = _opt("a", enums.TYPE_BOOL, cap=enums.CAP_INACTIVE)
    assert value_for_active_option(value=False, opt=active)
    assert not value_for_active_option(value=None, opt=active)
    assert not value_for_active_option(value=True, opt=inactive)
    assert option_value_message(_opt("b", enums.TYPE_BUTTON), 1, 2) == ""
    assert option_value_message(active, 1, 2) == " from '1' to '2'."


def test_clamp_option_value_bounds() -> None:
    """Tuple constraints clamp numeric values; list constraints are untouched."""
    opt = _opt("x", enums.TYPE_INT, constraint=(0, 10, 1))
    assert clamp_option_value(opt, -1) == 0
    assert clamp_option_value(opt, 11) == 10
    assert clamp_option_value(opt, 5) == 5
    free = _opt("x", enums.TYPE_INT, constraint=[1, 2, 3])
    assert clamp_option_value(free, 99) == 99


def test_resolution_value_and_resolve() -> None:
    """Resolution values are numeric or zero and follow option precedence."""
    assert resolution_value("bad") == 0
    assert resolution_value(300) == 300.0
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=False, resolution=0, xres=0, yres=0, points_per_inch=72
        ),
        [],
    ) == (
        None,
        None,
    )
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=True, resolution=300, xres=0, yres=0, points_per_inch=72
        ),
        [],
    ) == (
        300,
        300,
    )
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=True, resolution=0, xres=0, yres=0, points_per_inch=72
        ),
        [],
    ) == (72, 72)
    options = [("resolution", 150), ("y-resolution", 200), ("other", 1)]
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=True, resolution=300, xres=100, yres=100, points_per_inch=72
        ),
        options,
    ) == (
        150,
        200,
    )
    options = [("x-resolution", 120)]
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=True, resolution=300, xres=100, yres=100, points_per_inch=72
        ),
        options,
    ) == (
        120,
        100,
    )


def test_resolve_xy_resolution_zero_one_axis() -> None:
    """A missing x or y resolution falls back to points per inch."""
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=True, resolution=0, xres=0, yres=150, points_per_inch=72
        ),
        [],
    ) == (72, 150)
    assert resolve_xy_resolution(
        ResolutionInputs(
            has_options=True, resolution=0, xres=150, yres=0, points_per_inch=72
        ),
        [],
    ) == (150, 72)


@pytest.mark.parametrize(
    ("delivered", "depth", "mode", "expected"),
    [
        ("1", 1, "Color", False),
        ("L", 1, None, True),
        ("L", 8, "Lineart", True),
        ("L", 8, "Line art", True),
        ("L", 8, "binary", True),
        ("L", 8, "binary mode", True),
        ("L", 8, "Black and White", True),
        ("L", 8, "Black & White", True),
        ("L", 8, "Halftone", True),
        ("L", 8, "Error Diffusion", True),
        ("L", 8, "Color", False),
        ("L", 8, None, False),
    ],
)
def test_depth_mismatch(
    delivered: str, depth: object, mode: object | None, expected: object
) -> None:
    """A 1-bit mode with a deeper frame reports a depth mismatch."""
    assert depth_mismatch(delivered, depth, mode) is expected


def test_paper_policy_helpers() -> None:
    """Paper support, profile geometry, and geometry matching follow the tables."""

    class FakeOptions:
        def __init__(self, active: dict[str, bool]) -> None:
            """Store which page geometry options are active."""
            self.active = active

        def supports_paper(self, paper: dict[str, float], tolerance: float) -> bool:
            assert tolerance == 1
            return paper["x"] == 210.0

        def by_name(self, name: str) -> Option | None:
            if name not in self.active:
                return None
            cap = 0 if self.active[name] else enums.CAP_INACTIVE
            return _opt(name, enums.TYPE_FIXED, cap=cap)

    options = FakeOptions({"page-height": True, "page-width": False})
    formats: dict[str, dict[str, float]] = {
        "A4": {"x": 210.0, "y": 297.0, "l": 0.0, "t": 0.0},
        "Small": {"x": 100.0, "y": 100.0, "l": 0.0, "t": 0.0},
    }
    supported, ignored = split_paper_formats(formats, options)
    assert supported == ["A4"]
    assert ignored == ["Small"]

    values = {
        "page-height": 1,
        "page-width": 2,
        "tl-x": 3,
        "tl-y": 4,
        "br-x": 5,
        "br-y": 6,
    }
    entries = paper_profile_options(formats, "A4", options, values.get)
    assert entries == [
        ("tl-x", 0.0, 3),
        ("tl-y", 0.0, 4),
        ("br-x", 210.0, 5),
        ("br-y", 297.0, 6),
    ]

    active_options = FakeOptions({"page-height": True, "page-width": True})
    entries = paper_profile_options(formats, "A4", active_options, values.get)
    assert entries[:2] == [("page-height", 297.0, 1), ("page-width", 210.0, 2)]

    both_inactive = FakeOptions({"page-height": False, "page-width": False})
    entries = paper_profile_options(formats, "A4", both_inactive, values.get)
    assert entries[0][0] == "tl-x"

    missing_height = FakeOptions({"page-width": True})
    entries = paper_profile_options(formats, "A4", missing_height, values.get)
    assert entries[0][0] == "tl-x"

    missing_width = FakeOptions({"page-height": True})
    entries = paper_profile_options(formats, "A4", missing_width, values.get)
    assert entries[0][0] == "tl-x"

    geometry = {"l": 0.0, "t": 0.0, "x": 210.0, "y": 297.0}
    assert paper_matches_geometry(formats, geometry) == "A4"
    geometry["x"] = 100.0
    geometry["y"] = 100.0
    assert paper_matches_geometry(formats, geometry) == "Small"
    geometry["x"] = 5.0
    assert paper_matches_geometry(formats, geometry) is None
    assert paper_matches_geometry(None, geometry) is None


def test_uuid_position_helpers() -> None:
    """Page ids resolve at positions and before the first page."""
    data: list[tuple[object, object, str | None]] = _pages("one", "two")
    assert uuid_at_position(None, 1) is None
    assert uuid_at_position(data, None) is None
    assert uuid_at_position(data, 0) is None
    assert uuid_at_position(data, 3) is None
    assert uuid_at_position(data, 2) == "two"
    assert uuid_before_position(data, None) is None
    assert uuid_before_position(data, 0) is None
    assert uuid_before_position(data, 1) == INSERT_AT_START
    assert uuid_before_position(data, 2) == "one"
    assert uuid_before_position(data, 3) == "two"
    assert uuid_before_position(data, 4) is None


def test_insert_target_checkx_and_single() -> None:
    """Manual page numbering and single-sided scans pick the expected target."""
    batch = BatchState()
    request = InsertTargetRequest(
        checkx_active=True,
        page_number_start=2,
        page_number_increment=1,
        sided=Sided.SINGLE,
        side_to_scan=SideToScan.FACING,
        batch=batch,
    )
    assert insert_target(2, request, _pages("one", "two", "three")) == (
        "two",
        "facing",
    )
    request = InsertTargetRequest(
        checkx_active=False,
        page_number_start=1,
        page_number_increment=1,
        sided=Sided.SINGLE,
        side_to_scan=SideToScan.REVERSE,
        batch=batch,
    )
    assert insert_target(1, request, []) == (None, "facing")


def test_insert_target_double_sided_batch() -> None:
    """Double-sided facing and reverse passes track the batch window."""
    batch = BatchState()
    data = _pages("one")
    facing = InsertTargetRequest(
        checkx_active=False,
        page_number_start=1,
        page_number_increment=1,
        sided=Sided.DOUBLE,
        side_to_scan=SideToScan.FACING,
        batch=batch,
    )
    reverse = InsertTargetRequest(
        checkx_active=False,
        page_number_start=1,
        page_number_increment=1,
        sided=Sided.DOUBLE,
        side_to_scan=SideToScan.REVERSE,
        batch=batch,
    )
    assert insert_target(1, reverse, data) == (None, "reverse")
    assert insert_target(1, facing, data) == (None, "facing")
    assert batch.batch_start == 2
    assert batch.batch_n == 1
    assert insert_target(1, facing, data) == (None, "facing")
    assert batch.batch_start == 2
    assert batch.batch_n == 2
    assert insert_target(2, reverse, _pages("one", "facing")) == ("facing", "reverse")
    batch.reset()
    assert batch.batch_start is None
    assert batch.batch_n == 0


def test_insert_target_empty_document_facing() -> None:
    """A facing pass on an empty document starts at position one."""
    batch = BatchState()
    request = InsertTargetRequest(
        checkx_active=False,
        page_number_start=1,
        page_number_increment=1,
        sided=Sided.DOUBLE,
        side_to_scan=SideToScan.FACING,
        batch=batch,
    )
    assert insert_target(1, request, []) == (None, "facing")
    assert batch.batch_start == 1


def test_busy_state_transitions() -> None:
    """Busy counters queue at most one scan and abort cleanly."""
    state = BusyState()
    assert not state.scan_sensitive()
    state.available = True
    assert state.scan_sensitive()
    state.running = True
    assert not state.scan_sensitive()
    assert not state.request_scan()
    state.running = False
    assert state.request_scan()

    state.begin()
    state.begin()
    assert not state.request_scan()
    assert state.pending
    assert not state.end()
    assert state.end()
    assert state.take_pending()
    assert not state.take_pending()
    assert state.start_pending()
    state.running = True
    assert not state.start_pending()

    state.begin()
    state.abort()
    assert state.depth == 0
    assert not state.pending

    state.end()
    assert state.depth == 0


@pytest.mark.parametrize(
    ("newval", "limits", "expected"),
    [
        (1, SourceLimits(Sided.SINGLE, SideToScan.FACING), True),
        (0, SourceLimits(Sided.DOUBLE, SideToScan.FACING), True),
        (
            0,
            SourceLimits(
                Sided.SINGLE,
                SideToScan.FACING,
                allow_batch_flatbed=True,
                flatbed_cached=None,
            ),
            True,
        ),
        (
            0,
            SourceLimits(
                Sided.SINGLE,
                SideToScan.FACING,
                allow_batch_flatbed=True,
                flatbed_cached=True,
                flatbed_explicit=True,
            ),
            True,
        ),
        (
            0,
            SourceLimits(
                Sided.SINGLE,
                SideToScan.FACING,
                allow_batch_flatbed=True,
                flatbed_cached=True,
                flatbed_explicit=False,
            ),
            False,
        ),
        (
            2,
            SourceLimits(Sided.SINGLE, SideToScan.FACING, thread_available=False),
            False,
        ),
        (
            2,
            SourceLimits(
                Sided.SINGLE,
                SideToScan.FACING,
                flatbed_cached=False,
                thread_available=True,
            ),
            True,
        ),
        (
            2,
            SourceLimits(
                Sided.SINGLE,
                SideToScan.FACING,
                flatbed_cached=True,
                thread_available=True,
            ),
            False,
        ),
        (
            0,
            SourceLimits(
                Sided.DOUBLE,
                SideToScan.REVERSE,
                flatbed_cached=None,
                thread_available=False,
            ),
            False,
        ),
    ],
)
def test_can_set_num_pages_rules(
    newval: int, limits: SourceLimits, expected: object
) -> None:
    """Page-count changes respect duplex, flatbed, and thread state."""
    assert can_set_num_pages(newval, limits) is expected


def test_flatbed_batch_rules() -> None:
    """Unbounded flatbed batches are bounded unless the facing pass is open."""
    single = SourceLimits(Sided.SINGLE, SideToScan.FACING)
    double_facing = SourceLimits(Sided.DOUBLE, SideToScan.FACING)
    double_reverse = SourceLimits(Sided.DOUBLE, SideToScan.REVERSE)
    assert must_force_single_flatbed_page(0, 0, single, flatbed_selected=True)
    assert not must_force_single_flatbed_page(1, 0, single, flatbed_selected=True)
    assert not must_force_single_flatbed_page(
        0, 0, double_facing, flatbed_selected=True
    )
    assert must_force_single_flatbed_page(0, 0, double_reverse, flatbed_selected=True)
    assert not must_force_single_flatbed_page(
        0,
        0,
        SourceLimits(Sided.SINGLE, SideToScan.FACING, flatbed_explicit=True),
        flatbed_selected=True,
    )
    assert not must_force_single_flatbed_page(0, 5, single, flatbed_selected=True)
    assert not must_force_single_flatbed_page(0, 0, single, flatbed_selected=False)
    assert resolve_requested_pages(0, 5) == 5
    assert resolve_requested_pages(0, 0) == 0
    assert resolve_requested_pages(3, 5) == 3
    assert requires_facing_first(Sided.DOUBLE, SideToScan.REVERSE, 0)
    assert not requires_facing_first(Sided.DOUBLE, SideToScan.REVERSE, 1)
    assert not requires_facing_first(Sided.SINGLE, SideToScan.REVERSE, 0)
    assert not requires_facing_first(Sided.DOUBLE, SideToScan.FACING, 0)


def test_profile_apply_state_tracks_named_and_current_profiles() -> None:
    """Profile UUID queues consume only matching completions and pop current."""
    state = ProfileApplyState()
    assert not state.match_profile("ignored")
    state.select_profile("first")
    state.select_profile("second")
    assert not state.match_profile("second")
    assert state.match_profile("first")
    assert state.match_profile("second")
    assert not state.match_profile("second")

    state.begin_current("clone")
    assert state.pending_current == ["clone"]
    state.finish_current()
    assert state.pending_current == []
    state.finish_current()
    assert state.pending_current == []

    assert should_clear_profile(uuid=None, pending_current=[])
    assert not should_clear_profile(uuid=None, pending_current=["clone"])
    assert not should_clear_profile(uuid="profile", pending_current=[])


def test_within_tolerance_branches() -> None:
    """Tolerance depends on range constraints and SANE option types."""
    ranged = _opt("x", enums.TYPE_INT, constraint=(0, 10, 2))
    assert within_tolerance(ranged, 5, 5.5, 0)
    assert not within_tolerance(ranged, 5, 7, 0)
    listed = _opt("x", enums.TYPE_STRING, constraint=["a", "b"])
    assert within_tolerance(listed, 1, 1)
    assert not within_tolerance(listed, 1, 2)
    boolean = _opt("x", enums.TYPE_BOOL)
    assert within_tolerance(boolean, 1, 1)
    integer = _opt("x", enums.TYPE_INT)
    assert within_tolerance(integer, 1, 1.005, 0.01)
    assert not within_tolerance(integer, 1, 2, 0.01)
    fixed = _opt("x", enums.TYPE_FIXED)
    assert within_tolerance(fixed, 1, 1)
    other = _opt("x", enums.TYPE_BUTTON)
    assert not within_tolerance(other, 1, 1)


def _decide(
    policy: OptionApplyPolicy,
    opt: Option | None,
    val: object,
    *,
    option_info: dict[str, int] | None = None,
    current: float = 0,
    handle: bool = True,
) -> OptionDecision:
    return policy.decide(
        opt,
        opt.name if opt is not None else "missing",
        val,
        ApplyContext(
            option_info=option_info or {},
            current_value=lambda: current,
            device_handle_present=handle,
        ),
    )


def test_option_apply_policy_skips_and_set_sequence() -> None:
    """Each profile option outcome is selected from its data and state."""
    policy = OptionApplyPolicy()
    active = _opt("x", enums.TYPE_INT)
    assert _decide(policy, None, 1).action is OptionAction.SKIP_MISSING
    vector = _opt("x", enums.TYPE_INT, size=8)
    assert _decide(policy, vector, 1).action is OptionAction.SKIP_VECTOR
    inactive = _opt("x", enums.TYPE_INT, cap=enums.CAP_INACTIVE)
    assert _decide(policy, inactive, 1).action is OptionAction.SKIP_INACTIVE
    invalid = _opt("x", enums.TYPE_INT, constraint=[1, 2])
    assert _decide(policy, invalid, 3).action is OptionAction.SKIP_INVALID
    assert (
        _decide(
            policy,
            active,
            1,
            option_info={"x": enums.INFO_INEXACT},
        ).action
        is OptionAction.SKIP_INEXACT
    )
    assert (
        _decide(policy, active, 1, handle=False).action is OptionAction.SKIP_NO_HANDLE
    )
    assert _decide(policy, active, 1, current=1).action is OptionAction.SKIP_TOLERANCE
    policy.reset()
    for _ in range(2):
        assert _decide(policy, active, 2).action is OptionAction.SET
    decision = _decide(policy, active, 2)
    assert decision.action is OptionAction.DROP_REVERTED
    assert decision.reverted_count == 2
    assert policy.reverted_counts["x"] == 2
    policy.reset()
    assert policy.reverted_counts == {}
    assert not policy.reverted_option_exhausted("x")

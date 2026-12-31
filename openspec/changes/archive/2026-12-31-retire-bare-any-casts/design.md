# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 58 occurrences in 19 files (23 cast, 35 type-argument,
  0 bare). A full copy of `src/scantpaper` plus a `ty.toml` replicating
  `[tool.ty]` (`all = "error"` minus `missing-attribute` and
  `missing-union-attribute`) is ty-clean before any edit and
  `ruff format --check` clean.
- The 23 casts are escape hatches at the boundary with untyped
  third-party/GTK objects and with `**kwargs` forwarding. Six earlier
  mechanical strategies are exhausted: deleting each cast, swapping each
  for `cast("object", ...)`, `dict[str, object]` / `Mapping[str, object]`
  cast swaps and annotation swaps. A fresh per-site sweep of the 23 casts
  against `object`, `dict[str, object]`, `list[object]` and
  `Callable[..., object]` finds exactly one clean candidate
  (`conftest.py:271`); every other site returns 1–5 diagnostics, so a
  uniform type cannot work.
- Conversely, a per-site sweep of the 35 annotation sites finds **0**
  clean `dict[str, object]` swaps. Joint sweeps give 228 diagnostics
  (`dict[str, object]`) and 77 (`Mapping[str, object]`), and the
  uncounted `class ConfigDict(dict[str, Any])` base at `config.py:186`
  gives 22 more when converted. That domain needs its own designed
  change; this increment does not touch it.
- A tailored probe replacing all 23 casts with consumer-derived types
  is ty-clean (**0 diagnostics** on the full copy) and
  `ruff format --check` clean; 11 files differ by ~35 added lines.
- The gate's `count_file` projects 58 → 35 occurrences in 19 → 9 files:
  cast 23 → 0, type-argument 35 → 35, bare 0 → 0. Ten entries are
  deleted and `savethread.py` drops 12 → 11; none added or raised.
- No executable statements are added: the changes are type-only casts,
  one variable annotation and `TYPE_CHECKING` imports excluded by
  `[tool.coverage.report] exclude_lines`. Ten files can then drop their
  now-unused `Any` import; `savethread.py` keeps its (11 annotation
  occurrences). `dev/check_test_coverage.py` requires zero unexecuted
  statements and ratchets partial branches at 73 (test) and 164
  (shipped).

## Goals / Non-Goals

**Goals:**

- Replace all 23 `Any` casts with declared, checked types while keeping
  `ty check .` clean with no new `Any`, suppressions, dependencies or
  behaviour changes.
- Prefer deleting a cast over retyping it where an accurate annotation
  makes it unnecessary, and verify the shape on a full copy first.

**Non-Goals:**

- The 35 `dict[str, Any]` annotation sites, the `ConfigDict` class base,
  the `MagicMock` sweep, and any change to `dev/check_explicit_any.py`,
  its CI steps, the ruff `ignore` list or the ty rule blacklist.

## Decisions

### 1. Consumer-derived concrete types, not one uniform shape

Each cast target is typed from what its consumer requires:

- `conftest.py:271` → `Callable[..., object]`: forwards arbitrary
  `TemporaryFile` arguments.
- `conftest.py:895` and `tests/test_docthread.py:1478` →
  `dict[tuple[int, int], tuple[int, int, int]]`: PIL pixel write.
- `tests/test_docthread.py:1497,1523,1532` →
  `dict[tuple[int, int], int]`: PIL pixel read.
- `file_menu_mixins.py:265` → `ConfigDict`: the
  `update_config_from_imported_metadata` parameter.
- `tests/test_canvas.py:678` → `_CanvasRoot`: the
  `Canvas.set_root_item` parameter.
- `tests/test_conftest_helpers.py:239,249,261,269` → `pytest.Config`
  via `cast("object", config)`: the fixture uses `SimpleNamespace`.
- `tests/test_document.py:1776` → `ResponseInfo`: the payload type
  introduced by the previous change.
- `tests/test_layer.py:1299` → `Callable[..., object]`: invokes the
  callback.
- `tests/test_layer.py:1302` → `Request` via `cast("object", None)`:
  the `Response.request` parameter.

`conftest.py`, `helpers.py`, `savethread.py`, `test_document.py` and
`test_conftest_helpers.py` already import `Callable` under
`TYPE_CHECKING`; `importthread.py` and `tests/test_layer.py` need it,
`file_menu_mixins.py` needs `ConfigDict`, `tests/test_layer.py` needs
`Request` and `tests/test_document.py` needs `ResponseInfo`.
`tests/test_canvas.py` already imports `_CanvasRoot`.

Alternatives considered and rejected: `object` (1–5 diagnostics per
site, 0 clean except one); `dict[str, object]` /
`Mapping[str, object]` / `list[object]` sweeps (0 clean); new shared
protocols or aliases for pixel access (a plain dict with a tuple key
expresses the two subscript shapes exactly); a `MagicMock` sweep
(declined earlier as dishonest).

### 2. Delete the five bboxtree casts

`tests/test_bboxtree.py:915–919` mutate entries of `expected`, which ty
infers as `dict[str, str | list[int] | int]`. Annotating that fixture as
`list[dict[str, object]]` (at line 849) makes the five subscripts legal and
lets all five casts disappear; the probe confirms 0 diagnostics. This is
preferable to five double casts and matches the "precise field types
first" rule from the payload change. A `dict[str, object]` cast alone is
rejected with `disjoint-cast`.

### 3. Double casts through `object` only where ty reports disjointness

`pytest_configure(cast("Any", config))` has a `SimpleNamespace` value, and
`request=cast("Any", None)` has `None`: ty rejects a direct cast to
`pytest.Config` / `Request` as `disjoint-cast`.
`cast("Target", cast("object", value))` is the same double-cast pattern
already used in `savethread.py` and `page.py` by the payload change; it is
a static assertion with no `Any` and no runtime effect. The joint probe
found all four `test_conftest_helpers.py` sites clean this way.

### 4. Call-through casts for the three `**kwargs` sites

`helpers.py:377`, `importthread.py:60` and `savethread.py:287` forward
`**kwargs: object` into `subprocess.Popen` and `exec_command_run`, whose
typed signatures reject `**dict[str, object]` (3–5 diagnostics each).
The probe makes these clean by casting the callable rather than the
mapping:

- `cast("Callable[..., subprocess.Popen[str]]", subprocess.Popen)(...)`
  in `helpers.py`, which also satisfies the
  `CompletedProcess[str]` return (2 diagnostics otherwise).
- `cast("Callable[..., subprocess.CompletedProcess[str]]",
  exec_command_run)(cmd, pidfile, **kwargs)` in `importthread.py` and
  `savethread.py`.

Alternatives rejected: `**cast("dict[str, Any]", ...)` (banned),
`**cast("dict[str, object]", ...)` (4–5 `invalid-argument-type`
diagnostics), expanding the kwargs explicitly (duplicates the
subprocess surface and changes runtime behaviour).

### 5. Full-copy verification, then a downward-only baseline

Scratch files resolve cross-file imports against the unmodified repo, so
the candidate edits are proven on a full copy before they land; the
baseline is re-recorded with `--update` and the diff is inspected for ten
deletions, one decrease and no added or raised entry, then a clean
`python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [Double and call-through casts could read as hiding errors.] → They
  appear only where ty reports `disjoint-cast` or an overload mismatch;
  each is sized by the probe and uses no `Any`, `noqa` or rule change.
- [The `expected` annotation could mask a real dict shape drift.] →
  The comparison `tree.bbox_tree == expected` still runs in the test; ty
  checks every subscript against the annotated value type.
- [Cross-file effects can hide until the real tree is edited.] →
  Full-copy verification plus `ty check .` after each task group and in
  the gates.
- [A baseline edit can waive a regression.] → Assert the exact counts,
  ten deletions, one decrease, and zero added/raised entries.
- [This retires the cast domain only.] → Accepted; the 35 annotation
  sites are recorded as the next designed increment.

## Migration Plan

- Land the 11 file edits and the lowered baseline as one reviewable
  sequence; rollback is reverting them and running `--update` again.
  No runtime behaviour ships, so no user migration is needed.
- The next increment addresses the `dict[str, Any]` annotation domain,
  most likely with per-domain TypedDicts like `payload.py`.

## Open Questions

- Which designed increment comes after this one: the annotation domain
  or the uncounted `ConfigDict` class base. A future decision; it does
  not alter this approach or the task breakdown.

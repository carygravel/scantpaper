# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 30 occurrences in 5 files (0 cast, 30 type-argument, 0 bare).
  `document.py` holds 7, all `options: dict[str, Any]` parameters on the
  import callbacks and post-process methods. No other file is touched by
  this change; `dev/check_explicit_any.py` does not count annotations
  added under `if TYPE_CHECKING:` in `payload.py` unless they contain
  `Any`, and `DocumentOptions` contains none.
- A plain `dict[str, object]` sweep of the seven annotations produces 14
  diagnostics (7 in `document.py`, 7 test-call `invalid-argument-type`
  invariance errors). `Mapping[str, object]` is not viable because the
  methods mutate options with assignment, `del` and `pop`.
- Adding `DocumentOptions` with 27 `total=False` fields and updating all
  seven test-local options dicts makes a full copy `ty check`-clean
  (0 diagnostics). `ruff check` is clean; `ruff format` reformats
  `document.py` only.
- The candidate changes no runtime statements beyond same-line `bool`
  wrappers and casts: `DocumentOptions` and its `Callable`, `Response`
  and `Unpaper` imports live under `TYPE_CHECKING`, and the existing
  `test_payload` import still covers the module. Full `pytest` plus the
  coverage audit are still required because truthiness wrappers touch
  executed lines.

## Goals / Non-Goals

**Goals:**

- Retire the seven `document.py` `Any` annotations with an honest
  per-domain payload shape and keep `ty check .` clean.
- Keep the baseline diff downward-only and preserve runtime behaviour.
- Use no new `Any`, `noqa`, suppressions, dependencies or rule changes.

**Non-Goals:**

- The other 23 clustered annotations in `savethread.py` (11),
  `unpaper.py` (9), `window_contract.py` (2) and `docthread.py` (1).
- The uncounted `class ConfigDict(dict[str, Any])` base in
  `config.py:186` and the declined `MagicMock` sweep.
- Changes to `dev/check_explicit_any.py`, its CI steps, the ruff `ignore`
  list or the ty rule blacklist.

## Decisions

### 1. One `DocumentOptions` `TypedDict` in `payload.py`

Define `DocumentOptions` in `src/scantpaper/payload.py` beside the
existing `ResponseInfo`, `SaveOptions`, `ImportOptions` and `SubOptions`
payloads, with `total=False` and consumer-derived field types:

- Import/callback fields: `paths: list[str]`, `passwords: list[object]`,
  `pidfile: object | None`, `password_callback: Callable[[str], object]`,
  `queued_callback`, `started_callback`, `running_callback`,
  `error_callback`, `finished_callback`, `display_callback` as
  `Callable[..., object] | None` where absent is meaningful,
  `metadata_callback: Callable[[dict[str, object]], object]` and
  `pagerange_callback: Callable[[dict[str, object]], tuple[object,
  object]]`.
- Post-processing fields: `rotate: int`, `unpaper: Unpaper`, `udt: str`,
  `ocr: bool`, `engine: str`, `language: str | None`, `psm: str | None`,
  `engine_mode: str | None`, `variables: str | None`,
  `threshold: object | None`.
- Keys written to option copies: `angle: int`, `page: int`,
  `updated_page_callback: Callable[[Response], object]`,
  `options: dict[str, object]`, `command: str`.

Alternatives rejected: a global 115-key `OptionsDict` (576 diagnostics
measured earlier), `dict[str, object]` for these seven sites (14
diagnostics, invariance casts at every test call), `Mapping[str,
object]` (the methods mutate the mapping), and annotating with
`ConfigDict` (it hides `Any` behind a subclass whose own base is the
separate uncounted cleanup).

### 2. Source casts and truthiness wrappers only where needed

- `document.py`: add `DocumentOptions` to the `TYPE_CHECKING` import and
  drop the `Any` import. Retype the three `_get_file_info...` callbacks
  and the four `_post_process_*` methods.
- Six narrow cast expressions at the plain-dict boundaries:
  - `import_files` call to `_get_file_info_finished_callback1`:
    `cast("DocumentOptions", options)`.
  - `_get_file_info_finished_callback1` and `_post_process_scan`
    re-bindings of `defaultdict(None, options)`: double casts through
    `object` to `DocumentOptions` because ty rejects the direct cast as
    `disjoint-cast`.
  - `create_pidfile` call: `cast("dict[str, object]", options)`.
  - the `_post_process_enforce_depth` and `_post_process_auto_rotate`
    calls, whose existing `dict[str, object]` signatures are unchanged:
    `cast("dict[str, object]", options)`.
- Eight truthiness tests become explicit boolean comparisons with
  `.get` defaults: the `passwords` test in
  `_get_file_info_finished_callback2` and the seven dispatch tests in
  `_post_process_scan` (`enforce_depth`, `rotate`, `auto_rotate`,
  `unpaper`, `udt`, `ocr`, `finished_callback`). This avoids ty's
  `truthiness-test-of-none-union` diagnostics and preserves the original
  truthiness semantics, including empty strings and zero values.

No existing casts are removed, and `create_pidfile` and the two
post-process methods keep their current signatures so the change stays
scoped to `document.py` and its payload type.

### 3. Test annotations instead of test casts

Annotate the seven local `options` variables in
`tests/test_document.py` as `DocumentOptions` and import the type under
`TYPE_CHECKING`. `unittest.mock.Mock` values are accepted by the typed
callback, `Unpaper` and response-callback fields on the full-copy probe,
so the call sites need no casts and their runtime behaviour is
unchanged.

### 4. Full-copy verification and a downward-only baseline

Prove the candidate on a full copy before landing, then re-record with
`python3 dev/check_explicit_any.py --update` and assert the diff deletes
only the `document.py` entry: 30 -> 23 occurrences, 5 -> 4 files, cast
0 -> 0, type-argument 30 -> 23, bare 0 -> 0, with no entry reduced,
added or raised. A clean gate run must exit 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [New option keys drift from the TypedDict.] → The 27 keys are scoped
  to `Document`'s own consumers; adding a key to one of these paths
  makes ty flag the missing key until the payload is updated.
- [Casts could read as hiding errors.] → Each covers a real boundary
  between plain kwargs/`defaultdict` and the TypedDict or the existing
  `dict[str, object]` helpers; none uses `Any` or a suppression.
- [Truthiness wrappers could change behaviour.] → Each is a `bool(...)`
  with a `<field>`-appropriate falsy default and tests exercise every
  dispatch branch; behaviour is identical, including empty-string and
  zero cases.
- [Type-only imports could hide a runtime/coverage change.] → The new
  imports and declaration sit under `if TYPE_CHECKING:`, and full
  `pytest` plus `dev/check_test_coverage.py` remain mandatory gates.
- [Baseline edits could waive a regression.] → Assert the exact counts
  and the one-entry-deletion diff.

## Migration Plan

- Land `payload.py`, `document.py`, `test_document.py` and the lowered
  baseline as one reviewable sequence; rollback is reverting them and
  running `--update` again. No runtime behaviour ships.
- Later increments: per-domain TypedDicts for `savethread.py` (11),
  `unpaper.py` (9), `window_contract.py` (2) and `docthread.py` (1),
  plus the uncounted `ConfigDict` base in `config.py:186`.

## Open Questions

- Which remaining domain gets the next TypedDict design, and whether a
  shared payload base should be factored once one exists. This decision
  does not alter the current approach or task breakdown.

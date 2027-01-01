# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 3 occurrences in 3 files (0 cast, 3 type-argument,
  0 bare). `savethread.py` holds 1: `_options_from_request` returning
  `defaultdict[str, Any]`.
- `_options_from_request` is called by `do_save_pdf`, `do_save_image`,
  `do_save_text` and `do_save_hocr`. Retyping its return to
  `dict[str, object]` (with the local copy annotated as
  `defaultdict[str, object]`) produces 19 `invalid-argument-type`
  diagnostics, all in `savethread.py`.
- Adding narrow casts in the four handlers makes a full copy
  `ty check`-clean (0 diagnostics). `ruff check` and
  `ruff format --check` are clean on the edited file. Only
  `savethread.py` changes (+29/-22); the gate on that copy reports
  2 occurrences in 2 files with one `[RATCHET]` advisory for
  `savethread.py` (type-argument 0 below baseline 1), and `--update`
  removes the savethread entry.

## Goals / Non-Goals

**Goals:**

- Retire the final `Any` in `savethread.py` and keep `ty check .`
  clean.
- Preserve the copy semantics, lookup timing, missing-key errors and
  `options["options"] = None` assignment in the four handlers.
- Keep the baseline diff downward-only and use no new `Any`, `noqa`,
  suppressions, dependencies or rule changes.

**Non-Goals:**

- Replacing `_options_from_request` with `SaveOptions` or a new
  request-options TypedDict. `SaveOptions` currently has fields that
  do not match these handlers, and `do_save_text`/`do_save_hocr` set
  the nested `options` value to `None`.
- `window_contract.py` `settings` (1), `docthread.py`
  `_request_options` (1) and the uncounted
  `class ConfigDict(dict[str, Any])` base in `config.py:186`.
- Changes to `payload.py`, tests, `dev/check_explicit_any.py`, CI, the
  ruff ignore list or the ty rule blacklist.

## Decisions

### 1. Return `dict[str, object]` and keep the typed copy

`_options_from_request` returns a fresh mutable copy because
`do_save_text` and `do_save_hocr` assign `options["options"] = None`.
Retype the return to `dict[str, object]` and annotate the existing
`defaultdict(None)` as `defaultdict[str, object]`. Keeping
`default_factory` as `None` preserves missing-key behaviour: both a
plain dict and `defaultdict(None)` raise `KeyError` for a missing key.
No typed request payload is introduced in this increment.

### 2. Let `_need_temp_pdf` accept a read-only mapping

`_need_temp_pdf` only performs membership tests and one value lookup,
so `Mapping[str, object] | None` states its read-only contract and
lets the `options` value read in `do_save_pdf` be narrowed directly.

### 3. Narrow casts at value reads

The casts follow the value shapes callers already supply:

- Paths: `options["path"]` as `str` for `do_save_pdf`'s `filename`,
  `do_save_image`'s `path` local, and the `Path(...)` and
  `_post_save_hook` uses in `do_save_text`/`do_save_hocr`.
- Metadata and nested maps: `options["metadata"]` as
  `Mapping[str, object]` for `prepare_output_metadata`;
  `options.get("options")` as `Mapping[str, object] | None` for
  `_need_temp_pdf` and `_post_save_hook`; `options["options"]` as
  `Mapping[str, object] | None` at the text/hocr hooks.
- Page IDs: `list[int]` for `do_save_image`'s `page_ids` local.
- Pidfiles: `TextIO | None` at the three `_post_save_hook` calls.

### 4. Preserve lookup order and truthiness

`do_save_pdf` reads `filename` before `_need_temp_pdf` as before.
`do_save_image` evaluates `page_ids` at the `enumerate` position and
reads `path` after `get_page` inside the loop, so a missing `path`
still only fails once the loop enters; the ternary is equivalent to
the original if/else. `do_save_text` and `do_save_hocr` keep the
`if "options" not in options: options["options"] = None` guard and do
not add keys through casts. `_post_save_hook` keeps the same
positional and keyword arguments.

### 5. Full-copy verification and a controlled baseline diff

Prove the single-file candidate on a full copy before landing, then
re-record with `python3 dev/check_explicit_any.py --update`. Verify
3 -> 2 occurrences in 3 -> 2 files (0 cast, 2 type-argument, 0 bare),
that only the `savethread.py` entry is removed, and that the
`docthread.py` and `window_contract.py` entries are unchanged. A clean
`python3 dev/check_explicit_any.py` must exit 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [Casts could mask an unexpected value shape.] → Each cast names the
  shape callers already supply and matches the previous `Any`
  behaviour; runtime is unchanged and the full suite plus coverage
  audit remain mandatory.
- [Hoisting lookups could change missing-key error timing.] → Keep
  `path` inside the loop and `page_ids` at the `enumerate` position;
  the ternary preserves the branch semantics.
- [Returning `dict` hides the runtime `defaultdict`.] → Both raise
  `KeyError` for missing keys because `default_factory` is `None`, and
  no caller reads `default_factory`.
- [Baseline edits could waive a regression.] → Assert exact counts and
  that only the savethread entry is removed.
- [Typed save payload would be cleaner long-term.] → Deferring a
  corrected `SaveOptions`/request TypedDict keeps this ratchet small
  and behaviour-neutral.

## Migration Plan

- Land the `savethread.py` edits and lowered baseline as one reviewable
  sequence; rollback is reverting them and running `--update` again.
  No runtime behaviour ships.
- Later increments: `docthread.py` `_request_options`,
  `window_contract.py` `settings` and the uncounted `ConfigDict` base.

## Open Questions

- Whether save requests should eventually use a corrected
  `SaveOptions` or a dedicated request-options TypedDict instead of
  `dict[str, object]`. This decision does not alter the current
  approach or task breakdown.

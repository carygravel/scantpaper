# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 13 occurrences in 3 files (0 cast, 13 type-argument,
  0 bare). `savethread.py` holds 11: seven option-mapping annotations
  in the save helpers plus the four deferred sites (`call_kwargs`,
  `_assemble_pdf`, `_finalize_pdf`, `_options_from_request`).
- The seven helpers take `options: dict[str, Any]` (six) or
  `opts: dict[str, Any]` (`_estimate_page_pdf_size`) and only read
  the mapping. Retyping the seven to `Mapping[str, object]` produces
  17 diagnostics, all in `savethread.py`: 9 `invalid-argument-type`,
  7 `not-subscriptable` and 1 `no-matching-overload`. Because
  `Mapping` is covariant in its value type, concrete dict literals in
  tests still pass and no test diagnostics appear.
- Adding narrow casts at those value reads makes a full copy
  `ty check`-clean (0 diagnostics). `ruff check` and
  `ruff format --check` are clean on the edited file with no
  reformatting. Only `savethread.py` changes; the gate on that copy
  reports 6 occurrences in 3 files with one `[RATCHET]` advisory for
  `savethread.py` (type-argument 4 below baseline 11).

## Goals / Non-Goals

**Goals:**

- Retire seven `Any` annotations in `savethread.py` with an honest
  read-only mapping type and keep `ty check .` clean.
- Preserve every lookup and truthiness behaviour, including missing
  `options`/`pidfile` handling.
- Keep the baseline diff downward-only and use no new `Any`, `noqa`,
  suppressions, dependencies or rule changes.

**Non-Goals:**

- The four remaining `savethread.py` sites: `call_kwargs`,
  `_assemble_pdf`, `_finalize_pdf` and `_options_from_request`. A
  direct `SaveOptions` swap yields 67 diagnostics because that
  payload type is currently inaccurate for these helpers.
- `window_contract.py` `settings` (1) and `docthread.py`
  `_request_options` (1), plus the uncounted
  `class ConfigDict(dict[str, Any])` base in `config.py:186`.
- Changes to `payload.py`, tests, `dev/check_explicit_any.py`, CI, the
  ruff ignore list or the ty rule blacklist.

## Decisions

### 1. Read-only `Mapping[str, object]`, not `dict[str, object]`

All seven helpers only read the option mapping, and some receive a
`dict[str, object]` or a concrete literal from callers. `Mapping` is
covariant in its value type, so ordinary test dictionaries remain
assignable without casts and the signatures state the read-only
contract. If a helper later mutates the mapping, its annotation must
move back to a mutable mapping type.

### 2. Fix the 17 diagnostics with narrow casts

The casts follow the value shapes the callers already supply:

- Strings: `options["path"]` in `_add_metadata_to_djvu`,
  `_append_pdf` and `_set_timestamp`; nested `prepend`, `append` and
  `user-password` in `_append_pdf` and `_encrypt_pdf`; and
  `metadata["datetime"]` as `dt.datetime` in `_set_timestamp`.
- Optional scalars: `dir` as `str | None` in `_do_user_defined_batch`;
  `compression` as `str | None` and `quality` as `float | None` in
  `_estimate_page_pdf_size`.
- Process handles: `pidfile` as `TextIO | None` for
  `embed_djvu_payload`, `run_checked` and `run`.
- Nested maps: `metadata` in `_add_metadata_to_djvu` and `_set_timestamp`;
  the nested `options` map in `_append_pdf` and `_encrypt_pdf`, which
  replace the three existing `cast("dict[str, object]", ...)`
  membership tests with a local `suboptions` variable; and the existing
  `dirname` cast in `_embed_djvu_payload` stays.

### 3. Preserve lookup and truthiness semantics

In `_set_timestamp`, `suboptions = cast("Mapping[str, object]",
options.get("options") or {})` keeps the original falsy/missing guard
because a missing key, `None` and an empty map all become `{}` and
still return early; the remaining checks read the same keys as before.
In `_append_pdf`, the `pidfile` argument stays a subscript
(`options["pidfile"]`, wrapped in a cast) rather than becoming
`.get("pidfile")`, so a missing key still raises `KeyError` as before.
`_encrypt_pdf` keeps its existing `.get("pidfile")` behaviour. The
extracted `suboptions` and `password` locals are runtime-neutral.

### 4. Full-copy verification and a controlled baseline diff

Prove the single-file candidate on a full copy before landing, then
re-record with `python3 dev/check_explicit_any.py --update`. Verify
13 -> 6 occurrences in 3 -> 3 files (0 cast, 6 type-argument, 0 bare),
that only the `savethread.py` entry changes from 11 to 4, and that no
entry is added, deleted or raised. A clean
`python3 dev/check_explicit_any.py` must exit 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [Casts could mask an unexpected value shape.] → Each cast names the
  shape callers already supply and matches the previous `Any`
  behaviour; runtime is unchanged and the full suite plus coverage
  audit remain mandatory.
- [The `_set_timestamp` rewrite could alter empty-map handling.] →
  `options.get("options") or {}` maps missing, `None` and `{}` to `{}`,
  which is exactly falsy in the original guard; tests cover timestamp
  application.
- [A future helper edit could mutate the mapping.] → `Mapping` makes
  that a type error; switch to `MutableMapping[str, object]` then.
- [Using `.get` for `pidfile` could hide a missing-key `KeyError` in
  `_append_pdf`.] → Kept as a cast subscript deliberately.
- [Baseline edits could waive a regression.] → Assert exact counts and
  that only the single savethread entry decreases.

## Migration Plan

- Land the `savethread.py` edits and lowered baseline as one reviewable
  sequence; rollback is reverting them and running `--update` again.
  No runtime behaviour ships.
- Later increments: the four remaining savethread sites,
  `window_contract.py` `settings`, `docthread.py` `_request_options`
  and the uncounted `ConfigDict` base.

## Open Questions

- Whether the remaining four `savethread.py` sites should introduce a
  typed nested save-options payload (and correct `SaveOptions`) or use
  targeted mapping casts. This decision does not alter the current
  approach or task breakdown.

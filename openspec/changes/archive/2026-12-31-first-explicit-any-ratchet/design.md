# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The gate counts `Any` in annotations and in stringised `cast` targets,
  per file and shape (bare, cast, type-argument); the baseline is
  `dev/explicit-any-baseline.json` with 275 occurrences in 35 files:
  151 cast, 89 type-argument, 35 bare. `--update` rewrites it and a drop
  below an entry prints a `[RATCHET]` advisory.
- `[tool.ty.rules]` has `all = "error"` with only `missing-attribute` and
  `missing-union-attribute` ignored. `invalid-assignment`,
  `invalid-argument-type`, `not-callable`, `not-subscriptable`,
  `not-iterable` and `redundant-cast` are all enforced.
- Scratch audit: stripping all 92 `cast("Any", ...)` sites from copies of
  the sources produced ~65 ty diagnostics across ~16 files (mostly
  `invalid-assignment`), but zero for `test_basedocument.py`,
  `test_app_window.py`, `test_frontend_image_sane.py` and
  `test_save_orchestration.py` (21 casts together). Those casts were
  load-bearing during the ty ratchet but are noise now.
- A scratch copy with every tier-1 edit applied (including deleting one
  `cast("dict[str, object]", response)` that becomes redundant) passes
  `ty check` under the project's own rule set with zero diagnostics.
- `object` is not a general drop-in: a probe showed `not-callable`,
  `not-subscriptable` and `not-iterable` errors for a value typed
  `object`. That rules out a mechanical sweep of
  `window_contract.py`'s 35 bare annotations.
- Annotations are lazy (`from __future__ import annotations`), so changing
  an annotation does not change what PyGObject reads at class creation.
  `__gsignals__` values stay byte-for-byte identical.
- `dev/check_test_coverage.py` requires zero unexecuted statements in test
  modules and ratchets partial branches at 73 (test) and 164 (shipped).
  These edits remove statements; they should not add any.

## Goals / Non-Goals

**Goals:**

- Lower the baseline by exactly 28 occurrences with no new suppressions,
  no new dependencies and no new type vocabulary beyond `object`.
- Keep every existing gate green, and make the baseline diff provably
  downward-only.
- Leave the next ratchet's candidates untouched and easy to identify.

**Non-Goals:**

- `docthread.py`'s 19 identical `cast("dict[str, Any]", ...)` sites:
  reusing `savethread._options_from_request` would substitute a copied
  `defaultdict` for the original mapping, so it needs a mutation audit.
- `window_contract.py`'s 35 bare `Any` attributes and the
  `dict[str, Any]` options plumbing in `savethread.py`, `unpaper.py` and
  `document.py`.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff `ignore`
  list or the ty rule blacklist.

## Decisions

### 1. Only sites verified ty-clean in a scratch copy

The 21 casts are deleted rather than retyped, and the seven `object` swaps
are limited to places where no narrowing is needed (equality comparisons,
`__gsignals__` tables, membership checks, `str()`-wrapped `.get()`). This
is why the first ratchet is small and reviewable rather than a numeric
land grab.

Alternatives considered:

- Strip all 92 bare casts. Rejected: ~65 ty diagnostics in ~16 files,
  mostly `invalid-assignment` on `Unknown | None` attributes; it would
  need concrete protocols for every mock.
- Retype `window_contract.py` with `object`. Rejected: verified to break
  `not-callable`, `not-subscriptable` and `not-iterable`.
- Use `gi.repository` types (which resolve to `Unknown` under
  `allowed-unresolved-imports`) to empty that file's baseline entry.
  Rejected: a numerical win with no type-safety gain.

### 2. `object` is the only replacement type

Consumers that only compare, iterate keys or stringify do not need
narrowing, so `object` is accurate and forces no new asserts or casts.
Concrete widget types, `TypedDict` payloads or protocol classes belong to
a later, wider change.

Alternatives considered:

- `Unknown` via unresolved imports. Rejected as above.
- Inventing `TypedDict` shapes for the metadata callbacks. Rejected: their
  bodies only compare known keys; a payload type would be surplus.

### 3. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts the exact result: 275 → 247 occurrences,
35 → 29 files, cast 151 → 128, type-argument 89 → 84, bare 35 → 35, six
file entries deleted and two entries reduced. No entry may be added or
raised. A clean `python3 dev/check_explicit_any.py` then reports zero
regressions and no `[RATCHET]` advisory.

Alternatives considered:

- Hand-edit the JSON. Rejected: easy to introduce a stale count, and the
  gate would then pass a tree the script does not describe.

### 4. Fold import cleanup and the redundant cast into the same tasks

Six files lose their last `Any` use (`app_window.py`, `test_app_window.py`,
`test_basedocument.py`, `test_import_djvu.py`,
`test_import_multipage_pdf.py`, `test_save_orchestration.py`), and
`test_import_multipage_pdf.py` loses its last `cast` use. Ruff's `F401`
and ty's `redundant-cast` would fail otherwise, so the cleanup belongs in
the same group as each edit, not in a final sweep.

## Risks / Trade-offs

- [A baseline edit can waive a real regression.] → Inspect the `--update`
  diff for decreases/removals only, and confirm the exact counts above
  before ticking the baseline task.
- [Deleting a cast in test code exposes `invalid-assignment` later if the
  test changes shape.] → That is the gate and the ty rules doing their
  job; the scratch audit shows the current tree is clean.
- [Removing statements lowers test-code coverage counts.] → The audit
  requires zero unexecuted statements and ratchets partial branches;
  verify 73/164 after the full `pytest` run.
- [Changing `__gsignals__` annotations could affect PyGObject
  registration.] → Annotations are lazy and the dict values are
  unchanged; the integration-marked window tests exercise registration.

## Migration Plan

- Land the edits and the lowered baseline in one reviewable sequence; no
  runtime logic ships, so rollback is reverting the edits and running
  `--update` again.
- Later ratchets lower the baseline further; the `[RATCHET]` advisory
  supplies the suggested edit each time.

## Open Questions

- Which second-tier cluster to tackle next: `docthread.py`'s duplicate
  request-payload casts (needs a copy-vs-alias audit) or the
  `dict[str, Any]` options plumbing (needs a payload type). A future
  change; it does not alter this approach or the task breakdown.

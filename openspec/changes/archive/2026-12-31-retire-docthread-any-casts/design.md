# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 247 occurrences in 29 files: 128 cast, 84
  type-argument, 35 bare. `src/scantpaper/docthread.py` is exactly
  `{"cast": 19}` — every entry is the same
  `cast("dict[str, Any]", request.args[0])` expression, at lines 666,
  776, 783, 888, 1196, 1450, 1469, 1511, 1545, 1578, 1614, 1640,
  1677, 1719, 1780, 1881, 1947, 2006 and 2076.
- `Request.args` is a `*args: object` tuple, so the first positional
  argument needs a cast before it can be used as an options mapping.
- An AST audit of all 19 sites found one mutation of the derived
  mapping: `do_import_page`'s `kwargs.pop("insert_after", None)` at line
  2077. The `kwargs.pop(key)` at line 104 belongs to `_note_callbacks`
  and is a different scope. Eighteen sites only read the mapping.
- `savethread._options_from_request` returns a `defaultdict` **copy**
  (`defaultdict(None)` plus `.update`), so reusing it would change that
  one mutation's semantics: the request's own mapping would keep
  `insert_after`. This resolves the copy-vs-alias audit left open in
  `2026-12-31-first-explicit-any-ratchet`.
- A scratch copy with the helper below and all 19 substitutions passes
  `ty check` under the project's rule set (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`) with zero
  diagnostics. The gate's own `count_file` reports
  `{"cast": 1, "type-argument": 1}` for that copy, projecting
  247 → 230 with 29 files, cast 128 → 110, type-argument 84 → 85 and
  bare 35 → 35.
- `dev/check_test_coverage.py` audits shipped modules for zero
  unexecuted statements and ratchets partial branches at 73 (test) and
  164 (shipped). The helper adds two executable statements to shipped
  code, so the full suite must exercise them.

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 17 occurrences with one module touched, no
  runtime behaviour change and no new suppressions.
- Concentrate the `Any`-shaped cast into one honest, reviewable site.
- Keep the downward-only baseline diff verifiable by exact counts.

**Non-Goals:**

- The SANE constraint cluster (`list[Any]` / `tuple[Any, ...]` casts
  and annotations, 15 occurrences in 6 files), the `MagicMock` sweep of
  test-only bare casts, `window_contract.py`'s 35 bare attributes, and
  the `dict[str, Any]` options plumbing.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. A cast-only accessor inside `docthread.py`

```python
def _request_options(request: Request) -> dict[str, Any]:
    """Return the options mapping from a Request's first argument."""
    return cast("dict[str, Any]", request.args[0])
```

It returns the original object, so `do_import_page` keeps mutating the
request's mapping exactly as before. Defining it in the same module avoids
adding a new file to the baseline.

Alternatives considered:

- Reuse `savethread._options_from_request`. Rejected: it returns a copy,
  changing the one mutating site's behaviour.
- Put the helper in `basethread.py` next to `Request`. Rejected: it adds
  a new baseline file entry for no behavioural benefit and widens the
  diff beyond one module.
- Inline a `cast("dict[str, object]", ...)` at each site. Rejected:
  `invalid-argument-type` would fire at hundreds of consumers that pass
  options values to typed parameters.

### 2. Keep `dict[str, Any]` in the helper

The helper's return annotation counts as one type-argument and its cast
target as one cast site, replacing 19 cast sites. A `dict[str, object]`
return would force narrowing at every consumer; that is the wider
options-plumbing change deferred to a later ratchet. No new types,
protocols or `TypedDict` shapes are introduced here.

### 3. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 247 → 230 occurrences, 29 files
unchanged, cast 128 → 110, type-argument 84 → 85, bare 35 → 35, and
only the `docthread.py` entry changing from `{"cast": 19}` to
`{"cast": 1, "type-argument": 1}`. No entry may be added or raised. A
clean `python3 dev/check_explicit_any.py` then exits 0 with no
`[RATCHET]` advisory.

### 4. Leave the one mutation alone

`do_import_page`'s `kwargs.pop("insert_after", None)` stays as it is;
the accessor's identity-preserving return makes it equivalent by
construction. No defensive copy, no new parameter, no request rework.

## Risks / Trade-offs

- [A copy-like helper would silently change `request.args[0]` for
  `do_import_page`.] → The accessor casts instead of copying; the
  existing import-page tests and the full suite cover that handler.
- [A new shipped function adds statements the suite might not execute.]
  → Verify zero unexecuted statements and the 73/164 partial-branch
  baselines after the full `pytest` run.
- [One sanctioned `Any` site remains.] → That is the point of the
  ratchet: one honest site instead of 19, recorded in the baseline and
  replaceable later with a payload type.
- [A baseline edit can waive a real regression.] → Inspect the
  `--update` diff for a single changed entry and confirm the exact
  counts above.
- [The numerically larger `MagicMock` sweep is tempting.] → It casts
  real objects to a mock type; a suppression in disguise, explicitly
  out of scope.

## Migration Plan

- Land the helper, the 19 substitutions and the lowered baseline in one
  reviewable sequence; rollback is reverting them and running
  `--update` again.
- The SANE constraint cluster is the recorded follow-up; after this
  ratchet it would take 230 → 215.

## Open Questions

- Which cluster follows the constraint one. A future change; it does not
  alter this approach or the task breakdown.

# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- `dev/check_explicit_any.py` classifies `Any` in function and annotated
  assignment expressions plus `cast()` strings. Its `_annotations()` helper
  yields only function argument/return annotations and `ast.AnnAssign`
  annotations.
- Current baseline is `{}` after the docthread request-options ratchet, but
  `class ConfigDict(dict[str, Any])` remains at `config.py:186`.
- On a fresh copy, adding a `ClassDef` branch yields
  `[FAIL] src/scantpaper/config.py: type-argument 1 exceeds baseline 0
  (new file)` with no other new occurrences.
- A full scan over 225 source files measured roughly 2.01 s -> 2.06 s
  median (+55 ms, about 2.8%) for the extra branch. The focused gate test
  file still runs in roughly 0.3 s; one added test is negligible.
- Changing `ConfigDict` to `dict[str, object]` in the same scratch copy
  produced 22 `ty` diagnostics across `config.py`, `app_window.py`,
  `tests/test_config.py` and `tests/test_dialog_scan_sane.py`.

## Goals / Non-Goals

**Goals:**

- Count `Any` used in class bases with the existing `bare` and
  `type-argument` shapes.
- Keep the change tooling-only and the current gate green by sanctioning the
  one existing occurrence in the baseline.
- Cover the new branch with focused, fast unit tests.

**Non-Goals:**

- Fixing `ConfigDict` or reducing the new baseline entry in this change.
- Extending the checker to every remaining type-expression syntax, such as
  PEP 695 `type` alias values or generic type-parameter bounds/defaults.
- Renaming the private `_annotations()` helper or changing the baseline
  schema, report format, CLI or CI workflows.

## Decisions

### 1. Yield `ClassDef.bases` from `_annotations()`

Add one `elif isinstance(node, ast.ClassDef): yield from node.bases` branch
and adjust the helper docstring to mention class bases. `_any_sites()` then
classifies `dict[str, Any]` as one `type-argument` and a bare `Any` base as
one `bare`, reusing the existing shape semantics and baseline schema.

Alternatives considered:

- Counting every `ast.Name("Any")`/`ast.Attribute(".Any")` node would catch
  more syntax but also flag imports and runtime values, creating noise and
  requiring a new policy for non-annotation uses.
- A separate `class-base` shape would expand `SHAPES` and every baseline
  consumer for no diagnostic benefit.
- Renaming `_annotations()` to `_type_expressions()` would be clearer, but
  keeping the private name keeps the diff and review surface minimal; the
  docstring carries the broader meaning.

### 2. Sanction the pre-existing occurrence first

Run `python3 dev/check_explicit_any.py --update` after the scanner and test
changes so `dev/explicit-any-baseline.json` gains only
`src/scantpaper/config.py: {"type-argument": 1}`. Retiring that entry is a
separate type-ratchet change, where the 22 `ty` diagnostics can be resolved
without mixing runtime-adjacent code changes into a gate change.

### 3. Keep the new tests focused

Add a `count_file()` test alongside the existing shape tests using a source
snippet with both `class C(dict[str, Any])` and `class D(Any)`, asserting
`{"bare": 1, "type-argument": 1}`. Leave the shared `SOURCE` fixture and its
existing expected totals unchanged so unrelated tests stay stable.

### 4. Accept the small scan overhead

The extra `ClassDef` check costs roughly 3% of the standalone gate scan and
has no measurable effect on the pytest suite. Avoiding it with an AST
dispatch rewrite is not justified for a developer-only check.

## Risks / Trade-offs

- [Enabling the gate before updating the baseline breaks CI.] → Update the
  baseline in the same change and verify the diff adds only the `config.py`
  entry.
- [A broad baseline update could hide other occurrences.] → Inspect `--update`
  output and assert the gate moves from 0 to exactly 1 occurrence in 1 file,
  then run a clean check with no ratchet advisory.
- [Class bases remain an incomplete map of type-expression syntax.] → State
  the remaining blind spots in the proposal/design and address them in a
  later, separately tested change if desired.
- [The extra `isinstance` check slows the scan.] → Measured at ~55 ms per full
  scan; keep the branch in the existing `elif` chain and revisit only if the
  gate becomes a runtime bottleneck.

## Migration Plan

- Land the scanner, focused tests and updated baseline as one reviewable
  change; run the checker and its tests before committing.
- Roll back by reverting those files and re-running `--update`; there is no
  runtime or data migration.
- A later ratchet that retypes `ConfigDict` should remove the `config.py`
  entry from the baseline with `--update`.

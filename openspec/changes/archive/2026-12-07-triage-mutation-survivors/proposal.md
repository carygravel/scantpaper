# Proposal

## Why

The scheduled mutation report (issue #120) leaves seven survivors. Four are
real assertion gaps in the PDF save path; three are equivalent or unobservable
mutants. Untriaged survivors hide missing boundary and side-effect checks, and
the two equivalent `_crop_axis` mutants cannot be pardoned safely:
pytest-gremlins pardons a whole line, so a pardon on either compound condition
would also suppress the non-equivalent mutant that shares that line.

A re-run against the current tree surfaces two further pre-existing survivors
that the issue's snapshot predates: a redundant emptiness guard in
`_prune_empty_branches` and an unasserted progress fraction in
`SaveThreadProgressBar.update`. The run also records four timeouts-as-errors,
which are not survivors and need the raw report to classify; they are a
separate finding.

## What Changes

- Replace `_crop_axis`'s four-branch clipping logic with an equivalent clamp
  form built from `max`/`min`. This removes the two equivalent comparison
  mutants and the pardon comment that covered the old branch. Cropping
  behaviour is unchanged.
- Keep `SaveThread._saw_lossless_image`'s `False` default and add a regression
  assertion that a save whose assembly is stubbed reaches `_embed_text_layer`
  with `has_lossless=False`. The default is read when `_assemble_pdf` is
  substituted, so it is exercised rather than dead.
- Add or strengthen regression tests for the four real gaps:
  - a page with no text layer writes no hOCR sidecar files;
  - the 2 GiB estimate guard rejects exactly `_2GIB`;
  - an empty stderr emits no user message during a batch tool run;
  - `_restore_inline_bilevel_g4` reports no change for a page with no inline
    bilevel image.
- Remove the redundant `len(boxes) > 0` guard in `_prune_empty_branches`, which
  the enclosing loop already guarantees, removing an equivalent comparison
  mutant.
- Assert the progress fraction sent by `SaveThreadProgressBar.update`, which the
  existing test only checked by its trailing description message.
- No change to the mutation policy, target manifest, workflow, or user-visible
  behaviour.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This is a pure refactor and test-coverage change, so the change sets
`skip_specs: true`; no spec-level behaviour changes.

## Impact

- `src/scantpaper/bboxtree.py`: `_crop_axis` simplified and a redundant guard
  removed from `_prune_empty_branches`.
- `src/scantpaper/savethread.py`: default retained; its value is now asserted,
  and the progress-bar fraction is now asserted.
- `src/scantpaper/tests/test_75_bboxtree.py` and
  `src/scantpaper/tests/test_savethread.py`: new or strengthened tests.
- No CLI, data model, dependency, or documentation changes. On the two
  targeted files the recorded-environment score is 99.1% with zero survivors;
  the four remaining errors are baseline-timeout artifacts, not survivors.

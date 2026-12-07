# Design

## Context

See `proposal.md` - Why. The survivors span two modules: `_crop_axis` and
`_prune_empty_branches` in `bboxtree.py`, and the PDF save path in
`savethread.py`. Mutation pardons in this project are line-level: a
`# gremlin: pardon[...]` comment suppresses every mutant on its line.

## Goals / Non-Goals

**Goals:**

- Remove equivalent mutants by simplifying the code, not by pardoning it.
- Pin each remaining survivor's behaviour with an explicit assertion, rather
  than relying on incidental calls in unrelated tests.

**Non-Goals:**

- Raising the mutation-score target or editing the target manifest.
- Classifying the baseline-timeout errors; they need a separate run.

## Decisions

- Replace the four-branch `_crop_axis` chain with
  `max(text1, crop1) - crop1, min(text2, crop2) - crop1`.
  Rationale: the branches are a clamp written out longhand, and the closed
  form needs one comparison instead of five. Alternative: pardon the two
  boundary mutants. Rejected because a pardon is line-level and would also
  hide the non-equivalent mutants on the same compound conditions.
- Keep `SaveThread._saw_lossless_image = False` as a real default instead of
  dropping the assignment and relying on the annotation. Rationale:
  `_assemble_pdf` is stubbed in the cancellation test, so the default is the
  value actually read; deleting it would raise `AttributeError`. The test now
  asserts the value reaches `_embed_text_layer(has_lossless=False)`.
- Remove the `len(boxes) > 0` guard in `_prune_empty_branches`. Rationale: the
  enclosing `while i < len(boxes)` guarantees a non-empty list, so the guard is
  always true and its comparison mutants are equivalent.

## Risks / Trade-offs

- A clamp that differs at an edge case would change crop geometry →
  verified exhaustively against the old branch chain over a grid of text and
  crop endpoints (zero mismatches) and by the existing boundary tests.
- Asserting the `has_lossless` keyword couples the test to the call signature →
  acceptable: it is the channel the save path uses for the lossless decision,
  and the test already patches that method.

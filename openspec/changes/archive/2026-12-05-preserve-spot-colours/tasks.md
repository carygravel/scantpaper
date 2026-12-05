# Tasks

## 1. Constants

- [x] 1.1 Add `SPOT_ANALYSIS_COLOURS`, `SPOT_CHROMA_MIN`, `SPOT_MIN_SHARE`,
  `SPOT_MERGE_TOLERANCE`, `SPOT_MAX_CLUSTERS`, `PAPER_LUMA_MIN` and
  `INK_LUMA_MAX` to `src/scantpaper/const.py`, with comments matching the
  existing palette constants; verify with
  `python3 -c "import scantpaper.const"` and
  `ruff check src/scantpaper/const.py`.

## 2. Spot detection and fixture

- [x] 2.1 Add a deterministic `_spot_logo_form()` helper to
  `src/scantpaper/tests/test_04_page.py` that builds noisy paper, black text
  and a small two-tone blue logo covering about 0.2% of the page, then
  round-trips it through JPEG quality 70. The helper MUST be synthetic; do not
  use `low_col.jpeg.jpg` or any binary derived from it.
- [x] 2.2 Implement `_spot_clusters(image)` and `_neutral_minimum(image)` in
  `src/scantpaper/page.py` using the decimated sample and the analysis palette
  from `design.md`. Add tests for a detected two-tone spot, chroma noise being
  ignored, near-duplicate merging and the cluster cap; verify with
  `pytest src/scantpaper/tests/test_04_page.py -k "spot or neutral_minimum"`.

## 3. Reserved-palette quantization

- [x] 3.1 Rework `quantize_image` to reserve paper, ink and spot entries, fill
  the remainder with the neutral octree, convert mode `P` to RGB before the
  custom-palette map, and keep the exact-colour and no-spot fast paths. Add
  tests for 4-colour spot preservation, 2-colour blue-on-white, neutral pages
  unchanged, mode `P` input, no dithering and the at-most-N invariant; verify
  with `pytest src/scantpaper/tests/test_04_page.py`.
- [x] 3.2 Confirm the full-size path stays responsive on a 9 MP image and adds
  no dependency; verify with a timing run of the new quantizer on a 2480x3507
  page and with `git diff -- pyproject.toml` showing no dependency change.

## 4. Automatic palette selection

- [x] 4.1 Rework `auto_palette_size` to compute spots and `neutral_min` once,
  skip a size whose budget cannot hold every spot, and apply the existing error
  and size gates to the reserved palette. Add tests for selecting a
  spot-preserving size, falling back to `None` when spots exceed the cap,
  still rejecting photographs and ignoring chroma noise; verify with
  `pytest src/scantpaper/tests/test_04_page.py -k auto_palette`.
- [x] 4.2 Add a `slow` canary that saves the synthetic spot form through
  `Page.write_image_for_pdf` and img2pdf and asserts the embedded image is
  indexed Flate with the spot colour present; verify with
  `pytest -m slow -k spot`.

## 5. Documentation

- [x] 5.1 Update the Reduce Colours and automatic-compression wording in
  `README.md` to state that significant spot colours are preserved; verify the
  described behaviour against the new tests.
- [x] 5.2 Add a `changelog.md` entry describing spot-colour preservation;
  verify it follows the existing entry format.

## 6. Integration checks

- [x] 6.1 Run the full gate: `pytest`, `pytest -m "not slow"`,
  `ruff check .`, `ruff format --check .`, `ty check .` and the coverage
  report; verify all pass with no new uncovered or partially covered lines.
- [x] 6.2 Confirm `low_col.jpeg.jpg` is still untracked and no personal data
  or derived binary fixture is staged; verify with `git status --short`.
- [x] 6.3 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `openspec validate --archived --no-interactive` and
  `python3 dev/check_change_archive.py`; verify all pass.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, after the
  project's review requirements are satisfied.
- Verify the archived result with
  `openspec validate --archived --no-interactive`.

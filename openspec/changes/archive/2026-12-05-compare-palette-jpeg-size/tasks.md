# Tasks

## 1. Compare palette and JPEG at write time

- [x] 1.1 Add a helper that encodes the palette PNG and the JPEG candidate for
  an automatic RGB palette page, compares their byte lengths, writes the
  smaller stream and returns the codec written. Use the stored original JPEG
  bytes when the unmodified-JPEG passthrough would apply, otherwise encode the
  (possibly downsampled) image at the configured quality. Add tests for a
  16-colour low-quality page where JPEG wins and a low-colour form where the
  palette wins; verify with
  `pytest src/scantpaper/tests/test_04_page.py -k prefers`.
- [x] 1.2 Make `Page.write_image_for_pdf` and `Page._write_encoded_image`
  return the actual codec. Apply the comparison only when compression is
  automatic, after downsampling; leave explicit compression options and
  existing mode `P` palettes unchanged. Add tests for explicit compression,
  existing palettes and a downsampled page that flips to JPEG; verify with
  `pytest src/scantpaper/tests/test_04_page.py -k "write_image_for_pdf"`.

## 2. Use the actual codec in the save loop

- [x] 2.1 Update `savethread._assemble_pdf` to capture the codec returned by
  `write_image_for_pdf`, and use it for `saw_lossless` and
  `_estimate_page_pdf_size`. Add a test that a page falling back to JPEG does
  not set the lossless flag while a palette page still does; verify with
  `pytest src/scantpaper/tests/test_1111_save_pdf.py -k "lossless or palette"`.
- [x] 2.2 Add a slow PDF canary for a 16-colour low-quality page that must
  embed as JPEG, while the existing spot-colour form still embeds as indexed
  Flate. Verify with `pytest -m slow -k "palette or spot"`.

## 3. Documentation

- [x] 3.1 Update the automatic-compression wording in `README.md` and
  `changelog.md`: an indexed palette is chosen only when its stream is smaller
  than the JPEG, exact RGB pages may fall back to JPEG, and existing palette
  pages are still preserved. Verify the described behaviour against the new
  tests and keep Markdown lines within 80 characters.

## 4. Integration checks

- [x] 4.1 Run the full gate: `pytest`, `pytest -m "not slow"`,
  `ruff check .`, `ruff format --check .`, `ty check .` and the coverage
  report; verify all pass with no new uncovered or partially covered lines.
- [x] 4.2 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `openspec validate --archived --no-interactive` and
  `python3 dev/check_change_archive.py`; verify all pass.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, after the
  project's review requirements are satisfied.
- Verify the archived result with
  `openspec validate --archived --no-interactive`.

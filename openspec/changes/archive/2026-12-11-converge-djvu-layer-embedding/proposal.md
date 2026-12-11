# Proposal

## Why

A saved DjVu must carry the page's OCR text, its annotations and the document
metadata, but the three embedding paths in `page.py` and `savethread.py` have
drifted from the rest of the save pipeline.

Each writes its `djvused` payload with the process locale encoding, so a text
layer or title containing characters outside the locale (for example "ř"
under an ISO-8859-1 locale) fails the save with `UnicodeEncodeError`; a
payload that does encode is still not the UTF-8 that DjVu requires. The two
page methods then run `djvused` with a bare `subprocess.run(check=True)`, so
Cancel cannot stop that embedding at all; the metadata path does use the
pidfile-aware runner, but with `check=True`, so a process killed by Cancel
raises before the cancel flag is consulted and is reported as an error. Both
contradict `background-job-cancellation`, which requires the subprocesses a
save spawns to be terminated and an interrupted job to report cancelled
rather than error.

On top of that, the page pair is duplicated line for line (the FIXME at
`page.py:1164` records it), and the metadata copy has already drifted in
file mode, argument order and error handling.

## What Changes

- Add one DjVu payload helper, in a new `src/scantpaper/djvu.py`, that writes
  a payload as UTF-8 to a temporary file, runs `djvused`, and returns the
  completed process. It serves the page text layer, the annotations and the
  document metadata.
- Move layer embedding from `Page` into `SaveThread.do_save_djvu()`, beside
  the subprocesses that already have the pidfile and cancellation context.
  `Page.write_image_for_djvu()` keeps writing the page image only.
- Embed the text and annotation layers through one loop over
  `(payload, export, service)`; skip a layer that is absent, empty or
  unparseable, and log a warning for the unparseable case instead of
  dropping it silently.
- Treat a non-zero `djvused` result as a failed save that names the service
  and carries `djvused`'s stderr, unless a cancel was requested, in which
  case the save reports cancelled.
- Remove `_add_txt_to_djvu`, `_add_ann_to_djvu` and their FIXME.

## Capabilities

### New Capabilities

- `djvu-export`: how a saved DjVu receives the page text and annotation
  layers and the document metadata, including UTF-8 payloads, per-page
  ownership and failure reporting.

### Modified Capabilities

- `background-job-cancellation`: `djvused` layer and metadata embedding
  subprocesses are terminated by Cancel and reported as cancelled rather than
  as an error.

## Impact

- New `src/scantpaper/djvu.py`; `src/scantpaper/page.py` loses the two layer
  methods; `src/scantpaper/savethread.py` gains the layer loop and UTF-8
  metadata embedding.
- Tests: `test_04_page.py` (remove the method-level assertions),
  `test_121_save_djvu.py` (non-ASCII round trips, per-page layers),
  `test_savethread.py` (failure and cancel reporting, metadata runner), and a
  new `test_djvu.py` for the helper.
- `changelog.md` entry. No dependency, storage-format or new user-interface
  change; the error and cancel reporting on a failed or cancelled embedding
  becomes consistent with the rest of the save.

# Design

## Context

See `proposal.md` — Why. Three code paths write a `djvused` payload today:
`Page._add_txt_to_djvu()` and `Page._add_ann_to_djvu()` (called from
`Page.write_image_for_djvu()`), and `SaveThread._add_metadata_to_djvu()`
(called after the pages are merged with `djvm`). All three write the payload
to a `NamedTemporaryFile` in the output directory and run `djvused` with an
`-e` expression and `-s`.

Constraints that shape the approach:

- `Page` has no pidfile, no cancel flag and no `check_cancelled()`.
  `SaveThread` (via `Importhread`) has all three, and every other save
  subprocess is spawned from it. Page-level embedding therefore cannot take
  part in cancellation, which is why the current code uses a bare
  `subprocess.run(check=True)` there.
- `exec_command_run(check=True)` raises `CalledProcessError` from inside the
  handler, before the handler can consult `cancel`. `BaseThread` reports any
  other exception as `ERROR`; only `CancelledError` becomes `CANCELLED`.
  Ordering the return-code check before `check_cancelled()` is what keeps a
  killed embedding from being reported as an error.
- `NamedTemporaryFile(mode="wt")` uses `locale.getpreferredencoding(False)`.
  Verified: under `LC_ALL=en_US.ISO-8859-1`, writing "ř" raises
  `UnicodeEncodeError`, and an explicit `encoding="utf-8"` writes the bytes
  DjVu expects.
- Both `djvused <file> -e <expr> -s` and `djvused -e <expr> <file> -s` are
  accepted, and `set-meta <file>` works without the surrounding quotes the
  metadata path uses today.

## Goals / Non-Goals

**Goals:**

- One payload-embedding path for the text layer, the annotation layer and the
  document metadata.
- UTF-8 payload files regardless of locale.
- Cancellable embedding, reported as cancelled rather than as an error.
- One explicit failure policy for a failed embedding.

**Non-Goals:**

- Changing the page image codecs (`c44`/`cjb2`) or the `djvm` merge.
- Changing the read side (`djvused print-txt`/`print-ant` in
  `importthread.py`), which captures stdout rather than writing a payload
  file.
- Changing how subprocess output is decoded in `exec_command_run`.
- Changing metadata mapping, escaping, or the saved timestamp.

## Decisions

### A new `src/scantpaper/djvu.py` owns the payload mechanics

```python
def embed_payload(
    djvu: str,
    expression: str,
    payload: str,
    *,
    dirname: str | None,
    pidfile: TextIO | None = None,
) -> subprocess.CompletedProcess[str]:
```

It writes `payload` to a UTF-8 temporary file in `dirname`, appends the file
to `expression` (for example `select 1; set-txt` or `set-meta`), runs
`exec_command_run(cmd, pidfile, capture_output=True)` and returns the result.
`check=False` keeps the return code available to the caller. The expression is
built by the caller because `PLR0913` caps the helper at five parameters and
the `page` knob would make six; the repo does not add `noqa` suppressions
without approval.

Alternatives considered:

- **A private `SaveThread` method.** Rejected: it cannot be unit-tested
  without the thread, and the mechanics have no other home if DjVu export
  grows.
- **Put it in `helpers.py`.** Rejected: it is DjVu-specific, and
  `helpers.py` already carries the generic process runners.
- **Fix the encoding in each copy.** Rejected: that keeps the drift that
  produced the bug, and a fourth copy is one paste away.

### Layer embedding moves into `SaveThread.do_save_djvu()`

After `page.write_image_for_djvu()` creates the page file, the save thread
loops over the page's layers and calls `embed_payload()`. `Page` keeps
`export_djvu_txt()` and `export_djvu_ann()` as the source of the payload, so
layer knowledge stays with the page while process execution, the pidfile and
cancellation stay with the thread.

Alternatives considered:

- **Pass a runner or pidfile into `Page`.** Rejected: it makes the page
  responsible for spawning subprocesses and cancellation without giving it a
  cancel signal to honour.
- **Keep the pair and translate `CalledProcessError` centrally in
  `handler_wrapper()`.** Rejected: it changes the meaning of every handler's
  process failure, and a genuine failure that coincides with a cancel would
  be hidden.
- **Keep the duplicated pair.** Rejected by the proposal.

`write_image_for_djvu()` becomes image-only; its docstring says so, and its
only caller is updated. No other module calls it.

### One loop over the two layers, with skips

```python
for payload, export, service, message in (
    (page.text_layer, page.export_djvu_txt, "set-txt", TEXT_MESSAGE),
    (page.annotations, page.export_djvu_ann, "set-ant", ANNOTATION_MESSAGE),
):
```

A `None` or empty payload is skipped. A stored layer that raises
`JSONDecodeError` is logged as a warning and skipped, matching the current
behaviour of completing the save, but no longer silently. An export that
returns an empty string is skipped, which avoids a `djvused` call that
writes an empty layer (verified as a no-op).

Each message is a complete translatable sentence, e.g. `_("Error adding the
text layer to the DjVu: %(detail)s")`, rather than a translated fragment
joined to a service name.

### Return-code handling reports cancel first, then failure

After every `embed_payload()` call:

1. `if proc.returncode: self.check_cancelled()` — a kill from Cancel sets
   `cancel`, so this raises `CancelledError`, which `handler_wrapper()`
   already reports as `CANCELLED`.
2. Otherwise raise an error whose message contains the layer name and
   `djvused`'s stderr. `handler_wrapper()` turns it into `request.error()`,
   aborting the save before the merge commits.
3. On success, call `self.check_cancelled()` as a phase boundary.

`_add_metadata_to_djvu()` uses the same helper with `page=None` and the same
ordering; its existing `check=True` assertion in `test_savethread.py` becomes
an assertion that a non-zero status fails the save.

### Tests

- New `src/scantpaper/tests/test_djvu.py`: UTF-8 bytes under a monkeypatched
  ASCII `locale.getpreferredencoding`; the `select 1; set-txt` expression; the
  whole-document `set-meta` expression; the temp file is created in `dirname`
  and passed to the command; the pidfile is forwarded; the return code is
  returned rather than raised.
- `test_savethread.py`: a non-zero embed reports an error and no finished
  response; the same with `cancel` set reports cancelled and no error; the
  metadata call goes through the helper; a malformed stored layer is skipped
  with a warning; a layer whose export yields no data is skipped without
  invoking `djvused`.
- `test_121_save_djvu.py`: a non-ASCII text layer and metadata round trip; two
  pages keep their own text.
- `test_04_page.py`: the `_add_*` assertions are removed; page tests keep
  covering the image write.

## Risks / Trade-offs

- [Moving embedding changes `write_image_for_djvu`'s contract] → Its only
  caller and its tests are updated in the same change, and the docstring
  states that it writes the image only.
- [A genuine embedding failure that coincides with a cancel is reported as
  cancelled] → The save is abandoned either way, and the cancellation spec
  prefers cancelled over error for an interrupted job.
- [A killed `djvused` can leave the page file partly written] → The request
  aborts without merging and the per-page temporary file is discarded, so no
  partial output is presented as completed.
- [Skipping empty payloads changes which commands run] → No observable
  difference: `set-txt` and `set-ant` with an empty file are accepted no-ops.
- [A warning on unparseable layers adds log noise] → It fires only on
  already-corrupt stored data, and replaces a silent loss of OCR text.

## Migration Plan

None. The change applies at save time and leaves stored sessions untouched.
Reverting restores the previous methods and the locale-encoded writes.

## Open Questions

None.

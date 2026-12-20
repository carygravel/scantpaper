# Proposal

## Why

The deterministic **Suggest from OCR** action works well on clear layouts,
but it can miss metadata on noisy scans, unusual layouts, and heavily
abbreviated documents. Users who already run a compatible LLM want to use
that service on demand without giving scantpaper a credential store or
changing the local-only default. A separate, explicitly opt-in action lets
the user choose their own OpenAI-compatible endpoint while keeping provider
URLs and tokens in environment variables rather than on disk.

## What Changes

- Add a **Suggest with AI** button to the Document Metadata frame of the save
  dialog, shared by its save and email flows, only when a valid connection is
  configured through environment variables.
- Read the connection directly from `SCANTPAPER_LLM_BASE_URL`,
  `SCANTPAPER_LLM_MODEL`, and optional `SCANTPAPER_LLM_API_KEY` when the
  request is made. Never store, display, or log these values, and never read
  another application's configuration.
- Send a bounded excerpt of the current page range's existing OCR text to the
  configured OpenAI-compatible Chat Completions endpoint over validated
  HTTPS (plain HTTP only for loopback servers), with redirects disabled.
- Validate the JSON metadata response and fill title, author, subject,
  keywords, and date fields from it. Preserve edits made while the request is
  pending, leave unsupported fields unchanged, and keep suggested values out
  of completion history until the existing save path records them.
- Run the request off the main and document-worker threads. Disable the
  suggestion actions while pending, discard results after the dialog is
  hidden or destroyed or the page range changes, and report configuration,
  network, HTTP, response, and missing-OCR failures without exposing secrets
  or response bodies.
- Leave the deterministic **Suggest from OCR** behavior, page content, OCR,
  and undo history unchanged. Do not run the AI action automatically.
- Add tests, README guidance including the privacy implications, changelog
  text, and translatable UI/error strings. Add no runtime dependency and no
  configuration schema.

## Capabilities

### New Capabilities

- `ai-metadata-suggestions`: optional, environment-configured remote metadata
  suggestions through an OpenAI-compatible endpoint.

### Modified Capabilities

None.

## Impact

- New GTK-free networking, prompt, response-validation, and environment
  configuration module under `src/scantpaper/`; shared page-text access in
  `src/scantpaper/metadata.py`; async dialog integration in
  `src/scantpaper/dialog/save.py`.
- No changes to `pyproject.toml`, packaging, CI dependencies, preference or
  configuration defaults, saved metadata formats, SQLite schema, or external
  process handling.
- When explicitly activated, OCR text for the selected pages leaves the
  machine and is sent to the user-configured endpoint. The authorized URL and
  endpoint operator's handling of that text are outside scantpaper's control.

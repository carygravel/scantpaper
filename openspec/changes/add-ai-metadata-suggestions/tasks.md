# Tasks

## 1. GTK-free AI metadata module

- [ ] 1.1 Add the metadata field limits shared by deterministic and AI
      validation to `src/scantpaper/const.py`, update `metadata.py` to import
      them, and verify no limit is duplicated and the existing metadata tests
      pass.
- [ ] 1.2 Create `src/scantpaper/ai_metadata.py` with an immutable connection
      record, environment parsing for `SCANTPAPER_LLM_BASE_URL`,
      `SCANTPAPER_LLM_MODEL`, and optional `SCANTPAPER_LLM_API_KEY`, base URL
      validation, and a `repr` that redacts the key; verify with tests for
      valid, missing, malformed, credential-bearing, and secret-sentinel
      inputs.
- [ ] 1.3 Add a GTK-free helper in `metadata.py` that returns stripped
      non-empty line text in reading order from one text layer, and build the
      bounded prompt excerpt in `ai_metadata.py` with first/last page
      priority, whole-line additions, the 24,000-character budget, and
      word-boundary truncation; verify with unit tests including empty layers,
      hOCR-derived JSON, text-only layers, and oversized input.
- [ ] 1.4 Implement Chat Completions request construction and the synchronous
      `request_ai_metadata` call using `http.client`: minimal JSON body with
      `stream: false`, no tools or functions; HTTPS unless loopback; no
      redirects or ambient proxy; Bearer header only when a key is set; socket
      timeout, total deadline, and 1 MiB response cap; verify with local
      loopback server tests that also assert redirects are not followed,
      credentials and bodies are absent from errors, and requests send no
      stored metadata.
- [ ] 1.5 Implement response-envelope decoding, optional single-code-fence
      stripping, strict validation of title, author, subject, keywords, and
      date, unknown-key ignoring, conversion to `MetadataSuggestions`, and
      the no-usable-suggestions outcome; verify with unit tests for valid,
      malformed, overlong, invalid-date, missing-field, null-field, and
      unknown-key responses.

## 2. Save and email dialog integration

- [ ] 2.1 Add the **Suggest with AI** button in the Document Metadata frame
      beside **Suggest from OCR**, constructing it only when environment
      parsing succeeds, and add a shared pending guard that disables both
      suggestion actions and ignores repeated or concurrent activations;
      verify with dialog tests for configured, unconfigured, and pending
      states in the save and email flows.
- [ ] 2.2 Wire activation through the current page range's page-text provider
      and the injectable async requester, run the network call on a daemon
      thread with delivery through `GLib.idle_add`, reject empty OCR before
      sending, and discard results with no messages on hide, destroy, or
      `notify::page-range` using request-id checks; verify with tests for
      range changes, missing OCR, stale callbacks, and restored button state.
- [ ] 2.3 Implement field and date-control snapshots taken on activation,
      per-field replacement only when unchanged on delivery, **Specify**
      activation for accepted dates, use of the existing non-history setter
      path, and safe failure or empty-result messages containing neither
      secrets nor response bodies nor URLs; verify with tests for edits made
      while pending, all-field and partial fills, overwrites of configured
      metadata, unchanged completion history, and status-only HTTP errors.
- [ ] 2.4 Confirm by tests that activating or completing AI suggestions
      performs no page, OCR, text-layer, image, SQLite document, or undo
      change while a later save still records saved metadata in completion
      suggestions; verify every dialog scenario in
      `specs/ai-metadata-suggestions/spec.md` passes and keep the changed
      modules covered.

## 3. Documentation and translation strings

- [ ] 3.1 Document the three environment variables, an OpenAI-compatible
      endpoint example, loopback plain-HTTP support, explicit activation,
      off-machine OCR transmission, and environment-variable visibility in
      `README.md`; verify the wording matches the validated settings and
      failure behavior.
- [ ] 3.2 Add an unreleased `4.3.0` bullet to `changelog.md` describing
      optional **Suggest with AI** metadata suggestions and their
      environment-only configuration; verify the entry matches the UI label.
- [ ] 3.3 Mark all new user-visible strings with the existing translation
      helper as complete messages, add no unreviewed catalog translations or
      configuration schema entries, and verify
      `PYTHONPATH=src python3 dev/check_po.py` reports no advisories or
      failures.

## 4. Verification

- [ ] 4.1 Run `ruff check .`, `ruff format --check .`, and `ty check .` and
      fix all findings without adding suppressions or rule exclusions.
- [ ] 4.2 Run `pytest -m "not slow"` and the slow/coverage verification, then
      run `python3 dev/check_test_coverage.py` to confirm no new uncovered
      statements and no worse partial-branch baselines.
- [ ] 4.3 Run `openspec validate --changes --strict --no-interactive` and
      confirm the change validates cleanly.

## Workflow follow-up

- Archive the change after maintainer review and once the final task is
  complete, in the commit that ticks the last task.

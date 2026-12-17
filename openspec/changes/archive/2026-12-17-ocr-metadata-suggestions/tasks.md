# Tasks

## 1. Dependency and pure extraction module

- [x] 1.1 Add `dateparser` to the runtime dependencies in `pyproject.toml` and
      document its Debian package (`python3-dateparser`) where dependencies are
      listed in README.md.
- [x] 1.2 Create `src/scantpaper/metadata.py` with the page text input type,
      suggestion result type, line-grouping helper around `Bboxtree`, and the
      `suggest_metadata()` entry point. Keep it free of GTK and window state.
- [x] 1.3 Implement first-page line extraction with running header/footer
      detection, font-size/position/centering scoring, adjacent-line merging,
      stored-title matching, and the text-only fallback; verify title scenarios
      from `specs/metadata-suggestions/spec.md`.
- [x] 1.4 Implement author matching against stored author suggestions
      (normalized token matching and bounded fuzzy matching with stored
      spelling) and the byline, copyright, name-line, and signature fallbacks;
      verify author scenarios.
- [x] 1.5 Implement subject extraction from explicit subject lines,
      document-type headings, and subtitle fallback, including deduplication
      against the chosen title and author; verify subject scenarios.
- [x] 1.6 Implement language-aware keyword tokenization, bundled stopword
      tables, term scoring over the bounded page sample, and comma-separated
      output; verify keyword scenarios.
- [x] 1.7 Implement the date extractor: OCR-language to ISO 639-1 mapping,
      labelled/excluded-label line handling, strict absolute parsing through a
      typed `dateparser` wrapper, plausible-year filtering, scoring, and
      deterministic tie-breaks; verify date scenarios including relative and
      implausible dates.
- [x] 1.8 Add unit tests for the pure module covering empty/missing text layers,
      metric-less text layers, the no-candidate case per field, completion
      history isolation, and every spec scenario; keep the module at full
      statement coverage.

## 2. Document access and dialog integration

- [x] 2.1 Add a worker request and document helper that resolve the current page
      range and return the selected pages' `text_layer` values without loading
      images or altering pages; add tests for `selected` and `all` ranges and
      error paths.
- [x] 2.2 Add the **Suggest from OCR** button to the Document Metadata frame in
      `src/scantpaper/dialog/save.py`, with translated label and tooltip, and
      wire its disabled-while-pending asynchronous callback.
- [x] 2.3 Add metadata setter path(s) that update widgets without adding
      values to completion suggestions, and use them for OCR fills; confirm the
      existing save path still adds values to suggestions.
- [x] 2.4 Wire the page-text provider and OCR language into the save dialog in
      `src/scantpaper/file_menu_mixins.py` and the email dialog in
      `src/scantpaper/tools_menu_mixins.py`, including dialog-identity checks
      when callbacks finish.
- [x] 2.5 Apply suggestions per field: overwrite existing fields with
      candidates, leave fields without candidates unchanged, activate
      **Specify** and show a detected date, show the no-OCR message when no
      page in range has text, and report page-range errors through existing
      error handling.
- [x] 2.6 Add dialog and mixin tests covering the button presence in save and
      email flows, page-range changes, overwriting config/imported metadata,
      date visibility, no-OCR behavior, errors, and that no document or undo
      changes occur.

## 3. Documentation and translations

- [x] 3.1 Document the **Suggest from OCR** button and its
      overwrite/leave-unchanged behavior in README.md, including the new
      dependency note if not already covered.
- [x] 3.2 Mark all new user-visible strings with the project's translation
      helper (`ngettext` where counted, never concatenated fragments) and verify
      source-string checks pass with `PYTHONPATH=src python3 dev/check_po.py`.

## 4. Verification

- [x] 4.1 Run `ruff check .`, `ruff format --check .`, and `ty check .` and fix
      all findings without suppressing checks.
- [x] 4.2 Run `pytest -m "not slow"` and the slow/coverage verification, and
      run `python3 dev/check_test_coverage.py` to confirm no new uncovered
      statements and no worse partial-branch baselines.
- [x] 4.3 Run `openspec validate --changes --strict --no-interactive` and
      confirm the change validates.

## Workflow follow-up

- Archive the change after maintainer review and once the final task is
  complete, in the commit that ticks the last task.

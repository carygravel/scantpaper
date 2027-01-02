# Collaboration Guide

This document provides essential context for anyone working on this project. Adhering to these guidelines will ensure consistency and maintain code quality.

## 1. Project Overview & Purpose

-   **Primary Goal:** To provide a graphical user interface (GUI) for producing PDFs or DjVus from scanned documents. The application allows for scanning, editing (cropping, rotating), and saving documents with OCR and metadata support.
-   **Business Domain:** Document Management and Scanning. This is a utility application for end-users.

## 2. Core Technologies & Stack

-   **Languages:** Python 3.
-   **Frameworks & Runtimes:**
    -   GUI: PyGObject with GTK4.
    -   Runtime: Python 3.
-   **Databases:** SQLite is used to store all session data, which was a major architectural change in the rewrite from Perl to Python.
-   **Key Libraries/Dependencies:**
    -   `ocrmypdf`: Core dependency for creating OCR'd PDFs.
    -   `img2pdf`: Used for PDF conversion.
    -   `python-sane`: For interfacing with SANE-compatible scanners.
    -   `PyGObject`: Python bindings for GTK4.
    -   `pycairo`: For 2D graphics.
    -   `tesserocr`: OCR.
-   **Package Manager(s):** `pip` is used for Python dependencies, managed via `pyproject.toml`. System-level dependencies are managed by the OS package manager (e.g., `apt`).

## 3. Architectural Patterns

-   **Overall Architecture:** Monolithic Desktop Application. It is a standalone GUI application, not a client-server or web application.
-   **Directory Structure Philosophy:**
    -   `/src/scantpaper`: Contains the primary Python source code for the
        application.
    -   `/src/scantpaper/dialog`: Contains UI dialog components.
    -   `/dev`: Contains development-related scripts (e.g., `generate_pot.py`
        for translations). This folder is not a Python package.
    -   `/src/scantpaper/tests`: Contains all unit and integration tests,
        managed by pytest.

## 4. Coding Conventions & Style Guide
@MEMORY.md
-   **Markdown line length:** Wrap long lines in Markdown files (`.md`, including
    README.md and the OpenSpec artifacts) at 80 characters. There must be a very
    good reason for having any line longer than 512 characters.

-   **Formatting:** The project uses `ruff` for automated code formatting and linting.
-   **Type checking:** The project uses `ty` (the type checker Zed uses for
    Python) for static type checking. Its rule blacklist lives in
    `[tool.ty.rules]` in `pyproject.toml`; keep `ty check .` clean in the same
    manner as `ruff`.
-   **Naming Conventions:**
    -   `classes`: `PascalCase` (e.g., `Application`, `ApplicationWindow`).
    -   `variables`, `functions`: `snake_case` (e.g., `register_icon`, `parse_arguments`).
    -   This follows standard PEP 8 conventions.
-   **Constants:** Define any constant that is used in more than one place
    (across modules, or across code and tests) in `src/scantpaper/const.py` and
    import it from there, rather than duplicating the literal. This keeps a
    single source of truth for shared values (e.g. `MM_PER_INCH`,
    `POINTS_PER_INCH`, `A4_WIDTH_MM`). File-local values that are used in only
    one place may stay as a local module constant.
-   **API Design:** Not applicable, as this is a desktop GUI application, not a web service.
-   **Error Handling:** Standard `try...except` blocks are used for error handling. The application also features a robust logging system configured via command-line arguments, which is crucial for diagnostics.

## 5. Key Files & Entrypoints

-   **Main Entrypoint(s):** `src/scantpaper/app.py` is the main entrypoint for
    the application. From a source checkout it is run as
    `PYTHONPATH=src python3 -m scantpaper.app`.
-   **Configuration:**
    -   User configuration is stored in `~/.config/scantpaperrc`.
    -   Project configuration for development tools includes: `pyproject.toml`.
-   **CI/CD Pipeline:** A `.github/workflows` directory exists for GitHub Actions.

## 6. Development & Testing Workflow

-   **Local Development Environment:** Set up a Python virtual environment and
    install dependencies using `pip install .`. From a source checkout the
    application is run with `PYTHONPATH=src python3 -m scantpaper.app`.
-   **Testing:** Tests are written using the `pytest` framework. Run `pytest`
    from the repository root; tests run directly against the source tree via
    `pythonpath = ["src"]`. Unmarked tests are fast unit tests that run
    without a display, GTK windows or main loops, live worker threads, SQLite
    sessions, external tools, or subprocesses. Tests needing any of those
    facilities carry the `integration` marker. The default `pytest` command
    runs both layers and enforces the coverage gate; the display-independent
    fast lane is `pytest -m "not integration"` (it skips coverage). Test waits
    use two shared GLib budgets from `scantpaper.const`:
    `IN_PROCESS_WAIT_MS` (10 seconds) for in-process callbacks, GTK, database
    and worker synchronization, and `REAL_TOOL_WAIT_MS` (60 seconds) for
    awaited external tools such as OCRmyPDF, Ghostscript, Tesseract, unpaper,
    djvulibre, qpdf, user-defined tools and post-save hooks. Tests of timeout
    behaviour pass an explicit short timeout instead of relying on either
    budget; pytest's `--timeout=300` remains the last-resort limit for a hung
    test. The
    save-PDF codec path has two layers: a fast layer covering the codec and
    compression decision logic and the conversion bodies, and a real-toolchain
    canary marked `slow` and also `integration`. Deselect the canary with
    `pytest -m "not slow"` and select it with `pytest -m slow`. The
    canary chooses its assertions from runtime probes (the OCRmyPDF version,
    whether a JBIG2 encoder is installed, and the Ghostscript version) rather
    than a hardcoded per-distribution table. Other end-to-end tests, such as
    user-defined tools and post-save hooks, still run external programs
    because that is what they verify. The coverage gate measures only the
    shipped `scantpaper` package and fails below 99%, so its result does not
    depend on which optional test tooling is installed. A
    canonical-environment run can turn every skip into a failure with
    `pytest --fail-on-skip` or `SCANTPAPER_FAIL_ON_SKIP=1`. The mode is
    opt-in, and it is enabled in the complete GitHub jobs and the Debian
    autopkgtest. Do not enable it where a supported-floor toolkit or a
    third-party tool is intentionally absent; exclude such a test with
    `--ignore` instead. Developer-tooling tests live under `dev/tests/` next
    to the scripts they exercise. After a complete run, audit both shipped and
    test code for unexecuted statements with
    `python3 dev/check_test_coverage.py`; it runs in the complete GitHub jobs,
    requires zero unexecuted statements in either scope, and ratchets partial
    branches separately at the recorded test-code and application baselines.
    When it reports a `[RATCHET]` advisory, include the suggested baseline
    change in the test-results summary.
-   **Mutation testing:** an advisory developer-only check, not part of the
    required gate. Run `python3 dev/run_mutations.py` from a Python 3.11+
    environment with the pinned `pytest-gremlins` from
    `dev/mutation-version`; see `CONTRIBUTING.md` for the environment, the
    target tiers and the `# gremlin: pardon[...]` rule. Survivors are
    findings and do not fail the run.
-   **Translations:** Translation strings are marked with `_()` in the source.
    The full maintainer workflow, including setup, catalog refresh, coverage,
    the approval ledger, translation memory and the machine gate, is in
    `po/README.md`.
    The workflow for handling translations is:
    1. Regenerate the translation template with
       `PYTHONPATH=src python3 dev/generate_pot.py`, which creates the `.pot`
       file. The template also covers the AppStream metainfo and the desktop
       entry.
       The installed copies of both are generated from the compiled catalogs
       by `dev/join_metadata.py`, which takes the `.mo` tree with `--mo` and
       writes the pair into the `--out-dir`. The join reads the approval-gated
       `.mo` tree, so unapproved and fuzzy translations stay absent.
    2. Missing strings in `po/scantpaper/*.po` may be translated locally, but
       every such
       addition MUST be marked `#, fuzzy` (needs review). Never add a
       translation that is not marked fuzzy. The point of the marker is to
       hold every new translation behind review until a translator confirms
       it, not to block a release: a fuzzy translation is never shown to the
       user, because it falls back to the English msgid (see the release
       gate below), so an unreviewed translation cannot reach users by
       accident.
    3. A `#, fuzzy` flag that another author or tool added MAY be cleared
       (removed) as part of a translation review, but only when the
       maintainer explicitly directs it. Do not clear a fuzzy flag on your
       own initiative, and do not alter the translated text as part of
       clearing unless specifically asked. This is the only sanctioned way
       to ship a previously-fuzzy string without a Rosetta pass; it stays
       gated on human review rather than an agent's judgement.
    4. Upload the seeded `.po` files (not just the `.pot`) to Rosetta
       (Launchpad) so translators can confirm and clear the fuzzy entries.
     5. Check for upstream changes before a release with
        `python3 dev/check_launchpad.py`. It compares the template and every
        language's last-changed time against the committed baseline
        `po/launchpad-state.json`, and the scheduled translations-check
        workflow files one labelled issue when anything moved. A change
        caused by the maintainer's own recorded upload is reported separately
        as "Expected upload import (no action)" and does not set `changed`, so
        a slow import queue cannot file a false issue. It also reports the
        reverse direction — whether the local template is stale relative to
        the last pot uploaded to Launchpad — by comparing the generated
        message set against the `uploaded_pot` fingerprint in the baseline,
        and the workflow files a separate issue when new strings are ready to
        upload. It never
        downloads a catalog (Launchpad requires a login to export one) and is
        advisory: only a state the check could not read — never a detected
        change — exits non-zero, so "no changes" is a truthful silence.
        After the download below, advance the baseline with
        `python3 dev/check_launchpad.py --update`. After a new template has
        been uploaded to Rosetta, record its message set with
        `python3 dev/check_launchpad.py --record-pot`, then wait for the
        import queue to settle and advance again with
        `python3 dev/check_launchpad.py --update --wait`, so the baseline
        records the post-upload state and the next check reports neither a
        stale pot nor our own import as upstream work.
    6. Download the translated `.po` files from Rosetta before a release.
    7. Ensure every `po/scantpaper/*.po` passes the deterministic catalog
       checks: run
       `PYTHONPATH=src python3 dev/check_po.py` (CI enforces the same via
       `test_po_files.py`), which runs `msgfmt --check` (format-specifier
       drift, escaping, plural-entry counts) and validates each catalog's
       `Plural-Forms` header against CLDR. Never disable a check to make a
       catalog pass.
    8. The machine gate may clear a fuzzy flag without a per-string human
       decision only by recording an approval in
       `po/approvals/`. The evidence ladder is: unchanged
       pre-2026 text -> `human-historical`; a mnemonic or placeholder-only
       rebase -> `in-project-rebase`; a dominant cross-project match plus
       the deterministic checks -> `tm-consensus`; full independent
       proposals, blind judging and back-translation -> `machine-strong`.
       A translation-memory match alone never approves, and a high-impact
       menu action, destructive verb or data-loss message needs human-origin
       evidence or `machine-strong`. Machine approvals are provisional and
       may be revoked by language, deployment or release; revocation takes
       effect at the next build.
    Source conventions: counted strings must use `ngettext`, never `_()`;
    new-language catalogs must declare a CLDR-correct `Plural-Forms`
    header.
    `dev/check_po.py` also reports source-side *advisories* for strings that
    are hard to translate, which is where translation-authoring guidance
    comes from. The conventions to follow so the warnings stay at zero:
    - Never build a translatable sentence out of parts. A string ending in a
      colon or an ellipsis with no value of its own is a concatenation
      fragment: it fixes English word order into the translation. Pass the
      value in the same string with a named field, e.g.
      `_("Error opening device: %(status)s") % {"status": status}`. The same
      applies to a translated sentence joined to a non-translated list.
    - Never hand-write a plural as `file(s)` or `file(es)`. Use `ngettext`;
      a parenthesised unit or abbreviation such as `(Mb)` is fine.
    - Do not let two msgids differ only by case, such as `_Ok` and `_OK`.
      Use `_OK` for a mnemonic on a button, matching the label's own
      capitalisation.
    - Match the case of the surrounding text for unit labels: a `ppi` next to
      a spin button is lower case, an `OK` in a dialog is upper.
    - Keep msgids short; over 200 characters is flagged as a translation
      effort risk.
    Release gate: only non-fuzzy translations ship. Release builds never pass
    `--use-fuzzy` to `msgfmt`, so a fuzzy translation is excluded from the
    release and the English msgid is shown instead; a fuzzy string is
    therefore never visible to the user. A release is not blocked by the
    presence of fuzzy entries.
-   **CI/CD Process:** The `.github/workflows/test.yml` file runs the test suite.

## 7. Contribution Guidelines
  - Follow TDD, DRY & YAGNI
  - Before finishing a task ensure:
    - Any changes visible to the user are documented in README.md 
    - *all* tests pass (`pytest`)
    - the code is formatted with `ruff`.
    - the numbers of uncovered and partially covered lines are the same or
      better. The only acceptable newly-uncovered lines are the type-only
      imports inside `if TYPE_CHECKING:` blocks, which by design never execute;
    - no ruff linting errors. Do not disable checks with
      `noqa=` or `per-file-ignores` without first obtaining explicit
      agreement from the maintainer. The only standing exceptions are
      `gi.repository` imports following `gi.require_version()` and the
      pre-existing test-suite suppressions listed in `pyproject.toml`.
    - no `ty` type-check diagnostics (`ty check .` reports none). As with
      ruff, do not add rules to the `[tool.ty.rules]` blacklist without
      explicit agreement from the maintainer.
    - no new explicit `typing.Any` occurrences: run
      `python3 dev/check_explicit_any.py` and keep
      `dev/explicit-any-baseline.json` unchanged or lower it. That baseline is
      the only sanctioned exception, recording the occurrences that predate
      the gate.
-   **Security:** Be mindful of security. Do not hardcode secrets or keys.
-   **Dependencies:** To add a new Python dependency, add it to `pyproject.toml`. Ensure it is available on common distributions or via `pip`.
-   **OpenSpec:** The `openspec` CLI manages change workflows. The version CI
    installs is recorded once, in `dev/openspec-version`; install that same
    release locally, never whatever npm calls latest, so local validation
    matches CI:
    `npm install -g "@fission-ai/openspec@$(cat dev/openspec-version)"`.
    The scheduled `openspec-check` workflow compares the pin with npm's latest
    release, runs the candidate through the same strict validation, and keeps
    one issue labelled `openspec-update` whose title says either "safe to
    upgrade" or "blocked"; it closes itself once the pin matches. Run the same
    check locally with `python3 dev/check_openspec.py` (`--json` for the
    machine report). Adopt a reported release by editing
    `dev/openspec-version`, reinstalling as above, running `openspec update`
    to regenerate the instruction files, and then running
    `python3 dev/check_generated_instructions.py` and every command below.
    The gate compares the CLI it runs with the pin and exits 2 without a
    verdict when they differ, so install the pin first. The scheduled check
    does not replay it against a candidate: a candidate cannot match a tree
    that is still pinned to the old release, so the drift check is an adoption
    step, verified after the refresh. The files `openspec update` writes live
    in `.agents/skills/` and are tracked, so a bump and the files it changes
    land in one reviewable commit; the gate fails a push that leaves them
    behind. Never edit those files by hand - changing them makes the gate fail
    until `openspec update` restores them.
    Validate with the exact CI command:
    `openspec validate --specs --strict --no-interactive`. `--strict`
    turns warnings (such as an over-long requirement) into failures, so
    without it a change can pass locally and fail CI.
    Archived changes are validated by a separate command,
    `openspec validate --archived --no-interactive`, because `--archived`
    does not combine with `--specs`. It requires every task in every
    archive to be ticked, so a task that is deliberately deferred is
    rewritten as a plain prose bullet naming the issue that tracks it, not
    left as an open checkbox.
    Active changes are validated by a third command,
    `openspec validate --changes --strict --no-interactive`, which applies the
    same strict rules before a delta is archived instead of after. A change
    whose tasks are all ticked must then be archived by the same push: the
    `python3 dev/check_change_archive.py` gate fails while a completed change
    is still under `openspec/changes/`. Archive the change in the commit that
    ticks its last task. A change held for review keeps its last task unticked
    until it is ready; do not add an exemption to the gate. Run all five
    before pushing.
-   **Lint tools:** The ruff and ty versions CI installs are recorded once, in
    `dev/lint-versions` (one `tool=version` line each). Install exactly those
    releases as uv tools, using the pin file as the source of truth, so local
    linting and type checking match CI:

    ```sh
    uv tool install "ruff==$(grep '^ruff=' dev/lint-versions | cut -d= -f2)"
    uv tool install "ty==$(grep '^ty=' dev/lint-versions | cut -d= -f2)"
    ```

    Never install whatever PyPI calls latest. `uv tool install` isolates the
    tool, not the project: `ty check .` resolves imports from the project's
    environment, so the project dependencies must already be installed. The
    scheduled `lint-check` workflow compares the pins with PyPI's latest
    releases, installs the candidates in a throwaway venv, validates them with
    `ruff check .`, `ruff format --check .` and `ty check .`, and keeps one
    issue labelled `lint-update` naming each tool's state; it closes itself
    once the pins match. Run the same check locally with
    `python3 dev/check_linters.py` (`--json` for the machine report). Adopt a
    reported release by editing `dev/lint-versions` and reinstalling as above;
    a blocked candidate means the code or `pyproject.toml` needs changes
    before the bump.
-   **imports:** The project uses package-absolute imports for first-party
    modules: import statements always carry a leading `scantpaper` prefix,
    e.g. `from scantpaper.const import VERSION`.

## 8. Spec-Driven Development (SDD)

Non-trivial changes **must** follow a spec-first workflow via OpenSpec before any
implementation begins.

-   **What counts as non-trivial** (any one of these qualifies):
    -   Adds or changes user-visible behaviour (UI, CLI options, output files).
    -   Changes architecture, data model, or inter-module contracts.
    -   Touches more than one module, or more than ~50 lines.
    -   Adds/removes a dependency.
    -   Fixes a bug whose root cause is not immediately obvious from the report.
-   **What is trivial** (may proceed directly): typo fixes, comment/log message
    updates, formatting, and small self-contained fixes with an obvious cause
    and a test.
-   **Workflow:** create a change proposal first (`openspec new change`, or the
    `openspec-propose` skill), get it approved, then implement against its
    tasks (`openspec-apply-change`) and archive the change
    (`openspec-archive-change`) in the commit that ticks its last task. Do not
    start coding with only a verbal description.
-   Exploration and thinking are encouraged at any time (e.g.
    `openspec-explore`), but insights must be captured into
    proposal/spec/design artifacts before they turn into code.

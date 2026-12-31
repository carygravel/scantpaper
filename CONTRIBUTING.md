# Contribution Guidelines for Scantpaper

This document provides guidelines for contributing to the scantpaper project.
By following these guidelines, you can help ensure that your contributions are
consistent with the project's standards and easily integrated into the codebase.

## Project Overview

Scantpaper is a graphical user interface (GUI) application for scanning,
processing, and managing documents. It allows users to create PDF or DjVu files
from scanned images, with features such as batch scanning, optical character
recognition (OCR), and image editing. The project is written in Python and uses
the GTK+ toolkit for its user interface.

## Architecture

*   **Overall Architecture:** Monolithic Desktop Application. It is a standalone
    GUI application, not a client-server or web application.
*   **Directory Structure:**
    *   `src/scantpaper/`: Contains the primary Python source code for the
        application.
    *   `src/scantpaper/dialog/`: Contains UI dialog components.
    *   `src/scantpaper/scanner/`: Contains SANE scanner interface code.
    *   `src/scantpaper/frontend/`: Contains the scanner frontend
        implementations (e.g. SANE).
    *   `src/scantpaper/tests/`: Contains all unit and integration tests,
        managed by pytest.
    *   `dev/`: Contains development-related scripts (e.g., `generate_pot.py`
        for translations). This folder is not a Python package.
*   **Main Entrypoint:** `src/scantpaper/app.py`, invoked as
    `PYTHONPATH=src python3 -m scantpaper.app` from a source checkout. When
    installed, the package provides a `gui_scripts` entrypoint via
    `pyproject.toml`.
*   **Imports:** first-party modules are imported with a `scantpaper.`
    absolute prefix (e.g. `from scantpaper.const import VERSION`).
*   **Key Dependencies:** `ocrmypdf`, `img2pdf`, `pikepdf`, `python-sane`,
    `PyGObject`, `pycairo`, `tesserocr`, `python-iso639`. All listed in
    `pyproject.toml`.

## Getting Started

Before you begin, make sure you have a local clone of the scantpaper repository
and have installed the necessary dependencies.

### Prerequisites

- Python 3
- The python dependencies listed in `pyproject.toml` and system-level
  dependencies given in the `README.md` file.

### Installation

1.  **Clone the repository:**

    ```bash
    git clone https://github.com/carygravel/scantpaper.git
    cd scantpaper
    ```

2.  **Install dependencies:**

    It is recommended to use a virtual environment to manage dependencies:

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -e '.[test]'
    ```
    You will also need to install the system-level dependencies mentioned in
    the `README.md` file.

## How to Contribute

When contributing to scantpaper, please follow these steps:

1.  **Discuss your changes:** Before you start working on a new feature or bug
fix, it's a good idea to discuss it with the project maintainers. You can do
this by creating an issue on the GitHub repository.

2.  **Create a new branch:** For each new feature or bug fix, create a new
branch in your local repository:

    ```bash
    git checkout -b my-new-feature
    ```

3.  **Make your changes:** Write your code, following the project's coding
style and conventions.

4.  **Write or update tests:** If you are adding a new feature, please include
tests that cover the new functionality. If you are fixing a bug, consider
adding a test that reproduces the bug and verifies that your fix resolves it.

5.  **Run the tests:** Before submitting your changes, make sure that all tests pass:

    ```bash
    pytest
    ```

6.  **Commit your changes:** Write a clear and concise commit message that
explains the purpose of your changes.

7.  **Push your changes:** Push your changes to your forked repository.

8.  **Create a pull request:** Open a pull request on the scantpaper GitHub
repository.

## Coding Style

Please run `ruff format` over new or changed code to automatically format it,
and `ruff check` to lint it. Both are configured in `pyproject.toml` and are
enforced in CI (`ruff format --check .` and `ruff check .`).

Please also run `ty check .` (the project's type checker) and keep it clean,
matching the ruff discipline. Its rule blacklist is configured in
`[tool.ty.rules]` in `pyproject.toml`. `ty check .` runs in CI alongside the
ruff checks, so new or changed code should not add `ty` diagnostics.

The ruff and ty versions CI installs are pinned in `dev/lint-versions` (one
`tool=version` line each). Install those exact releases as uv tools before
linting:

```sh
uv tool install "ruff==$(grep '^ruff=' dev/lint-versions | cut -d= -f2)"
uv tool install "ty==$(grep '^ty=' dev/lint-versions | cut -d= -f2)"
```

`uv tool install` keeps each linter in its own environment. `ty check .` still
resolves imports from the project's environment (for example the `.venv` that
`uv sync --extra test` creates), so the project dependencies must already be
installed. Watch for the scheduled `lint-update` issue, which reports when
PyPI has a newer release and whether this repository still passes the lint and
type gates with it. Run `python3 dev/check_linters.py` to check for and
validate updates yourself. Do not pin a different ruff or ty version in local
tooling than the one the pins record.

Scantpaper follows the PEP 8 style guide for Python code. Please ensure that
your code adheres to these guidelines. Ruff is used to check your code; the
configuration lives in `pyproject.toml`.

### Lint Suppression

**Ask before adding any suppression.** Do not add `noqa` comments on your own
initiative. If a linter warning cannot be resolved by correcting the code, stop
and discuss the case with a maintainer first, and only add the suppression after
it has been explicitly approved. Approvals may be given per-case or once for a
clearly-scoped class of cases.

Whenever a suppression is approved and added, it must carry an explanation that
states why the warning is being suppressed. Either:
- put the explanation inline after an em dash (`# noqa: RULE — reason`), or
- put a comment line immediately above the offending code explaining the reason.

Keep suppressions intentional, documented, and limited to cases where they are
truly necessary.

Do not add rules to the `ignore` list in `pyproject.toml` without prior
agreement from a maintainer. Each suppression should be discussed and justified
in the pull request that introduces it.

### Line Length

Wrap markdown documentation at 80 characters per line.

### Type Annotations

Do not use `typing.Any` (or bare `Any`) as a type annotation. `Any` disables
type checking entirely and hides real bugs, so prefer the most specific type
that is accurate. Where a value genuinely has several possible types, use a
`Union` (e.g. `int | None`, `list | tuple | None`) of the concrete types; for
a truly polymorphic payload use `object` rather than `Any`, so consumers are
forced to narrow it explicitly.

`python3 dev/check_explicit_any.py` enforces this: it counts explicit `Any` in
annotations and `cast` targets with `ast` and fails when any file exceeds
`dev/explicit-any-baseline.json`. That baseline is the only sanctioned
exception; it records the GTK interop, `cast` targets and polymorphic
dictionaries that predate the gate, and should only be lowered. Use `--update`
when retiring occurrences, never to admit new ones. `ANN401` is also
enforced, but only rejects a bare `Any` in a function signature, so it cannot
see the shapes the baseline covers.

The classifier rules `ANN001`-`ANN003` and `ANN201`/`ANN202` are enforced, so
every module is fully annotated. The codebase adopts the following conventions:

- Add `from __future__ import annotations` at the top of every module, so
  annotations are evaluated lazily and forward references need no quoting.
- Type-only imports (types referenced only in annotations) live in an
  `if TYPE_CHECKING:` block at the top of the module instead of being imported
  at runtime; import `TYPE_CHECKING` from `typing`. `ruff` (`TC003`) enforces
  this.
- GTK signal handlers are annotated with the concrete `gi.repository` types
  (e.g. `Gtk.Widget`, `Gdk.Rectangle`, `Gdk.Event`) where the parameter
  corresponds to an emitted widget or payload; fall back to `object` only when
  the value is genuinely duck-typed. Handlers return `-> None`.
- Because annotations are lazy, a `@GObject.Property` getter/setter must keep
  an explicit `type=` argument on the `@GObject.Property` decorator; it cannot
  rely on the (stringised) return annotation. Methods with
  `@GObject.Property` must annotate the getter with `-> <type>` and the
  setter with both the parameter and `-> None`.

## Commit messages

Please ensure that all commits have meaningful messages:

1. Start with at least one [git emoji](see https://gitmoji.dev)
2. Include at least one sentence describing the change

## Testing

Scantpaper uses `pytest` for testing. The tests are located in the
`src/scantpaper/tests/` directory. To run the tests, use the following command:

```bash
pytest
```

This will run all tests and generate a coverage report. Please ensure that your
changes do not increase the number of uncovered or partially-covered lines.
The only acceptable newly-uncovered lines are the type-only imports inside
`if TYPE_CHECKING:` blocks, which by design never execute.

### Mutation testing

Mutation testing is an advisory developer check, not part of the required
gate. It changes a line of shipped code in a small way and asks whether the
test suite notices. A mutant the suite does not notice is a *survivor* and
marks an assertion gap that coverage alone cannot see.

Use a dedicated environment with Python 3.11 or newer. The tool is neither a
shipping nor a `[test]` dependency, so install it from its pin:

```bash
python3 -m venv --system-site-packages /path/to/mutation-venv
source /path/to/mutation-venv/bin/activate
pip install -e '.[test]'
pip install "pytest-gremlins==$(cut -d= -f2 dev/mutation-version)"
```

`--system-site-packages` lets the environment use the distribution's GTK,
SANE and Tesseract bindings, which pip does not build.

Run the curated targets from the repository root:

```bash
python3 dev/run_mutations.py
```

The first run builds a coverage map for the whole test tree, then tests each
mutant in a fresh subprocess. To iterate on one module, pass `--target`
(repeatable) to override the manifest:

```bash
python3 dev/run_mutations.py --target src/scantpaper/savethread.py
```

The runner writes `mutation-report/summary.json` and
`mutation-report/summary.md`, copies the tool's raw report to
`mutation-report/gremlins.json`, writes the HTML report under
`mutation-report/html/`, and leaves the coverage gate's `.coverage` file
untouched. The summary keeps the tool's killed, survived, error, timeout
and pardoned verdicts separate; a verdict is never inferred from the
`selected_tests` field, which the tool omits for cached results.

Survivors are findings, not a failed run: the command exits 0 when the run
completed, and non-zero only when the manifest, pin, installed tool, baseline
suite, coverage pre-scan or report is unusable. When the mutation tool skips a
run because the baseline suite was not green, the runner names the skipped
baseline as the cause in its `[FAIL]` message.

The manifest records the initial target tiers:

- `savethread.py`, `bboxtree.py`, `unpaper.py`, `tesseract.py` and
  `config.py` are the initial targets.
- `canvas.py`, `imageview.py`, `layer.py` and `docthread.py` are the next
  tier.
- `page.py`, `document.py` and `helpers.py` are avoided initially because
  their fan-in makes survivors expensive to evaluate.

Add a target by adding its path to the `targets` list in
`dev/mutation-targets.toml`; the runner and the scheduled workflow both read
that file, so no workflow change is needed. Only modules under
`src/scantpaper` are accepted; test modules, `dev/` scripts and generated
files are rejected.

Leave a survivor visible unless it is genuinely equivalent or untestable.
Record a suppression inline, with a reason (`equivalent`, `untestable` or
`out_of_scope`) and a justification:

```python
condition = value > 0  # gremlin: pardon[equivalent] the branch is unreachable
```

Do not use `--gremlin-exclude` to hide a file or package. The summary reports
the pardon count, and every pardon is reviewable in the source diff.

Bump the pin by editing `dev/mutation-version`, reinstalling the pinned
release in the dedicated environment, and recording the new version in the
report. Scores from different tool versions, Python versions, OCRmyPDF
versions or Ghostscript versions are not comparable; the report records all
four so a comparison belongs to one environment. The scheduled
`mutation-check` workflow runs the same manifest weekly on
`ubuntu-26.04` with its system Python 3.14 and reports findings in one
rolling issue; it never gates a pull request.

## Documentation

If you are adding a new feature, please update the documentation to reflect the
changes. The documentation is located in the `README.md` file.

## Submitting a Pull Request

When you are ready to submit your changes, please create a pull request on the
scantpaper GitHub repository. In your pull request, please include the
following information:

-   A clear and concise title and description of your changes.
-   A reference to the issue that your pull request addresses (if applicable).
-   A summary of the changes you have made.
-   Any additional information that may be helpful for the reviewers.

Thank you for contributing to scantpaper!

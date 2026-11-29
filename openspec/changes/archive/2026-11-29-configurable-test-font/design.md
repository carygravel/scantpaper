# Design

## Context

See `proposal.md` for the motivation. The current font discovery chain is
duplicated in three places:

- `src/scantpaper/conftest.py` owns `_FONT_PATHS` and the fallback used by
  `_create_qbfox_image`.
- `src/scantpaper/tests/test_1111_save_pdf.py` owns a second `_FONT_PATHS`,
  `_try_font` and `_load_font` for the bilevel canary.
- `src/scantpaper/tests/test_conftest_helpers.py` owns a third
  `KNOWN_FONT_PATHS` list and uses it in mocks that require a real file.

`conftest.py`'s loader tolerates a missing hardcoded path; the helper
tests do not. `conftest.py` is the pytest plugin for
`src/scantpaper/tests/`, so it is the natural home for a single resolver
and a session fixture. It already owns `_FONT_PATHS` and
`_create_qbfox_image`, and the helper tests import from it; a new
`tests/fonts.py` module would split the font logic from the fixture that
uses it for no gain.

## Goals / Non-Goals

**Goals:**

- One resolver that all test font users share.
- A file-path override that is validated before any test runs.
- Unit tests that pass without any system font installed.

**Non-Goals:**

- Changing the font used by the application's Pango canvas rendering.
- Making the ImageMagick `-family "DejaVu Sans"` fixtures configurable;
  they name a family, not a hardcoded path.
- Adding a pytest command-line option. The environment variable is enough
  for nix's `preCheck` and for a local shell.

## Decisions

### D1: The override is a file path, not a directory

`SCANTPAPER_TEST_FONT` names a font file. Nix already has the exact path
(`${dejavu_fonts}/share/fonts/truetype/DejaVuSans.ttf`), so no filename
guessing is needed. A directory would force the resolver to choose among
regular, bold and symbol fonts.

Alternative: a directory variable that searches for known filenames. It
matches the issue's wording but adds ambiguity for no benefit.

### D2: Resolution stays a plain function; a fixture supplies it

The resolver is `resolve_test_font_path() -> str | None` in
`src/scantpaper/conftest.py`. It returns `None` when only Pillow's default
is available. A session-scoped `test_font_path` fixture wraps it for the
two image fixtures:

```python
@pytest.fixture(scope="session")
def test_font_path() -> str | None:
    return resolve_test_font_path()
```

The image functions take the path as an argument and use a plain
`load_font_from(path, size)` helper, which applies the Pillow-default
fallback. `_create_qbfox_image` and `_create_large_bilevel_image` get a
`font_path: str | None = None` parameter so their direct unit-test calls
keep working.

A fixture cannot replace the function: a session fixture cannot use
function-scoped `monkeypatch`, and the resolver tests need to change the
environment per test. A function alone would also work, but the fixture
avoids importing `conftest` from `test_1111_save_pdf.py` and makes the
font a visible test dependency.

Alternative: a fixture-only design. Rejected because the per-test override
and fallback-order tests would lose their injection point.

### D3: A set override is authoritative and validated early

`pytest_configure` already runs in `conftest.py` (it sets
`config.timeout`). It will also read `SCANTPAPER_TEST_FONT` and, when the
variable is set, validate the file with `ImageFont.truetype`. A failure
raises `pytest.UsageError` naming the variable and the path, so a typo
fails before any test runs even when no font-dependent test is selected.

`resolve_test_font_path()` repeats the validation when it reads the
variable, so direct calls from tests are safe even if `pytest_configure`
did not see the value. The check is cheap; a font loads at a probe size
in microseconds.

Alternative: lazy validation only. It would hide a bad override when the
font-dependent tests are deselected, which contradicts "authoritative".

### D4: The unset fallback order is unchanged

With no override, the resolver tries the existing `_FONT_PATHS`, then
`fc-match --format=%{file} sans:style=Regular`, then returns `None`.
`load_font_from(None, size)` uses `ImageFont.load_default(size=...)` and
falls back to the bitmap `load_default()` on older Pillow.

The known paths stay first: they avoid a subprocess on the common Debian
and Ubuntu layout and preserve the current font choice. `fc-match`
honours `FONTCONFIG_FILE` and `FONTCONFIG_PATH`, so a packager can use the
standard mechanism instead of the override. A missing `fc-match` binary
or a timeout is treated as "no result" rather than an error, so the suite
still reaches Pillow's default.

Alternative: put `fc-match` first. It is more standard but slower and
changes which font the tests use on systems with several sans fonts.

### D5: The error type is `pytest.UsageError`

A bad override is a configuration error, not a test failure.
`pytest.UsageError` gives a clean message and the usage exit status. The
resolver itself raises `ValueError` with the same message, so direct
callers do not depend on pytest.

## Risks / Trade-offs

- **A stale global override breaks every run of the `scantpaper` test
  suite**, because `src/scantpaper/conftest.py` is loaded for
  `src/scantpaper/tests`. `dev/tests` does not load it. Mitigation: the
  message names the variable and the path, and says how to unset it.
- **A probe load and a real load read the font twice.** This is
  negligible for a single session-scoped resolution.
- **`fc-match` may be absent or slow.** The resolver catches `OSError`,
  `FileNotFoundError` and `subprocess.TimeoutExpired` and falls through
  to Pillow's default.
- **A session fixture returning `str | None` is less expressive than a
  loader callable.** The image functions keep the fallback logic in
  `load_font_from`, so the fixture stays a simple value.
- **The override does not affect ImageMagick's `-family` fixtures.**
  That is deliberate; those tests only need a legible family, and nix
  already provides one.

## Migration Plan

Test-only change; no data or user migration. After a release, nixpkgs can
drop its two `substituteInPlace` patches and export
`SCANTPAPER_TEST_FONT` in `preCheck`. Rollback is a revert; the hardcoded
paths remain the unset fallback, so nothing user-visible changes.

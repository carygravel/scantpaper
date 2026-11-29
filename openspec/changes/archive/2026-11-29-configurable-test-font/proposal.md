# Proposal

## Why

The test suite hardcodes
`/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` in three places
(`src/scantpaper/conftest.py`, `src/scantpaper/tests/test_1111_save_pdf.py`
and `src/scantpaper/tests/test_conftest_helpers.py`). That path does not
exist in a nix build sandbox, and writing to `/usr/share/fonts` there is
awkward, so nixpkgs currently patches the test files (issue #112). The
duplication means every new test that needs a font repeats the path, and
the helper tests load it directly instead of falling back, so they fail
outright rather than using another available font.

A single, explicit override lets a packager or developer point the suite
at a font they already have. Making a set override authoritative means a
mistyped path fails with an actionable message instead of silently
producing a bitmap-font image that makes OCR tests unreliable.

## What Changes

- Add `SCANTPAPER_TEST_FONT`, a test-only variable naming a font file.
- When the variable is set, it is authoritative: an unreadable or
  unloadable file SHALL fail the run with an error naming the variable
  and the path. It SHALL NOT fall back silently. A set override is
  validated in `pytest_configure`, so a typo fails before any test runs
  even when no font-dependent test is selected.
- When the variable is unset, keep the current discovery order: the
  known system paths, then `fc-match`, then Pillow's default font.
- Keep resolution in a plain `resolve_test_font_path()` function in
  `src/scantpaper/conftest.py`, with `load_font_from(path, size)` as
  the loader. A session-scoped `test_font_path` fixture wraps the resolver
  for the image fixtures. `src/scantpaper/tests/test_1111_save_pdf.py`
  drops its duplicate path list and loader.
- Rewrite the helper tests so they call the resolver directly with
  `monkeypatch` instead of requiring a real DejaVu file at a
  distro-specific path.
- Document the variable in the README's "Complete test environment"
  section, next to the strict-mode switches.
- Let nixpkgs set the variable in `preCheck` instead of patching the
  test files.

Out of scope: the ImageMagick `-family "DejaVu Sans"` fixtures, which
name a family rather than a hardcoded path, and any application font
handling.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `test-environment`: adds requirements for configurable test-font
  resolution, the authoritative override and its loud failure, the unset
  fallback order, and documentation of the new variable.

## Impact

- Affected code: `src/scantpaper/conftest.py`,
  `src/scantpaper/tests/test_1111_save_pdf.py`,
  `src/scantpaper/tests/test_conftest_helpers.py`, and `README.md`.
- No application behaviour, command-line interface, output file or
  packaging contract changes. The work is test-only.
- No new dependency: `fc-match` is already used by the current fallback.
- Nix packaging can drop its `substituteInPlace` patches and set
  `SCANTPAPER_TEST_FONT` in `preCheck`.
- CI is unchanged; the canonical environment's DejaVu install remains
  the default when the variable is unset.

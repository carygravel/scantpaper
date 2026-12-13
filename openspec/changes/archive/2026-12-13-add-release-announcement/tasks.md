# Tasks

## 1. Select the release section

- [x] 1.1 Add `dev/tests/test_announce.py` with a fixture changelog holding
      three dated sections and bullets. Write failing tests for the default
      (newest) selection, `--version` selection of an older section, an
      unknown version, and a selected section with no following heading.
      Verify: `pytest dev/tests/test_announce.py -k section` fails for the
      expected reason (no such script).
- [x] 1.2 Add `dev/announce.py` with a module docstring and usage matching
      `dev/release.py`, a `--root`, `--version` and `--dry-run` argument
      parser, a dated-heading regex, and an `AnnounceError` whose messages are
      safe to print. Resolve the version and previous release before any
      launch attempt and exit non-zero on failure.
      Verify: the section tests from 1.1 pass.

## 2. Build the announcement body

- [x] 2.1 Add failing tests that a bullet spanning several changelog lines
      becomes one logical line, every bullet appears in order, and inline
      backticks and `**` emphasis survive verbatim.
- [x] 2.2 Parse the selected section's top-level bullets, joining
      continuations with a single space; make the 2.1 tests pass.
- [x] 2.3 Add failing tests for the exact subject, the `Changes compared to
      vPREVIOUS:` heading, the `Available on Github:` and `Or via the PPA:`
      sections, the release-tag URL, and the absence of a trailing newline.
- [x] 2.4 Implement the subject/body template with the three fixed
      recipients as a module constant; make the 2.3 tests pass.
- [x] 2.5 Add failing tests for wrapping at 72 columns with a two-space
      hanging indent, a hyphen break (`indexed-palette`), an unbreakable
      token longer than the width, and `--width 60`.
- [x] 2.6 Implement wrapping with `textwrap.fill`,
      `break_long_words=False`, and a validated `--width`; make the 2.5
      tests pass.

## 3. Open the draft

- [x] 3.1 Add failing tests for the pre-encoded `mailto:` URI: recipients in
      announcement order, a UTF-8 body, and a body containing a backslash,
      single quote, ampersand and non-ASCII text that decodes back unchanged.
- [x] 3.2 Implement the URI builder with `urllib.parse.quote` and wire
      `--dry-run` to print `To:`, `Subject:` and the body without launching
      anything; make the 3.1 tests pass.
- [x] 3.3 Add an executable `xdg-email` stub on `PATH` that captures its
      arguments to a file. Test that a normal run invokes
      `xdg-email --utf8 <mailto-uri>` and wait for the capture file with a
      short deadline. Verify the captured URI decodes to the expected
      message.
- [x] 3.4 Launch `xdg-email` with `subprocess.Popen`, `start_new_session=True`
      and `DEVNULL` output, without waiting. Test that a missing binary
      prints the complete message plus a diagnostic and exits non-zero.
- [x] 3.5 Run `pytest dev/tests/test_announce.py` and confirm every new line
      is executed.

## 4. Update the procedure and pass the gates

- [x] 4.1 Replace the bare recipient list at the end of
      `release_procedure.md` with an instruction to run
      `python3 dev/announce.py`, review the prefilled draft and send it, and
      document `--version` and `--dry-run` in the same step.
- [x] 4.2 Run `ruff format .`, `ruff check .` and `ty check .`; clear every
      diagnostic without suppressions.
- [x] 4.3 Run the full `pytest` suite and
      `python3 dev/check_test_coverage.py`, and confirm the coverage gate and
      the unexecuted-statement baselines do not regress.
- [x] 4.4 Run `openspec validate --changes --strict --no-interactive` and fix
      any validation error.
- [x] 4.5 Archive the change with the OpenSpec archive workflow in the same
      commit that ticks this list, then run
      `openspec validate --archived --no-interactive` and
      `python3 dev/check_change_archive.py`.

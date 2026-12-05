# Proposal

## Why

GitHub accepts `.zip`, `.gz` and `.tgz` archives as issue attachments, but
not `.xz`. scantpaper compresses the `--log` file to `.xz` on exit, so a
reporter cannot attach it directly and has to re-compress it first; the
workaround of wrapping the `.xz` in a `.zip` hides the real format and adds a
step to every bug report. Gzip is accepted by GitHub and by mail clients and
is a near drop-in replacement for the current code.

## What Changes

- Compress the log requested with `--log` to gzip (`<log-file>.gz`) instead of
  xz (`<log-file>.xz`) on normal exit.
- Update the `--log` documentation and the bug-reporting instructions in
  `README.md` to name the `.gz` artifact, and add a changelog entry.
- Fix the exit hook so it flushes and closes the logging handlers before
  reading the log. This guarantees the archive contains every record,
  including the last one, and releases the file before it is removed on
  platforms that refuse to delete an open file.
- On a compression failure, keep the plain log, remove any partially written
  archive, and report the failure on standard error so the only copy of the
  log is never lost.
- **BREAKING** for anyone scripting around the artifact name: the exit hook
  now produces `log.gz` where it used to produce `log.xz`.

Out of scope:

- A zip output or a selectable compression format. Gzip alone satisfies the
  attachment constraint.
- Rotating or capping the log size. A very large debug log can still exceed
  GitHub's 25 MB attachment limit, but that is a separate problem.
- Converting existing `.xz` files.

## Capabilities

### New Capabilities

- `log-file`: the lifecycle of the optional `--log` file, from writing
  records through compressing the file on exit, preserving it on failure, and
  guaranteeing that the archived copy is complete.

### Modified Capabilities

None.

## Impact

- `src/scantpaper/app.py`: replace `lzma` with `gzip` and rework the
  `atexit` handler.
- `src/scantpaper/tests/test_app.py`: update the exit-hook tests.
- `README.md`: the command-line option and the bug-reporting section.
- `changelog.md`: note the new artifact name and the exit-hook fix.
- No new dependencies: `gzip` is in the standard library.

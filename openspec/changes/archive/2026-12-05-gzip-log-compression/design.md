# Design

## Context

See `proposal.md` for the motivation. The current state that shapes the
approach:

- `src/scantpaper/app.py` imports `lzma`, and when `--log` is given it calls
  `logging.basicConfig(filename=..., filemode="w")` and registers a
  `compress_log` function with `atexit`.
- The `atexit` hook reads `<log>` and writes `<log>.xz` while the logging
  `FileHandler` created by `basicConfig` is still attached to the root
  logger.
- The `logging` module registers its own `atexit` shutdown when it is
  imported, which is before the hook is registered. `atexit` runs callbacks
  last-in-first-out, so `compress_log` runs before `logging.shutdown()`.
- GitHub accepts `.zip`, `.gz` and `.tgz` archives and plain `.log` files as
  issue attachments, but not `.xz`. Its non-image attachment limit is 25 MB.
- On an 18 MB realistic debug log, gzip produced 3.7 MB and xz 2.9 MB; xz is
  only about 22% smaller, so the format is not a meaningful size lever for
  normal logs.

## Goals / Non-Goals

**Goals:**

- Produce one gzip archive using only the standard library.
- Guarantee that the archive contains the complete log and that the plain
  file is removed after a successful run.
- Never destroy the only copy of the log when compression fails.
- Keep the hook correct on platforms that refuse to delete an open file.

**Non-Goals:**

- Zip output or a user-selectable compression format.
- Rotating or capping the log size.
- Converting existing `.xz` files.
- Changing the default log level when `--log` is given.

## Decisions

### Decision: gzip rather than zip or xz

gzip is a single-file stream with a one-line standard-library API, and both
GitHub and mail clients accept `.gz`. zip has the same DEFLATE ratio but adds
container and member-naming logic; its advantage, a future multi-file support
bundle, is not needed now. xz compresses better but is not attachable, which
is the problem being solved. The measured gzip overhead is small for normal
logs and well below the 25 MB limit.

### Decision: shut down logging before reading the log

The hook calls `logging.shutdown()` before opening the plain log. That flushes
and closes every handler, including the `FileHandler` created for `--log`, so
the last records reach the file and the file is not open when it is removed.
The call is idempotent: the handler the `logging` module registered earlier
finds nothing left to close when its own `atexit` callback runs.

The alternative, flushing without closing, would still read a complete file
on POSIX but would leave the log open across `unlink`, which fails on
platforms that forbid deleting an open file. Closing first also avoids
reading a file that a handler could still append to.

### Decision: report a compression failure on standard error

After `logging.shutdown()`, the file handler is closed. Logging the failure
through the normal logger would either reopen the file or fall through to
`logging`'s internal error reporting, which is inconsistent and hard to test.
The hook writes a short failure message to `sys.stderr` instead. The plain log
remains the source of truth, and the failure cannot lose data.

### Decision: remove a partial archive on failure

`gzip.open` can create the destination before a read or write error occurs.
On any failure the hook deletes `<log>.gz` if it was created, leaving exactly
the plain log rather than a corrupt archive that looks usable. The order is:
compress, remove the plain log, and only then consider the operation done. A
failed unlink after a successful compression leaves both files, which is safe;
the hook reports the failure.

### Decision: no option to choose the format

A `--log-compression` option would add command-line, documentation, test and
translation surface for a choice most users do not need. If a support bundle
with several files is introduced later, zip can be reconsidered in that
change.

## Risks / Trade-offs

- **The archive is larger than before.** gzip is roughly 20-25% larger than
  xz on realistic logs. A run whose debug log is already near 25 MB can
  exceed GitHub's attachment limit either way; capping or rotating the log is
  the real fix and is left as a follow-up.
- **Scripts that expect `log.xz` break.** This is a deliberate artifact-name
  change. The README and changelog name `log.gz`, and no in-tree script
  consumes the compressed name.
- **`logging.shutdown()` closes handlers added by libraries.** That is the
  intended end-of-process state, and the hook runs at `atexit` after the rest
  of the application has stopped.
- **A crash or kill skips the hook.** The plain log remains, as it does
  today, so the reporter can still attach it or compress it manually.

## Migration Plan

- Existing `.xz` files are not converted automatically; new runs produce
  `.gz`.
- The bug-reporting instructions switch to `log.gz`. No data migration or
  configuration change is needed.
- Rollback is reverting the code and documentation; no persisted state
  depends on the archive name.

## Open Questions

None.

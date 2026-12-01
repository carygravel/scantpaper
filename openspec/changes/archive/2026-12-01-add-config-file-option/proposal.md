# Proposal

## Why

The configuration file always lives at `$XDG_CONFIG_HOME/scantpaperrc`, or
`$HOME/.config/scantpaperrc` when `XDG_CONFIG_HOME` is unset. A user running a
packaged build and a source build therefore has one shared file, and an older
build can discard settings written by a newer one on exit. Testing a fresh
configuration has the same problem: the only workaround is to delete or rename
the real file first.

## What Changes

- Add a `--config-file PATH` command-line option that selects the file read at
  startup and written on exit.
- Expand a leading `~` and resolve a relative path against the current working
  directory, so the option behaves the same whatever the shell's directory.
- When the chosen file does not exist, create it empty at startup and continue
  with the defaults, matching what the default path already does. A missing
  parent directory is a command-line error rather than a crash or an implicitly
  created directory.
- Keep the failed-parse backup next to the chosen file (`PATH.old`).
- Skip the one-time `gscan2pdfrc` import for a custom path: the user named that
  exact file, so it is not a fresh default location.
- Leave the default behaviour unchanged when the option is absent.
- Document the option in `README.md` and `changelog.md`.

Out of scope:

- Running two instances with the same `org.scantpaper` application id at the
  same time. A second launch activates the first and its command line is not
  honoured; a custom config file is still enough for alternating launches.
- Making a shared config forward-compatible (preserving settings an older build
  does not know). That is a separate resilience change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `config-loading`: add a requirement that the configuration file location can
  be selected on the command line, with defined behaviour for a missing file,
  a missing parent directory, relative paths and the legacy import.

## Impact

- `src/scantpaper/app.py`: parse and validate `--config-file`.
- `src/scantpaper/app_window.py`: use the selected path in `_read_config()` and
  skip the `gscan2pdfrc` copy for a custom path.
- Tests: `src/scantpaper/tests/test_app.py` and
  `src/scantpaper/tests/test_app_window.py`.
- Documentation: `README.md` (command-line options and configuration) and
  `changelog.md`.
- No new dependencies, data-model changes or output-file changes.

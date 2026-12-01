# Tasks

## 1. Command-line option

- [x] 1.1 Add `--config-file PATH` to `_parse_arguments()` and verify that the
  default test asserts `args.config_file is None` and a new parser test keeps
  a supplied value.
- [x] 1.2 Expand a leading `~` and resolve a relative value against the
  current directory into `args.config_file` at parse time; verify with tests
  that set `HOME` for a `~/...` value and change directory for a relative
  value.
- [x] 1.3 Reject an existing directory and a missing parent directory with
  `parser.error`, naming the path; verify the tests assert a non-zero exit and
  the message on stderr, and that no directory or file is created.

## 2. Window selection and documentation

- [x] 2.1 Use `args.config_file` in `_read_config()` when it is set, otherwise
  keep the current `$XDG_CONFIG_HOME`/`$HOME` path; verify a window test
  asserts `config.read_config` receives the custom path and `_configfile`
  stores it, while the default-location test is unchanged.
- [x] 2.2 Skip the `gscan2pdfrc` copy when a custom path is selected; verify
  tests assert no copy for a custom path and the existing copy for the default
  path.
- [x] 2.3 Add regression tests that a missing custom file is created empty
  without a `.old` backup, and an unparseable custom file is backed up as
  `<path>.old` with the message naming that path; verify with `read_config()`
  tests using `tmp_path`.
- [x] 2.4 Document `--config-file` in the README command-line options and
  configuration sections, update the `--help` sample, and add a changelog
  entry; verify both files mention the option and the sample matches the
  parser output.

## 3. Integration verification

- [x] 3.1 Run `pytest -m "not slow"` and confirm the suite passes with no new
  uncovered or partially covered lines.
- [x] 3.2 Run `ruff format --check .`, `ruff check .` and `ty check .` and
  confirm all are clean.
- [x] 3.3 Run `openspec validate --changes --strict --no-interactive` and
  confirm the change validates.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, per AGENTS.md.
- Run `openspec validate --archived --no-interactive` after archiving.

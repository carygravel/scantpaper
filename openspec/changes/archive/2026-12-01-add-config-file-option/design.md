# Design

## Context

See `proposal.md` for motivation. The current mechanics that shape the
approach:

- `_parse_arguments()` in `src/scantpaper/app.py` builds an `argparse`
  namespace, which `Application` stores as `app.args`.
- `ApplicationWindow._read_config()` computes the path from
  `$XDG_CONFIG_HOME` or `$HOME/.config`, performs the one-time `gscan2pdfrc`
  import, and stores the result in `self._configfile`.
- `config.read_config()` already creates a missing file and already backs up a
  failed parse as `f"{filename}.old"`, so both behave correctly for any chosen
  path without changes in `config.py`.
- `write_config()` receives `self._configfile` on quit. The window already
  reaches the parsed arguments through `get_application().args`; the scan
  dialog uses the same route for `--device`.

## Goals / Non-Goals

**Goals:**

- Select the config file before any window or GTK work depends on it.
- Fail early and clearly for an unusable path, instead of raising from inside
  `read_config()` or creating directories as a side effect.
- Keep the default path, legacy import and existing config-rescue behaviour
  exactly as they are when the option is absent.
- Keep the path stable for the whole session, even though the application
  changes the working directory while working with session files.

**Non-Goals:**

- Concurrent instances of the same `org.scantpaper` application id.
- Forward compatibility of a shared config file.
- A read-only or ephemeral config mode; a custom path already covers the
  fresh-config test.

## Decisions

### Decision: Validate and absolutise in `_parse_arguments()`

`--config-file` is added to the existing parser. Immediately after
`parse_args()`, the value is expanded and resolved:

1. `pathlib.Path(value).expanduser()`
2. if relative, joined to `pathlib.Path.cwd()`
3. resolved to an absolute path

Validation happens there too: if the path is an existing directory, or its
parent directory does not exist, call `parser.error(...)`, which prints a
message naming the path and exits with status 2 before `Application` is
constructed.

*Why parse time*: the failure is a command-line error, not a runtime
condition. It also guarantees the window never starts with an unusable file,
and it is straightforward to test without GTK. Doing it in `_read_config()`
would postpone the error until after application startup and make the error
path depend on window construction.

*Alternatives considered*: resolving in `_read_config()` keeps the parser
purely syntactic, but then the error needs its own dialog or exception path;
creating missing parent directories silently hides typos.

The resolved absolute string is stored in `args.config_file`. Resolving at
startup means a later `chdir` (the application changes directory while
handling sessions) cannot change which file is used.

### Decision: Read the option through the existing `Application.args` route

`_read_config()` uses the selected path when `args.config_file` is present,
and otherwise executes the current default-path and `gscan2pdfrc` branch
unchanged. `argparse` leaves the attribute as `None` when the option is
absent, so the branch is a simple `is not None` test.

The lookup is defensive: `getattr(get_application().args, "config_file",
None)`. Tests build windows with a bare `Gtk.Application` whose `args` may not
carry the attribute; the default path must still work there.

*Alternative considered*: passing the path as a constructor argument to
`ApplicationWindow`. That duplicates plumbing for one value and diverges from
how every other CLI option is consumed.

### Decision: Reuse the existing missing-file and backup behaviour

`read_config()` already opens a missing file for writing and already names the
backup `<filename>.old`, so `config.py` needs no change. The only window-side
change is to skip the `gscan2pdfrc` copy when a custom path was given; the
import belongs to the default location, not to an explicit file choice.

*Alternative considered*: importing `gscan2pdfrc` into any selected path. That
would silently populate a file the user meant to be fresh, and could overwrite
their intent to test a clean configuration.

### Decision: Name the option `--config-file`

The suffix makes the file-versus-directory meaning unambiguous. `--config`
was rejected as ambiguous; `--config-dir` was rejected because it cannot select
two differently named files in one directory and adds a path-joining rule for
no gain. An environment variable was deferred until a caller that cannot pass
arguments needs one.

## Risks / Trade-offs

- A typo in the path's parent produces a startup error rather than a silently
  fresh configuration. That is deliberate, but users must read the message.
  Mitigation: the message names the full path, and the option is documented.
- A mistyped file name in an existing directory creates an empty file and
  starts from defaults. Mitigation: the path is explicit on the command line
  and `read_config()` already logs `Reading config from ...` at INFO; a fresh
  file is also the documented fresh-config workflow.
- A custom config file does not make two concurrently running builds
  independent: the shared application id means the second launch activates the
  first and its command line is not applied. Mitigation: documented as a
  limitation; alternating launches are fully isolated.
- Resolving symlinks may surprise a user who expected the link path to appear
  in messages. Mitigation: the resolved path is the one actually read and
  written, and it is logged at startup.

## Migration Plan

The option is additive; no stored data or default path changes. Rollback is a
plain code revert. Any custom config file created while the option was in use
stays on disk and is simply ignored afterwards.

# Design

## Context

See `proposal.md` for the motivation. The current state that shapes the
approach:

- `changelog.md` lists releases newest first as `## X.Y.Z (YYYY-MM-DD)`, each
  followed by one or more `* ` bullets hard-wrapped with a two-space
  continuation indent. Bullets never contain blank lines; a blank line ends
  the section.
- The archived announcements use a fixed shape: a subject of `scantpaper
  vX.Y.Z released`, `Changes compared to vPREVIOUS:` with the bullets, then
  `Available on Github:` and the release tag URL, then `Or via the PPA:` and
  the PPA URL. The bullets are wrapped for plain-text mail; hyphen breaks stay
  on so a compound such as `indexed-palette` may split after the hyphen.
- The maintainer's Thunderbird identities use plain-text compose
  (`mail.identity.id*.compose_html = false`), so a plain-text body is
  preserved. Thunderbird's default wrap width is 72, so the body is
  pre-wrapped just inside it rather than left for the client to reflow.
- `xdg-email` is present and selects Thunderbird through the
  `x-scheme-handler/mailto` handler. Its Thunderbird path
  (`/usr/bin/xdg-email:625-671`) builds one `-compose` argument, and its
  `url_encode` (`:870-908`) percent-encodes newlines, commas and non-ASCII
  bytes.
- `xdg-email --body` runs the body through `url_encode`, whose first step is
  `echo "$1"` under `/bin/sh`; that interprets a backslash escape, so
  `C:\temp` would become a tab. A pre-encoded `mailto:` URI bypasses
  `url_encode` and preserves the body exactly; this was verified end to end.
- Archived mail ends directly after the PPA URL, with no trailing blank line.
- `dev/release.py` is the nearest precedent for CLI shape, `--root` and
  `--dry-run`; its tests call the script as a subprocess against a fixture
  tree.

## Goals / Non-Goals

**Goals:**

- Produce the established announcement from the changelog in one command.
- Remove the manual reflow step and keep the body independent of the mail
  client's wrap setting.
- Make the draft safe to review: no recipient is contacted until Send.
- Keep the tool testable without a desktop session or a real mail client.

**Non-Goals:**

- Sending the message, adding an OpenPGP signature, or choosing an identity.
  Thunderbird applies the identity's existing signature when the draft is
  sent.
- Adding, removing or reordering recipients, or maintaining a mailing-list
  configuration file.
- Rewriting the changelog, generating release notes for GitHub, or handling
  an announcement that has no previous release section.
- Supporting a non-Thunderbird client specially. Any handler for
  `x-scheme-handler/mailto` receives the same standard `mailto:` URI.

## Decisions

### D1. Select sections by dated heading

Parse headings with `^##[ \t]+(\S+)[ \t]+\((\d{4}-\d{2}-\d{2})\)[ \t]*$`, in
file order. The default is the first match; `--version` selects a match by its
version string. The previous release is the next match in the same list, so
newest-first order in the changelog is the only ordering assumption.

Rationale: it reuses the changelog's own release boundary and cannot pick up
an `(unreleased)` heading, which has no date. A missing version or a missing
following heading is a `ReleaseError`-style diagnostic, checked before any
process is launched.

### D2. Join bullets, then rewrap at 72 columns

Within the selected section, a line beginning `* ` starts a bullet; following
non-blank lines are continuations. Strip each line and join a bullet's parts
with one space. Feed every logical bullet to:

```python
textwrap.fill(
    bullet,
    width=width,
    initial_indent="* ",
    subsequent_indent="  ",
    break_long_words=False,
)
```

`break_on_hyphens` stays at its default (true), and `break_long_words=False`
leaves a long unbreakable token intact. `--width` changes only `width`.

Rationale: 72 columns leaves the pre-wrapped body inside Thunderbird's
default wrap width, so a line is never reflowed on send, and the two-space
hanging indent matches the changelog's own continuation style. Letting
Thunderbird wrap instead would work on this desktop but would couple the
result to `mailnews.wraplength`, and a client with a different setting would
send different line breaks.

### D3. Fixed template, one constant recipient list

Build the subject and body in one pure function:

```
scantpaper v{version} released

Changes compared to v{previous}:

* ...
...

Available on Github:

https://github.com/carygravel/scantpaper/releases/tag/v{version}

Or via the PPA:

https://launchpad.net/~jeffreyratcliffe/+archive/ubuntu/ppa
```

The body has no trailing newline. The three recipients are a module constant
in announcement order: announce, help, then sane-devel.

Rationale: the format is stable across releases and the footer is not derived
from the changelog. A constant makes the recipient set reviewable and lets
tests assert it without parsing help output.

### D4. Hand xdg-email a pre-encoded mailto: URI

Build the URI with `urllib.parse.quote`:

```python
"mailto:?to=" + quote(",".join(RECIPIENTS), safe=",")
+ "&subject=" + quote(subject, safe="")
+ "&body=" + quote(body, safe="")
```

and invoke `xdg-email --utf8 <uri>` as a single positional argument, with no
`--to`, `--subject` or `--body` options. `quote` uses UTF-8 by default, so
non-ASCII text becomes `%XX` bytes, matching what `xdg-email` expects.

Rationale: `--body` passes the text through `echo` before encoding, so a
literal backslash can be consumed as an escape. Encoding it ourselves keeps
every character, including a future changelog entry with `C:\path` or `\d+`,
and still lets `xdg-email` produce the Thunderbird `-compose` argument. The
tool must not pre-encode the body and then also pass `--body`, or it would be
double-encoded.

`xdg-email` appends `,` to the `to=` value when it builds the Thunderbird
argument. Thunderbird ignores the empty address; the trailing comma is
accepted rather than worked around, because rewriting it would mean bypassing
the desktop handler.

### D5. Launch without waiting, with a printed fallback

Use `subprocess.Popen([...], stdout=DEVNULL, stderr=DEVNULL,
start_new_session=True)`, then exit 0. Do not wait for `xdg-email`: on this
desktop it can block while Thunderbird starts if no instance is running.

Check `shutil.which("xdg-email")` first, and also catch `OSError` from
`Popen`. In that case print the recipients, subject and body, report that the
composer could not be opened, and exit 1 so the draft is recoverable. A
non-zero exit from `xdg-email` cannot be observed without waiting, and is out
of scope; the printed fallback covers the local cases the tool can detect.

`--dry-run` prints the same recipients, subject and body and returns before
any launch attempt. Both paths print with an explicit `To:`, `Subject:` and
blank-line body layout so the output can be copied if needed.

### D6. Test through the CLI with a stub xdg-email

Follow `dev/tests/test_release.py`: write a minimal `changelog.md` into
`tmp_path`, run `python3 dev/announce.py --root <dir>` as a subprocess, and
assert on stdout and the exit code. For delivery tests, create an executable
`xdg-email` stub earlier on `PATH` that writes its arguments to a capture file
and exits 0; poll for the file with a short deadline, because the tool does
not wait for the child. Parse the captured URI with `urllib.parse` and assert
the decoded recipients, subject and body. Cover:

- default and `--version` section selection, and both error paths;
- continuation joining and preserved inline Markdown;
- the fixed subject, footer and URL;
- 72-column wrapping, hyphen breaking, an unbreakable token and `--width`;
- dry-run output with no stub invocation;
- missing `xdg-email`, asserting the printed body and exit code;
- a backslash, quote, ampersand and non-ASCII body round-tripping through the
  captured URI.

## Risks / Trade-offs

- A changelog bullet with a nested list or a blank-line paragraph would be
  flattened or truncated. The changelog has neither today, and the design
  fails closed only for missing sections, so a future structural change needs
  a parser update and a test. Keeping the parser strict about `* ` at column
  zero means an unexpected nested bullet would be joined into its parent
  rather than silently dropped.
- The archived format is a convention, not a contract; a future intentional
  change to the announcement style updates the template and its test in one
  place.
- Pre-encoding means the tool depends on `xdg-email` accepting a `mailto:`
  URI. That is its documented input (`xdg-email(1)`), and it was verified
  against xdg-utils 1.2.1 on this desktop.
- Launching asynchronously means the tool cannot report a handler failure
  after spawn. The fallback covers a missing binary and a spawn error; a
  broken desktop handler is outside what a one-shot CLI can detect.

"""Compose the release announcement and open it in the desktop composer.

The tool reads the newest dated section from ``changelog.md`` (or the one
named by ``--version``), joins its hard-wrapped bullets into logical lines,
rewraps them for plain-text mail, and hands the result to ``xdg-email``. The
desktop mail composer opens with the recipients, subject and body prefilled,
so the announcement only needs review and Send.

It does not send anything, and it does not tag or publish the release (see
``release_procedure.md``).

Usage:
    python3 dev/announce.py [--version X.Y.Z] [--width COLUMNS] [--dry-run]
        [--root DIR]
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import textwrap
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]

CHANGELOG = "changelog.md"

RECIPIENTS = (
    "gscan2pdf-announce@lists.sourceforge.net",
    "gscan2pdf-help@lists.sourceforge.net",
    "sane-devel@lists.alioth.debian.org",
)

GITHUB_RELEASES = "https://github.com/carygravel/scantpaper/releases/tag"
PPA_URL = "https://launchpad.net/~jeffreyratcliffe/+archive/ubuntu/ppa"

DEFAULT_WIDTH = 72
MIN_WIDTH = 20

_HEADING_RE = re.compile(r"(?m)^##[ \t]+(\S+)[ \t]+\((\d{4}-\d{2}-\d{2})\)[ \t]*$")


class AnnounceError(Exception):
    """An announcement error whose message is safe to show the user."""


def resolve_release(
    changelog: str,
    override: str | None = None,
) -> tuple[str, str, str]:
    """Return the selected version, previous version and section text."""
    headings = list(_HEADING_RE.finditer(changelog))
    if not headings:
        message = f"{CHANGELOG}: no dated release heading found"
        raise AnnounceError(message)
    versions = [match.group(1) for match in headings]
    if override is None:
        index = 0
    else:
        try:
            index = versions.index(override)
        except ValueError:
            message = f"{CHANGELOG}: no dated section for version {override}"
            raise AnnounceError(message) from None
    if index + 1 >= len(headings):
        message = (
            f"{CHANGELOG}: cannot determine the release previous to {versions[index]}"
        )
        raise AnnounceError(message)
    start = headings[index].end()
    end = headings[index + 1].start()
    version = cast("str", versions[index])
    previous = cast("str", versions[index + 1])
    return version, previous, changelog[start:end]


def extract_bullets(section: str) -> list[str]:
    """Join the section's hard-wrapped top-level bullets into logical lines."""
    bullets: list[str] = []
    current: list[str] | None = None
    for line in section.splitlines():
        stripped = line.strip()
        if line.startswith("* "):
            if current is not None:
                bullets.append(" ".join(current))
            current = [line[2:].strip()]
        elif not stripped:
            if current is not None:
                bullets.append(" ".join(current))
                current = None
        elif current is not None:
            current.append(stripped)
    if current is not None:
        bullets.append(" ".join(current))
    if not bullets:
        message = f"{CHANGELOG}: the selected section has no bullets"
        raise AnnounceError(message)
    return bullets


def wrap_bullets(bullets: Sequence[str], width: int = DEFAULT_WIDTH) -> str:
    """Wrap logical bullets for plain-text mail with a hanging indent."""
    if width < MIN_WIDTH:
        message = f"--width must be at least {MIN_WIDTH}, got {width}"
        raise AnnounceError(message)
    return "\n".join(
        textwrap.fill(
            bullet,
            width=width,
            initial_indent="* ",
            subsequent_indent="  ",
            break_long_words=False,
        )
        for bullet in bullets
    )


def compose(
    version: str,
    previous: str,
    bullets: Sequence[str],
    width: int = DEFAULT_WIDTH,
) -> tuple[str, str]:
    """Return the announcement subject and plain-text body."""
    subject = f"scantpaper v{version} released"
    body = (
        f"Changes compared to v{previous}:\n\n"
        f"{wrap_bullets(bullets, width)}\n\n"
        f"Available on Github:\n\n{GITHUB_RELEASES}/v{version}\n\n"
        f"Or via the PPA:\n\n{PPA_URL}"
    )
    return subject, body


def build_mailto(
    subject: str,
    body: str,
    recipients: Sequence[str] = RECIPIENTS,
) -> str:
    """Return a mailto: URI that preserves the recipients, subject and body."""
    return (
        "mailto:?to="
        + urllib.parse.quote(",".join(recipients), safe=",")
        + "&subject="
        + urllib.parse.quote(subject, safe="")
        + "&body="
        + urllib.parse.quote(body, safe="")
    )


def format_message(
    subject: str,
    body: str,
    recipients: Sequence[str] = RECIPIENTS,
) -> str:
    """Return the draft as printable text with a header and one final newline."""
    return f"To: {', '.join(recipients)}\nSubject: {subject}\n\n{body}\n"


def main() -> int:
    """Run the announcement entry point."""
    parser = argparse.ArgumentParser(
        description="Compose the release announcement for the mail composer"
    )
    parser.add_argument(
        "--version",
        help="Release version from the changelog (default: the newest section)",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=DEFAULT_WIDTH,
        help=f"Wrap bullets at this column (default: {DEFAULT_WIDTH})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the message without opening the composer",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root containing the changelog (default: repo root)",
    )
    args = parser.parse_args()

    try:
        changelog = _read(args.root / CHANGELOG)
        version, previous, section = resolve_release(changelog, args.version)
        bullets = extract_bullets(section)
        subject, body = compose(version, previous, bullets, args.width)
    except AnnounceError as error:
        print(f"[FAIL] {error}")
        return 1

    message = format_message(subject, body)
    if args.dry_run:
        sys.stdout.write(message)
        return 0

    executable = shutil.which("xdg-email")
    if executable is None:
        return _report_launch_failure(
            message,
            "xdg-email was not found; the draft is below",
        )
    try:
        subprocess.Popen(
            [executable, "--utf8", build_mailto(subject, body)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as error:
        return _report_launch_failure(
            message,
            f"cannot run xdg-email: {error}; the draft is below",
        )
    print(f"Opened the announcement for {version} in the desktop mail composer.")
    return 0


def _read(path: Path) -> str:
    """Read ``path`` as UTF-8, converting OS errors into an AnnounceError."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        message = f"cannot read {path}: {error}"
        raise AnnounceError(message) from error


def _report_launch_failure(message: str, reason: str) -> int:
    """Print the diagnostic and the complete draft, and return a failure code."""
    print(f"[FAIL] {reason}", file=sys.stderr)
    sys.stdout.write(message)
    return 1


if __name__ == "__main__":
    sys.exit(main())

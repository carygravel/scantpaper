"""Tests for the release-announcement script dev/announce.py."""

from __future__ import annotations

import functools
import importlib.util
import os
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ANNOUNCE = REPO_ROOT / "dev" / "announce.py"

CHANGELOG = """## 4.1.1 (2026-12-13)

* Newest change that spans
  two source lines.

## 4.1.0 (2026-12-05)

* Older change with `code` and **bold**.

## 4.0.5 (2026-11-20)

* Oldest change.
"""

SIMPLE_CHANGELOG = """## 4.1.1 (2026-12-13)

* First change.
* Second change.

## 4.1.0 (2026-12-05)

* Older change.
"""

SPECIAL_CHANGELOG = """## 4.1.1 (2026-12-13)

* A path C:\\temp and a regex \\d+ with a quote ' and & and \u00fc.

## 4.1.0 (2026-12-05)

* Older change.
"""

RECIPIENTS = (
    "gscan2pdf-announce@lists.sourceforge.net",
    "gscan2pdf-help@lists.sourceforge.net",
    "sane-devel@lists.alioth.debian.org",
)

PPA = "https://launchpad.net/~jeffreyratcliffe/+archive/ubuntu/ppa"

STUB = """#!/bin/sh
printf '%s\\n' "$@" > "$ANNOUNCE_CAPTURE"
"""


@functools.lru_cache(maxsize=1)
def _module() -> ModuleType:
    """Load dev/announce.py as a module for unit-level checks."""
    spec = importlib.util.spec_from_file_location("scantpaper_announce", ANNOUNCE)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(tmp_path: Path, changelog: str = CHANGELOG) -> Path:
    """Write a changelog fixture and return its root."""
    (tmp_path / "changelog.md").write_text(changelog, encoding="utf-8")
    return tmp_path


def _run(
    root: Path,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run dev/announce.py against ``root`` and capture its output."""
    return subprocess.run(
        [sys.executable, str(ANNOUNCE), "--root", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def _message_parts(output: str) -> tuple[str, str]:
    """Split printed message output into its subject and body."""
    header, body = output.split("\n\n", 1)
    subject = next(
        line.removeprefix("Subject: ")
        for line in header.splitlines()
        if line.startswith("Subject: ")
    )
    return subject, body.removesuffix("\n")


def _stub(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Install a capturing xdg-email stub and return its capture path."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "xdg-email"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    capture = tmp_path / "capture.txt"
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["ANNOUNCE_CAPTURE"] = str(capture)
    return capture, env


def _wait_for_capture(capture: Path, timeout: float = 5.0) -> list[str]:
    """Wait until the stub has written its two arguments."""
    deadline = time.monotonic() + timeout
    lines: list[str] = []
    while time.monotonic() < deadline and len(lines) < 2:
        time.sleep(0.02)
        if capture.exists():
            lines = capture.read_text(encoding="utf-8").splitlines()
    return lines


def test_wait_for_capture_times_out_without_a_capture(tmp_path: Path) -> None:
    """Return no arguments when the stub never writes its capture file."""
    assert _wait_for_capture(tmp_path / "missing", timeout=0.05) == []


@pytest.mark.integration
def test_newest_section_is_default(tmp_path: Path) -> None:
    """Use the newest dated section when no version is given."""
    result = _run(_write(tmp_path), "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Subject: scantpaper v4.1.1 released" in result.stdout
    assert "Changes compared to v4.1.0:" in result.stdout


@pytest.mark.integration
def test_version_selects_older_section(tmp_path: Path) -> None:
    """Select an older section and its following section as the previous."""
    result = _run(_write(tmp_path), "--version", "4.1.0", "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Subject: scantpaper v4.1.0 released" in result.stdout
    assert "Changes compared to v4.0.5:" in result.stdout


@pytest.mark.integration
def test_unknown_version_fails(tmp_path: Path) -> None:
    """Reject a version that names no dated section."""
    result = _run(_write(tmp_path), "--version", "4.2.0", "--dry-run")
    assert result.returncode == 1
    assert "4.2.0" in result.stdout
    assert "Subject:" not in result.stdout


@pytest.mark.integration
def test_no_previous_release_fails(tmp_path: Path) -> None:
    """Reject a section that has no following release."""
    root = _write(tmp_path, "## 4.1.1 (2026-12-13)\n\n* Only change.\n")
    result = _run(root, "--dry-run")
    assert result.returncode == 1
    assert "previous" in result.stdout
    assert "Subject:" not in result.stdout


@pytest.mark.integration
def test_no_dated_heading_fails(tmp_path: Path) -> None:
    """Reject a changelog with no dated release heading."""
    root = _write(tmp_path, "## 4.1.1 (unreleased)\n\n* Only change.\n")
    result = _run(root, "--dry-run")
    assert result.returncode == 1
    assert "dated" in result.stdout


@pytest.mark.integration
def test_unreadable_changelog_fails(tmp_path: Path) -> None:
    """Report a missing changelog instead of raising."""
    result = _run(tmp_path, "--dry-run")
    assert result.returncode == 1
    assert "cannot read" in result.stdout


@pytest.mark.integration
def test_section_without_bullets_fails(tmp_path: Path) -> None:
    """Reject a selected section that has no bullets."""
    root = _write(
        tmp_path,
        "## 4.1.1 (2026-12-13)\n\nNo bullets here.\n\n"
        "## 4.1.0 (2026-12-05)\n\n* Older change.\n",
    )
    result = _run(root, "--dry-run")
    assert result.returncode == 1
    assert "bullet" in result.stdout


@pytest.mark.integration
def test_last_bullet_without_trailing_blank_line(tmp_path: Path) -> None:
    """Keep a final bullet that runs straight into the next heading."""
    root = _write(
        tmp_path,
        "## 4.1.1 (2026-12-13)\n\n* First change.\n"
        "* Last change.\n## 4.1.0 (2026-12-05)\n\n* Older change.\n",
    )
    result = _run(root, "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    _subject, body = _message_parts(result.stdout)
    assert "* Last change." in body


@pytest.mark.integration
def test_continuation_lines_are_joined(tmp_path: Path) -> None:
    """Join a bullet's hard-wrapped lines into one logical line."""
    result = _run(_write(tmp_path), "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    _subject, body = _message_parts(result.stdout)
    assert "* Newest change that spans two source lines." in body


@pytest.mark.integration
def test_every_bullet_is_included_in_order(tmp_path: Path) -> None:
    """Keep every bullet in changelog order."""
    result = _run(_write(tmp_path, SIMPLE_CHANGELOG), "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    _subject, body = _message_parts(result.stdout)
    first = body.index("* First change.")
    second = body.index("* Second change.")
    assert first < second
    assert body.count("\n* ") == 2


@pytest.mark.integration
def test_inline_formatting_is_preserved(tmp_path: Path) -> None:
    """Keep inline backticks and emphasis exactly as written."""
    result = _run(_write(tmp_path), "--version", "4.1.0", "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "`code`" in result.stdout
    assert "**bold**" in result.stdout


@pytest.mark.integration
def test_message_structure(tmp_path: Path) -> None:
    """Print the established message with no trailing blank line."""
    result = _run(_write(tmp_path, SIMPLE_CHANGELOG), "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    expected = (
        f"To: {', '.join(RECIPIENTS)}\n"
        "Subject: scantpaper v4.1.1 released\n"
        "\n"
        "Changes compared to v4.1.0:\n"
        "\n"
        "* First change.\n"
        "* Second change.\n"
        "\n"
        "Available on Github:\n"
        "\n"
        "https://github.com/carygravel/scantpaper/releases/tag/v4.1.1\n"
        "\n"
        "Or via the PPA:\n"
        "\n"
        f"{PPA}\n"
    )
    assert result.stdout == expected


@pytest.mark.integration
def test_release_url_uses_selected_version(tmp_path: Path) -> None:
    """Point the Github link at the selected release tag."""
    result = _run(_write(tmp_path), "--version", "4.1.0", "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "/releases/tag/v4.1.0" in result.stdout
    assert "/releases/tag/v4.1.1" not in result.stdout


def test_bullets_wrap_at_72_with_two_space_indent() -> None:
    """Wrap each bullet at 72 columns with a hanging indent."""
    bullet = "word " * 30
    wrapped = _module().wrap_bullets([bullet.strip()])
    lines = wrapped.splitlines()
    assert len(lines) > 1
    assert all(len(line) <= 72 for line in lines)
    assert lines[0].startswith("* ")
    assert all(line.startswith("  ") for line in lines[1:])


def test_hyphenated_word_may_break() -> None:
    """Allow a break after the hyphen in a compound word."""
    bullet = f"{'a' * 61} indexed-palette tail"
    wrapped = _module().wrap_bullets([bullet])
    assert "indexed-\n  palette tail" in wrapped


def test_unbreakable_token_stays_whole() -> None:
    """Leave a token with no break opportunity intact."""
    token = "B" * 90
    wrapped = _module().wrap_bullets([f"short {token} end"])
    assert token in wrapped
    assert max(len(line) for line in wrapped.splitlines()) > 72


def test_width_override() -> None:
    """Wrap to the column count given as the width."""
    wrapped = _module().wrap_bullets(["word " * 20], width=60)
    assert all(len(line) <= 60 for line in wrapped.splitlines())


def test_width_must_be_usable() -> None:
    """Reject a width too narrow for the bullet indent."""
    with pytest.raises(_module().AnnounceError):
        _module().wrap_bullets(["text"], width=2)


def test_composed_body_has_no_trailing_newline() -> None:
    """End the composed body directly after the PPA URL."""
    subject, body = _module().compose("4.1.1", "4.1.0", ["A change."])
    assert subject == "scantpaper v4.1.1 released"
    assert body.endswith(PPA)
    assert not body.endswith("\n")


def test_mailto_preserves_every_character() -> None:
    """Round-trip the recipients, subject and body through the URI."""
    body = "Changes:\n\n* C:\\temp, 'quote' & \u00fcn\u00efcode."
    subject = "scantpaper v4.1.1 released"
    uri = _module().build_mailto(subject, body)
    assert uri.startswith("mailto:?to=")
    parsed = urllib.parse.parse_qs(urllib.parse.urlsplit(uri).query)
    assert parsed["to"] == [",".join(RECIPIENTS)]
    assert parsed["subject"] == [subject]
    assert parsed["body"] == [body]


@pytest.mark.integration
def test_draft_is_handed_to_xdg_email(tmp_path: Path) -> None:
    """Pass the dry-run message to xdg-email as one encoded URI."""
    root = _write(tmp_path)
    capture, env = _stub(tmp_path)
    dry = _run(root, "--dry-run")
    assert dry.returncode == 0, dry.stdout + dry.stderr
    result = _run(root, env=env)
    assert result.returncode == 0, result.stdout + result.stderr

    args = _wait_for_capture(capture)
    assert len(args) == 2, f"xdg-email was not invoked; {capture} is missing"
    assert args[0] == "--utf8"
    parsed = urllib.parse.parse_qs(urllib.parse.urlsplit(args[1]).query)
    subject, body = _message_parts(dry.stdout)
    assert parsed["to"] == [",".join(RECIPIENTS)]
    assert parsed["subject"] == [subject]
    assert parsed["body"] == [body]


@pytest.mark.integration
def test_special_characters_survive_delivery(tmp_path: Path) -> None:
    """Deliver backslashes, quotes, ampersands and non-ASCII unchanged."""
    root = _write(tmp_path, SPECIAL_CHANGELOG)
    capture, env = _stub(tmp_path)
    result = _run(root, env=env)
    assert result.returncode == 0, result.stdout + result.stderr

    args = _wait_for_capture(capture)
    assert len(args) == 2, f"xdg-email was not invoked; {capture} is missing"
    parsed = urllib.parse.parse_qs(urllib.parse.urlsplit(args[1]).query)
    body = parsed["body"][0]
    assert "C:\\temp" in body
    assert "\\d+" in body
    assert "'" in body
    assert "&" in body
    assert "\u00fc" in body


@pytest.mark.integration
def test_dry_run_does_not_launch(tmp_path: Path) -> None:
    """Print the draft without invoking xdg-email."""
    root = _write(tmp_path)
    capture, env = _stub(tmp_path)
    result = _run(root, "--dry-run", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    time.sleep(0.2)
    assert not capture.exists()


@pytest.mark.integration
def test_missing_xdg_email_prints_the_message(tmp_path: Path) -> None:
    """Print the complete draft when the launcher is unavailable."""
    root = _write(tmp_path)
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    env = dict(os.environ)
    env["PATH"] = str(empty)
    result = _run(root, env=env)
    assert result.returncode == 1
    assert "xdg-email" in result.stdout + result.stderr
    assert "Subject: scantpaper v4.1.1 released" in result.stdout
    assert result.stdout.rstrip().endswith(PPA)


@pytest.mark.integration
def test_unlaunchable_xdg_email_prints_the_message(tmp_path: Path) -> None:
    """Print the draft when the launcher cannot be executed."""
    root = _write(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "xdg-email"
    stub.write_text("#!/nonexistent/interpreter\n", encoding="utf-8")
    stub.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    result = _run(root, env=env)
    assert result.returncode == 1
    assert "cannot run xdg-email" in result.stderr
    assert "Subject: scantpaper v4.1.1 released" in result.stdout
    assert result.stdout.rstrip().endswith(PPA)

"""Tests for dev/build_ppa.py."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.skipif(
        shutil.which("git") is None,
        reason="git is not available",
    ),
    pytest.mark.integration,
]

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD = REPO_ROOT / "dev" / "build_ppa.py"

CHANGELOG = """scantpaper (4.0.2-1) unstable; urgency=medium

  * New upstream release.

 -- Test Packager <test@example.com>  Sun, 25 Oct 2026 00:00:00 +0000
"""

CONTROL = """Source: scantpaper
Section: utils
Maintainer: Debian Python Team <team+python@tracker.debian.org>
Build-Depends: debhelper-compat (= 14),
               dh-python

Package: scantpaper
Architecture: all
"""

TESTS_CONTROL = """Tests: test-suite
Depends: @,
 jbig2,
 python3-polib,
"""

MATRIX = """[series.noble]
debhelper-compat = 13

[series.resolute]
debhelper-compat = 13

[series.jammy]
debhelper-compat = 13
drop-test-depends = ["jbig2"]
"""


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """Run git in ``repo`` and return stripped output."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _commit(repo: Path) -> None:
    """Stage everything and commit it."""
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": "2026-10-31T12:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-10-31T12:00:00+00:00",
    }
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "synced packaging", env=env)


def _init_repo(tmp_path: Path) -> Path:
    """Create a clean salsa-like checkout with a matrix and an orig tarball."""
    repo = tmp_path / "salsa"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "debian/master")
    _git(repo, "config", "user.name", "Test Packager")
    _git(repo, "config", "user.email", "test@example.com")
    debian = repo / "debian"
    debian.mkdir()
    (debian / "changelog").write_text(CHANGELOG, encoding="utf-8")
    (debian / "control").write_text(CONTROL, encoding="utf-8")
    (debian / "tests").mkdir()
    (debian / "tests" / "control").write_text(TESTS_CONTROL, encoding="utf-8")
    ubuntu = repo / "packaging" / "ubuntu"
    ubuntu.mkdir(parents=True)
    (ubuntu / "suites.toml").write_text(MATRIX, encoding="utf-8")
    _commit(repo)
    (tmp_path / "scantpaper_4.0.2.orig.tar.gz").write_bytes(b"orig\n")
    return repo


def _run(
    repo: Path,
    output: Path,
    *extra: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the PPA tool and return the completed process."""
    return subprocess.run(
        [
            sys.executable,
            str(BUILD),
            "--root",
            str(repo),
            "--output-dir",
            str(output),
            *extra,
        ],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _fake_debuild(tmp_path: Path, fail_series: str | None = None) -> dict[str, str]:
    """Install a fake debuild and return an env that finds it."""
    fakebin = tmp_path / "bin"
    fakebin.mkdir(exist_ok=True)
    script = fakebin / "debuild"
    script.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$*" > "$FAKE_DEBUILD_LOG"\n'
        'if [ -n "$FAKE_DEBUILD_FAIL_SERIES" ]; then\n'
        '  case "$(pwd)" in *"/$FAKE_DEBUILD_FAIL_SERIES/"*) exit 1 ;; esac\n'
        "fi\n"
        "version=$(sed -n 's/^scantpaper (\\([^)]*\\)).*/\\1/p' debian/changelog "
        "| head -1)\n"
        ': > "../scantpaper_${version}_source.changes"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}",
        "FAKE_DEBUILD_LOG": str(tmp_path / "debuild.args"),
        "FAKE_DEBUILD_FAIL_SERIES": fail_series or "",
    }


def test_noble_dry_run_rewrites_the_tree(tmp_path: Path) -> None:
    """Apply the noble compat, version and distribution."""
    repo = _init_repo(tmp_path)
    output = tmp_path / "out"

    result = _run(repo, output, "--series", "noble", "--dry-run")

    assert result.returncode == 0, result.stdout + result.stderr
    tree = output / "noble" / "scantpaper-4.0.2"
    assert tree.is_dir()
    changelog = (tree / "debian" / "changelog").read_text()
    assert changelog.startswith(
        "scantpaper (4.0.2-0~ppa1noble) noble; urgency=medium\n"
    )
    control = (tree / "debian" / "control").read_text()
    assert "debhelper-compat (= 13)" in control
    assert "debhelper-compat (= 14)" not in control
    assert " jbig2," in (tree / "debian" / "tests" / "control").read_text()
    assert "debsign" not in result.stdout
    assert "dput gscan2pdf-ppa" in result.stdout
    assert _git(repo, "status", "--porcelain") == ""


def test_jammy_drops_the_test_dependency(tmp_path: Path) -> None:
    """Remove a test dependency the series does not carry."""
    repo = _init_repo(tmp_path)
    output = tmp_path / "out"

    result = _run(repo, output, "--series", "jammy", "--dry-run")

    assert result.returncode == 0, result.stdout + result.stderr
    tests = output / "jammy" / "scantpaper-4.0.2" / "debian" / "tests" / "control"
    text = tests.read_text()
    assert "jbig2" not in text
    assert "python3-polib" in text


def test_dirty_packaging_is_refused(tmp_path: Path) -> None:
    """Refuse to build from uncommitted packaging changes."""
    repo = _init_repo(tmp_path)
    changelog = repo / "debian" / "changelog"
    changelog.write_text(changelog.read_text() + "\n", encoding="utf-8")

    result = _run(repo, tmp_path / "out", "--series", "noble", "--dry-run")

    assert result.returncode != 0
    assert "uncommitted packaging changes" in result.stdout + result.stderr


def test_build_artifacts_are_tolerated(tmp_path: Path) -> None:
    """Ignore untracked build output such as debian/files."""
    repo = _init_repo(tmp_path)
    (repo / "debian" / "files").write_text("scantpaper_4.0.2-1_source.changes\n")

    result = _run(repo, tmp_path / "out", "--series", "noble", "--dry-run")

    assert result.returncode == 0, result.stdout + result.stderr


def test_unknown_series_is_refused(tmp_path: Path) -> None:
    """Name a series the matrix does not know."""
    repo = _init_repo(tmp_path)

    result = _run(repo, tmp_path / "out", "--series", "oracular", "--dry-run")

    assert result.returncode != 0
    assert "unknown series: oracular" in result.stdout + result.stderr


def test_missing_orig_tarball_fails(tmp_path: Path) -> None:
    """Report a missing orig when gbp cannot export one."""
    repo = _init_repo(tmp_path)
    (tmp_path / "scantpaper_4.0.2.orig.tar.gz").unlink()

    result = _run(repo, tmp_path / "out", "--series", "noble", "--dry-run")

    assert result.returncode != 0
    assert "orig tarball" in (result.stdout + result.stderr)
    assert "4.0.2" in (result.stdout + result.stderr)


def test_build_signs_and_prints_only_dput(tmp_path: Path) -> None:
    """Build with signing and leave only the upload to the maintainer."""
    repo = _init_repo(tmp_path)
    env = _fake_debuild(tmp_path)
    log = tmp_path / "debuild.args"

    result = _run(repo, tmp_path / "out", "--series", "noble", env=env)

    assert result.returncode == 0, result.stdout + result.stderr
    arguments = log.read_text(encoding="utf-8")
    assert "-S -sa" in arguments
    assert "-us" not in arguments
    assert "-uc" not in arguments
    assert "dput gscan2pdf-ppa" in result.stdout
    assert "debsign" not in result.stdout
    changes = list((tmp_path / "out" / "noble").glob("*.changes"))
    assert len(changes) == 1


def _dput(output: Path, series: str) -> str:
    """Return the expected dput command for a series."""
    return (
        f"dput gscan2pdf-ppa {output / series}/"
        f"scantpaper_4.0.2-0~ppa1{series}_source.changes"
    )


def test_dry_run_prints_one_next_steps_block(tmp_path: Path) -> None:
    """Collect the dry-run commands into one block in selection order."""
    repo = _init_repo(tmp_path)
    output = tmp_path / "out"

    result = _run(repo, output, "--series", "jammy", "--series", "noble", "--dry-run")

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Next steps:") == 1
    header = result.stdout.index("Next steps:")
    assert header > result.stdout.index("jammy: prepared")
    assert header > result.stdout.index("noble: prepared")
    jammy = _dput(output, "jammy")
    noble = _dput(output, "noble")
    assert result.stdout.index(jammy) < result.stdout.index(noble)


def test_two_series_build_print_one_next_steps_block(tmp_path: Path) -> None:
    """Collect built packages into one block in selection order."""
    repo = _init_repo(tmp_path)
    output = tmp_path / "out"
    env = _fake_debuild(tmp_path)

    result = _run(repo, output, "--series", "jammy", "--series", "noble", env=env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Next steps:") == 1
    header = result.stdout.index("Next steps:")
    assert header > result.stdout.index("jammy: built")
    assert header > result.stdout.index("noble: built")
    assert result.stdout.count("dput gscan2pdf-ppa") == 2
    jammy = _dput(output, "jammy")
    noble = _dput(output, "noble")
    assert result.stdout.index(jammy) < result.stdout.index(noble)


def test_failure_keeps_the_commands_of_earlier_series(
    tmp_path: Path,
) -> None:
    """Print the commands for series built before a later failure."""
    repo = _init_repo(tmp_path)
    output = tmp_path / "out"
    env = _fake_debuild(tmp_path, fail_series="jammy")

    result = _run(
        repo,
        output,
        "--series",
        "noble",
        "--series",
        "resolute",
        "--series",
        "jammy",
        env=env,
    )

    assert result.returncode != 0
    assert "debuild failed" in result.stderr
    assert result.stdout.count("Next steps:") == 1
    assert _dput(output, "noble") in result.stdout
    assert _dput(output, "resolute") in result.stdout
    assert _dput(output, "jammy") not in result.stdout
    assert "jammy: built" not in result.stdout


def test_first_failure_prints_no_next_steps(tmp_path: Path) -> None:
    """Do not print an empty block when no series finishes."""
    repo = _init_repo(tmp_path)
    env = _fake_debuild(tmp_path, fail_series="jammy")

    result = _run(
        repo,
        tmp_path / "out",
        "--series",
        "jammy",
        "--series",
        "noble",
        env=env,
    )

    assert result.returncode != 0
    assert "Next steps:" not in result.stdout

"""Tests for the openSUSE build driver and its Tumbleweed target."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
BUILD = REPO_ROOT / "packaging" / "opensuse" / "build.sh"
SANE = REPO_ROOT / "packaging" / "opensuse" / "python313-sane.spec"
SPECS = tuple(sorted((REPO_ROOT / "packaging" / "opensuse").glob("*.spec")))
PYTHON_SPECS = tuple(spec for spec in SPECS if spec.name != "jbig2enc.spec")
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "opensuse-tumbleweed.yml"
LEAP_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "opensuse.yml"
RPM_WORKFLOWS = (LEAP_WORKFLOW, WORKFLOW)
README = REPO_ROOT / "README.md"


def _run(target: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the build driver with a target and capture its trace."""
    env = dict(os.environ, TARGET=target)
    return subprocess.run(
        ["bash", "-x", str(BUILD), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


@pytest.mark.integration
def test_unknown_target_is_rejected() -> None:
    """Reject a target before setup or a build starts."""
    result = _run("bogus", "build", "sane")
    assert result.returncode == 1
    assert "unknown target" in result.stderr
    assert "bogus" in result.stderr


@pytest.mark.integration
def test_target_arrays_are_distinct() -> None:
    """Keep the Leap dependency chain out of the Tumbleweed target."""
    leap = _run("leap16").stderr
    tumbleweed = _run("tumbleweed").stderr
    assert "ORDER=(sane jbig2enc scantpaper)" in tumbleweed
    assert "RUNTIME=(sane jbig2enc scantpaper)" in tumbleweed
    assert "ORDER=(sane jbig2enc scantpaper)" not in leap
    assert "cysignals" in leap
    assert "ocrmypdf" in leap
    assert "jbig2enc" in leap


def test_build_driver_maps_jbig2enc() -> None:
    """Build and collect the encoder for both openSUSE targets."""
    text = BUILD.read_text(encoding="utf-8")
    assert "jbig2enc)       echo jbig2enc.spec ;;" in text
    assert "jbig2enc)       echo jbig2enc ;;" in text
    assert "jbig2enc scantpaper" in text
    assert "jbig2enc, which openSUSE does not" in text


def test_setup_installs_jbig2enc_build_tools() -> None:
    """Install the autotools the encoder spec regenerates with."""
    text = BUILD.read_text(encoding="utf-8")
    setup = text[text.index("do_setup()") : text.index("fetch_source()")]
    packages = [line.strip() for line in setup.splitlines() if "autoconf" in line]
    assert packages
    assert "autoconf" in packages[-1]
    assert "automake" in packages[-1]
    assert "libtool" in packages[-1]


def test_dist_suffix_is_target_specific() -> None:
    """Apply the Leap suffix only to the Leap target."""
    text = BUILD.read_text(encoding="utf-8")
    leap_branch = 'if [ "$TARGET" = leap16 ]; then'
    assert leap_branch in text
    assert "%dist .lp160.1" in text
    assert "rm -f /usr/lib/rpm/macros.d/macros.dist" in text
    assert text.index(leap_branch) < text.index("%dist .lp160.1")


def test_setup_installs_the_metainfo_its_rules() -> None:
    """Install the AppStream ITS package the metadata join requires."""
    text = BUILD.read_text(encoding="utf-8")
    setup = text[text.index("do_setup()") : text.index("fetch_source()")]
    assert "AppStream-devel" in [line.strip() for line in setup.splitlines()]


def test_sane_spec_follows_the_python_flavor() -> None:
    """Build the patched sane for the target's default Python flavor."""
    text = SANE.read_text(encoding="utf-8")
    assert "%{!?pyflavor:%define pyflavor 313}" in text
    assert "Name:           python%{pyflavor}-sane" in text
    assert "BuildRequires:  python%{pyflavor}-devel" in text
    assert "Requires:       python%{pyflavor}-numpy" in text


def test_sane_spec_preserves_tumbleweed_capabilities() -> None:
    """Keep the distribution names available when replacing its package."""
    text = SANE.read_text(encoding="utf-8")
    assert "Provides:       python3-sane = %{version}" in text
    assert "Provides:       python3dist(python-sane) = %{version}" in text


def test_sane_spec_sorts_above_the_same_distro_version() -> None:
    """Use the trailing segment that wins over the distribution build."""
    text = SANE.read_text(encoding="utf-8")
    assert "%define pkg_version 2.9.2" in text
    assert "Version:        %{pkg_version}.0" in text


def test_opensuse_specs_own_site_packages_directories() -> None:
    """Own the version-named metadata directory so upgrades clean it up."""
    assert len(SPECS) == 11
    assert len(PYTHON_SPECS) == 10
    for spec in PYTHON_SPECS:
        text = spec.read_text(encoding="utf-8")
        assert "-type d" in text, spec
        assert "%{python3_sitelib}/*" in text, spec
        assert "%{python3_sitearch}/*" in text, spec
        assert ">> %{_builddir}/%{name}-files.list" in text, spec


@pytest.mark.parametrize("workflow", RPM_WORKFLOWS, ids=lambda path: path.name)
def test_workflow_guards_stale_distribution_metadata(workflow: Path) -> None:
    """Guard both openSUSE targets against unowned and stale metadata."""
    text = workflow.read_text(encoding="utf-8")
    assert "Assert RPMs own their distribution metadata" in text
    assert "%{FILEMODES:perms}" in text
    assert r"'^d.* /.*\.dist-info$'" in text
    assert "Verify stale distribution metadata does not break startup" in text
    assert "scantpaper-0.0.0.dist-info" in text
    assert "stale=$(python3 -c" in text


def test_tumbleweed_workflow_uses_the_standard_triggers() -> None:
    """Match the triggers of the other package builds."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "on:\n  push:\n  pull_request:\n  workflow_dispatch:" in text
    assert "source_ref:" in text


def test_tumbleweed_workflow_builds_the_distribution_set() -> None:
    """Build the patched sane, jbig2enc and ScantPaper on Tumbleweed."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "image: opensuse/tumbleweed:latest" in text
    assert "TARGET=tumbleweed bash packaging/opensuse/build.sh build sane" in text
    assert "TARGET=tumbleweed bash packaging/opensuse/build.sh build jbig2enc" in text
    assert "TARGET=tumbleweed bash packaging/opensuse/build.sh build scantpaper" in text
    assert "name: scantpaper-opensuse-tumbleweed" in text
    assert "Verify the installed version matches the release tag" in text


def test_opensuse_workflows_build_and_verify_jbig2enc() -> None:
    """Build, install and verify the bundled encoder on both targets."""
    leap = LEAP_WORKFLOW.read_text(encoding="utf-8")
    assert "Restore jbig2enc cache" in leap
    assert "bash packaging/opensuse/build.sh build jbig2enc" in leap
    assert "bash packaging/opensuse/build.sh install jbig2enc" in leap
    for text in (leap, WORKFLOW.read_text(encoding="utf-8")):
        assert text.count("rpm -q jbig2enc") >= 2
        assert text.count("jbig2 --version 2>&1") >= 2


def test_tumbleweed_workflow_has_a_seeded_clean_room() -> None:
    """Exercise replacing the distribution python-sane without an update."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "matrix.scenario == 'seeded'" in text
    assert "zypper -n --gpg-auto-import-keys install python3-sane" in text
    assert "Survive a subsequent update" not in text


def test_readme_documents_the_tumbleweed_artifact() -> None:
    """Tell Tumbleweed users what is rebuilt and what is unavailable."""
    text = README.read_text(encoding="utf-8")
    assert "##### Tumbleweed" in text
    assert "patched `python-sane`" in text
    assert "tiff2ps" in text

"""Tests for the Nix flake, package recipe and packaging integration."""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
FLAKE = REPO_ROOT / "flake.nix"
LOCK = REPO_ROOT / "flake.lock"
PACKAGE = REPO_ROOT / "packaging" / "nix" / "package.nix"
NIX_README = REPO_ROOT / "packaging" / "nix" / "README.md"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "nix.yml"
README = REPO_ROOT / "README.md"


def _package_text() -> str:
    """Return the Nix package recipe."""
    return PACKAGE.read_text(encoding="utf-8")


def test_flake_exposes_the_locked_linux_packages() -> None:
    """Expose default/scantpaper packages and checks for both Linux systems."""
    text = FLAKE.read_text(encoding="utf-8")
    assert "github:NixOS/nixpkgs/nixos-unstable" in text
    assert '"x86_64-linux"' in text
    assert '"aarch64-linux"' in text
    assert "packaging/nix/package.nix" in text
    assert re.search(r"(?m)^\s*scantpaper = ", text)
    assert "default = value.scantpaper;" in text
    assert re.search(r"(?m)^\s*checks = ", text)
    assert "inherit (value) scantpaper" in text
    assert "pkgs.nixfmt" in text


def test_flake_lock_pins_nixpkgs() -> None:
    """Commit a lock file resolving nixpkgs to a fixed revision."""
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    node = lock["nodes"]["nixpkgs"]
    assert node["original"]["ref"] == "nixos-unstable"
    assert re.fullmatch(r"[0-9a-f]{40}", node["locked"]["rev"])
    assert node["locked"]["narHash"].startswith("sha256-")


def test_flake_version_comes_from_pyproject() -> None:
    """Derive the package version from pyproject.toml, not a second copy."""
    flake = FLAKE.read_text(encoding="utf-8")
    assert "builtins.fromTOML" in flake
    assert "pyproject.toml" in flake
    assert ".project.version" in flake

    package = _package_text()
    assert "inherit version src;" in package
    assert not re.search(r"(?m)^\s*version\s*=\s*\"", package)


def test_package_uses_gtk4_and_the_python_stack() -> None:
    """Use GTK4 wrapping and the runtime Python dependencies."""
    text = _package_text()
    for name in (
        "wrapGAppsHook4",
        "gobject-introspection",
        "gtk4",
        "dateparser",
        "img2pdf",
        "ocrmypdf",
        "pikepdf",
        "pillow",
        "pycairo",
        "pygobject3",
        "python-iso639",
        "tesserocr",
        "typing-extensions",
    ):
        assert name in text, name


def test_runtime_tools_are_wrapped() -> None:
    """Put every declared external tool on the wrapped PATH."""
    text = _package_text()
    match = re.search(r"runtimeExecDeps = \[(.*?)\];", text, re.DOTALL)
    assert match is not None
    runtime = match.group(1)
    for tool in (
        "imagemagick",
        "libtiff",
        "djvulibre",
        "unpaper",
        "tesseract",
        "qpdf",
        "jbig2enc",
        "poppler-utils",
        "ghostscript_headless",
        "xdg-utils",
    ):
        assert re.search(rf"(?m)^\s*{re.escape(tool)}$", runtime), tool
    assert "--prefix" in text
    assert "PATH" in text
    assert "lib.makeBinPath runtimeExecDeps" in text


def test_python_sane_dependency_is_patched() -> None:
    """Build python-sane 2.9.2 with the shared snap() patch."""
    text = _package_text()
    assert 'saneVersion = "2.9.2";' in text
    assert "pythonPkgs.sane.overridePythonAttrs" in text
    assert "../fedora/python3-sane-snap-params-cache.patch" in text
    assert "++ [ sanePatched ]" in text
    dependencies = re.search(
        r"dependencies =\n(.*?)\n\n  disabledTestPaths", text, re.DOTALL
    )
    assert dependencies is not None
    assert not re.search(r"(?m)^\s*sane\s*$", dependencies.group(1))


def test_metadata_is_generated_before_joining() -> None:
    """Regenerate the template, compile catalogs, then join metadata."""
    text = _package_text()
    generate = text.index("dev/generate_pot.py")
    compile_mo = text.index("dev/compile_mo.py")
    join = text.index("dev/join_metadata.py")
    assert generate < compile_mo < join
    assert "--approvals po/approvals" in text
    assert "--pot po/scantpaper/scantpaper.pot" in text
    assert "--report translation-report.json" in text
    assert "GETTEXTDATADIR=${appstream}/share/gettext" in text
    assert "--its-dir ${appstream}/share/gettext/its" in text
    assert "--mo locale" in text
    assert "--out-dir generated" in text


def test_install_payload_is_complete() -> None:
    """Install generated metadata, translations, icons, README and man page."""
    text = _package_text()
    assert "generated/org.scantpaper.desktop" in text
    assert "$out/share/applications/org.scantpaper.desktop" in text
    assert "generated/org.scantpaper.desktop.metainfo.xml" in text
    assert "$out/share/metainfo/org.scantpaper.desktop.metainfo.xml" in text
    assert 'install -d "$out/${python3.sitePackages}/scantpaper/locale"' in text
    assert 'cp -a locale/. "$out/${python3.sitePackages}/scantpaper/locale/"' in text
    assert 'cp -a src/scantpaper/icons/hicolor "$out/share/icons/"' in text
    assert 'install -Dm644 README.md "$out/share/doc/scantpaper/README.md"' in text
    assert "help2man" in text
    assert '"$out/bin/scantpaper"' in text
    assert "$out/share/man/man1/scantpaper.1" in text


def test_packaging_readme_documents_the_recipe_and_nixpkgs_delta() -> None:
    """Record the layout, nixpkgs PR and upstream test fixes for maintainers."""
    text = NIX_README.read_text(encoding="utf-8")
    assert "#588469" in text
    assert "packaging/nix/package.nix" in text
    assert "dev/generate_pot.py" in text
    assert "dev/compile_mo.py" in text
    assert "dev/join_metadata.py" in text
    assert "python3-sane-snap-params-cache.patch" in text
    assert "SCANTPAPER_TEST_FONT" in text
    assert "test_fail_on_skip.py" in text
    assert "dateparser" in text


def test_nix_workflow_builds_the_flake_without_publishing() -> None:
    """Trigger on the standard refs, build the selected ref and publish nothing."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"(?m)^on:\n  push:\n  pull_request:\n  workflow_dispatch:", text)
    assert "source_ref:" in text
    assert "required: false" in text
    assert "type: string" in text
    assert "ref: ${{ inputs.source_ref || github.sha }}" in text
    assert "fetch-depth: 0" in text
    assert "uses: cachix/install-nix-action@v32.1.1" in text
    assert "container:" not in text
    assert "nix" in text
    assert "build .#scantpaper -L" in text
    normalized = " ".join(text.split())
    assert "fmt flake.nix packaging/nix/package.nix -- --check" in normalized
    assert "contents: read" in text
    for forbidden in (
        "upload-artifact",
        "action-gh-release",
        "contents: write",
        "gh release",
    ):
        assert forbidden not in text


def test_readme_documents_nix_installation_and_scanner_setup() -> None:
    """Document flake install commands, local builds and NixOS SANE setup."""
    text = README.read_text(encoding="utf-8")
    assert "nix profile install github:carygravel/scantpaper" in text
    assert "nix run github:carygravel/scantpaper" in text
    assert 'inputs.scantpaper.url = "github:carygravel/scantpaper"' in text
    assert "environment.systemPackages" in text
    assert "inputs.scantpaper.packages.${pkgs.system}.default" in text
    assert "hardware.sane.enable = true;" in text
    assert '"scanner"' in text
    assert "CI publishes no Nix binary" in text
    assert "cache.nixos.org" in text
    assert "builds only scantpaper and the patched `python-sane` locally" in text


def test_nix_tests_run_strictly_with_limited_exclusions() -> None:
    """Run the functionality suite with fail-on-skip and Nix test inputs."""
    text = _package_text()
    match = re.search(r"disabledTestPaths = \[(.*?)\];", text, re.DOTALL)
    assert match is not None
    disabled = match.group(1)
    assert "dev/tests" in disabled
    assert "src/scantpaper/tests/test_openspec_specs.py" in disabled
    assert "test_fail_on_skip.py" not in disabled
    assert 'pytestFlags = [ "--fail-on-skip" ];' in text
    assert "pytest-cov-stub" in text
    assert "pytest-xvfb" in text
    assert "preInstallCheck" in text
    assert "XDG_DATA_DIRS=$GSETTINGS_SCHEMAS_PATH:$XDG_DATA_DIRS" in text
    assert "export XDG_DATA_DIRS=${adwaita-icon-theme}/share:$XDG_DATA_DIRS" in text
    assert "LOCALE_ARCHIVE=${testLocales}/lib/locale/locale-archive" in text

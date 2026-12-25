"""Tests for the Arch recipes and their CI workflow."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

from scantpaper.const import tomllib

REPO_ROOT = Path(__file__).resolve().parents[3]
ARCH = REPO_ROOT / "packaging" / "arch"
SCANTPAPER = ARCH / "scantpaper" / "PKGBUILD"
SANE = ARCH / "python-sane-snap" / "PKGBUILD"
PATCH = ARCH / "python-sane-snap" / "python-sane-snap-params-cache.patch"
FEDORA_PATCH = (
    REPO_ROOT / "packaging" / "fedora" / ("python3-sane-snap-params-cache.patch")
)
OPENSUSE_PATCH = (
    REPO_ROOT / "packaging" / "opensuse" / ("python3-sane-snap-params-cache.patch")
)
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "arch.yml"
README = REPO_ROOT / "README.md"
ARCH_README = ARCH / "README.md"
PYPROJECT = REPO_ROOT / "pyproject.toml"


def _array(text: str, name: str) -> list[str]:
    """Return the entries of a multiline PKGBUILD array."""
    match = re.search(rf"(?ms)^{name}=\(\n(.*?)^\)", text)
    assert match is not None, name
    return [
        line.strip().strip("'\"")
        for line in match.group(1).splitlines()
        if line.strip()
    ]


def _scalar(text: str, name: str) -> str:
    """Return a scalar PKGBUILD assignment."""
    match = re.search(rf"(?m)^{name}=(.+)$", text)
    assert match is not None, name
    value = match.group(1)
    assert isinstance(value, str)
    return value.strip().strip("'\"")


def _project_version() -> str:
    """Return ``[project] version`` from pyproject.toml."""
    parsed = cast(
        "dict[str, object]",
        tomllib.loads(PYPROJECT.read_text(encoding="utf-8")),
    )
    project = cast("dict[str, object]", parsed["project"])
    return cast("str", project["version"])


def test_arch_recipe_shape() -> None:
    """Keep the recipe distribution-native with a tag-pinned default source."""
    text = SCANTPAPER.read_text(encoding="utf-8")

    assert "pkgname=scantpaper" in text
    assert _scalar(text, "pkgver") == _project_version()
    assert _scalar(text, "pkgrel") == "1"
    assert "arch=('any')" in text
    assert "license=('GPL-3.0-only')" in text
    assert "_source_ref=${_source_ref:-tag=v$pkgver}" in text
    assert (
        'source=("git+https://github.com/carygravel/scantpaper.git#${_source_ref}")'
    ) in text
    assert not re.search(r"commit=[0-9a-fA-F]{7,40}", text)
    assert "sha256sums=('SKIP')" in text


def test_arch_dependencies_follow_the_distribution_python() -> None:
    """Use unversioned Arch names and the modern iso639 provider."""
    text = SCANTPAPER.read_text(encoding="utf-8")
    deps = _array(text, "depends")

    for name in (
        "python",
        "python-sane",
        "python-tesserocr",
        "ocrmypdf>=16.10.0",
        "img2pdf",
        "python-pikepdf",
        "python-python-iso639",
        "python-gobject",
        "python-cairo",
        "python-pillow",
        "python-typing_extensions",
        "tesseract",
        "jbig2enc",
        "ghostscript",
        "qpdf",
        "unpaper",
        "sane",
        "libtiff",
        "poppler",
        "imagemagick",
        "djvulibre",
        "xdg-utils",
        "file",
        "gtk4",
        "gobject-introspection",
        "librsvg",
    ):
        assert name in deps
    assert "python-iso639" not in deps
    assert [name for name in deps if re.search(r"[<>=]", name)] == ["ocrmypdf>=16.10.0"]
    assert all(not re.search(r"python3\d", name) for name in deps)


def test_arch_recipe_depends_on_aur_jbig2enc() -> None:
    """Use the AUR package instead of building a private encoder copy."""
    text = SCANTPAPER.read_text(encoding="utf-8")

    assert _array(text, "depends").count("jbig2enc") == 1
    assert "jbig2enc" not in _array(text, "makedepends")
    assert "jbig2enc" not in _scalar(text, "source")


def test_companion_package_provides_python_sane() -> None:
    """Replace the distribution package while satisfying its name."""
    text = SANE.read_text(encoding="utf-8")

    assert "pkgname=python-sane-snap" in text
    assert "provides=('python-sane')" in text
    assert "conflicts=('python-sane')" in text
    assert "python-sane-snap-params-cache.patch" in text
    assert "python_sane-$pkgver.tar.gz" in text


def test_patch_copies_are_identical() -> None:
    """Keep the three packaged copies of the snap() fix in step."""
    expected = FEDORA_PATCH.read_bytes()
    assert OPENSUSE_PATCH.read_bytes() == expected
    assert PATCH.read_bytes() == expected


def test_arch_package_installs_the_release_payload() -> None:
    """Build the wheel and the same extra files as the Fedora package."""
    text = SCANTPAPER.read_text(encoding="utf-8")

    assert "python -m build --wheel --no-isolation" in text
    assert 'python -m installer --destdir="$pkgdir"' in text
    assert "dev/compile_mo.py" in text
    assert "--approvals po/approvals" in text
    assert "--pot po/scantpaper/scantpaper.pot" in text
    assert "dev/join_metadata.py" in text
    assert "src/scantpaper/icons" in text
    assert "help2man" in text
    assert "scantpaper.1" in text
    assert "documentation.html" not in text
    assert "pandoc" not in text
    assert re.search(r"(?m)^check\(\)", text) is None


def test_arch_pkgver_tracks_pyproject() -> None:
    """Fail when the release version and the recipe drift apart."""
    text = SCANTPAPER.read_text(encoding="utf-8")

    assert _scalar(text, "pkgver") == _project_version()


def test_arch_workflow_builds_the_committed_recipes() -> None:
    """Build both recipes and the AUR stack in an Arch container."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "pull_request:" in text
    assert "workflow_dispatch:" in text
    assert "source_ref:" in text
    assert "image: archlinux:latest" in text
    assert "ref: ${{ inputs.source_ref || github.sha }}" in text
    assert "cp -a packaging/arch/scantpaper /home/builder/arch/" in text
    assert "cp -a packaging/arch/python-sane-snap /home/builder/arch/" in text
    assert 'source_commit=$(git -C "$GITHUB_WORKSPACE" rev-parse HEAD)' in text
    assert '_source_ref="commit=${source_commit}"' in text
    assert text.count("_source_ref=") == 1
    assert "makepkg --noconfirm --nodeps" in text
    for name in (
        "python-python-iso639",
        "python-tesserocr",
        "python-fpdf2",
        "jbig2enc",
        "ocrmypdf",
        "python-sane-snap",
    ):
        assert name in text
    assert "pacman -Q jbig2enc" in text
    assert "jbig2 --version" in text
    assert text.index("jbig2 --version") < text.index("scantpaper --version")
    assert "pacman -U" in text
    assert "scantpaper --version" in text
    assert "import ocrmypdf" in text
    assert "import pikepdf" in text
    assert "import sane" in text
    assert "import tesserocr" in text
    assert "desktop-file-validate" in text
    assert "appstreamcli validate" in text
    assert "namcap" in text
    assert "contents: write" in text
    assert "find /home/builder/aur /home/builder/arch -maxdepth 2" in text
    assert "! -name '*-debug-*'" in text
    assert "python dev/make_release_bundle.py" in text
    assert "--target arch-x86_64" in text
    assert "softprops/action-gh-release@v3" in text
    assert "files: dist/*.tar.gz" in text
    assert "body_path: .github/release-notes.md" in text
    assert 'expected="scantpaper ${GITHUB_REF_NAME#v}"' in text
    assert "actions/upload-artifact@v7" in text
    assert "name: scantpaper-arch" in text
    assert "artifacts/*.pkg.tar.zst" in text


def test_arch_workflow_does_not_author_a_pkgbuild() -> None:
    """Keep the recipe in the tree instead of writing it in the workflow."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "cat >" not in text
    assert "cat <<" not in text
    assert "sed -i" not in text
    assert "printf" not in text


def test_arch_workflow_checks_the_installed_payload() -> None:
    """Prove the package owns its metadata, locales, man page and icon."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "NoExtract" in text
    assert "/usr/share/applications/org.scantpaper.desktop" in text
    assert "/usr/share/metainfo/org.scantpaper.desktop.metainfo.xml" in text
    assert "/usr/share/man/man1/scantpaper.1.gz" in text
    assert "/usr/share/locale/de/LC_MESSAGES/scantpaper.mo" in text
    assert "/usr/share/icons/hicolor/scalable/apps/scantpaper.svg" in text
    assert "pacman -Q python-sane" in text
    assert "pacman -Q python-sane-snap" in text


def test_readme_documents_the_arch_install() -> None:
    """Give Arch, Manjaro and EndeavourOS users the release archive route."""
    text = README.read_text(encoding="utf-8")

    assert "#### Arch Linux, Manjaro and EndeavourOS" in text
    assert "arch-x86_64" in text
    assert "tar -xf scantpaper-*-arch-x86_64.tar.gz" in text
    assert "sudo pacman -U scantpaper-*-arch-x86_64/*.pkg.tar.zst" in text
    assert "python-sane-snap" in text
    assert "`jbig2enc`" in text
    assert "python-python-iso639" in text
    assert "python-iso639" in text
    assert "rolling-release" in text
    assert "ocrmypdf>=16.10.0" in text
    assert "packaging/arch/README.md" in text
    assert "yay -S scantpaper" not in text
    assert "pamac build scantpaper" not in text
    assert "AUR helper also installs" not in text


def test_arch_readme_documents_publication() -> None:
    """Tell the maintainer how the tag-built archive is published."""
    text = ARCH_README.read_text(encoding="utf-8")

    assert "makepkg --printsrcinfo > .SRCINFO" not in text
    assert "git clone ssh://aur@aur.archlinux.org/scantpaper.git" not in text
    assert "dev/make_release_bundle.py" in text
    assert "--target arch-x86_64" in text
    assert "SHA256SUMS" in text
    assert "INSTALL.txt" in text
    assert "replace the release's `scantpaper-<version>-arch-x86_64.tar.gz`" in text
    assert "python-sane-snap-params-cache.patch" in text
    assert "`jbig2enc` is a hard dependency" in text
    assert "from the AUR" in text
    assert "python-fpdf2`, `jbig2enc` and `ocrmypdf`" in text
    assert "python-iso639" in text
    assert "Manjaro" in text
    assert "selected checked-out commit" in text
    assert "_source_ref=commit=<sha>" in text
    assert "tag-pinned" in text

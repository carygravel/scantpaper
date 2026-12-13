"""Tests for dev/check_test_coverage.py."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECK = REPO_ROOT / "dev" / "check_test_coverage.py"


def _load_check() -> ModuleType:
    """Import dev/check_test_coverage.py directly, bypassing the dev namespace."""
    spec = importlib.util.spec_from_file_location("check_test_coverage", str(CHECK))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_test_coverage"] = module
    spec.loader.exec_module(module)
    return module


def _entry(missing: tuple[int, ...] = (), partial: int = 0) -> dict[str, object]:
    """Build the JSON-report shape the audit reads for one module."""
    return {
        "missing_lines": list(missing),
        "summary": {"num_partial_branches": partial},
    }


def test_passes_when_every_module_is_measured_and_complete() -> None:
    """Fully executed modules below the partial-branch baseline pass."""
    check = _load_check()
    modules = [Path("/repo/a.py"), Path("/repo/b.py")]
    report = {module: _entry(partial=40) for module in modules}

    result = check.audit(modules, report, baseline=85)

    assert result.errors == []
    assert result.module_count == 2
    assert result.missing_statements == 0
    assert result.partial_branches == 80


def test_unmeasured_module_is_named() -> None:
    """A module absent from the run data fails with its name."""
    check = _load_check()
    measured = Path("/repo/a.py")
    absent = Path("/repo/b.py")

    result = check.audit([measured, absent], {measured: _entry()}, baseline=85)

    assert len(result.errors) == 1
    assert "b.py" in result.errors[0]
    assert "not measured" in result.errors[0]


def test_missing_statement_names_module_and_lines() -> None:
    """An unexecuted statement fails and reports its line numbers."""
    check = _load_check()
    module = Path("/repo/a.py")

    result = check.audit([module], {module: _entry(missing=(12, 14))}, baseline=85)

    assert len(result.errors) == 1
    assert "a.py" in result.errors[0]
    assert "12, 14" in result.errors[0]
    assert result.missing_statements == 2


def test_partial_branches_over_baseline_fail() -> None:
    """One branch above the recorded baseline fails the audit."""
    check = _load_check()
    module = Path("/repo/a.py")

    result = check.audit([module], {module: _entry(partial=86)}, baseline=85)

    assert len(result.errors) == 1
    assert "86" in result.errors[0]
    assert "85" in result.errors[0]


def _write_module(root: Path, relative: str) -> Path:
    """Create an empty module at ``relative`` under ``root``."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    return path


def test_iter_package_modules_skips_the_test_tree(tmp_path: Path) -> None:
    """The package iterator walks subpackages and drops any ``tests`` part."""
    check = _load_check()
    app = _write_module(tmp_path, "scantpaper/app.py")
    options = _write_module(tmp_path, "scantpaper/scanner/options.py")
    conftest = _write_module(tmp_path, "scantpaper/conftest.py")
    _write_module(tmp_path, "scantpaper/tests/test_app.py")
    _write_module(tmp_path, "scantpaper/tests/nested/test_more.py")
    helpers = _write_module(tmp_path, "scantpaper/test_helpers.py")

    assert check.iter_package_modules(tmp_path) == sorted(
        [app, conftest, helpers, options]
    )


def test_audit_names_the_application_scope() -> None:
    """A label distinguishes an application-scope failure from test code."""
    check = _load_check()
    module = Path("/repo/a.py")

    result = check.audit(
        [module], {module: _entry(partial=176)}, baseline=175, label="application"
    )

    assert result.errors == ["application partial branches 176 exceed baseline 175"]


def _stub_main(
    check: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    report: dict[Path, dict[str, object]],
    seen: list[Path],
) -> Path:
    """Point ``main`` at a stubbed report and one module per scope."""
    data_file = tmp_path / ".coverage"
    data_file.write_text("", encoding="utf-8")

    def fake_load(path: Path) -> dict[Path, dict[str, object]]:
        seen.append(path)
        return report

    monkeypatch.setattr(check, "load_report", fake_load)
    monkeypatch.setattr(check, "iter_test_modules", lambda: [Path("/repo/test_a.py")])
    monkeypatch.setattr(check, "iter_package_modules", lambda: [Path("/repo/app.py")])
    return data_file


@pytest.mark.parametrize(
    ("package_entry", "expected"),
    [
        (_entry(missing=(7,)), "app.py: 1 unexecuted statement(s) at 7"),
        (None, "app.py: not measured (module was not imported)"),
    ],
)
def test_main_fails_when_the_application_scope_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    package_entry: dict[str, object] | None,
    expected: str,
) -> None:
    """A failing application scope makes ``main`` exit non-zero."""
    check = _load_check()
    seen: list[Path] = []
    report: dict[Path, dict[str, object]] = {Path("/repo/test_a.py"): _entry()}
    if package_entry is not None:
        report[Path("/repo/app.py")] = package_entry
    data_file = _stub_main(check, monkeypatch, tmp_path, report, seen)

    status = check.main(["--data-file", str(data_file)])

    assert status == 1
    assert seen == [data_file]
    output = capsys.readouterr().out
    assert f"[FAIL] /repo/{expected}" in output
    assert "Audited 1 test modules" in output
    assert "Audited 1 application modules" in output


def test_main_passes_when_both_scopes_are_complete(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Complete modules in both scopes pass with their own baselines."""
    check = _load_check()
    seen: list[Path] = []
    report = {
        Path("/repo/test_a.py"): _entry(partial=40),
        Path("/repo/app.py"): _entry(partial=170),
    }
    data_file = _stub_main(check, monkeypatch, tmp_path, report, seen)

    status = check.main(["--data-file", str(data_file)])

    assert status == 0
    output = capsys.readouterr().out
    assert (
        "Audited 1 test modules: 0 unexecuted statements, "
        "40 partial branches (baseline 74)."
    ) in output
    assert (
        "Audited 1 application modules: 0 unexecuted statements, "
        "170 partial branches (baseline 172)."
    ) in output


def test_main_suggests_lowering_a_ratchet_below_its_baseline(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A scope below its baseline names the constant and its new value."""
    check = _load_check()
    report = {
        Path("/repo/test_a.py"): _entry(partial=39),
        Path("/repo/app.py"): _entry(partial=169),
    }
    data_file = _stub_main(check, monkeypatch, tmp_path, report, [])

    status = check.main(["--data-file", str(data_file)])

    assert status == 0
    output = capsys.readouterr().out
    assert (
        "[RATCHET] test partial branches 39 are below baseline 74; "
        "lower PARTIAL_BRANCH_BASELINE to 39."
    ) in output
    assert (
        "[RATCHET] application partial branches 169 are below baseline 172; "
        "lower PACKAGE_PARTIAL_BRANCH_BASELINE to 169."
    ) in output

"""Tests for the explicit-Any gate dev/check_explicit_any.py."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType

    import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CHECK = REPO_ROOT / "dev" / "check_explicit_any.py"

SOURCE = """
from typing import Any, ClassVar, cast

x: Any = None
y: dict[str, Any] = {}
z: ClassVar[dict[str, tuple[Any, ...]]] = {}

def f(value: Any) -> Any:
    return value

def g(value: dict[str, Any]) -> list[Any]:
    return [value]

a = cast("Any", 1)
b = cast("dict[str, Any]", {})
c = cast("dict[Any, Any]", {})
"""


def _check() -> ModuleType:
    """Import dev/check_explicit_any.py directly, bypassing the dev package."""
    spec = importlib.util.spec_from_file_location("cea", str(CHECK))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["cea"] = module
    spec.loader.exec_module(module)
    return module


def _write(root: Path, relative: str, source: str) -> Path:
    """Write a fixture source file under ``root`` and return its path."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def test_iter_source_files_selects_only_python_under_src_and_dev(
    tmp_path: Path,
) -> None:
    """Discovery covers src/ and dev/ but not caches, hidden dirs or others."""
    _write(tmp_path, "src/pkg/mod.py", "x = 1\n")
    _write(tmp_path, "dev/script.py", "x = 1\n")
    _write(tmp_path, "src/pkg/__pycache__/cached.py", "x = 1\n")
    _write(tmp_path, "src/.hidden/secret.py", "x = 1\n")
    _write(tmp_path, "dev/.cache/ignored.py", "x = 1\n")
    _write(tmp_path, "other/outside.py", "x = 1\n")
    _write(tmp_path, "src/readme.txt", "x = 1\n")
    assert _check().iter_source_files(tmp_path) == [
        Path("dev/script.py"),
        Path("src/pkg/mod.py"),
    ]


def test_count_file_classifies_every_shape() -> None:
    """Bare, type-argument and cast occurrences land in separate buckets."""
    counts = _check().count_file(ast.parse(SOURCE))
    assert counts == {"bare": 3, "cast": 3, "type-argument": 4}


def test_count_file_counts_class_base_annotations() -> None:
    """Any in a class base is counted in the same shapes as annotations."""
    counts = _check().count_file(
        ast.parse("class C(dict[str, Any]):\n    pass\nclass D(Any):\n    pass\n")
    )
    assert counts == {"bare": 1, "type-argument": 1}


def test_count_file_counts_one_occurrence_per_cast_site() -> None:
    """A cast string with two Any tokens is one site, annotations are not."""
    counts = _check().count_file(ast.parse('cast("dict[Any, Any]", {})\n'))
    assert counts == {"cast": 1}


def test_scan_reports_only_files_with_occurrences(tmp_path: Path) -> None:
    """The per-file map uses relative POSIX paths and omits clean files."""
    _write(tmp_path, "src/clean.py", "x = 1\n")
    _write(tmp_path, "src/pkg/uses.py", SOURCE)
    assert _check().scan(tmp_path) == {
        "src/pkg/uses.py": {"bare": 3, "cast": 3, "type-argument": 4}
    }


def test_compare_names_over_baseline_and_new_files() -> None:
    """A regression names both the file and the shape that grew."""
    errors, advisories = _check().compare(
        {"src/a.py": {"cast": 3}, "src/new.py": {"type-argument": 2}},
        {"src/a.py": {"cast": 2, "type-argument": 1}},
    )
    assert errors == [
        "src/a.py: cast 3 exceeds baseline 2",
        "src/new.py: type-argument 2 exceeds baseline 0 (new file)",
    ]
    assert advisories == [
        "[RATCHET] src/a.py: type-argument 0 is below baseline 1; lower it to 0."
    ]


def test_compare_advises_a_ratchet_when_counts_drop() -> None:
    """A drop below the baseline passes, with a suggested baseline edit."""
    errors, advisories = _check().compare(
        {"src/a.py": {"cast": 1}},
        {"src/a.py": {"cast": 2, "type-argument": 1}},
    )
    assert errors == []
    assert advisories == [
        "[RATCHET] src/a.py: cast 1 is below baseline 2; lower it to 1.",
        "[RATCHET] src/a.py: type-argument 0 is below baseline 1; lower it to 0.",
    ]


def test_main_reports_a_regression_as_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A new occurrence fails and its shape is visible in the JSON report."""
    _write(tmp_path, "src/pkg/uses.py", "value: dict[str, Any] = {}\n")
    baseline = _write(
        tmp_path, "baseline.json", '{"src/pkg/uses.py": {"type-argument": 0}}'
    )
    result = _check().main(
        ["--root", str(tmp_path), "--baseline", str(baseline), "--json"]
    )
    assert result == 1
    report = json.loads(capsys.readouterr().out)
    assert report["state"] == "regression"
    assert report["errors"] == ["src/pkg/uses.py: type-argument 1 exceeds baseline 0"]
    assert report["counts"] == {"src/pkg/uses.py": {"type-argument": 1}}


def test_main_accepts_a_clean_tree_with_a_ratchet_advisory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A clean tree exits 0 and suggests lowering a stale baseline entry."""
    _write(tmp_path, "src/pkg/uses.py", "value: int = 1\n")
    baseline = _write(tmp_path, "baseline.json", '{"src/pkg/uses.py": {"cast": 2}}')
    result = _check().main(["--root", str(tmp_path), "--baseline", str(baseline)])
    assert result == 0
    output = capsys.readouterr().out
    assert (
        "[RATCHET] src/pkg/uses.py: cast 0 is below baseline 2; lower it to 0."
        in output
    )
    assert "[FAIL]" not in output


def test_main_fails_loudly_on_a_missing_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unreadable baseline is never reported as a clean result."""
    result = _check().main(
        ["--root", str(tmp_path), "--baseline", str(tmp_path / "absent.json")]
    )
    assert result == 2
    assert "[FAIL]" in capsys.readouterr().out


def test_main_fails_loudly_on_an_invalid_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Malformed baseline data is reported instead of silently ignored."""
    baseline = _write(tmp_path, "baseline.json", '{"src/a.py": {"cast": "two"}}')
    result = _check().main(
        ["--root", str(tmp_path), "--baseline", str(baseline), "--json"]
    )
    assert result == 2
    assert json.loads(capsys.readouterr().out)["state"] == "error"


def test_main_update_writes_the_measured_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """--update records the current counts as sorted, reviewable JSON."""
    _write(tmp_path, "src/pkg/uses.py", SOURCE)
    baseline = tmp_path / "baseline.json"
    result = _check().main(
        ["--root", str(tmp_path), "--baseline", str(baseline), "--update"]
    )
    assert result == 0
    assert json.loads(baseline.read_text(encoding="utf-8")) == {
        "src/pkg/uses.py": {"bare": 3, "cast": 3, "type-argument": 4}
    }
    assert "Wrote baseline" in capsys.readouterr().out

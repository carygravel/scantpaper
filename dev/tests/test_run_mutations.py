"""Tests for the mutation-testing runner dev/run_mutations.py."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

if TYPE_CHECKING:
    from types import ModuleType


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
RUNNER = REPO_ROOT / "dev" / "run_mutations.py"
MANIFEST = REPO_ROOT / "dev" / "mutation-targets.toml"


def _load_runner() -> ModuleType:
    """Import dev/run_mutations.py directly, bypassing the dev namespace."""
    spec = importlib.util.spec_from_file_location("run_mutations", str(RUNNER))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_mutations"] = module
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path: Path) -> Path:
    """Create a minimal repository tree the runner can validate."""
    root = tmp_path / "repo"
    package = root / "src" / "scantpaper"
    tests = package / "tests"
    tests.mkdir(parents=True)
    (package / "savethread.py").write_text("", encoding="utf-8")
    (package / "bboxtree.py").write_text("", encoding="utf-8")
    (tests / "test_savethread.py").write_text("", encoding="utf-8")
    dev = root / "dev"
    dev.mkdir()
    (dev / "mutation-version").write_text("pytest-gremlins=1.15.0\n", encoding="utf-8")
    return root


def _write_manifest(
    root: Path,
    targets: list[str],
    *,
    workers: int = 4,
    coverage_timeout: int = 600,
    mutant_timeout: int = 120,
) -> Path:
    """Write a mutation target manifest under ``root`` and return its path."""
    lines = ["targets = ["]
    lines.extend(f'  "{target}",' for target in targets)
    lines.extend(
        [
            "]",
            f"workers = {workers}",
            f"coverage_timeout = {coverage_timeout}",
            f"mutant_timeout = {mutant_timeout}",
            "",
        ]
    )
    path = root / "dev" / "mutation-targets.toml"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _gremlins_report(*entries: tuple[str, bool]) -> dict[str, object]:
    """Build a report from ``(status, has_selected_tests)`` entries."""
    results: list[dict[str, object]] = []
    counts = {
        "total": len(entries),
        "zapped": 0,
        "survived": 0,
        "timeout": 0,
        "error": 0,
        "pardoned": 0,
    }
    for index, (status, selected) in enumerate(entries):
        counts[status] = counts.get(status, 0) + 1
        result: dict[str, object] = {
            "gremlin_id": f"g{index:03d}",
            "file_path": "src/scantpaper/savethread.py",
            "line_number": index + 1,
            "status": status,
            "operator": "comparison",
            "description": ">= to >",
        }
        if selected:
            result["selected_tests"] = [
                "src/scantpaper/tests/test_savethread.py::test_x"
            ]
        results.append(result)
    summary = {**counts, "percentage": 50.0}
    return {"summary": summary, "files": {}, "results": results}


def _run(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    *flags: str,
    installed: str | None = "1.15.0",
    returncode: int = 0,
    report: dict[str, object] | None = None,
    output: str = "",
    aborted: bool = False,
    environment: dict[str, str] | None = None,
    delete_coverage: bool = False,
    create_coverage: bool = False,
) -> tuple[int, dict[str, object]]:
    """Run the runner's main() with a fake tool and capture its invocation."""
    runner = _load_runner()
    captured: dict[str, object] = {}

    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(runner, "installed_version", lambda: installed)
    monkeypatch.setattr(
        runner,
        "record_environment",
        lambda version: (
            environment
            or {
                "pytest_gremlins": version,
                "python": "3.12.1",
                "ocrmypdf": "16.10.0",
                "ghostscript": "10.02.1",
            }
        ),
    )

    def fake_run(
        command: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        abort_marker: str | None = None,
        stdout: object = None,
    ) -> object:
        captured["command"] = command
        captured["cwd"] = cwd
        captured["env"] = env
        captured["abort_marker"] = abort_marker
        captured["stdout"] = stdout
        if delete_coverage:
            (root / ".coverage").unlink(missing_ok=True)
        if create_coverage:
            (root / ".coverage").write_text("created", encoding="utf-8")
        if report is not None:
            raw = root / "coverage" / "gremlins" / "gremlins.json"
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_text(json.dumps(report), encoding="utf-8")
        return runner.CommandResult(
            returncode=returncode, output=output, aborted=aborted
        )

    monkeypatch.setattr(runner, "run_streaming", fake_run)
    code = cast("int", runner.main(["--root", str(root), *flags]))
    return code, captured


def test_manifest_accepts_shipped_targets(tmp_path: Path) -> None:
    """A manifest of shipped modules loads with its run settings."""
    root = _repo(tmp_path)
    path = _write_manifest(
        root,
        ["src/scantpaper/savethread.py", "src/scantpaper/bboxtree.py"],
    )
    runner = _load_runner()
    manifest = runner.load_manifest(path, root)
    assert manifest.targets == (
        root / "src" / "scantpaper" / "savethread.py",
        root / "src" / "scantpaper" / "bboxtree.py",
    )
    assert manifest.workers == 4
    assert manifest.coverage_timeout == 600
    assert manifest.mutant_timeout == 120


def test_manifest_rejects_a_missing_target(tmp_path: Path) -> None:
    """A target that does not exist cannot be mutated."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/missing.py"])
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="does not exist"):
        runner.load_manifest(path, root)


def test_manifest_rejects_developer_tooling(tmp_path: Path) -> None:
    """A module under dev/ is out of scope."""
    root = _repo(tmp_path)
    (root / "dev" / "script.py").write_text("", encoding="utf-8")
    path = _write_manifest(root, ["dev/script.py"])
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="outside src/scantpaper"):
        runner.load_manifest(path, root)


def test_manifest_rejects_test_modules(tmp_path: Path) -> None:
    """Test code is never a mutation target."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/tests/test_savethread.py"])
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="test"):
        runner.load_manifest(path, root)


def test_manifest_rejects_an_empty_target_list(tmp_path: Path) -> None:
    """A manifest with no targets cannot produce a score."""
    root = _repo(tmp_path)
    path = _write_manifest(root, [])
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="no targets"):
        runner.load_manifest(path, root)


def test_manifest_rejects_a_non_positive_setting(tmp_path: Path) -> None:
    """Worker and timeout settings must be positive integers."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/savethread.py"], workers=0)
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="workers"):
        runner.load_manifest(path, root)


def test_manifest_rejects_an_unknown_key(tmp_path: Path) -> None:
    """A typo in a setting is an error rather than silently ignored."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/savethread.py"])
    path.write_text(
        path.read_text(encoding="utf-8") + "mystery = 1\n",
        encoding="utf-8",
    )
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="unknown"):
        runner.load_manifest(path, root)


def test_manifest_rejects_broken_toml(tmp_path: Path) -> None:
    """An unparseable manifest is a configuration failure."""
    root = _repo(tmp_path)
    path = root / "dev" / "mutation-targets.toml"
    path.write_text("targets = [", encoding="utf-8")
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="TOML"):
        runner.load_manifest(path, root)


def test_manifest_rejects_a_duplicate_target(tmp_path: Path) -> None:
    """A duplicated target would mutate the same module twice."""
    root = _repo(tmp_path)
    path = _write_manifest(
        root,
        ["src/scantpaper/savethread.py", "src/scantpaper/savethread.py"],
    )
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="duplicate"):
        runner.load_manifest(path, root)


def test_read_pin_returns_the_tool_version(tmp_path: Path) -> None:
    """The dedicated pin file records the one tool and version."""
    path = tmp_path / "mutation-version"
    path.write_text("pytest-gremlins=1.15.0\n", encoding="utf-8")
    runner = _load_runner()
    assert runner.read_pin(path) == "1.15.0"


def test_read_pin_rejects_a_missing_file(tmp_path: Path) -> None:
    """An unreadable pin cannot be verified."""
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="cannot read"):
        runner.read_pin(tmp_path / "absent")


def test_read_pin_rejects_another_tool(tmp_path: Path) -> None:
    """The mutation pin must name pytest-gremlins."""
    path = tmp_path / "mutation-version"
    path.write_text("ruff=0.17.6\n", encoding="utf-8")
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="pytest-gremlins"):
        runner.read_pin(path)


def test_read_pin_rejects_an_empty_version(tmp_path: Path) -> None:
    """An empty version is not a pin."""
    path = tmp_path / "mutation-version"
    path.write_text("pytest-gremlins=\n", encoding="utf-8")
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="empty"):
        runner.read_pin(path)


def test_build_command_includes_the_gremlin_flags(tmp_path: Path) -> None:
    """The command clears addopts and passes the manifest settings."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/savethread.py"])
    runner = _load_runner()
    manifest = runner.load_manifest(path, root)
    command = runner.build_command(
        manifest,
        root=root,
        report_dir=root / "mutation-report",
        use_cache=True,
        use_xvfb=False,
    )
    assert command[:2] == [sys.executable, "-m"]
    assert command[2] == "pytest"
    assert command[3:5] == ["-o", "addopts="]
    assert "--gremlins" in command
    assert "--gremlin-report=json" in command
    assert "--gremlin-report=html" in command
    assert command[command.index("--gremlin-workers") + 1] == "4"
    assert command[command.index("--gremlin-coverage-timeout") + 1] == "600"
    assert command[command.index("--gremlin-mutant-timeout") + 1] == "120"
    assert (
        command[command.index("--gremlin-targets") + 1]
        == "src/scantpaper/savethread.py"
    )
    assert command[command.index("--gremlins-html-dir") + 1] == str(
        root / "mutation-report" / "html"
    )
    assert command[-1] == "src/scantpaper/tests"
    assert "--gremlin-cache" in command


def test_build_command_omits_the_cache_when_requested(tmp_path: Path) -> None:
    """CI runs without the local incremental cache."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/savethread.py"])
    runner = _load_runner()
    manifest = runner.load_manifest(path, root)
    command = runner.build_command(
        manifest,
        root=root,
        report_dir=root / "mutation-report",
        use_cache=False,
        use_xvfb=False,
    )
    assert "--gremlin-cache" not in command


def test_build_command_prefixes_xvfb_when_requested(tmp_path: Path) -> None:
    """Without a display the run starts under xvfb-run -a."""
    root = _repo(tmp_path)
    path = _write_manifest(root, ["src/scantpaper/savethread.py"])
    runner = _load_runner()
    manifest = runner.load_manifest(path, root)
    command = runner.build_command(
        manifest,
        root=root,
        report_dir=root / "mutation-report",
        use_cache=False,
        use_xvfb=True,
    )
    assert command[:2] == ["xvfb-run", "-a"]


def test_should_use_xvfb_only_without_a_display() -> None:
    """An existing display is reused."""
    runner = _load_runner()
    assert runner.should_use_xvfb({"DISPLAY": ":0"}) is False
    assert runner.should_use_xvfb({}) is True


def test_build_env_prepends_src_and_isolates_coverage(tmp_path: Path) -> None:
    """The child gets src/ first and a temporary coverage data file."""
    root = _repo(tmp_path)
    runner = _load_runner()
    coverage = tmp_path / "coverage-data"
    env = runner.build_env(
        root,
        coverage,
        base_env={"PYTHONPATH": "existing", "PYTEST_ADDOPTS": "--cov=x"},
    )
    assert env["PYTHONPATH"].split(os.pathsep) == [str(root / "src"), "existing"]
    assert env["COVERAGE_FILE"] == str(coverage)
    assert "PYTEST_ADDOPTS" not in env


def test_classify_counts_each_outcome() -> None:
    """Every status maps to one explicit category."""
    runner = _load_runner()
    report = _gremlins_report(
        ("zapped", True),
        ("survived", True),
        ("survived", False),
        ("error", True),
        ("timeout", True),
        ("pardoned", False),
    )
    summary = runner.classify(report)
    assert summary.total == 6
    assert summary.killed == 1
    assert summary.survived == 2
    assert summary.error == 1
    assert summary.timeout == 1
    assert summary.pardoned == 1
    assert [survivor["line_number"] for survivor in summary.survivors] == [2, 3]


def test_classify_rejects_a_dropped_mutant() -> None:
    """A report whose total disagrees with its results is unusable."""
    runner = _load_runner()
    report = _gremlins_report(("zapped", True))
    cast("dict[str, object]", report["summary"])["total"] = 99
    with pytest.raises(runner.MutationError, match="total"):
        runner.classify(report)


def test_a_cached_result_keeps_its_verdict() -> None:
    """Cached rows omit selected_tests, so the status alone names the verdict."""
    runner = _load_runner()
    report = _gremlins_report(("zapped", False), ("survived", False))
    summary = runner.classify(report)
    assert summary.killed == 1
    assert summary.survived == 1


def test_classify_rejects_an_unknown_status() -> None:
    """An unrecognised status cannot be counted as a kill or survivor."""
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="unknown status"):
        runner.classify(_gremlins_report(("exploded", True)))


def test_classify_rejects_a_report_without_results() -> None:
    """A report without a result list is not a completed run."""
    runner = _load_runner()
    with pytest.raises(runner.MutationError, match="results"):
        runner.classify({"summary": {"total": 0}})


def test_classify_rejects_a_run_without_mutants() -> None:
    """An empty run must not read as a clean score."""
    runner = _load_runner()
    report: dict[str, object] = {"summary": {"total": 0}, "results": []}
    with pytest.raises(runner.MutationError, match="no mutants"):
        runner.classify(report)


def test_classify_rejects_a_non_object_result() -> None:
    """Every result must be an object with a status."""
    runner = _load_runner()
    report: dict[str, object] = {"summary": {"total": 1}, "results": ["nope"]}
    with pytest.raises(runner.MutationError, match="result"):
        runner.classify(report)


def test_record_environment_records_the_versions() -> None:
    """The report names the tool, Python, OCRmyPDF and Ghostscript."""
    runner = _load_runner()
    versions = {"ocrmypdf": "16.10.0", "gs": "10.02.1"}

    def version_of(command: list[str]) -> str:
        return versions[command[0]]

    environment = runner.record_environment(
        "1.15.0",
        python_version="3.12.1",
        version_of=version_of,
    )
    assert environment == {
        "pytest_gremlins": "1.15.0",
        "python": "3.12.1",
        "ocrmypdf": "16.10.0",
        "ghostscript": "10.02.1",
    }


def test_record_environment_marks_missing_tools() -> None:
    """A missing external tool is recorded, not hidden."""

    def version_of(command: list[str]) -> str:
        raise OSError(command[0])

    runner = _load_runner()
    environment = runner.record_environment(
        "1.15.0",
        python_version="3.12.1",
        version_of=version_of,
    )
    assert environment["ocrmypdf"] == "unknown"
    assert environment["ghostscript"] == "unknown"


@pytest.mark.integration
def test_version_of_reads_standard_output() -> None:
    """The probe keeps the first non-empty line."""
    runner = _load_runner()
    command = [sys.executable, "-c", "print('9.9.9')"]
    assert runner.version_of(command) == "9.9.9"


def test_findings_exit_zero_and_write_reports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Survivors are findings, not a run failure."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    report = _gremlins_report(("zapped", True), ("survived", True))
    code, _ = _run(monkeypatch, root, report=report)
    assert code == 0
    summary = json.loads(
        (root / "mutation-report" / "summary.json").read_text(encoding="utf-8")
    )
    assert summary["totals"]["survived"] == 1
    assert summary["clean"] is False
    markdown = (root / "mutation-report" / "summary.md").read_text(encoding="utf-8")
    assert "Survived: 1" in markdown
    assert (root / "mutation-report" / "gremlins.json").is_file()
    assert not (root / "coverage" / "gremlins" / "gremlins.json").exists()


def test_the_coverage_gate_data_file_is_restored(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The tool deletes .coverage directly, so the runner restores it."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    gate = root / ".coverage"
    gate.write_bytes(b"gate data\n")
    code, _ = _run(
        monkeypatch,
        root,
        report=_gremlins_report(("zapped", True)),
        delete_coverage=True,
    )
    assert code == 0
    assert gate.read_bytes() == b"gate data\n"


def test_a_missing_coverage_file_is_not_created(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run without existing coverage data leaves none behind."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(
        monkeypatch,
        root,
        report=_gremlins_report(("zapped", True)),
        create_coverage=True,
    )
    assert code == 0
    assert not (root / ".coverage").exists()


def test_the_coverage_gate_data_file_survives_a_failed_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A red baseline must not cost the gate its data file."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    gate = root / ".coverage"
    gate.write_bytes(b"gate data\n")
    code, _ = _run(monkeypatch, root, returncode=1, delete_coverage=True)
    assert code == 4
    assert gate.read_bytes() == b"gate data\n"


def test_a_clean_run_exits_zero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run without survivors is clean."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(monkeypatch, root, report=_gremlins_report(("zapped", True)))
    assert code == 0
    summary = json.loads(
        (root / "mutation-report" / "summary.json").read_text(encoding="utf-8")
    )
    assert summary["clean"] is True


def test_an_invalid_manifest_exits_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bad manifest never produces a clean-looking report."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/missing.py"])
    code, _ = _run(monkeypatch, root)
    assert code == 2


def test_a_missing_tool_exits_tool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pinned tool must be installed in the mutation environment."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(monkeypatch, root, installed=None)
    assert code == 3


def test_a_version_mismatch_exits_tool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A different installed release is not the pinned one."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(monkeypatch, root, installed="1.14.3")
    assert code == 3


def test_a_failed_baseline_exits_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A non-zero pytest exit means the suite was not green."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(monkeypatch, root, returncode=1)
    assert code == 4


def test_a_skipped_baseline_names_the_cause(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The tool's skip notice names the red baseline, not a missing report."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    notice = (
        "pytest-gremlins: skipping mutation testing because "
        "1 baseline test(s) failed; mutation scores need a passing suite"
    )
    code, _ = _run(monkeypatch, root, output=notice)
    assert code == 4
    error = capsys.readouterr().err
    assert "[FAIL]" in error
    assert "baseline suite was not green" in error


def test_an_unreadable_report_exits_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completed process without a report is not a clean score."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(monkeypatch, root, report=None)
    assert code == 5


def test_disabled_coverage_selection_exits_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A disabled pre-scan would run every test for every mutant."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    code, _ = _run(monkeypatch, root, aborted=True)
    assert code == 6


def test_the_coverage_notice_alone_exits_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The notice is detected even when the process was not aborted."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    notice = (
        "pytest-gremlins: coverage pre-scan exceeded 600s; "
        "coverage-guided test selection disabled"
    )
    code, _ = _run(monkeypatch, root, output=notice)
    assert code == 6


def test_the_summary_records_the_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The summary names the environment that produced the score."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    environment = {
        "pytest_gremlins": "1.15.0",
        "python": "3.12.1",
        "ocrmypdf": "16.10.0",
        "ghostscript": "10.02.1",
    }
    code, _ = _run(
        monkeypatch,
        root,
        report=_gremlins_report(("zapped", True)),
        environment=environment,
    )
    assert code == 0
    summary = json.loads(
        (root / "mutation-report" / "summary.json").read_text(encoding="utf-8")
    )
    assert summary["environment"] == environment
    markdown = (root / "mutation-report" / "summary.md").read_text(encoding="utf-8")
    assert "Python 3.12.1" in markdown


def test_the_command_neutralises_addopts_and_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The coverage gate and the gate's data file are kept out of the run."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    monkeypatch.setenv("DISPLAY", ":0")
    code, captured = _run(monkeypatch, root, report=_gremlins_report(("zapped", True)))
    assert code == 0
    command = cast("list[str]", captured["command"])
    env = cast("dict[str, str]", captured["env"])
    assert command[3:5] == ["-o", "addopts="]
    assert env["PYTHONPATH"].split(os.pathsep)[0] == str(root / "src")
    assert env["COVERAGE_FILE"] != str(root / ".coverage")
    assert not Path(env["COVERAGE_FILE"]).exists()
    assert captured["abort_marker"] == "coverage-guided test selection disabled"


def test_the_cache_is_omitted_in_ci(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CI always runs from a clean cache."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("DISPLAY", ":0")
    code, captured = _run(monkeypatch, root, report=_gremlins_report(("zapped", True)))
    assert code == 0
    command = cast("list[str]", captured["command"])
    assert "--gremlin-cache" not in command


def test_the_cache_is_used_locally(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A local iteration reuses the incremental cache."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    code, captured = _run(monkeypatch, root, report=_gremlins_report(("zapped", True)))
    assert code == 0
    command = cast("list[str]", captured["command"])
    assert "--gremlin-cache" in command


def test_target_override_replaces_the_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--target is repeatable and overrides the manifest list."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    monkeypatch.setenv("DISPLAY", ":0")
    code, captured = _run(
        monkeypatch,
        root,
        "--target",
        "src/scantpaper/bboxtree.py",
        "--target",
        "src/scantpaper/savethread.py",
        report=_gremlins_report(("zapped", True)),
    )
    assert code == 0
    command = cast("list[str]", captured["command"])
    assert command[command.index("--gremlin-targets") + 1] == (
        "src/scantpaper/bboxtree.py,src/scantpaper/savethread.py"
    )


def test_target_override_rejects_out_of_scope_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An override cannot reach developer tooling."""
    root = _repo(tmp_path)
    _write_manifest(root, ["src/scantpaper/savethread.py"])
    (root / "dev" / "script.py").write_text("", encoding="utf-8")
    code, _ = _run(monkeypatch, root, "--target", "dev/script.py")
    assert code == 2


def test_clean_reports_removes_stale_results(tmp_path: Path) -> None:
    """A failed run cannot leave the previous run's clean report behind."""
    root = _repo(tmp_path)
    report_dir = root / "mutation-report"
    report_dir.mkdir()
    (report_dir / "summary.json").write_text("stale", encoding="utf-8")
    (report_dir / "summary.md").write_text("stale", encoding="utf-8")
    (report_dir / "gremlins.json").write_text("stale", encoding="utf-8")
    (report_dir / "html").mkdir()
    (report_dir / "html" / "index.html").write_text("stale", encoding="utf-8")
    raw = root / "coverage" / "gremlins" / "gremlins.json"
    raw.parent.mkdir(parents=True)
    raw.write_text("stale", encoding="utf-8")

    runner = _load_runner()
    runner.clean_reports(root, report_dir)

    assert not (report_dir / "summary.json").exists()
    assert not (report_dir / "summary.md").exists()
    assert not (report_dir / "gremlins.json").exists()
    assert not (report_dir / "html").exists()
    assert not raw.exists()


@pytest.mark.integration
def test_run_streaming_streams_and_captures(tmp_path: Path) -> None:
    """The tool output is echoed while being kept for validation."""
    runner = _load_runner()
    stream = io.StringIO()
    result = runner.run_streaming(
        [sys.executable, "-c", "print('hello')"],
        cwd=tmp_path,
        env=os.environ.copy(),
        stdout=stream,
    )
    assert result.returncode == 0
    assert result.aborted is False
    assert "hello" in result.output
    assert "hello" in stream.getvalue()


@pytest.mark.integration
def test_run_streaming_aborts_on_the_coverage_notice(tmp_path: Path) -> None:
    """A disabled pre-scan is stopped instead of running the whole suite."""
    runner = _load_runner()
    marker = runner.COVERAGE_DISABLED_NOTICE
    code = f"import time; print({marker!r}, flush=True); time.sleep(30)"
    result = runner.run_streaming(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=os.environ.copy(),
        abort_marker=marker,
    )
    assert result.aborted is True
    assert marker in result.output


def test_the_repository_manifest_is_valid() -> None:
    """The checked-in manifest loads against the real source tree."""
    runner = _load_runner()
    manifest = runner.load_manifest(MANIFEST, REPO_ROOT)
    assert {target.name for target in manifest.targets} == {
        "savethread.py",
        "bboxtree.py",
        "unpaper.py",
        "tesseract.py",
        "config.py",
    }
    assert manifest.workers > 0
    assert manifest.coverage_timeout > 0
    assert manifest.mutant_timeout > 0

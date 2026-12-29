"""Run pytest-gremlins over the curated mutation-target manifest.

This is a thin developer-only wrapper around ``pytest-gremlins``. It reads the
targets and run settings from ``dev/mutation-targets.toml``, neutralises the
normal coverage gate, runs the tool with a temporary coverage data file, and
turns the tool's JSON report into ``mutation-report/summary.json`` and
``mutation-report/summary.md``.

The check is advisory: survivors are findings, not a failure. The runner exits
non-zero only when the run itself cannot be trusted (bad manifest or pin,
missing tool, a red baseline, a disabled coverage pre-scan, or an unreadable
report).
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence
    from typing import TextIO

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = Path("dev") / "mutation-targets.toml"
DEFAULT_PIN_FILE = Path("dev") / "mutation-version"
DEFAULT_REPORT_DIR = Path("mutation-report")
SOURCE_ROOT = Path("src") / "scantpaper"
TESTS_ROOT = SOURCE_ROOT / "tests"
GREMLINS_JSON = Path("coverage") / "gremlins" / "gremlins.json"

TOOL = "pytest-gremlins"
COVERAGE_DISABLED_NOTICE = "coverage-guided test selection disabled"
BASELINE_SKIPPED_NOTICE = "skipping mutation testing because"
MAX_SURVIVORS = 20
VERSION_TIMEOUT_SECONDS = 60

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_TOOL = 3
EXIT_RUN = 4
EXIT_REPORT = 5
EXIT_COVERAGE = 6

ALLOWED_MANIFEST_KEYS = frozenset(
    {"targets", "workers", "coverage_timeout", "mutant_timeout"}
)
CATEGORIES = ("killed", "survived", "error", "timeout", "pardoned")
STATUS_CATEGORIES = {
    "zapped": "killed",
    "survived": "survived",
    "error": "error",
    "timeout": "timeout",
}


class MutationError(Exception):
    """A failure that prevents a usable mutation report."""

    def __init__(self, message: str, exit_code: int) -> None:
        """Record the message and the process exit code it maps to."""
        super().__init__(message)
        self.exit_code = exit_code


@dataclass(frozen=True)
class Manifest:
    """The validated target list and run settings from the manifest."""

    targets: tuple[Path, ...]
    workers: int
    coverage_timeout: int
    mutant_timeout: int


@dataclass(frozen=True)
class CommandResult:
    """The captured outcome of the streamed tool run."""

    returncode: int
    output: str
    aborted: bool = False


class Survivor(TypedDict):
    """A surviving mutant named in the summary."""

    file_path: str
    line_number: int
    operator: str
    description: str


@dataclass(frozen=True)
class Summary:
    """The classified mutation outcomes and the surviving mutants."""

    total: int
    killed: int
    survived: int
    error: int
    timeout: int
    pardoned: int
    survivors: list[Survivor]
    files: dict[str, dict[str, int]]


def _empty_counts() -> dict[str, int]:
    """Return a fresh zeroed count for every outcome category."""
    return dict.fromkeys(CATEGORIES, 0)


def _validate_targets(
    raw_targets: Sequence[str],
    root: Path,
    source: Path,
) -> tuple[Path, ...]:
    """Resolve and validate mutation targets, rejecting anything out of scope."""
    package_root = (root / SOURCE_ROOT).resolve()
    tests_root = (root / TESTS_ROOT).resolve()
    targets: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        if not isinstance(raw, str) or not raw.strip():
            message = f"the mutation target in {source} is not a non-empty string"
            raise MutationError(message, EXIT_CONFIG)
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = root / candidate
        target = candidate.resolve()
        if target in seen:
            message = f"the mutation manifest {source} has a duplicate target: {raw}"
            raise MutationError(message, EXIT_CONFIG)
        seen.add(target)
        if not target.is_file():
            message = f"mutation target {target} does not exist"
            raise MutationError(message, EXIT_CONFIG)
        if not target.is_relative_to(package_root):
            message = f"mutation target {target} is outside src/scantpaper"
            raise MutationError(message, EXIT_CONFIG)
        if target.is_relative_to(tests_root):
            message = f"mutation target {target} is test code"
            raise MutationError(message, EXIT_CONFIG)
        if target.suffix != ".py":
            message = f"mutation target {target} is not a Python module"
            raise MutationError(message, EXIT_CONFIG)
        targets.append(target)
    return tuple(targets)


def load_manifest(path: Path, root: Path) -> Manifest:
    """Read the manifest, validate every target and return the run settings."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        message = f"cannot read the mutation manifest {path}: {error}"
        raise MutationError(message, EXIT_CONFIG) from error
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        message = f"the mutation manifest {path} is not valid TOML: {error}"
        raise MutationError(message, EXIT_CONFIG) from error
    unknown = set(data) - ALLOWED_MANIFEST_KEYS
    if unknown:
        message = (
            f"the mutation manifest {path} has unknown key(s): "
            f"{', '.join(sorted(unknown))}"
        )
        raise MutationError(message, EXIT_CONFIG)
    raw_targets = data.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        message = f"the mutation manifest {path} has no targets"
        raise MutationError(message, EXIT_CONFIG)
    settings: dict[str, int] = {}
    for key in ("workers", "coverage_timeout", "mutant_timeout"):
        value = data.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            message = f"the mutation manifest {path} has an invalid {key}: {value!r}"
            raise MutationError(message, EXIT_CONFIG)
        settings[key] = value
    targets = _validate_targets(raw_targets, root, path)
    return Manifest(
        targets=targets,
        workers=settings["workers"],
        coverage_timeout=settings["coverage_timeout"],
        mutant_timeout=settings["mutant_timeout"],
    )


def read_pin(path: Path) -> str:
    """Return the pinned pytest-gremlins version from the dedicated pin file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        message = f"cannot read the mutation pin file {path}: {error}"
        raise MutationError(message, EXIT_CONFIG) from error
    entries: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            message = (
                f"the mutation pin file {path} has an unexpected line: {stripped!r}"
            )
            raise MutationError(message, EXIT_CONFIG)
        tool, version = (part.strip() for part in stripped.split("=", 1))
        if not tool or not version:
            message = f"the mutation pin file {path} has an empty tool or version"
            raise MutationError(message, EXIT_CONFIG)
        entries[tool] = version
    if TOOL not in entries:
        message = f"the mutation pin file {path} does not pin {TOOL}"
        raise MutationError(message, EXIT_CONFIG)
    if len(entries) != 1:
        message = f"the mutation pin file {path} should pin only {TOOL}"
        raise MutationError(message, EXIT_CONFIG)
    return entries[TOOL]


def installed_version() -> str | None:
    """Return the installed pytest-gremlins version, or none when absent."""
    try:
        return importlib.metadata.version(TOOL)
    except importlib.metadata.PackageNotFoundError:
        return None


def build_command(
    manifest: Manifest,
    *,
    root: Path,
    report_dir: Path,
    use_cache: bool,
    use_xvfb: bool,
) -> list[str]:
    """Build the pytest command that runs the mutation tool."""
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=",
        "--gremlins",
        "--gremlin-report=json",
        "--gremlin-report=html",
        "--gremlins-html-dir",
        str(report_dir / "html"),
        "--gremlin-workers",
        str(manifest.workers),
        "--gremlin-coverage-timeout",
        str(manifest.coverage_timeout),
        "--gremlin-mutant-timeout",
        str(manifest.mutant_timeout),
    ]
    if use_cache:
        command.append("--gremlin-cache")
    targets = ",".join(
        str(target.relative_to(root.resolve())) for target in manifest.targets
    )
    command += ["--gremlin-targets", targets, str(TESTS_ROOT)]
    if use_xvfb:
        command = ["xvfb-run", "-a", *command]
    return command


def build_env(
    root: Path,
    coverage_file: Path,
    *,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return the child environment with src/ first and coverage isolated."""
    env = dict(os.environ if base_env is None else base_env)
    env.pop("PYTEST_ADDOPTS", None)
    src = str(root / "src")
    existing = env.get("PYTHONPATH")
    parts = [src]
    if existing is not None and existing != "":
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["COVERAGE_FILE"] = str(coverage_file)
    return env


def should_use_xvfb(env: Mapping[str, str]) -> bool:
    """Return whether the run needs its own Xvfb display."""
    display = env.get("DISPLAY")
    return display is None or display == ""


def xvfb_run_available() -> str | None:
    """Return the xvfb-run executable, or none when it is not installed."""
    return shutil.which("xvfb-run")


def run_streaming(
    command: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    abort_marker: str | None = None,
    stdout: TextIO | None = None,
) -> CommandResult:
    """Run the command, echoing its output while capturing it for validation."""
    stream = stdout if stdout is not None else sys.stdout
    process = subprocess.Popen(
        list(command),
        cwd=cwd,
        env=dict(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,
    )
    output = process.stdout
    if output is None:
        message = "the mutation tool did not provide an output stream"
        raise MutationError(message, EXIT_RUN)
    lines: list[str] = []
    aborted = False
    try:
        for line in output:
            stream.write(line)
            stream.flush()
            lines.append(line)
            if abort_marker is not None and abort_marker in line:
                aborted = True
                with contextlib.suppress(OSError):
                    process.terminate()
                break
        returncode = process.wait()
    finally:
        output.close()
    return CommandResult(returncode=returncode, output="".join(lines), aborted=aborted)


def classify(report: object) -> Summary:
    """Classify every mutant in a pytest-gremlins JSON report."""
    total, results = _report_parts(report)
    counts = _empty_counts()
    files: dict[str, dict[str, int]] = {}
    survivors: list[Survivor] = []
    for raw in results:
        category, file_path, survivor = _classify_result(raw)
        counts[category] += 1
        files.setdefault(file_path, _empty_counts())[category] += 1
        if survivor is not None:
            survivors.append(survivor)
    return Summary(
        total=total,
        killed=counts["killed"],
        survived=counts["survived"],
        error=counts["error"],
        timeout=counts["timeout"],
        pardoned=counts["pardoned"],
        survivors=survivors,
        files=files,
    )


def _report_parts(report: object) -> tuple[int, list[object]]:
    """Return the validated total and result list from a gremlins report."""
    if not isinstance(report, dict):
        message = "the gremlins report is not a JSON object"
        raise MutationError(message, EXIT_REPORT)
    summary_data = report.get("summary")
    results = report.get("results")
    if not isinstance(summary_data, dict):
        message = "the gremlins report has no summary object"
        raise MutationError(message, EXIT_REPORT)
    if not isinstance(results, list):
        message = "the gremlins report has no results list"
        raise MutationError(message, EXIT_REPORT)
    total = summary_data.get("total")
    if not isinstance(total, int) or isinstance(total, bool):
        message = "the gremlins report has no numeric total"
        raise MutationError(message, EXIT_REPORT)
    if total != len(results):
        message = (
            f"the gremlins report total ({total}) does not match its "
            f"results ({len(results)}); a mutant was dropped"
        )
        raise MutationError(message, EXIT_REPORT)
    if total == 0:
        message = "the gremlins report contains no mutants"
        raise MutationError(message, EXIT_REPORT)
    return cast("int", total), cast("list[object]", results)


def _classify_result(raw: object) -> tuple[str, str, Survivor | None]:
    """Return the category, file and survivor entry for one result."""
    if not isinstance(raw, dict):
        message = "a gremlins result is not an object"
        raise MutationError(message, EXIT_REPORT)
    status = raw.get("status")
    if not isinstance(status, str):
        message = "a gremlins result has no status"
        raise MutationError(message, EXIT_REPORT)
    file_path = raw.get("file_path")
    if not isinstance(file_path, str):
        message = "a gremlins result has no file_path"
        raise MutationError(message, EXIT_REPORT)
    category = _category(status)
    if category != "survived":
        return category, file_path, None
    line_number = raw.get("line_number")
    survivor = Survivor(
        file_path=file_path,
        line_number=line_number if isinstance(line_number, int) else 0,
        operator=str(raw.get("operator", "unknown")),
        description=str(raw.get("description", "")),
    )
    return category, file_path, survivor


def _category(status: str) -> str:
    """Return the outcome category the tool recorded for one mutant.

    The verdict is the tool's, never inferred from ``selected_tests``: the JSON
    reporter omits that key for cached results, so its absence says nothing
    about whether a test was selected.
    """
    if status == "pardoned":
        return "pardoned"
    if status not in STATUS_CATEGORIES:
        message = f"unknown status {status!r} in the gremlins report"
        raise MutationError(message, EXIT_REPORT)
    return STATUS_CATEGORIES[status]


def version_of(command: Sequence[str]) -> str:
    """Return the first non-empty line a version command prints."""
    try:
        completed = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            check=False,
            timeout=VERSION_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    output = (completed.stdout + completed.stderr).strip()
    for line in output.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return "unknown"


def record_environment(
    pin_version: str,
    *,
    python_version: str | None = None,
    version_of: Callable[[Sequence[str]], str] = version_of,
) -> dict[str, str]:
    """Record the tool, Python and external-tool versions used by the run."""
    return {
        "pytest_gremlins": pin_version,
        "python": python_version
        if python_version is not None
        else platform.python_version(),
        "ocrmypdf": _safe_version(version_of, ["ocrmypdf", "--version"]),
        "ghostscript": _safe_version(version_of, ["gs", "--version"]),
    }


def _safe_version(
    probe: Callable[[Sequence[str]], str],
    command: Sequence[str],
) -> str:
    """Return a probe's version, or ``unknown`` when the probe cannot run."""
    try:
        return probe(command)
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def clean_reports(root: Path, report_dir: Path) -> None:
    """Remove the previous run's reports so a failure cannot look clean."""
    for path in (
        root / GREMLINS_JSON,
        report_dir / "gremlins.json",
        report_dir / "summary.json",
        report_dir / "summary.md",
    ):
        path.unlink(missing_ok=True)
    shutil.rmtree(report_dir / "html", ignore_errors=True)


@contextlib.contextmanager
def _preserve_coverage(path: Path, backup: Path) -> Generator[None, None, None]:
    """Keep the coverage gate's data file across a tool run that deletes it."""
    existed = path.is_file()
    if existed:
        shutil.copy2(path, backup)
    try:
        yield
    finally:
        if existed:
            path.unlink(missing_ok=True)
            shutil.copy2(backup, path)
        else:
            path.unlink(missing_ok=True)


def _score(summary: Summary) -> float:
    """Return the percentage of scored mutants that were caught."""
    scored = summary.total - summary.pardoned
    if scored <= 0:
        return 0.0
    return round(100.0 * (summary.killed + summary.timeout) / scored, 1)


def _markdown(summary: Summary, environment: Mapping[str, str]) -> str:
    """Render the human-readable summary."""
    lines = [
        "# Mutation testing summary",
        "",
        (
            f"**Environment:** pytest-gremlins {environment['pytest_gremlins']}, "
            f"Python {environment['python']}, OCRmyPDF {environment['ocrmypdf']}, "
            f"Ghostscript {environment['ghostscript']}"
        ),
        "",
        "Compare scores only within one recorded environment.",
        "",
        "| File | Killed | Survived | Error | Timeout | Pardoned | Total |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for file_path in sorted(summary.files):
        counts = summary.files[file_path]
        lines.append(
            f"| `{file_path}` | {counts['killed']} | {counts['survived']} | "
            f"{counts['error']} | {counts['timeout']} | "
            f"{counts['pardoned']} | {sum(counts.values())} |"
        )
    lines += [
        "",
        f"- Total: {summary.total}",
        f"- Killed: {summary.killed}",
        f"- Survived: {summary.survived}",
        f"- Error: {summary.error}",
        f"- Timeout: {summary.timeout}",
        f"- Pardoned: {summary.pardoned}",
        f"- Score: {_score(summary):.1f}%",
        "",
    ]
    if summary.survivors:
        lines += ["## Top survivors", ""]
        for survivor in summary.survivors[:MAX_SURVIVORS]:
            lines.append(
                f"- `{survivor['file_path']}:{survivor['line_number']}` "
                f"`{survivor['operator']}` - {survivor['description']}"
            )
    else:
        lines.append("No unpardoned survivors.")
    lines += [
        "",
        (
            "Survivors are triaged with `# gremlin: pardon[reason] justification`; "
            "blanket file exclusions are not permitted."
        ),
        "",
    ]
    return "\n".join(lines)


def write_reports(
    report_dir: Path,
    raw_text: str,
    summary: Summary,
    environment: Mapping[str, str],
    targets: Sequence[str],
) -> None:
    """Write the copied raw report, the JSON summary and the Markdown summary."""
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "gremlins.json").write_text(raw_text, encoding="utf-8")
    payload = {
        "environment": dict(environment),
        "targets": list(targets),
        "totals": {
            "total": summary.total,
            "killed": summary.killed,
            "survived": summary.survived,
            "error": summary.error,
            "timeout": summary.timeout,
            "pardoned": summary.pardoned,
        },
        "score": _score(summary),
        "clean": summary.survived == 0,
        "files": summary.files,
        "survivors": summary.survivors,
    }
    (report_dir / "summary.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (report_dir / "summary.md").write_text(
        _markdown(summary, environment),
        encoding="utf-8",
    )


def _summary_text(
    summary: Summary,
    environment: Mapping[str, str],
    report_dir: Path,
) -> str:
    """Return the terminal summary printed after a completed run."""
    return (
        f"Mutation run: {summary.total} mutants, {summary.killed} killed, "
        f"{summary.survived} survived, {summary.error} error, "
        f"{summary.timeout} timeout, {summary.pardoned} pardoned; "
        f"score {_score(summary):.1f}%\n"
        f"Environment: pytest-gremlins {environment['pytest_gremlins']}, "
        f"Python {environment['python']}, OCRmyPDF {environment['ocrmypdf']}, "
        f"Ghostscript {environment['ghostscript']}\n"
        f"Report: {report_dir / 'summary.md'}"
    )


def _resolve(root: Path, path: Path) -> Path:
    """Resolve a command-line path relative to the repository root."""
    return path if path.is_absolute() else root / path


def _in_ci(env: Mapping[str, str]) -> bool:
    """Return whether the environment looks like a CI runner."""
    return env.get("CI", "").strip().lower() not in ("", "0", "false", "no")


def _build_parser() -> argparse.ArgumentParser:
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Run pytest-gremlins over the curated target manifest"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root (default: the checkout containing this script)",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=f"Target manifest (default: {DEFAULT_MANIFEST})",
    )
    parser.add_argument(
        "--pin-file",
        type=Path,
        default=DEFAULT_PIN_FILE,
        help=f"Mutation-tool pin file (default: {DEFAULT_PIN_FILE})",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DEFAULT_REPORT_DIR,
        help=f"Report directory (default: {DEFAULT_REPORT_DIR})",
    )
    parser.add_argument(
        "--target",
        action="append",
        default=None,
        help="Mutate this module instead of the manifest list; repeatable",
    )
    return parser


def _prepare(
    manifest_path: Path,
    pin_path: Path,
    report_dir: Path,
    root: Path,
    raw_targets: Sequence[str] | None,
) -> tuple[Manifest, str]:
    """Validate the manifest and pin, and verify the installed tool version."""
    try:
        clean_reports(root, report_dir)
    except OSError as error:
        message = f"cannot clear the previous mutation report: {error}"
        raise MutationError(message, EXIT_CONFIG) from error
    manifest = load_manifest(manifest_path, root)
    if raw_targets is not None:
        manifest = replace(
            manifest,
            targets=_validate_targets(raw_targets, root, manifest_path),
        )
    pin_version = read_pin(pin_path)
    _check_tool(pin_version, pin_path)
    return manifest, pin_version


def _check_tool(pin_version: str, pin_path: Path) -> None:
    """Verify the installed pytest-gremlins version matches the pin."""
    installed = installed_version()
    if installed is None:
        message = (
            f"{TOOL} is not installed; install {TOOL}=={pin_version} "
            "in a dedicated environment"
        )
        raise MutationError(message, EXIT_TOOL)
    if installed != pin_version:
        message = f"installed {TOOL} is {installed}, but {pin_path} pins {pin_version}"
        raise MutationError(message, EXIT_TOOL)


def _run_check(
    manifest: Manifest,
    pin_version: str,
    *,
    root: Path,
    report_dir: Path,
) -> tuple[Summary, dict[str, str]]:
    """Run the tool and return the classified summary and environment."""
    with tempfile.TemporaryDirectory(prefix="scantpaper-mutation-") as temporary:
        env = build_env(root, Path(temporary) / "coverage")
        use_xvfb = should_use_xvfb(env)
        if use_xvfb and xvfb_run_available() is None:
            message = "DISPLAY is unset and xvfb-run is not installed"
            raise MutationError(message, EXIT_RUN)
        command = build_command(
            manifest,
            root=root,
            report_dir=report_dir,
            use_cache=not _in_ci(env),
            use_xvfb=use_xvfb,
        )
        try:
            with _preserve_coverage(
                root / ".coverage",
                Path(temporary) / "gate.coverage",
            ):
                result = _run_command(command, root=root, env=env)
        except OSError as error:
            message = f"cannot preserve the coverage data file: {error}"
            raise MutationError(message, EXIT_RUN) from error
    _check_result(result)
    raw_path = root / GREMLINS_JSON
    raw_text = _read_report(raw_path)
    raw_report = _parse_report(raw_text, raw_path)
    summary = classify(raw_report)
    environment = record_environment(pin_version)
    targets = [str(target.relative_to(root)) for target in manifest.targets]
    _write_report(report_dir, raw_text, summary, environment, targets)
    raw_path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        raw_path.parent.rmdir()
    return summary, environment


def _run_command(
    command: Sequence[str],
    *,
    root: Path,
    env: Mapping[str, str],
) -> CommandResult:
    """Run the mutation tool, converting a launch failure into a run error."""
    try:
        return run_streaming(
            command,
            cwd=root,
            env=env,
            abort_marker=COVERAGE_DISABLED_NOTICE,
        )
    except OSError as error:
        message = f"cannot start the mutation tool: {error}"
        raise MutationError(message, EXIT_RUN) from error


def _check_result(result: CommandResult) -> None:
    """Reject a run whose tool outcome cannot back a report."""
    if result.aborted or COVERAGE_DISABLED_NOTICE in result.output:
        message = (
            "coverage-guided test selection was disabled; the run would "
            "execute the whole suite for every mutant"
        )
        raise MutationError(message, EXIT_COVERAGE)
    if BASELINE_SKIPPED_NOTICE in result.output:
        message = (
            "the mutation tool skipped the run because the baseline suite was not green"
        )
        raise MutationError(message, EXIT_RUN)
    if result.returncode != 0:
        message = (
            f"pytest exited with status {result.returncode}; the baseline "
            "suite or the mutation tool failed"
        )
        raise MutationError(message, EXIT_RUN)


def _read_report(path: Path) -> str:
    """Read the raw gremlins report, converting an I/O failure."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        message = f"cannot read the gremlins report {path}: {error}"
        raise MutationError(message, EXIT_REPORT) from error


def _parse_report(text: str, path: Path) -> object:
    """Parse the raw gremlins report, converting a JSON failure."""
    try:
        return json.loads(text)
    except ValueError as error:
        message = f"the gremlins report {path} is not JSON: {error}"
        raise MutationError(message, EXIT_REPORT) from error


def _write_report(
    report_dir: Path,
    raw_text: str,
    summary: Summary,
    environment: Mapping[str, str],
    targets: Sequence[str],
) -> None:
    """Write the report files, converting an I/O failure."""
    try:
        write_reports(report_dir, raw_text, summary, environment, targets)
    except OSError as error:
        message = f"cannot write the mutation report: {error}"
        raise MutationError(message, EXIT_REPORT) from error


def main(argv: Sequence[str] | None = None) -> int:
    """Run the mutation check and return a process exit code."""
    args = _build_parser().parse_args(argv)
    root = args.root.resolve()
    manifest_path = _resolve(root, args.manifest)
    pin_path = _resolve(root, args.pin_file)
    report_dir = _resolve(root, args.report_dir)
    try:
        manifest, pin_version = _prepare(
            manifest_path,
            pin_path,
            report_dir,
            root,
            args.target,
        )
        summary, environment = _run_check(
            manifest,
            pin_version,
            root=root,
            report_dir=report_dir,
        )
    except MutationError as error:
        print(f"[FAIL] {error}", file=sys.stderr)
        return error.exit_code
    print(_summary_text(summary, environment, report_dir))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

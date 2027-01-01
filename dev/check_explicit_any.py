"""Fail when a change adds an explicit ``typing.Any`` occurrence.

``ruff``'s ANN401 only rejects a bare ``Any`` in a function signature, and ty
has no explicit-Any rule, so ``cast("Any", ...)``, ``dict[str, Any]`` and
attribute annotations drifted in while the ty rule blacklist was ratcheted
down. This gate counts those shapes with ``ast``, compares them with the
recorded per-file baseline and fails on any increase. Existing occurrences
are sanctioned by the baseline until a deliberate cleanup lowers it.

    python3 dev/check_explicit_any.py
    python3 dev/check_explicit_any.py --update   # re-record the baseline

Exit codes: 0 clean, 1 regression, 2 unreadable baseline or sources.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = REPO_ROOT / "dev" / "explicit-any-baseline.json"
SOURCE_ROOTS = ("src", "dev")
ANY_TOKEN = re.compile(r"\bAny\b")
SHAPES = ("bare", "cast", "type-argument")


class CheckError(Exception):
    """Raised when the recorded baseline cannot be read or trusted."""


def _is_any(node: ast.AST) -> bool:
    """Return whether ``node`` names ``Any`` or ``typing.Any``."""
    return (isinstance(node, ast.Name) and node.id == "Any") or (
        isinstance(node, ast.Attribute) and node.attr == "Any"
    )


def _has_any_string(value: object) -> bool:
    """Return whether a stringised type contains ``Any``."""
    return isinstance(value, str) and bool(ANY_TOKEN.search(value))


def _is_cast_with_any(call: ast.Call) -> bool:
    """Return whether ``call`` is ``cast("...Any...", ...)``."""
    func = call.func
    if isinstance(func, ast.Name):
        name = func.id
    elif isinstance(func, ast.Attribute):
        name = func.attr
    else:
        return False
    return (
        name == "cast"
        and bool(call.args)
        and isinstance(call.args[0], ast.Constant)
        and _has_any_string(call.args[0].value)
    )


def _annotations(tree: ast.AST) -> Iterator[ast.expr]:
    """Yield every argument, return, variable and class-base annotation."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args
            for arg in (
                *arguments.posonlyargs,
                *arguments.args,
                *arguments.kwonlyargs,
                arguments.vararg,
                arguments.kwarg,
            ):
                if arg is not None and arg.annotation is not None:
                    yield arg.annotation
            if node.returns is not None:
                yield node.returns
        elif isinstance(node, ast.AnnAssign):
            yield node.annotation
        elif isinstance(node, ast.ClassDef):
            yield from node.bases


def _any_sites(expr: ast.expr) -> tuple[int, int]:
    """Return the bare and type-argument ``Any`` counts in an annotation."""
    bare = 0
    type_argument = 0
    stack: list[tuple[ast.AST, bool]] = [(expr, False)]
    while stack:
        node, inside = stack.pop()
        if _is_any(node) or (
            isinstance(node, ast.Constant) and _has_any_string(node.value)
        ):
            if inside:
                type_argument += 1
            else:
                bare += 1
            continue
        child_inside = inside or isinstance(node, ast.Subscript)
        stack.extend((child, child_inside) for child in ast.iter_child_nodes(node))
    return bare, type_argument


def count_file(tree: ast.AST) -> dict[str, int]:
    """Return the non-zero shape counts for one parsed module."""
    counts = {"bare": 0, "cast": 0, "type-argument": 0}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_cast_with_any(node):
            counts["cast"] += 1
    for annotation in _annotations(tree):
        bare, type_argument = _any_sites(annotation)
        counts["bare"] += bare
        counts["type-argument"] += type_argument
    return {shape: total for shape, total in counts.items() if total}


def iter_source_files(root: Path = REPO_ROOT) -> list[Path]:
    """Return ``*.py`` under ``src/`` and ``dev/``, sorted and root-relative."""
    return sorted(
        path.relative_to(root)
        for name in SOURCE_ROOTS
        for path in (root / name).rglob("*.py")
        if not any(
            part.startswith(".") or part == "__pycache__"
            for part in path.relative_to(root).parts
        )
    )


def scan(root: Path) -> dict[str, dict[str, int]]:
    """Return per-file shape counts for sources with any occurrence."""
    counts: dict[str, dict[str, int]] = {}
    for relative in iter_source_files(root):
        source = (root / relative).read_text(encoding="utf-8")
        found = count_file(ast.parse(source, filename=str(relative)))
        if found:
            counts[relative.as_posix()] = found
    return counts


def read_baseline(path: Path) -> dict[str, dict[str, int]]:
    """Read and validate the recorded per-file baseline."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        message = f"cannot read baseline {path}: {error}"
        raise CheckError(message) from error
    if not isinstance(payload, dict):
        message = f"baseline {path} is not an object"
        raise CheckError(message)
    baseline: dict[str, dict[str, int]] = {}
    for file, entry in payload.items():
        if not isinstance(file, str) or not isinstance(entry, dict):
            message = f"baseline {path} has an invalid entry for {file!r}"
            raise CheckError(message)
        counts: dict[str, int] = {}
        for shape, value in entry.items():
            if (
                shape not in SHAPES
                or not isinstance(value, int)
                or isinstance(value, bool)
                or value < 0
            ):
                message = f"baseline {path} has an invalid {file!r}/{shape!r} value"
                raise CheckError(message)
            if value:
                counts[shape] = value
        baseline[file] = counts
    return baseline


def write_baseline(path: Path, counts: dict[str, dict[str, int]]) -> None:
    """Write the measured counts as sorted, reviewable JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(counts, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def compare(
    counts: dict[str, dict[str, int]], baseline: dict[str, dict[str, int]]
) -> tuple[list[str], list[str]]:
    """Return regression messages and ratchet advisories for both file sets."""
    errors: list[str] = []
    advisories: list[str] = []
    for file in sorted(set(counts) | set(baseline)):
        current = counts.get(file, {})
        recorded = baseline.get(file, {})
        new_file = file not in baseline
        for shape in SHAPES:
            now = current.get(shape, 0)
            was = recorded.get(shape, 0)
            if now > was:
                suffix = " (new file)" if new_file else ""
                errors.append(f"{file}: {shape} {now} exceeds baseline {was}{suffix}")
            elif now < was:
                advisories.append(
                    f"[RATCHET] {file}: {shape} {now} is below baseline {was}; "
                    f"lower it to {now}."
                )
    return errors, advisories


def build_report(
    state: str,
    counts: dict[str, dict[str, int]],
    errors: list[str],
    advisories: list[str],
) -> dict[str, object]:
    """Assemble the report the workflow can consume as JSON."""
    total = sum(sum(entry.values()) for entry in counts.values())
    summary = (
        f"Explicit Any: {total} occurrences in {len(counts)} files; "
        f"{len(errors)} regression(s)."
    )
    return {
        "state": state,
        "counts": counts,
        "errors": errors,
        "advisories": advisories,
        "summary": summary,
    }


def _emit_error(message: str, *, as_json: bool) -> int:
    """Report an undeterminable state and return its exit status."""
    if as_json:
        print(
            json.dumps(
                build_report("error", {}, [message], []), indent=2, sort_keys=True
            )
        )
    else:
        print(f"[FAIL] {message}")
    return 2


def main(argv: list[str] | None = None) -> int:
    """Fail when explicit ``Any`` usage exceeds the recorded baseline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root to scan (default: the repository of this script)",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=DEFAULT_BASELINE,
        help="Recorded baseline JSON (default: dev/explicit-any-baseline.json)",
    )
    parser.add_argument("--json", action="store_true", help="Emit the report as JSON")
    parser.add_argument(
        "--update", action="store_true", help="Re-record the measured baseline"
    )
    args = parser.parse_args(argv)

    try:
        counts = scan(args.root)
    except (OSError, SyntaxError) as error:
        return _emit_error(f"cannot scan {args.root}: {error}", as_json=args.json)

    if args.update:
        write_baseline(args.baseline, counts)
        total = sum(sum(entry.values()) for entry in counts.values())
        print(
            f"Wrote baseline {args.baseline}: {total} occurrences "
            f"in {len(counts)} files."
        )
        return 0

    try:
        baseline = read_baseline(args.baseline)
    except CheckError as error:
        return _emit_error(str(error), as_json=args.json)

    errors, advisories = compare(counts, baseline)
    report = build_report(
        "regression" if errors else "clean", counts, errors, advisories
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for error in errors:
            print(f"[FAIL] {error}")
        for advisory in advisories:
            print(advisory)
        print(report["summary"])
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

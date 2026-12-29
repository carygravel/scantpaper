"""Tests for the scheduled mutation-testing workflow."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "mutation-check.yml"


def _workflow() -> str:
    """Return the workflow text."""
    return WORKFLOW.read_text(encoding="utf-8")


def test_the_workflow_exists() -> None:
    """The scheduled check has a workflow file."""
    assert WORKFLOW.is_file()


def test_the_workflow_runs_weekly_and_on_demand() -> None:
    """A weekly schedule and a manual dispatch trigger the run."""
    text = _workflow()
    assert "workflow_dispatch:" in text
    assert re.search(r"- cron: '[^']+ [^']+ \* \* 1'", text)


def test_the_workflow_may_write_issues() -> None:
    """The rolling-issue step needs issues: write."""
    assert "issues: write" in _workflow()


def test_the_workflow_uses_the_pinned_environment() -> None:
    """The runner image and interpreter are pinned for comparability."""
    text = _workflow()
    assert "runs-on: ubuntu-26.04" in text
    assert "sys.version_info[:2] == (3, 14)" in text


def test_the_workflow_installs_the_application_test_dependencies() -> None:
    """The GTK, SANE, Tesseract and PDF tools the suite needs are present."""
    text = _workflow()
    for package in (
        "gir1.2-gtk-4.0",
        "gobject-introspection",
        "jbig2",
        "python3-gi",
        "python3-sane",
        "python3-tesserocr",
        "tesseract-ocr-eng",
        "tesseract-ocr-deu",
        "unpaper",
        "xvfb",
    ):
        assert package in text, package


def test_the_workflow_installs_the_pinned_mutation_tool() -> None:
    """The report records the same pin a local run installs."""
    text = _workflow()
    assert "dev/mutation-version" in text
    assert "pytest-gremlins==" in text


def test_the_workflow_runs_the_repository_runner() -> None:
    """The workflow uses the shared runner rather than duplicating it."""
    text = _workflow()
    assert "dev/run_mutations.py" in text
    assert "mutation-report" in text


def test_the_workflow_publishes_the_job_summary() -> None:
    """Every run leaves a conclusion on the job page."""
    text = _workflow()
    assert "GITHUB_STEP_SUMMARY" in text
    assert "mutation-report/summary.md" in text


def test_the_workflow_uploads_every_report_form() -> None:
    """The JSON, Markdown and HTML reports are kept as artifacts."""
    text = _workflow()
    assert "actions/upload-artifact@" in text
    assert "summary.json" in text
    assert "summary.md" in text
    assert "mutation-report/html/" in text


def test_the_workflow_keeps_one_rolling_issue() -> None:
    """The run creates, edits or closes one labelled issue."""
    text = _workflow()
    assert 'label="mutation-testing"' in text
    assert "gh label create" in text
    assert "gh issue list" in text
    assert "gh issue create" in text
    assert "gh issue edit" in text
    assert "gh issue close" in text
    assert "--body-file mutation-report/summary.md" in text


def test_the_issue_is_not_updated_when_the_run_fails() -> None:
    """A failed run must not leave a clean-looking issue update."""
    text = _workflow()
    issue_step = text.split("Report findings in a single issue", 1)[1]
    assert "if: success()" in issue_step
    assert "if: always()" not in issue_step


def test_the_check_step_keeps_the_runner_exit_status() -> None:
    """Piping the runner through tee must not hide a failed run."""
    text = _workflow()
    check_step = text.split("- name: Run the mutation check", 1)[1].split(
        "- name: Publish the job summary", 1
    )[0]
    assert "set -o pipefail" in check_step
    assert "python3 dev/run_mutations.py | tee mutation-run.log" in check_step
    issue_step = text.split("Report findings in a single issue", 1)[1]
    assert "if: success()" in issue_step

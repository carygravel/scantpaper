# Tasks

## 1. Workflow image and guard

- [x] 1.1 Change `.github/workflows/mutation-check.yml` to
      `runs-on: ubuntu-26.04`, update the pin comment, and change the
      interpreter guard to `sys.version_info[:2] == (3, 14)`; update
      `dev/tests/test_mutation_workflow.py` to assert the new image and
      guard; verify the workflow tests pass and the YAML parses.

## 2. Documentation

- [x] 2.1 Document the workflow's image and Python version in
      `CONTRIBUTING.md`, including that scores are compared only within
      one recorded environment; verify the Markdown line-length test.

## 3. Integration checks

- [x] 3.1 Run `ruff check .`, `ruff format --check .`, `ty check .`, the
      three `openspec validate` commands and `pytest`; verify all pass.

## Follow-up

- Push a branch, run the workflow with `workflow_dispatch`, and record the
  first `ubuntu-26.04` / Python 3.14 baseline, confirming every
  distribution package in the install step exists on the new image.
- Archive this change once the workflow edit and local verification are
  complete; the first remote run is tracked as follow-up prose, not an
  open task.

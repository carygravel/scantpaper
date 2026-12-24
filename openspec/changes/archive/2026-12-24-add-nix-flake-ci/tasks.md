# Tasks

## 1. Upstream test-helper portability

- [x] 1.1 Change `_run()` in `src/scantpaper/tests/test_fail_on_skip.py` to prepend `REPO_ROOT/src` to any existing `PYTHONPATH` instead of replacing it; add a regression test asserting an existing entry is preserved after the repository path and verify `test_fail_on_skip.py` passes.
- [x] 1.2 Confirm the fail-on-skip helper still passes under the other callers by running `pytest src/scantpaper/tests/test_fail_on_skip.py -q`.

## 2. Flake and Nix package recipe

- [x] 2.1 Add `flake.nix` pinning `nixpkgs` (`nixos-unstable`), exposing `scantpaper`/`default` packages and a `checks` entry for `x86_64-linux` and `aarch64-linux`, plus an `nixfmt-rfc-style` formatter; generate and commit `flake.lock`, and verify `nix flake show` lists the expected outputs.
- [x] 2.2 Add `packaging/nix/package.nix` with GTK4 wrapping, the `pyproject.toml` version source, runtime tool wrapping, the patched 2.9.2 `python-sane`, metadata/translation generation, full payload installation, and the Nix sandbox pytest setup with fail-on-skip and the documented exclusions.
- [x] 2.3 Add `src/scantpaper/tests/test_packaging_nix.py` asserting the flake outputs, version source and absence of a hard-coded version, runtime tool list, python-sane patch, metadata command order, payload items and disabled test paths; extend `dev/tests/test_packaging_ledger_path.py` to cover `packaging/nix/package.nix`; verify both test files pass.
- [x] 2.4 Add `packaging/nix/README.md` describing the recipe layout, the local changes from nixpkgs PR #588469 and the upstream test fixes, and verify the packaging test asserts those notes are present.
- [x] 2.5 Build the package with `nix build .#scantpaper -L` and verify the test suite runs with fail-on-skip, the installed payload contains joined metadata, compiled locales, icons, README and man page, and `result/bin/scantpaper --version` reports the `pyproject.toml` version.
- [x] 2.6 Verify flake formatting and checks with `nix fmt -- --check` (or the pinned `nixfmt --check`) and `nix flake check`.

## 3. CI workflow

- [x] 3.1 Add `.github/workflows/nix.yml` with `push`, `pull_request` and `workflow_dispatch` (optional `source_ref`) triggers that check out the selected ref, install Nix, run the flake package build and a Nix formatting check, and contain no artifact upload or release publishing steps.
- [x] 3.2 Add workflow contract tests in `src/scantpaper/tests/test_packaging_nix.py` asserting the triggers, `source_ref` handling, selected-ref checkout, `nix build` invocation and absence of `upload-artifact`/release actions; parse the YAML or assert the required strings and verify the tests pass.

## 4. Installation documentation

- [x] 4.1 Add a Nix installation section to `README.md` documenting `nix profile install github:carygravel/scantpaper`, the NixOS flake-input/`environment.systemPackages` example, `hardware.sane.enable` and scanner group setup, and that CI publishes no binary so ScantPaper and patched `python-sane` build locally while dependencies come from `cache.nixos.org`.
- [x] 4.2 Add documentation tests asserting the README commands, local-build caveat and NixOS scanner setup, and verify `pytest src/scantpaper/tests/test_packaging_nix.py` passes.

## 5. Integration and quality gates

- [x] 5.1 Run the full `pytest`, `ruff check .`, `ruff format --check .` and `ty check .`, and verify the coverage gate and `python3 dev/check_test_coverage.py` report no new uncovered lines.
- [x] 5.2 Run the OpenSpec gates: `openspec validate --specs --strict --no-interactive`, `openspec validate --archived --no-interactive`, `openspec validate --changes --strict --no-interactive`, `python3 dev/check_change_archive.py` and `python3 dev/check_generated_instructions.py`.
- [x] 5.3 Re-run `nix build .# -L` after the final changes and inspect `.github/workflows/nix.yml` to confirm it still performs no publishing.

## Workflow follow-up

- Archive this change in the commit that ticks the last task, per AGENTS.md.
- Share the recipe differences and the PYTHONPATH test fix with the nixpkgs PR #588469 maintainer.

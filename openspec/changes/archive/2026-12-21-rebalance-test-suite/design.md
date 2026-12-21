# Design

## Context

See `proposal.md` - Why for the measurements. The suite currently mixes pure
helper tests with GTK widget, main-loop, worker-thread, SQLite, real-tool, and
subprocess tests inside the same modules. A single marker (`slow`) covers only
seven real-toolchain canaries, so there is no practical fast lane. Expensive
behaviour also lives in widget and worker classes, making the integration test
the easiest path to exercise it.

## Goals / Non-Goals

**Goals:**

- Make the fast lane real and measurable: unmarked tests run without GTK
  windows, worker threads, SQLite, external tools, or subprocesses.
- Move logic tests down the pyramid without weakening the 99% coverage gate,
  the test-code statement audit, or the partial-branch ratchets.
- Make test teardown clean and deterministic so runtime no longer depends on
  what ran earlier in the session.
- Keep the complete `pytest` run and the existing `slow` canary contract.

**Non-Goals:**

- Parallelising with pytest-xdist; GTK/Xvfb global state makes that a separate
  change.
- Removing all integration tests or avoiding real-tool tests entirely; wiring
  and toolchain fidelity still need them.
- Changing application behaviour or user-facing features.
- Changing the coverage threshold or allowing `noqa`/ignore suppressions.

## Decisions

### D1: Add an `integration` marker, keep `slow` for canaries

Every test that needs a display/window/main loop, live worker thread, SQLite
session, external tool, or subprocess gets `@pytest.mark.integration`. Real
toolchain canaries keep `@pytest.mark.slow` and are also marked `integration`.
The default `pytest` invocation runs everything; `pytest -m "not integration"`
is the fast lane and `pytest -m slow` still selects canaries.

Alternatives considered: reuse `slow` for all heavy tests (breaks the
existing canary-only meaning and makes `-m slow` huge); separate directories
(moves files unnecessarily and hides layer classification from test code).
The marker keeps the contract visible beside each test and requires no move.

### D2: Extract pure seams from widget and worker classes

Move policy, validation, formatting, state transitions, and decision logic
out of GTK/thread classes into plain modules or controllers, then test those
directly. Target order:

1. Scan dialog policy: option coercion and convergence, profile application,
   paper-size rules, flatbed page limits, page-count and busy-state rules from
   `dialog/scan.py` and `dialog/sane.py`. Keep widget/signal tests as
   integration.
2. Save/import orchestration: sequencing, metadata, progress, cancellation,
   and format decisions in `savethread.py` and `importthread.py` behind a
   substituted external-tool boundary; keep a small real-tool canary set.
3. Window action/state: menu/action dispatch and state tracking that does not
   need rendering, pulled out of `ApplicationWindow`; wire it into the window
   and test callbacks with lightweight collaborators.
4. Canvas and geometry: bbox, navigation, hit-testing, and layout calculations
   out of `Canvas`; keep Cairo/render/widget tests as integration.

Alternatives considered: only marking existing tests (leaves shape and cost
unchanged); mocking widgets in place (still builds the widget tree and
main-loop harness). Extraction is what reduces both cost and brittleness.

### D3: Reuse existing patterns and keep assertions at the right boundary

Follow the existing good examples: `metadata.py` has pure logic with unit
tests; `docthread.py` handlers are already callable synchronously and are the
model for save/import orchestration; `TestOcrmypdfVersionGate` substitutes
inputs instead of running a converter. Mock the external-tool boundary, not
the whole worker, so orchestration and coverage remain real.

Persisted SQLite behaviour stays an integration test where storage semantics
are the subject; pure transforms and policy extracted from those handlers are
unit-tested.

### D4: Fix teardown and waiting before extraction

`BaseThread._release_sources()` currently schedules cleanup with
`GLib.idle_add()`, retaining the thread and its pipe descriptors until some
later main loop runs. Release sources and close descriptors without a stranded
idle callback (or make the cleanup weak-reference-safe), and ensure fixtures
destroy widgets/threads they create. Replace fixed sleeps and timeout-as-pass
waits in `test_dialog_scan.py`, `test_docthread.py`, and tests using
`mainloop_with_timeout`/`_pump_until` with event- or callback-driven waits that
fail promptly with diagnostics. Make integration fixtures use module scope
only where state isolation permits, or prefer worker doubles for tests that do
not need a live SANE thread.

### D5: Measure before and after each phase

Record baseline timings and marker counts before changing test placement, then
after each phase run `pytest -m "not integration"` and the full `pytest` with
coverage and `dev/check_test_coverage.py`. A phase is complete only when the
coverage gate and audit remain green and the fast lane's wall time and
unmarked count move in the expected direction.

## Risks / Trade-offs

- Marking a test `integration` by mistake hides it from local fast runs →
  keep the default CI run complete and add a validation test/check that
  unmarked tests do not spawn subprocesses or construct GTK windows.
- Extraction changes shipped code → land one module seam at a time, keep the
  existing tests green while migrating them, and keep coverage/partial-branch
  ratchets unchanged.
- Over-marking leaves an empty fast lane → track unmarked test count and fast
  lane wall time per phase; do not mark a pure test merely to make a run green.
- Safe wait replacements can expose genuinely flaky timing → prefer explicit
  events/callbacks and bounded failures over longer sleeps.
- Test cleanup changes can affect background-thread behaviour → cover the
  release path with unit tests in `test_basethread.py` and keep the existing
  lifecycle/async tests green.

## Migration Plan

1. Add marker configuration, classify tests, and fix teardown/deterministic
   waits; verify the fast lane and full suite.
2. Extract and migrate tests module by module in the order above, checking
   coverage/audit after each module.
3. Update testing documentation and run all OpenSpec, lint, type, test, and
   audit gates.

Rollback is per phase: markers and marker classification can land separately
from each extracted seam, and each seam can be reverted with its tests without
affecting application behaviour.

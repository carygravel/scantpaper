# test-suite-pyramid Specification

## Purpose

Defines how the test suite separates the fast unit layer from marked
integration tests, how developers select the fast lane, and how behaviour is
tested at the lowest layer that can observe it.

## Requirements

### Requirement: A fast lane excludes integration tests

Tests that require a GTK display or window, a main loop, live worker threads,
a SQLite session, an external tool, or a subprocess SHALL carry the
`integration` marker. Unmarked tests SHALL be runnable without those
facilities. The default `pytest` invocation SHALL run both layers.

#### Scenario: Fast lane runs only unmarked tests

- **WHEN** a developer runs `pytest -m "not integration"`
- **THEN** no test carrying the `integration` marker is executed
- **AND** the unmarked tests still run

#### Scenario: Default run includes both layers

- **WHEN** `pytest` runs without a marker selection
- **THEN** both unmarked and integration-marked tests are executed

### Requirement: Real-toolchain canaries stay explicitly selectable

A test that proves fidelity against the real external toolchain SHALL retain
the `slow` marker and SHALL remain selected explicitly by the marker
contract. It MAY also carry the `integration` marker.

#### Scenario: Canary selection is unchanged

- **WHEN** a developer runs `pytest -m slow`
- **THEN** the real-toolchain canaries run

#### Scenario: Fast lane excludes canaries

- **WHEN** a developer runs `pytest -m "not integration"`
- **AND** every canary carries the `integration` marker
- **THEN** no real-toolchain canary runs

### Requirement: Behaviour is tested at the lowest observing layer

A behaviour that does not depend on a GTK widget, event loop, worker thread,
SQLite session, or external tool SHALL be tested without constructing those
objects. Policy, validation, formatting, state transitions, and decision logic
SHALL therefore be exercised through plain-Python interfaces.

#### Scenario: Dialog policy runs without a dialog

- **WHEN** scan option, profile, paper-size, or page-count policy is tested
- **THEN** the test runs without constructing a GTK dialog or starting a
  worker thread

#### Scenario: Save and import orchestration is substituted at the tool boundary

- **WHEN** save or import sequencing, metadata, progress, or cancellation
  behaviour is tested
- **THEN** the test substitutes the external-tool boundary and does not spawn
  a document converter

#### Scenario: Window action state is tested without a window

- **WHEN** application action dispatch or state tracking that does not need
  widget rendering is tested
- **THEN** the test does not construct an application window

### Requirement: Test teardown releases worker resources

When a test finishes, every worker thread it created SHALL stop or be
cleaned up without leaving a live thread, an unclosed worker pipe, or a
pending resource-release source that retains the thread object. Retained
thread objects SHALL NOT accumulate across tests.

#### Scenario: A finished test leaves no live worker

- **WHEN** a test that created a worker thread completes
- **THEN** the worker is no longer alive after teardown

#### Scenario: Cleanup does not depend on a later main loop

- **WHEN** a test creates and stops a worker without running a GLib main loop
  afterwards
- **THEN** the worker's GLib sources, pipe descriptors, and object reference
  are released without waiting for another test to pump the loop

### Requirement: Waiting synchronizes on observable conditions

A test SHALL synchronize on an event, callback, signal, or condition rather
than sleeping for a fixed interval or waiting for a full timeout to expire.
A bounded wait SHALL fail with a diagnostic when its condition is not met
instead of silently continuing. Bounded waits SHALL use shared budgets: a
short budget for in-process event waits and a generous budget for waits on
real external tools or subprocesses. A test that exercises timeout behaviour
MAY pass an explicit short timeout.

#### Scenario: Trigger synchronization uses an event

- **WHEN** a test needs to wait for another thread to enter a section
- **THEN** it waits on the event that marks that state rather than sleeping
  for a fixed duration

#### Scenario: Event-loop wait ends on the condition

- **WHEN** a test pumps a main loop until a callback or signal arrives
- **THEN** the loop quits as soon as that callback or signal runs
- **AND** an unmet condition fails the test rather than consuming a fixed
  timeout as a passing wait

#### Scenario: In-process wait uses the short budget

- **WHEN** a test waits for a callback, signal, or condition that does not
  run an external tool or subprocess
- **THEN** the wait uses the shared short budget

#### Scenario: Real-tool wait uses the generous budget

- **WHEN** a test waits for a completion callback after a real external tool
  or subprocess
- **THEN** the wait uses the shared generous budget rather than a short
  in-process cap

#### Scenario: A deliberate timeout test keeps an explicit short wait

- **WHEN** a test's subject is that a wait expires
- **THEN** it MAY pass an explicit short timeout without changing the shared
  budgets

### Requirement: Testing documentation names the layers

The testing documentation in `README.md` and `AGENTS.md` SHALL name the
`integration` and `slow` markers, explain when a test belongs in the fast
unit layer or the integration layer, and show both default and fast-lane
pytest commands. It SHALL also explain the shared wait budgets for in-process
and real-tool waits and state that pytest's per-test limit remains the
last-resort hang killer.

#### Scenario: Contributor finds where a test belongs

- **WHEN** a contributor reads the testing documentation
- **THEN** it states that unmarked tests are fast unit tests and that tests
  needing GTK, threads, SQLite, tools, or subprocesses are marked
  `integration`
- **AND** it shows `pytest -m "not integration"` as the fast lane

#### Scenario: Contributor finds the wait-budget rules

- **WHEN** a contributor reads the testing documentation
- **THEN** it explains the short in-process and generous real-tool wait
  budgets
- **AND** it states that a test exercising timeout behaviour may use an
  explicit short timeout
- **AND** it states that pytest's per-test limit remains the last-resort hang
  killer

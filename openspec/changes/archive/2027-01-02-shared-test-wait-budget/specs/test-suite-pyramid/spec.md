# Spec Delta

## MODIFIED Requirements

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

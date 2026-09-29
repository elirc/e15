> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../../../astraupskill/README.md) for the improved implementation.

# What This File Is For

`tests/test_mvp.py` is the repo's high-signal integration test file. It exercises the app through HTTP requests instead of unit-testing isolated helpers.

This file is primarily:
- an executable specification
- an integration test suite
- a guide to the system's most important invariants

# Why This File Matters

For a junior developer, test files like this are valuable because they show not just how the code works, but what behavior the codebase currently cares enough to protect.

Studying it teaches:
- how to read tests as product intent
- which flows are considered risky
- how to design concise end-to-end style tests in a small app

# Key Exports / Main Units

- `client()` fixture
  Rebuilds the app test environment around a fresh SQLite database and empty upload directory.
- `login(...)`
  Small helper for authenticated test flows.
- `test_ticket_lifecycle_transitions(...)`
  Covers create, reply, pending, resolved, and closed transitions.
- `test_permission_boundaries(...)`
  Covers customer/staff separation and light-agent reply restrictions.
- `test_internal_note_isolation(...)`
  Protects the staff-only nature of internal notes.
- `test_sla_pause_and_resume_behavior(...)`
  Verifies SLA fields pause and resume around pending/open changes.
- `test_automation_rule_execution(...)`
  Verifies the seeded billing automation.
- `test_duplicate_ingestion_is_idempotent(...)`
  Verifies duplicate external email payloads do not create duplicate tickets.

# How It Works

The tests intentionally go through `TestClient(app)` rather than calling service helpers directly. That is important because it validates the real stack:
- startup
- routing
- auth
- service logic
- DB behavior
- serialization

The fixture clears the on-disk SQLite DB and upload directory before each test, then lets the app startup code recreate schema and seed data. That means each test runs against a known baseline.

Notable testing pattern:
- Each test focuses on one invariant-rich user story rather than many tiny assertions about internals.
- This gives better confidence for an app of this size than writing lots of narrow unit tests.

# How It Connects To Other Files

Inbound relationships:
- Pytest discovers and runs this file.

Outbound relationships:
- Imports `app.main.app` and interacts with it via FastAPI's `TestClient`.
- Depends on startup behavior in `app/main.py` and seeding in `app/services.py`.
- Verifies behavior implemented across `app/models.py`, `app/services.py`, `app/security.py`, and route logic.

Important contracts:
- Seeded demo credentials and integration token must stay aligned with the tests.
- Portal/staff route behavior must continue to respect the same permission and visibility rules.

# Important Design Choices

- Integration-heavy over unit-heavy
  Good fit for a compact app where the interesting bugs are often at boundaries, not inside single pure functions.

- Fresh on-disk DB per test
  Slightly slower, but closer to real app behavior than mocking the ORM heavily.

- Behavior-oriented assertions
  The tests assert business outcomes like "internal notes are not exposed" instead of implementation details.

# Things A Junior Dev Should Notice

- The fixture resets runtime state, not just Python objects.
  That matters because the app uses a real SQLite file and real upload directory.

- Tests use both allowed and denied paths.
  That is especially important for permission-sensitive features.

- The tests reveal which seeded behavior the app assumes.
  Example: the billing automation is part of the expected baseline.

- Coverage is meaningful but not exhaustive.
  There are still important untested areas like merge/split behavior, audit coverage, and attachment failure handling.

# Code Review Lens

If this file appears in a PR, focus on:
- whether new behavior is being tested at the right level
- whether tests cover denial/error cases, not just success
- whether the fixture still creates a trustworthy baseline
- whether tests are asserting user-visible invariants instead of brittle implementation details

Common failure modes:
- tests depending too much on seeded numeric IDs without understanding why
- tests becoming order-dependent
- adding narrow tests that miss the real multi-layer behavior

Good review questions:
- What product risk does this test protect?
- If this test fails, will the failure message help us?
- Is there a more invariant-focused assertion available?

# Common Change Scenarios

## Add a new route or business rule

Before editing:
- Find the closest existing test and extend that style.
- Prefer one realistic request flow over several tiny mocked tests unless the behavior is very isolated.

## Change seed data

Before editing:
- Re-check login helpers and automation/idempotency tests.
- Decide whether the tests should adapt or whether the seed change broke intended behavior.

## Add a new permission rule

Before editing:
- Add both a success case and a denial case.
- Make sure the denial is asserted at the HTTP layer, not just inside a helper.

## Refactor service internals

Before editing:
- Keep these tests passing without rewriting them to match implementation details.
- If you need to rewrite many of them, ask whether the refactor changed external behavior unintentionally.

# Suggested Exercises

- For each test, name the single most important invariant it protects.
- Identify one important behavior not yet covered and sketch a test for it.
- Trace one test from HTTP request to the service helper that does most of the work.
- Explain why `test_internal_note_isolation(...)` is more important than it first appears.

# Observed Facts vs Inference

## Observed from code

- The test suite resets the SQLite database file and upload directory for each test.
- The tests cover lifecycle transitions, permission boundaries, internal note isolation, SLA behavior, automation firing, and idempotent ingestion.
- The tests interact with the app through HTTP requests.

## Inference / likely intent

- The author wanted a compact but high-value safety net around the most embarrassing classes of regressions.
- This suite is meant to validate system behavior, not just function outputs.
- As the codebase grows, this file will likely either expand or split into feature-focused integration suites.

> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../../../astraupskill/README.md) for the improved implementation.

# What This File Is For

`app/services.py` is the application's main business-logic layer. It contains most of the help desk behavior that would otherwise be scattered across routes, templates, and tests.

This file is primarily:
- a domain service module
- an orchestration layer
- a serialization and query helper layer

# Why This File Matters

If you only study one file deeply in this repo, study this one. It explains why the app behaves like a support desk instead of a generic CRUD app.

It teaches:
- how to centralize business rules
- how one user action can require coordinated updates to many fields
- why mutation-heavy code needs careful review instincts

# Key Exports / Main Units

- Access and query helpers:
  - `staff_ticket_query(...)`
  - `ticket_is_visible_to_user(...)`
  - `require_ticket_access(...)`
  - `build_ticket_filters(...)`

- SLA helpers:
  - `default_business_hours(...)`
  - `default_sla(...)`
  - `add_business_minutes(...)`
  - `business_minutes_between(...)`
  - `pause_sla(...)`
  - `resume_sla(...)`
  - `refresh_sla(...)`

- Mutation helpers:
  - `create_ticket(...)`
  - `add_message(...)`
  - `apply_ticket_updates(...)`
  - `merge_tickets(...)`
  - `split_ticket(...)`
  - `merge_customers(...)`

- Automation and reporting helpers:
  - `match_automation(...)`
  - `run_automations(...)`
  - `report_summary(...)`
  - `report_csv(...)`

- Serialization helpers:
  - `serialize_message(...)`
  - `serialize_ticket(...)`
  - `get_ticket(...)`

- System/bootstrap helpers:
  - `audit(...)`
  - `add_event(...)`
  - `seed_database(...)`

# How It Works

This file mixes several kinds of logic, but the center of gravity is ticket orchestration.

The most important flows are:

## 1. Visibility and querying

`staff_ticket_query(...)` and `ticket_is_visible_to_user(...)` encode who can see what. This is not a UI concern. It is domain/security logic expressed close to the data layer.

## 2. SLA math

The SLA section computes business-hour-aware deadlines and handles pause/resume behavior when ticket status changes.

Important pattern:
- deadlines are not just recalculated blindly
- remaining minutes are captured into `ticket.metadata_json["sla_pause"]`
- those remaining minutes are restored later when the ticket resumes

That is a subtle but important design choice because it preserves "time left" rather than re-deriving from scratch.

## 3. Message creation

`add_message(...)` is one of the most important functions in the repo. It:
- validates the body
- creates the message
- optionally stores attachments
- updates ticket timestamps
- may transition status
- writes ticket events
- writes audit entries
- refreshes SLA state
- may trigger reply automations

This is a good example of why "just save the message" is not actually simple in workflow systems.

## 4. Ticket updates

`apply_ticket_updates(...)` normalizes multi-field ticket mutation through one path. It tracks changed fields, updates timestamps for certain statuses, refreshes SLA state, logs events/audits, and runs `on_update` automations.

## 5. Automation execution

`run_automations(...)` evaluates rules in order and applies matching actions directly to the ticket. It can set status, priority, assignment, tags, and sometimes send a canned public reply.

Important subtlety:
- automation side effects can themselves influence later logic
- that means order and event type matter

## 6. Serialization

`serialize_ticket(...)` is not just formatting. It enforces an important security/product rule: portal views must exclude internal notes by filtering on `MessageKind.PUBLIC`.

# How It Connects To Other Files

Inbound relationships:
- `app/main.py` uses this file for nearly every meaningful behavior.
- Tests in `tests/test_mvp.py` indirectly exercise many of these functions through route calls.

Outbound relationships:
- Depends heavily on `app/models.py`.
- Uses `app/security.py` during seeding for password/token hashing.
- Uses `app.permissions.STAFF_ROLES` and `can_reply_externally(...)`.
- Uses upload paths from `app.config`.

Important contracts:
- Route handlers expect these helpers to be the safe/default way to mutate tickets.
- Serializers are expected to enforce portal/staff visibility differences.
- Audit and event helpers are expected to preserve historical traceability.

# Important Design Choices

- Centralized mutation logic
  Good for consistency. Harder for accidental drift. Also makes this file a hotspot.

- Rich writes, simpler reads
  Ticket rows store deadline and reply timestamps so UI/reporting reads can stay simpler.

- Business-hours logic inside the app layer
  Simple and portable for an MVP, though it makes time behavior part of application correctness.

- JSON-backed automation conditions/actions
  Very flexible, but lightly typed.

- Serialization inside the service layer
  Keeps route handlers thin, though some teams might separate this into dedicated schema/serializer modules later.

# Things A Junior Dev Should Notice

- Many helpers are coupled through side effects.
  If you touch one field update, you may accidentally affect SLA behavior, automation triggering, or event history.

- `create_ticket(...)` and `add_message(...)` are especially high-risk edit points.
  They sit on critical paths used by portal, staff, and integration flows.

- `seed_database(...)` is not just demo fluff.
  It also reveals expected baseline data and how the app boots itself.

- `as_utc(...)` exists because datetime handling was tricky enough to deserve normalization.
  Time bugs are easy to underestimate.

- Tag syncing normalizes names to lowercase.
  That is a small convention, but changing it would ripple into search, automation, and UI expectations.

# Code Review Lens

If this file appears in a PR, focus on:
- invariant preservation
- hidden side effects
- ordering of mutations versus audit/event writes
- automation double-triggering or missed triggering
- datetime correctness
- security-sensitive serialization differences
- whether the change belongs here or should be factored into a narrower helper

Common edge cases:
- duplicate messages or duplicate inbound payloads
- customers merged after tickets already exist
- status changes that should pause, resume, or clear SLA fields
- internal notes accidentally serialized to customers
- attachment writes succeeding while the rest of the operation fails

Maintainability questions:
- Is the new logic making this file noticeably harder to reason about?
- Would a smaller dedicated helper reduce risk without hiding the domain meaning?

# Common Change Scenarios

## Change ticket lifecycle behavior

Before editing:
- Inspect `apply_ticket_updates(...)`
- Inspect `add_message(...)`
- Inspect tests covering lifecycle and SLA behavior

## Add or change an automation action

Before editing:
- Inspect `match_automation(...)` and `run_automations(...)`
- Decide whether the new action should affect audit/event logging
- Decide whether it changes ticket visibility, SLA state, or reply behavior

## Add a new report metric

Before editing:
- Inspect `report_summary(...)` and `report_csv(...)`
- Decide whether the data can be derived from current fields or whether schema changes are needed

## Change customer/staff visibility logic

Before editing:
- Inspect `ticket_is_visible_to_user(...)`
- Inspect `serialize_ticket(...)`
- Inspect tests for permission boundaries and note isolation

## Add attachment-related behavior

Before editing:
- Inspect `save_attachments(...)`
- Think through file-system failure, validation, and transaction consistency

# Suggested Exercises

- Trace one customer portal ticket creation through `create_ticket(...)`, including SLA setup and automation firing.
- Explain why `add_message(...)` updates more than just the `ticket_messages` table.
- Find one place where JSON-backed flexibility makes the code harder to validate and propose a safer design.
- Identify one function here that you would split if the repo grew, and explain the boundary you would choose.

# Observed Facts vs Inference

## Observed from code

- This file contains visibility checks, SLA calculations, ticket mutation logic, automation execution, serialization, reporting, and seeding.
- Portal serialization filters out non-public messages.
- Inbound deduplication depends on `InboundMessage` plus route-level checks.
- SLA pause state is stored in ticket metadata as remaining minutes.

## Inference / likely intent

- The author chose a service-heavy architecture to keep business rules centralized in a small codebase.
- The file is intentionally broad because the repo is still in an MVP phase and the overhead of many modules was likely seen as not yet worth it.
- If the system grows, this is the first file that will likely need decomposition into smaller service domains.

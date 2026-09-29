> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../astraupskill/README.md) for the improved implementation.

# Reading Order

## Goal of this reading path

The best way to learn this repo is not to read every file in alphabetical order. Read it in layers so each later file has context from the earlier ones.

This sequence is designed to help a junior developer answer:
- What does this app do?
- Where do requests enter?
- Which data shapes matter?
- Where does business logic live?
- What should I be afraid of breaking?

## Stage 0: Start with the product shape

Read:
- `README.md`
- [00-codebase-map.md](/c:/Users/Owner/Desktop/e15/docs/onboarding/00-codebase-map.md)

Why this comes first:
- You need a mental picture before reading implementation details.
- Otherwise every route and table looks equally important.

Focus on learning:
- The app has staff, admin, customer, and integration entry points.
- Ticket workflow is the center of the system.
- The repo is intentionally compact and MVP-shaped.

Checkpoint:
- After this stage, you should understand what problem the app is solving and roughly which directories matter.

## Stage 1: Read the entrypoint and routing shape

Read:
- `app/main.py`

Why this comes next:
- It shows the whole app surface area quickly.
- You will see the route groups, auth dependencies, and which service functions matter enough to be imported here.

Focus on learning:
- How FastAPI dependencies are used for auth and role gating.
- How HTML page routes differ from JSON/form endpoints.
- Which flows are staff-only, admin-only, customer-only, or integration-only.

Checkpoint:
- After this stage, you should understand where requests enter, how user identity is resolved, and which route families exist.

Suggested tracing exercise:
- Trace `POST /portal/tickets` from route entry to DB commit.

## Stage 2: Read the domain model

Read:
- `app/models.py`

Why this comes before the service layer:
- Service code only makes sense once you know what a ticket, message, SLA, automation rule, and inbound message record actually are.

Focus on learning:
- Core tables and relationships.
- Which fields feel canonical versus derived.
- Which uniqueness constraints protect correctness.

Things to notice:
- The schema distinguishes `TicketMessage`, `TicketEvent`, and `AuditLog`.
- Some data is structured loosely in JSON columns.
- `InboundMessage` exists specifically to support idempotency.

Checkpoint:
- After this stage, you should be able to sketch the main ticket-centered data model from memory.

Suggested tracing exercise:
- Pick a ticket and list every directly related table that could change when an agent replies.

## Stage 3: Read the high-value service flows

Read first:
- `app/services.py`

Do not try to memorize everything in one pass. Read it in slices:
1. Access and querying helpers
2. SLA and business-hours logic
3. Message and ticket mutation paths
4. Automation and reporting helpers
5. Seed data and setup helpers

Why this stage is the core of onboarding:
- This file contains the "why the app behaves this way" logic.
- Most architectural judgment in this repo lives here.

Focus on learning:
- Which operations are intentionally centralized.
- Which fields get updated together.
- How service functions preserve invariants.

Checkpoint:
- After this stage, you should understand why changing status, replying, merging, or ingesting external messages is more than simple CRUD.

Suggested tracing exercises:
- Trace how `add_message(...)` changes ticket state.
- Trace how `refresh_sla(...)` interacts with pause/resume behavior.
- Trace how a "billing" ticket becomes high priority through automation.

## Stage 4: Read the auth and infrastructure seams

Read:
- `app/security.py`
- `app/permissions.py`
- `app/db.py`

Why this stage comes after services:
- These files are short, but they matter more once you already know what they protect.

Focus on learning:
- Password hashing vs token hashing.
- Session cookies vs bearer token behavior.
- The difference between authentication and authorization.
- Why `get_db()` and session lifecycle matter to route correctness.

Checkpoint:
- After this stage, you should be able to explain how a request becomes an authenticated user and where permission checks actually happen.

Suggested tracing exercise:
- Trace one permission check from the browser action to `require_roles(...)` or `require_staff(...)`.

## Stage 5: Read the browser-side coordinator

Read:
- `app/static/app.js`
- Then glance at the templates in `app/templates/`

Why this comes later:
- The JavaScript is much easier to understand once you already know the backend contracts it depends on.

Focus on learning:
- How page-specific initialization works.
- How the browser stores minimal state.
- Which endpoints each screen actually calls.
- Where UI consistency depends on re-fetching server state.

Checkpoint:
- After this stage, you should understand how a click in the staff UI becomes a network call and then a DOM update.

Suggested tracing exercise:
- Trace "agent clicks Send Reply" through JS, route handling, service mutation, and back to refreshed UI state.

## Stage 6: Read the tests as executable behavior

Read:
- `tests/test_mvp.py`

Why this comes near the end:
- Tests are most valuable once you can already recognize the flows they are asserting.
- At this point, the tests become a compact summary of what the codebase currently cares about.

Focus on learning:
- What behavior is protected by tests.
- Which edge cases the codebase treats as important.
- Which important areas are not deeply tested yet.

Checkpoint:
- After this stage, you should know the current safety net and where it is still thin.

Suggested tracing exercise:
- For each test, identify the route, service function, and invariant it is trying to protect.

## Suggested second-pass reading

On a second pass, revisit:
1. `app/main.py` after you understand the models and services.
2. `app/services.py` while keeping a ticket lifecycle example in your head.
3. `app/static/app.js` while watching the app in a browser.

This is where deeper judgment starts to form. You stop asking "what does this function do?" and start asking "why is this logic here instead of somewhere else?"

## Practical tracing drills

### Drill 1: Request to persistence
- Start at `POST /portal/tickets`.
- Find the customer creation/upsert path.
- Find where the ticket number is assigned.
- Find where the initial message is stored.
- Find where the transaction is committed.

### Drill 2: Permission through the stack
- Start with the light agent trying to send a public reply.
- Find every place where the code prevents that.
- Ask yourself which checks are for authentication and which are for authorization.

### Drill 3: Internal note isolation
- Start at `POST /tickets/{id}/note`.
- Trace how the note is stored.
- Then trace how portal serialization filters it back out.

### Drill 4: Duplicate ingestion
- Start at `POST /integrations/inbound/email`.
- Trace how the code decides whether the inbound payload is new or duplicate.
- Identify which parts rely on application logic and which parts rely on DB constraints.

## What not to over-focus on early

- CSS details in `app/static/app.css`
- Template markup details in `app/templates/*`
- Seed content specifics

Those files matter, but they are not the fastest route to understanding architecture.

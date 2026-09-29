> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../astraupskill/README.md) for the improved implementation.

# Codebase Map

## What kind of application this is

This repo is a small full-stack help desk application built as a FastAPI server with server-rendered HTML pages, a vanilla JavaScript frontend, SQLite persistence, and some lightweight background-style logic embedded in request-time service functions.

Observed from code:
- The backend lives under `app/`.
- FastAPI routes and page handlers live in `app/main.py`.
- SQLAlchemy ORM models live in `app/models.py`.
- Most business logic lives in `app/services.py`.
- HTML templates live in `app/templates/`.
- Browser behavior lives in `app/static/app.js`.
- Tests live in `tests/test_mvp.py`.

Inference / likely intent:
- This is meant to be a pragmatic MVP rather than a fully separated production system.
- The code favors "one process, one database, one service layer" simplicity over deep abstraction.

## Major architectural layers

### 1. HTTP and page entry layer
- `app/main.py`
- Owns FastAPI app startup, middleware, auth resolution, route registration, and page rendering.
- This is the first server-side code that handles incoming requests.

### 2. Domain and persistence model layer
- `app/models.py`
- Defines the main nouns: users, customers, teams, channels, tickets, messages, SLA records, automation rules, audit logs, sessions, and inbound message deduplication.

### 3. Business logic / orchestration layer
- `app/services.py`
- Contains the rules that make the app behave like a help desk rather than a generic CRUD app.
- Examples: ticket creation, message handling, SLA timing, automations, merge/split behavior, reporting, seeding.

### 4. Infrastructure helpers
- `app/db.py`
- `app/security.py`
- `app/permissions.py`
- These files are small, but they define important boundaries around database sessions, password/token handling, and role checks.

### 5. UI composition layer
- `app/templates/*.html`
- `app/static/app.js`
- Templates define the page shells and DOM targets.
- `app.js` binds events, calls the API, and updates the DOM.

### 6. Executable specification layer
- `tests/test_mvp.py`
- The tests capture the current intended behavior for the highest-risk flows: lifecycle changes, permission boundaries, note isolation, SLA pause/resume, automation firing, and idempotent ingestion.

## Major runtime boundaries

### Browser UI
- HTML templates plus `app/static/app.js`.
- Handles user interaction, minimal client-side state, and fetch calls.

### HTTP API / controller boundary
- FastAPI route functions in `app/main.py`.
- Converts incoming HTTP requests into service calls and DB operations.

### Domain service boundary
- `app/services.py`.
- Central place where ticket-related behavior is coordinated.

### Database boundary
- SQLAlchemy ORM models plus `SessionLocal` from `app/db.py`.
- SQLite is the current backing store.

### File system boundary
- Attachments are written to `uploads/`.
- The SQLite database file lives in `data/helpdesk.db`.

### External integration boundary
- Inbound email and webhook endpoints in `app/main.py`.
- API tokens and deduplication records support idempotent ingestion.

What is not present:
- No separate worker process.
- No message queue.
- No websocket or realtime channel.
- No cache layer.
- No separate API schema module with Pydantic request/response models.

## Important directories

### `app/`
- Core application package.
- If you are trying to understand behavior, start here.

### `app/templates/`
- Server-rendered page shells for index, staff, admin, and portal screens.
- These are structurally important, but the real behavior mostly comes from `app/static/app.js`.

### `app/static/`
- Frontend assets.
- `app.js` is important because it shows how the backend is actually used from the browser.

### `tests/`
- High-signal integration-style tests.
- Good place to learn intended behavior and edge cases.

### `data/`
- Runtime database storage.
- Useful to know about, but not a source directory.

### `uploads/`
- Attachment storage.
- Another runtime directory rather than a design directory.

### `docs/onboarding/`
- The documentation set you are reading now.

## How data flows through the app

### Example 1: Customer creates a ticket from the portal
1. The browser submits the portal form.
2. `app/static/app.js` posts form data to `POST /portal/tickets`.
3. `app/main.py` route handler resolves or creates the customer, finds the web channel, and calls `create_ticket(...)`.
4. `app/services.py` creates the `Ticket`, adds the initial public `TicketMessage`, sets SLA deadlines, logs an event/audit record, and may run `on_create` automations.
5. The route commits the transaction.
6. The browser receives serialized ticket JSON and updates the page.

### Example 2: Agent replies to a ticket
1. Staff UI sends form data to `POST /tickets/{id}/reply`.
2. `app/main.py` checks authentication, staff access, and whether the role is allowed to send public replies.
3. `app/services.py:add_message(...)` creates a public message, updates reply timestamps, may transition status to `open`, updates SLA fields, and may trigger `on_reply` automations.
4. The route commits and returns a serialized ticket with refreshed conversation state.

### Example 3: Inbound email ingestion
1. External caller sends JSON to `POST /integrations/inbound/email`.
2. `app/main.py` authenticates using bearer token or session, then checks role.
3. The route checks `InboundMessage` for the external message ID.
4. If already seen, it returns a duplicate response instead of creating a second ticket.
5. Otherwise it resolves the customer and creates a ticket through the same service layer used by the UI.

## Key concepts and invariants

### Ticket is the main workflow object
- Messages, tags, followers, assignments, SLA data, and audit/event records all hang off a ticket.

### Public replies and internal notes are intentionally different
- Public messages can be shown in the portal.
- Internal notes must stay staff-only.
- This is enforced during serialization and route access.

### Permissions are enforced server-side
- The frontend is not trusted to hide forbidden actions correctly.
- Routes still check role and ticket visibility.

### Ticket visibility is role- and relationship-based
- Managers and admins can see more.
- Customers can only see their own requester tickets.
- Staff access depends on assignment, team membership, or following.

### SLA behavior depends on state transitions
- Deadlines are created, paused, resumed, or cleared depending on status and reply activity.
- This makes seemingly simple status changes more dangerous than they look.

### Inbound integration paths must be idempotent
- Duplicate external messages should not create duplicate tickets.
- `InboundMessage` and uniqueness constraints support this.

### Audit trail and event trail are separate ideas
- `TicketEvent` is about ticket timeline/system history.
- `AuditLog` is broader and supports security/compliance style tracing.

## Where a junior dev should be careful

- Do not bypass `app/services.py` for meaningful ticket behavior unless you are very sure the change is read-only.
- Be careful with datetime handling. This code already had to normalize UTC values because SQLite can return naive datetimes.
- Keep internal notes out of customer-facing serialization.
- Any new route needs both authentication and authorization thinking.
- JSON fields make iteration fast, but they also weaken structure. Validate assumptions before reading keys from them.
- The service layer mutates many fields together. Partial changes can silently break invariants.

## Big picture risks / complexity hotspots

### `app/services.py` is doing a lot
- It is the most important file, but also the most likely to become a maintenance bottleneck.
- Review changes there carefully for unintended coupling.

### `app/main.py` mixes several responsibilities
- App setup, auth, page serving, JSON endpoints, and integration endpoints all live together.
- Fine for an MVP, but it increases the chance of route-level inconsistencies.

### Request validation is lightweight
- Routes mostly accept raw `dict` or `Form` inputs.
- That keeps code short, but it means malformed input and type drift are easier to introduce.

### SQLite hides some production concerns
- This code is simple to run locally, but some concurrency, locking, and query-shape issues would behave differently on a larger database.

## Suggested mental model

If you are new, think in this order:
1. `main.py` answers "how do requests enter?"
2. `models.py` answers "what data exists?"
3. `services.py` answers "what rules make the data behave like a help desk?"
4. `app.js` answers "how does the browser exercise those server behaviors?"
5. `test_mvp.py` answers "which behaviors does the codebase currently treat as important?"

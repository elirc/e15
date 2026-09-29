> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../../../astraupskill/README.md) for the improved implementation.

# What This File Is For

`app/main.py` is the application's main server entrypoint. It creates the FastAPI app, wires startup behavior, resolves the current user, serves HTML pages, and defines the HTTP endpoints for staff, admin, customer, and integration flows.

This file is primarily:
- an entrypoint
- a route/controller module
- a composition root for auth, services, templates, and persistence dependencies

# Why This File Matters

This is one of the fastest ways to understand the whole system because nearly every major user flow appears here in route form.

Studying it teaches:
- how requests enter the system
- how authentication and authorization are layered
- how thin controllers should delegate to service code
- how one app can serve both HTML pages and JSON/form APIs

# Key Exports / Main Units

- `lifespan`
  Creates tables on startup and seeds the database if it is empty.
- `app`
  The FastAPI application instance.
- `attach_request_id`
  Middleware that puts a request ID on the request and response.
- `resolve_token_user`
  Shared auth helper for session cookies and bearer tokens.
- `get_current_user`, `get_optional_user`
  Authentication dependencies.
- `get_staff_user`, `get_admin_user`, `get_customer_user`
  Role-gated dependency helpers.
- Route handlers such as `ticket_create`, `ticket_reply`, `portal_ticket_create`, `inbound_email`
  These define the application surface area.

# How It Works

The file starts by importing models, permission helpers, security helpers, and service-layer functions. That import pattern is a clue: this file is intentionally orchestration-heavy rather than domain-heavy.

The high-level control flow is:
1. Create the app and mount static assets.
2. On startup, create tables and seed demo data.
3. For each request, assign a request ID.
4. Resolve the current user from cookie or bearer token when needed.
5. Route handlers load inputs, check permissions, call service functions, commit, and serialize responses.

Important branches and patterns:

- Authentication path
  `resolve_token_user(...)` checks session cookies first when present and also supports bearer tokens by hashing the supplied token and comparing against stored hashes.

- Authorization path
  Route dependencies such as `get_staff_user(...)` and explicit checks like `require_ticket_access(...)` are combined. That means role checks alone are not enough; object-level checks still matter.

- HTML vs API split
  The page routes (`/`, `/app`, `/admin`, `/portal`) return templates, while the rest mostly return JSON or streamed CSV.

- Mutation pattern
  Most write routes follow the same shape:
  1. Load the object.
  2. Authorize access.
  3. Call a service helper.
  4. `db.commit()`.
  5. Reload and serialize the updated object.

That last reload matters because service helpers mutate relationship-heavy objects and the response should reflect committed server truth.

# How It Connects To Other Files

Inbound relationships:
- Uvicorn imports this file when starting the app.
- Browser pages and API clients call the routes defined here.
- Tests in `tests/test_mvp.py` exercise these endpoints through `TestClient`.

Outbound relationships:
- Depends on `app/db.py` for `Base`, `engine`, `get_db`, and `utcnow`.
- Depends on `app/security.py` for password and token behavior.
- Depends on `app/permissions.py` for role checks.
- Depends heavily on `app/services.py` for actual help desk behavior.
- Uses `app/models.py` both for ORM queries and enum values.
- Serves templates from `app/templates/`.

Important contracts:
- Service helpers are expected to preserve ticket invariants.
- Serializers from `app/services.py` are expected to hide internal-only data for portal users.
- Permission helpers are expected to raise HTTP 403, not return booleans to be ignored.

# Important Design Choices

- Thin routes, thick services
  Likely chosen to keep route code readable and avoid scattering ticket rules across many endpoints.

- Combined page-serving and API-serving module
  Simpler for an MVP, but less modular than a split router structure.

- Dependency-based auth
  Fits FastAPI well and makes route signatures self-describing.

- Manual request parsing with `dict` and `Form`
  Faster to write than dedicated request models, but weaker on validation.

- Re-fetch after mutation
  Slightly more work, but it reduces stale-response bugs.

# Things A Junior Dev Should Notice

- Authentication and authorization are separate steps.
  A valid user is not automatically allowed to touch a given ticket.

- Some routes use role-based dependencies plus explicit object checks.
  That is intentional, not redundant.

- Integration routes reuse the same service layer as human-driven routes.
  That is good architecture because it keeps business behavior consistent.

- The file commits explicitly in route handlers.
  If you add a new mutation route and forget to commit, your tests may catch it but the failure can be confusing.

- `portal_ticket_detail(...)` and staff ticket detail intentionally serialize differently.
  That difference protects internal notes.

# Code Review Lens

If this file appears in a PR, focus on:
- missing authorization checks
- routes duplicating service-layer behavior
- inconsistent response shapes across similar endpoints
- missing commits or reloads after mutation
- bad input assumptions due to raw dict/form handling
- portal routes accidentally exposing staff-only data

Edge cases to think about:
- nonexistent IDs
- duplicate integration payloads
- role-specific restrictions such as light agents and customer ownership
- malformed enum values from the frontend

Testability questions:
- Can the change be proven via `TestClient` without mocking internals?
- Is there both an allowed-path and denied-path test?

# Common Change Scenarios

## Add a new ticket mutation endpoint

Before editing:
- Inspect `app/services.py` for an existing helper you should reuse.
- Inspect `tests/test_mvp.py` for the closest behavior to extend.
- Confirm whether the route should be staff-only, admin-only, customer-only, or integration-only.

## Add a new admin settings resource

Before editing:
- Check existing patterns in team/SLA/automation/canned-reply routes.
- Decide whether it needs audit coverage.
- Decide whether raw dict input is still acceptable or if the feature now deserves stronger validation.

## Add a new portal feature

Before editing:
- Re-check portal serialization boundaries.
- Compare with the staff version of the flow so you do not leak internal-only fields.

## Add a new integration endpoint

Before editing:
- Look at `inbound_email(...)` and `inbound_webhook(...)`.
- Decide whether the operation should be idempotent.
- Decide what external identifier should be stored for deduplication.

# Suggested Exercises

- Trace the exact path of a successful staff reply from `/tickets/{id}/reply` to the final JSON response.
- Find three routes that require both role checks and object-level checks, and explain why both are needed.
- Identify one route that currently accepts weakly typed input and propose a safer contract.
- Write down which endpoints a light agent can reach versus which ones they should be denied from using.

# Observed Facts vs Inference

## Observed from code

- This file creates the FastAPI app and mounts `/static`.
- It defines auth, ticket, customer, team, channel, SLA, automation, report, portal, and integration routes.
- Route handlers call service helpers such as `create_ticket(...)`, `add_message(...)`, `merge_tickets(...)`, and `run_automations(...)`.
- The file supports both cookie sessions and bearer tokens.

## Inference / likely intent

- The author wanted a compact MVP with minimal router/module overhead.
- The route layer is intended to stay mostly orchestration-only, with domain rules concentrated in `app/services.py`.
- The request-ID middleware exists to support future debugging and audit correlation, even though observability is still lightweight overall.

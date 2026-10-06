# System design follow-ups

Each answer starts from what the code does today, names the trade-off, and gives the target-stack equivalent.

## The shape today

```
  browser  (draft held in memory; detailSequence / listSequence
            discard a late response for an older request)
     |
     v
+--------------------------------------------------------------+
| attach_request_id  (app/main.py:188, outermost)               |
|   x-request-id accepted only if [A-Za-z0-9._-]{1,64}          |
|   response: nosniff, Referrer-Policy, no-store, CSP           |
|   (wraps everything below, so boundary 403s get them too)     |
+---------------------------+----------------------------------+
                            |
                            v
+--------------------------------------------------------------+
| TrustedHostMiddleware  (app/main.py:111, loopback hosts)      |
+---------------------------+----------------------------------+
                            |
                            v
+--------------------------------------------------------------+
| HttpBoundary  (pure ASGI, app/http_boundary.py:37)            |
|   state-changing methods only:                                |
|     Origin mismatch ..................... 403                 |
|     Sec-Fetch-Site: cross-site .......... 403                 |
|     body > 1 MiB JSON / 12 MiB other .... 413 (during read)   |
|     duplicate JSON key / NaN / non-object 422                 |
|   then replays the consumed body downstream                   |
+---------------------------+----------------------------------+
                            |
                            v
+--------------------------------------------------------------+
| routes (app/main.py)                                          |
|   current-user dependency                                     |
|   check_expected_version -> 428 / 422 / 409                   |
+-------------+--------------------------------+---------------+
              |                                |
              v                                v
+---------------------------+   +------------------------------+
| services.py / management  |   | attachments.py               |
|   visibility clause (SQL) |   |   stream, 413 during read    |
|   visibility predicate    |   |   uuid.blob, "xb", fsync     |
|   business_time SLA calc  |   |   after_rollback -> unlink   |
|   csv_cell neutralisation |   |   after_commit  -> forget    |
+-------------+-------------+   +---------------+--------------+
              |                                 |
              v                                 v
        SQLite (Versioned mixin)          uploads/ on disk
              |                                 |
              +------------ storage_audit.py ---+
                        (read-only orphan report)
```

## 1. Multi-tenancy. What would have to change?

Today there is no tenant. The application is one help desk, and the closest thing to a scoping axis is team membership, used inside `ticket_visibility_clause` via `team_ids_for_user(user)` (`app/services.py:78`). The important thing to say is that the architecture is already shaped for it: visibility is one clause and one predicate, so a tenant predicate would be added in exactly two places rather than scattered across routes.

What makes it harder than it looks here is the second copy. Every tenancy rule has to be written into both functions and, crucially, into the parity test at `tests/test_visibility.py:142`, or you get a list that shows a ticket whose detail page refuses it. That test is the tenancy guarantee, not the code.

Trade-off: an EF Core `HasQueryFilter` would make the read side structural and remove the need for the SQL half entirely, which is a genuine argument for that stack. On Prisma there is no equivalent, so the discipline stays the same as here. On Postgres, row-level security is the strongest option and costs you cross-tenant admin queries through the same connection.

## 2. Concurrent writers on one ticket.

Two guards, catching different things. `check_expected_version` (`app/main.py:168`) catches a client whose view is old, which the database cannot see because the request's own read was fresh. The `Versioned` mixin's `version_id_col` (`app/models.py:21-28`) catches a commit that landed between this request's read and its commit. The course is explicit that the second exists for code paths with independent sessions and for future changes to transaction behaviour.

The frontend is the third guard and the one people forget. `detailSequence` and `listSequence` discard a response that arrives for a request the user has already moved past, which is the same race as a React `useEffect` needing a `cancelled` flag or an `AbortController`. Without it, a slow response for ticket 4 can overwrite the display of ticket 7, and no amount of server correctness helps.

Trade-off: optimistic concurrency means the user sometimes does work twice. The alternative, locking a ticket while someone has it open, means the user sometimes cannot work at all, and someone always leaves a tab open over a weekend. For human-edited records optimistic is right; the cost is that you must invest in the conflict user interface, which is what the "review latest while keeping draft" flow is.

## 3. Background jobs. What is missing and what would come first?

There is no scheduler; `astraupskill/VERIFICATION.md` lists automated worker scheduling and external email delivery among the things this application does not have. So the honest answer is about what the code is ready for rather than what it does.

Two jobs are already implied by the data. SLA breach detection: `add_business_minutes` (`app/business_time.py:109`) computes due instants at write time and stores them, so a breach sweep is a query against `first_response_due_at`, `next_response_due_at` and `resolution_due_at`, which `build_ticket_filters` already reads for the "overdue" view (`app/services.py:880-888`). Computing at write time rather than on read is the decision that makes the job cheap, and it is the decision I would defend: a due instant that depends on a business-hours schedule is expensive to recompute on every list request and cheap to recompute when the schedule changes.

The second is outbound notification, which needs an outbox table written in the same transaction as the ticket change, a claim step, and the same honesty about ambiguous sends that any at-least-once delivery requires.

Trade-off: storing computed due instants means a business-hours change does not retroactively fix existing tickets unless you run a backfill. That is a real operational cost and it is the correct trade for read performance.

## 4. Pagination and reporting at a million tickets.

The list query orders by `Ticket.updated_at.desc(), Ticket.id.desc()` (`app/services.py:96`), which is already a keyset-friendly compound ordering, and eagerly loads seven relationships via `joinedload` (`app/services.py:86-94`) to avoid N+1 queries during serialization.

Two things break at scale, and they break differently. Offset pagination makes the database walk skipped rows, so the cursor should become the pair `(updated_at, id)` with the predicate "earlier than the cursor's timestamp, or equal with a smaller id"; the ordering is already right, so this is a contained change. The heavier problem is the `joinedload` set: seven joined collections on a million-row table produces a very wide cartesian result that SQLAlchemy then de-duplicates in Python, which is why `.unique()` is needed on the result. At scale, the collection loads (`tag_links`, `followers`) should become `selectinload` so they are a second query rather than a join multiplier.

For reporting, `report_summary` and `report_csv` both recompute from the ticket table under the caller's visibility. At a million rows that becomes a materialized rollup refreshed on a schedule, and the moment you do that you have to decide whether the rollup is per-user-visibility (impossible to precompute) or global with a filter applied after (leaks nothing but costs a scan). The usual answer is to precompute per team and compose.

Trade-off: a cursor removes random page access, and a rollup makes reports stale by the refresh interval. Both are usually fine and both must be stated rather than discovered.

## 5. Authentication and the security headers.

Sessions and roles exist; `app/security.py` and `app/permissions.py` are small and the role set is in `app/models.py:31-37`. CSRF is handled at the boundary rather than with tokens: state-changing requests must have a matching `Origin` or none at all, and `Sec-Fetch-Site: cross-site` is refused outright (`app/http_boundary.py:43-67`). Response headers are stamped centrally in `attach_request_id`: `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Cache-Control: no-store` and a Content-Security-Policy (`app/main.py:196-200`).

What is missing is listed honestly in `astraupskill/VERIFICATION.md`: no account invitation service, no password reset, no provider-backed identity verification, and a demo that uses known credentials and belongs on a disposable loopback dataset only.

The `Origin`-based CSRF defence is worth defending in an interview because it is the modern answer and people expect tokens. It relies on the browser setting `Origin` on state-changing requests, which every current browser does, and on `Sec-Fetch-Site`, which is a strictly better signal. The weakness is a non-browser client that sets neither, which is why the check accepts a missing `Origin`, and that is the seam a token would close.

Trade-off: tokens cost you a secret to distribute, rotate and store, and they break on multi-tab and back-button flows in ways origin checks do not.

## 6. Observability.

The correlation key exists: `request_id`, validated or minted per request and echoed on the response (`app/main.py:188-196`). That is the piece most codebases skip, and it is what makes a log searchable after a user reports something.

What I would add first, in order: counts by response code partitioned by route, because a rising 409 rate means the conflict user interface is not doing its job rather than that users are careless; SLA breach counts by team, since the due instants are already stored; and the storage audit's orphan count as a gauge, because an audit nobody runs is not observability. The read-only design of the audit (`app/storage_audit.py`) means it is safe to run on a schedule, which is exactly what makes it a metric source.

Trade-off: the security headers include `Cache-Control: no-store` on every response, which is right for an authenticated help desk and means you get no CDN-level telemetry and no shared caching of static-ish responses. That is a deliberate cost.

## 7. Files at scale.

Attachments are local files with paths in the database, bounded at 5 MiB each and 10 MiB per request (`app/config.py:25`, `app/attachments.py:17`), cleaned up by session events, and audited read-only for orphans. Downloads verify containment and size agreement, answering 409 when the disk and the database disagree (`app/attachments.py:96-100`).

Moving to object storage changes the failure model rather than removing it. The `after_rollback` listener becomes a delete against the object store, which can fail independently, so the orphan problem gets worse and the audit gets more important, not less. The usual production shape is to upload directly from the browser to a presigned URL and record the object only after the client confirms, which inverts the ordering: the row is created last, so a failed request leaves an object with no row, which a lifecycle rule on unreferenced objects sweeps.

Trade-off: presigned direct upload removes the size enforcement this code does during the read, because the bytes never pass through your process. You get it back as a policy on the presigned URL, which is weaker in that it is enforced by the storage provider rather than by your own code path, and stronger in that your process never buffers a hostile upload.

## 8. Porting to ASP.NET Core with EF Core.

Ports directly: the status code contract, the ordering of checks in each route, the business-time calculator (almost line for line, with `NodaTime` or `TimeZoneInfo` in place of `ZoneInfo`), the CSV neutralisation, and the visibility rule as a pair of an `Expression<Func<Ticket, bool>>` for the query and a compiled version or a plain method for the object check.

Gets better: `HasQueryFilter` makes soft-delete and any tenant filter structural rather than remembered, and `[ConcurrencyCheck]` plus `DbUpdateConcurrencyException` wires the ORM's concurrency detection explicitly to your 409 rather than relying on a mixin's declarative magic.

Gets worse, or at least more verbose: the `Versioned` declarative mixin is four lines in Python and becomes a base class plus configuration in C#. And the ASGI boundary that reads, validates and replays the body has no clean equivalent, because ASP.NET's request body is a stream you must explicitly enable buffering on. The duplicate-JSON-key rejection in particular is not something `System.Text.Json` gives you, so it would become a custom converter, which is the one piece of this codebase I would expect to lose in a port unless someone insisted on it.

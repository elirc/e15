# Read the code by following a request

Begin with [the application entry point](../app/main.py), but do not try to memorize its 51 routes. Trace one operation, then generalize. Creating or editing a customer is a useful first path because it has a form, a strict contract, a resource service, a database transaction, an audit event, and an accepted response.

## The main pieces

| File | Responsibility | Question to ask while reading |
| --- | --- | --- |
| `app/templates/admin.html` | Page structure, labels, list and editor containers | Can a keyboard user identify each field? |
| `app/static/app.js` | Fetching, form capture, drafts, versions, rendering | What happens if the response never arrives? |
| `app/main.py` | HTTP routes, middleware, authentication dependencies, error mapping | Who may call this operation? |
| `app/http_boundary.py` | Origin checks, body limits, strict JSON parsing before FastAPI | What is rejected before any route runs? |
| `app/contracts.py` | Bounded Pydantic types and cross-field validation | Is omitted data different from explicit null? |
| `app/management.py` | Configuration CRUD (customers, teams, channels, SLAs, calendars, automations, canned replies) | Can this edit break a referenced record? |
| `app/services.py` | Ticket lifecycle, visibility, SLA timers, reports, intake, merge/split | Which business invariants must all callers share? |
| `app/models.py` | Tables, relationships, the `Versioned` mixin | Which constraints does the database enforce? |
| `app/db.py` | Engine, SQLite pragmas, request transaction lifetime | When is the write lock obtained and released? |

## Request lifecycle, outermost first

Starlette runs the most recently added middleware outermost, so read `app/main.py` bottom-up for this part:

1. `attach_request_id` (`app/main.py:187-203`) assigns or validates `x-request-id` and stamps security headers on every response, including rejections from the layers below.
2. `TrustedHostMiddleware` (`app/main.py:111-112`) accepts only `127.0.0.1`, `localhost`, and the test client host.
3. `HttpBoundary` (`app/http_boundary.py:33-115`) rejects foreign `Origin` and `Sec-Fetch-Site: cross-site` on state-changing methods, caps bodies at 1 MiB JSON / 12 MiB other, rejects duplicate keys and non-finite numbers, then replays the body downstream.
4. Dependencies: `get_db` (`app/db.py:54-65`) opens a session and, for non-GET methods, runs `BEGIN IMMEDIATE`; `get_current_user` / `get_staff_user` / `get_admin_user` (`app/main.py:232-268`) authenticate and check role.
5. The route body, then the exception handlers at `app/main.py:119-165` translate `StaleDataError` and `IntegrityError` to 409, `ContractError` and `ScheduleError` to 422, and SQLite busy/locked to 503 with `Retry-After`.

You can confirm the order yourself: `python -c "from app.main import app; print([m.cls.__name__ for m in app.user_middleware])"` prints the request-id middleware first.

## Path 1: editing a customer, file by file

**Browser.** `bindForm` (`app/static/app.js:74-100`) builds `FormData` *before* disabling the controls (the comment is at line 80), because disabled controls are omitted from `FormData`. It keeps `form` from its closure rather than `event.currentTarget`, which is not reliable after an `await`. The administration save callback (`app/static/app.js:971-995`) chooses POST for a new record and PUT plus `If-Match: <state.item.version>` for an existing one. `payload` (`app/static/app.js:870-883`) converts number/lookup fields to numbers, checkboxes to booleans, and blank optional fields to `null`. The server still validates everything; browser conversion is for usability, not trust.

**Route.** `manage_update` (`app/main.py:1221-1234`) depends on `get_admin_user`, loads the row with `management.get_record`, calls `check_expected_version` (`app/main.py:168-184`), then `management.save_record`, then `db.commit()`, then returns the serialized accepted record.

**Service.** `save_record` (`app/management.py:233-281`) looks up the resource spec in `RESOURCES` (`app/management.py:26`), validates the body against its contract (full PUT: omitted optional fields become defaults, line 235 says so), refuses a case-insensitive duplicate name with 409, checks references, assigns only known columns, flushes, and writes an audit row. A successful flush is not a successful transaction: later work in the same request can still fail and roll everything back.

**Model.** `Customer` inherits `Versioned` (`app/models.py:21-28`), whose `version_id_col` makes SQLAlchemy emit `UPDATE ... WHERE id = ? AND version = ?` and bump the version. If that matches zero rows the ORM raises `StaleDataError`, which `app/main.py:124-131` turns into 409.

## Path 2: public intake with an idempotency key

The portal form posts to `portal_ticket_create` (`app/main.py:992-1046`). The order is the lesson:

1. Refuse with 503 if no active instance admin exists (the help desk is not initialized).
2. Validate against `contracts.PortalIntake`.
3. `operation_key` (`app/receipts.py:13-24`) requires a lowercase UUID4 `Idempotency-Key`, otherwise 428.
4. `find_receipt` (`app/receipts.py:38-62`) looks up `(source, key)`. A matching SHA-256 `fingerprint` (`app/receipts.py:27-35`) of the normalized payload returns the original ticket; different content returns 409; a legacy receipt without a fingerprint returns 409 rather than replaying blindly.
5. `get_or_create_customer` (`app/services.py:1279-1320`) returns an existing customer by email *without* editing their profile (comment at line 1315).
6. `create_ticket` (`app/services.py:1194-1276`) picks the next number, writes the first public message, event, audit row, and runs on-create automations.
7. `record_receipt` (`app/receipts.py:65-75`) adds the receipt; one `db.commit()` stores ticket and receipt together.

Because `get_db` already ran `BEGIN IMMEDIATE` (`app/db.py:57-60`), the receipt lookup and `next_ticket_number` (`app/services.py:276-278`, which is `max(number) + 1`) cannot interleave with another writer. Without that lock, two simultaneous retries could both miss the receipt, or two creations could pick the same number. `test_simultaneous_same_key_creates_one_ticket` (`tests/test_creation_receipts.py:54`) exercises this.

## Supporting modules

- [references.py](../app/references.py): `referenced` and `assignment` resolve team/assignee ids before mutation, so a bad id is a 4xx, not a half-applied change.
- [attachments.py](../app/attachments.py): `save_attachments` (line 37) streams files in 64 KiB chunks under generated `.blob` names; session listeners (lines 20-34) delete uncommitted files on rollback; `download_path` (line 88) checks containment and size.
- [business_time.py](../app/business_time.py): `add_business_minutes` (line 109) and `business_minutes_between` (line 141) own calendar arithmetic so routes never invent time rules.
- [migrations.py](../app/migrations.py): `migrate_database` (line 64) runs at startup from `lifespan` (`app/main.py:103-106`). It creates a new schema, accepts the current one, or for the known legacy layout takes a verified backup (`_backup`, line 30) and adds `version`/`fingerprint` columns inside one transaction. Unknown layouts are refused.
- [setup.py](../app/setup.py): explicit `owner` or `demo` account creation. Server startup never creates logins; schema changes and identity creation are separate permissions.
- [storage_audit.py](../app/storage_audit.py): read-only report of missing, mismatched, and unreferenced files.

## Check your map

Draw a five-box sequence for a staff reply: form (`mutate`, `app/static/app.js:429-450`), route (`ticket_reply`, `app/main.py:504-530`), authorization/version checks, message/timer service (`add_message`, `app/services.py:424-498`), commit/response. Put the attachment file beside the transaction and mark the point where a process crash leaves an unreferenced file even though ordinary rollback cleanup works: after `save_attachments` writes and fsyncs a blob, before `db.commit()` returns.

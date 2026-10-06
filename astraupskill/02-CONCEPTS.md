# The concepts behind reliable CRUD

CRUD means create, read, update, and delete, but each verb carries a contract. "Update this customer" must specify which fields may change, who may change them, which previous version the user reviewed, and what happens when another request wins first. Each section below names the concept, shows where this repository implements it, and names the test that pins it.

## 1. Validate shape before changing state

Every request body model extends `StrictBody` (`app/contracts.py:90-97`):

```python
class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
```

- `extra="forbid"`: an unknown field is a 422. Misspelling `resolution_minutes` must not produce a 200 that quietly keeps the old value.
- `strict=True`: Pydantic will not coerce `"60"` to `60` or `true` to `1`. Python's `bool` is a subclass of `int`, so without strict mode a JSON `true` could become identifier 1.
- Zero is a real value. `SLABody` (`app/contracts.py:217-225`) allows `ge=0`, so code must not write `value or default`, which would turn a deliberate 0 into the default. `test_zero_minute_sla_is_preserved_and_not_replaced_by_default` (`tests/test_contracts.py:56`) pins this.

`contracts.validate` (`app/contracts.py:288-298`) turns a Pydantic error into `ContractError`, mapped to 422 at `app/main.py:134-136`. Note the `patch` flag: with `patch=True` it uses `exclude_unset`, so omitted keys stay omitted.

**PATCH vs PUT.** Ticket PATCH preserves omission: `apply_ticket_updates` (`app/services.py:501-571`) only touches keys present in the validated payload, so `{"subject": "New"}` leaves the assignee alone and `{"assignee_id": null}` explicitly clears it. `TicketPatch.require_changes` (`app/contracts.py:150-157`) rejects an empty body and rejects `null` for fields that cannot be empty. Administration uses full PUT replacement: the comment at `app/management.py:235` says omitted optional fields are cleared. `test_partial_update_keeps_omitted_fields_distinct_from_explicit_null` (`tests/test_contracts.py:33`) shows the difference.

## 2. Authentication, authorization, and visibility

These are three different questions:

| Question | Where answered | Example |
| --- | --- | --- |
| Who is calling? | `resolve_token_user` (`app/main.py:206-229`): session cookie or bearer token, hashed and looked up, expiry and `is_active` checked | An expired API token is anonymous |
| May this role do this operation? | `require_staff`, `require_roles`, `can_reply_externally` (`app/permissions.py`) | A light agent may add an internal note but `add_message` refuses a public reply (`app/services.py:437-444`) |
| Which records may this caller see? | `ticket_visibility_clause` (`app/services.py:68-80`) and `ticket_is_visible_to_user` (`app/services.py:101-115`) | An integration bot authenticates for intake but sees no tickets |

Visibility is written twice on purpose: the SQL clause filters lists without loading every row, and the Python predicate checks an object already loaded for a detail route. The danger is drift, so `test_sql_visibility_matches_detail_visibility_for_every_role` (`tests/test_visibility.py:131-155`) asserts `listed == detailed == expected` for six roles. The reports reuse the same clause (`report_summary`, `app/services.py:1046`; `report_csv`, `app/services.py:1172`), which prevents the common leak where the detail route is secured but a count or CSV export is not.

Customer-facing serialization is a separate, smaller shape: `serialize_ticket(..., staff_view=False)` omits internal notes, routing metadata, followers, and author ids. `test_customer_serialization_excludes_internal_fields_and_message_actor_ids` (`tests/test_visibility.py:177`) checks both what is missing and that staff view *does* still expose it.

## 3. Optimistic concurrency and transaction serialization

Two mechanisms, two time scales.

**Across requests: `If-Match`.** A human read version 8 five minutes ago. `check_expected_version` (`app/main.py:168-184`) compares the header with the row:

```python
raw = request.headers.get(header)
if raw is None:
    raise HTTPException(status_code=428, ...)          # never sent a version
match = re.fullmatch(r'"?([1-9][0-9]{0,9})"?', raw)
if not match or (raw.startswith('"') != raw.endswith('"')):
    raise HTTPException(status_code=422, ...)          # unusable header
if int(match.group(1)) != entity.version:
    raise HTTPException(status_code=409, ...)          # record moved
```

The browser never silently refreshes the version and resends an old draft; on 409 it keeps the draft and offers a review (see chapter 03).

**Inside one flush: `version_id_col`.** The `Versioned` mixin (`app/models.py:21-28`) makes every ORM `UPDATE` include `AND version = <loaded>`. If another session committed in between, zero rows match and SQLAlchemy raises `StaleDataError` (409 via `app/main.py:124-131`). `test_orm_compare_and_swap_rejects_a_stale_customer_write` (`tests/test_migrations.py:92`) uses two sessions to prove it. Versions are monotonic integers, not timestamps, and may advance more than once in one request; team membership edits bump it explicitly (`app/management.py:270`) because changing only the child `TeamMember` rows would not otherwise touch the team row.

**Within the request: `BEGIN IMMEDIATE`.** SQLite allows one writer. `get_db` (`app/db.py:54-65`) takes the write lock at the start of every non-GET request:

```python
if request.method not in {"GET", "HEAD", "OPTIONS"}:
    # SQLite has one writer. Acquire it before reading a number or receipt,
    # while If-Match still protects a user's earlier reviewed version.
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
```

That protects read-then-write sequences inside the request, such as `next_ticket_number` (`max + 1`) and the receipt lookup. It cannot tell you what a person read five minutes ago; that is the version header's job. You need both. `PRAGMA busy_timeout=5000` (`app/db.py:24`) makes a second writer wait up to five seconds before SQLite reports busy, which the handler at `app/main.py:149-165` maps to 503 with `Retry-After: 1`.

## 4. Idempotency and uncertain outcomes

The server commits a new ticket, then the network drops before the browser sees the response. Retrying with a *new* key creates a second ticket. Retrying with the *same* key and the same normalized content lets `find_receipt` (`app/receipts.py:38-62`) return the first ticket. Same key, different content: 409, because that is a different proposed operation. The browser supports this by keeping the key on the form until success: `creationKey` (`app/static/app.js:108-112`) stores a `crypto.randomUUID()` in `form.dataset.operationKey`, and only a successful response deletes it (`app/static/app.js:588-589`).

Receipt and ticket are written in the same transaction (`app/main.py:1044-1045`), so there is never a receipt without its ticket or a ticket without its receipt. `test_failed_receipt_insert_rolls_back_ticket_and_customer` (`tests/test_creation_receipts.py:76`) injects a failure into the receipt write and asserts that neither the ticket nor a new customer survives.

Replies and edits do not use receipts; they use the reviewed version. If a reply succeeded but its response was lost, resending with the old version is a 409, and the user must look at the conversation to see whether the message already exists. `fetchJSON` (`app/static/app.js:3-46`) says exactly that when the connection fails: "The server may have saved your change." A timeout does not mean nothing happened.

## 5. Deletion and time are domain decisions

- **Ticket delete is soft.** `ticket_delete` (`app/main.py:1252-1275`) sets `deleted = True`, clears timers through `refresh_sla`, and audits. Messages and receipts stay; `get_ticket` (`app/services.py:838-858`) and both visibility functions exclude deleted rows.
- **Configuration delete is guarded.** `delete_record` (`app/management.py:284-323`) refuses the default SLA and fallback calendar, and scans automation JSON for references because JSON columns have no foreign keys. SQL foreign keys (`PRAGMA foreign_keys=ON`, `app/db.py:23`) catch the rest as `IntegrityError` → 409.
- **Status changes move timers.** `transition_status` (`app/services.py:358-387`) clears all due dates on resolved/closed/spam and, on reopening from a terminal state, records `sla_reopened_at` so `refresh_sla` (`app/services.py:239-273`) starts a fresh resolution window. Pending and on-hold pause timers when the SLA says so (`sla_paused_for_status`, line 177): `pause_sla` stores remaining business minutes in `metadata_json["sla_pause"]` and `resume_sla` rebuilds due dates from them.
- **Business time is explicit.** `add_business_minutes` (`app/business_time.py:109-138`) walks calendar intervals in the configured timezone, uses `type(minutes) is not int` so a boolean is rejected, bounds durations at `MAX_MINUTES` and the search at `MAX_DAYS`, and raises `ScheduleError` instead of falling back to UTC for an unknown zone (`get_timezone`, line 65).

These are product rules for this app, not universal laws. The mid-level skill is making them explicit and applying them the same way in manual edits, automation, reports, and tests.

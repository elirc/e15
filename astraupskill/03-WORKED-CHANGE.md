# Worked change: prevent one customer editor from overwriting another

The product requirement is concrete: if two administrators open the same customer, saving the older editor must preserve the newer accepted record and keep the older draft available for review. This chapter walks the implementation that already exists, layer by layer, so you can see what each layer contributes and which test would fail if you removed it.

## Reproduce it with a disposable customer

![The customer editor used for the disposable record and the hostile-text check](images/02-customer-editor.png)

Start the app on a fresh demo dataset (see [the project README](../README.md)) and sign in as `admin@example.com`. Create a customer called "Concurrency learner" with the synthetic email `concurrency@example.invalid`. Open it in two browser tabs. In tab A, change the staff note to "Confirmed address by phone" and save. In tab B, change the company to "Learning Company" and save. Tab B must show a conflict, keep the company draft, and leave tab A's note in storage.

`GET /manage/customers/{id}` returns the id and version with the editable fields, produced by `management.serialize` (`app/management.py:115-127`):

```json
{"id": 12, "version": 4, "name": "Concurrency learner",
 "email": "concurrency@example.invalid", "phone": null,
 "company": null, "notes": "Original note"}
```

The ids are illustrative; use the values from your own run. The editor keeps the loaded record in `state.item` (set by `renderForm`, `app/static/app.js:794-796`) separately from the input values. It must not fetch a fresh version just before saving, because that would erase the evidence that the person edited an older record.

## Layer 1: the browser sends the reviewed version

The save callback (`app/static/app.js:971-995`):

```js
const item = state.item;
const result = await fetchJSON(
  `/manage/${state.kind}${item ? `/${item.id}` : ""}`,
  {
    method: item ? "PUT" : "POST",
    headers: item ? { "If-Match": String(item.version) } : {},
    body: JSON.stringify(payload(data)),
  },
);
renderForm(result);
showFlash(flash, "Saved. The form shows the accepted record.");
```

Two details matter. The version comes from `state.item`, not from a re-fetch. And "Saved" is shown only after `fetchJSON` resolves with the server's accepted record, which `renderForm(result)` then displays; clicking the button is not success.

## Layer 2: the route rejects a stale version before touching fields

Tab A sends:

```http
PUT /manage/customers/12
If-Match: 4
Content-Type: application/json

{"name":"Concurrency learner","email":"concurrency@example.invalid",
 "phone":null,"company":null,"notes":"Confirmed address by phone"}
```

`manage_update` (`app/main.py:1221-1234`) runs `get_admin_user` (403 for non-admins), loads the row, and calls `check_expected_version` (`app/main.py:168-184`) *before* `save_record`. 4 equals the stored version, so validation, the duplicate-name check, and assignment run; `db.commit()` then makes it durable and the ORM bumps the row to version 5.

Tab B also sends `If-Match: 4`. Now `int("4") != 5`, so the route raises 409 before any submitted field is assigned. Nothing was flushed; `get_db` (`app/db.py:62-64`) rolls back the open transaction when the request ends.

## Layer 3: the ORM guards the write itself

Even if the header check passed, the write is conditional. `Versioned` (`app/models.py:21-28`) registers `version_id_col`, so the flush is `UPDATE customers SET ..., version = 5 WHERE id = 12 AND version = 4`. If a separate session changed the row between this request's read and its flush, zero rows match and SQLAlchemy raises `StaleDataError`, which `concurrent_edit` (`app/main.py:124-131`) maps to 409. With `BEGIN IMMEDIATE` in `get_db` that window is closed for ordinary requests, but the ORM guard still protects scripts, future background jobs, and any code path that opens its own session. `test_orm_compare_and_swap_rejects_a_stale_customer_write` (`tests/test_migrations.py:92-106`) demonstrates it with two sessions.

## Layer 4: the browser keeps the draft and makes the user decide

![The conflict review the second tab sees after the first tab saved](images/03-conflict-review.png)

`fetchJSON` throws an `Error` carrying the 409 detail. `bindForm` (`app/static/app.js:74-100`) catches it in its `catch`, shows the message, and in `finally` restores each control's previous `disabled` state. It never calls `form.reset()`, so the typed values survive.

Click "Review latest while keeping draft" (`#resource-review`, handler at `app/static/app.js:996-1014`). It fetches the latest record into `state.reviewed` and shows it as JSON beside the untouched inputs. It also checks that the user has not switched to another record while the fetch was in flight (`if (state.kind !== kind || state.item?.id !== id) return;`).

Now the important part. Administration uses full replacement, and tab B's draft still contains the *old* note. If you accept the new version and save immediately, you overwrite tab A's note. So: read the comparison, copy "Confirmed address by phone" into tab B's note field, keep "Learning Company", then click "I reviewed the latest record; use its version" (`#resource-accept`, `app/static/app.js:1015-1028`). That handler asks for confirmation, sets `state.item = state.reviewed`, and leaves the draft unsaved. Only the next Save sends `If-Match: 5`.

This is deliberately a human step. Automatically merging free text, or always preferring the current tab, would hide a product decision. Practice exercise 5 adds field-level help without removing the decision.

## Verify each layer

| Layer | Evidence | Command |
| --- | --- | --- |
| Header contract (428/422/409) | `test_missing_stale_or_malformed_version_headers_reject` (`tests/test_contracts.py:104-113`) | `python -m pytest tests/test_contracts.py -k version -q` |
| Accepted then stale PUT over HTTP | `test_customer_crud_conflict_validation_pagination_and_roles` (`tests/test_crud_and_files.py:17-51`) | `python -m pytest tests/test_crud_and_files.py -k customer_crud -q` |
| ORM compare-and-swap | `tests/test_migrations.py:92` | `python -m pytest tests/test_migrations.py -k compare_and_swap -q` |
| Retained draft and review UI | Chromium workflow in `verification/verify_browser.py` | see [VERIFICATION.md](VERIFICATION.md) |

The HTTP test is worth reading line by line. It creates a customer, sends a PUT with no header (428), with an unknown field (422), then an accepted edit, then the *same* old header again (409), and finally searches for `%` to prove the accepted name `Changed % learner` is what is stored and that `%` is matched literally. Use the virtual-environment interpreter from the README (`.\.venv\Scripts\python.exe`) in place of `python` if your shell's `python` is not that one.

## Vary the example

Predict the status and the unchanged state before running each:

| Request | Expected | Rejected by |
| --- | --- | --- |
| PUT with `{"...", "unknown": "typo"}` | 422 | `StrictBody` `extra="forbid"` via `contracts.validate` |
| POST a second customer with the same name, any case | 409 | duplicate-name check in `save_record` (`app/management.py:240-250`) |
| PATCH a ticket with `{"team_id": 999999}` | 422, version unchanged | `assignment` in `app/references.py`; see `tests/test_crud_and_files.py:126-127` |
| DELETE a customer that a ticket references | 409 | SQLite foreign key → `IntegrityError` → `app/main.py:139-146` |
| Same PUT twice with a fresh version each time | 200, 200 | nothing; idempotent replacement |

For each, write one sentence naming the boundary that rejected it and why no partial update was committed.

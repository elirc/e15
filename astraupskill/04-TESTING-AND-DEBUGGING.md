# Test behavior, then investigate failures at the right boundary

Run tests only against disposable data. The shared `client` fixture (`tests/conftest.py:28-67`) creates a new SQLite file and upload directory under pytest's `tmp_path`, points `config`, `services`, and `main` at them with `monkeypatch`, runs the real `migrate_database`, seeds synthetic demo data with `services.seed_database`, and swaps `get_db` for an `isolated_db` that also runs `BEGIN IMMEDIATE` on writes. It never touches your configured `HELPDESK_DATA_DIR`. Server startup itself does not seed accounts; only this fixture and `python -m app.setup demo` do.

A second style of fixture, `fixture` in `tests/test_visibility.py:34-128`, skips HTTP entirely: it builds two customers, two teams, six users (one per role), and seven tickets with hand-chosen visibility, then yields `(db, users, tickets)`. Use it when you are testing a service function; use `client` when the HTTP contract (status codes, headers, serialization) is the point.

## Start with the smallest relevant suite

From the project root with the README's virtual environment active (or prefix with `.\.venv\Scripts\python.exe`):

```powershell
python -m pytest tests/test_contracts.py -q              # types, omission/null, If-Match parsing
python -m pytest tests/test_creation_receipts.py -q      # idempotency keys and receipts
python -m pytest tests/test_crud_and_files.py -q         # CRUD, stale edits, uploads, rollback cleanup
python -m pytest tests/test_visibility.py -q             # role parity, reports, CSV escaping
python -m pytest -q                                      # everything: 156 collected cases
python -m pytest --collect-only -q | Select-Object -Last 1   # count without running
```

There are 12 test modules, 76 test functions, and 17 `parametrize` decorators, expanding to 156 cases. A full run takes a few minutes (218 s on a 2026-10-06 re-run; 411 s on the original recording machine), most of it in password hashing and per-test database setup, so iterate with `-k` on one file. Use `-x` to stop at the first failure and `-s` to see `print` output.

| Module | Covers |
| --- | --- |
| `test_contracts.py` | wrong types, unknown fields, zero-minute SLAs, version header parsing |
| `test_creation_receipts.py` | same-key retry, changed content, simultaneous requests, legacy receipts, rollback when the receipt cannot be stored |
| `test_crud_and_files.py` | customer and configuration CRUD, reference guards, stale ticket edit, timers on close/reopen, upload limits and rollback |
| `test_visibility.py` | SQL vs object visibility for every role, report and CSV scope, customer serialization |
| `test_reply_timers.py` | customer vs staff reply after a paused SLA |
| `test_business_time.py` | calendar validation, weekends, split shifts, DST, horizon |
| `test_migrations.py` | legacy upgrade with backup, repeat/concurrent startup, refusal of unknown layouts, rollback on DDL failure, ORM compare-and-swap |
| `test_http_boundary.py` | duplicate keys, NaN, foreign origin, body limits, chunked replay |
| `test_auth_contracts.py` | malformed password hashes, token expiry, inactive accounts, login field shapes |
| `test_intake_and_history.py` | intake not editing existing profiles, merge/split moving messages and attachments |
| `test_setup_and_audit.py` | explicit owner/demo setup, read-only storage audit |
| `test_mvp.py` | original end-to-end ticket workflows and the shared `login` helper |

Do not replace production code with an "always succeeds" stub to make tests fast. The fixture caches a *real* hash for the shared demo password (`fixture_password`, `tests/conftest.py:21-25`) and leaves `verify_password` untouched. That is faster setup, not bypassed authentication.

## Read a failure by its status code

Every response carries `x-request-id`; quote it when you report a bug. Never paste session cookies or tokens.

| Status | Most likely source | First thing to check |
| --- | --- | --- |
| 403 `Use the application from its own browser origin` | `HttpBoundary` origin check (`app/http_boundary.py:42-63`) | Are you calling from a different host/port than the page? |
| 413 | body cap (`app/http_boundary.py:81-86`) or attachment limit (`app/attachments.py:69-73`) | Which limit: 1 MiB JSON, 12 MiB body, 5 MiB file, 10 MiB files combined? |
| 422 `Invalid JSON request` | strict JSON parse in the boundary | duplicate key, `NaN`, or a top-level array |
| 422 with a field path, e.g. `member_ids.0: ...` | `contracts.validate` | Is it an integer array or a string? blank vs null vs 0? misspelled key? |
| 428 | missing `If-Match` or `Idempotency-Key` | Did the client send the version it loaded / a UUID4? |
| 409 `This record changed since you loaded it` | `check_expected_version` | Reload and compare; do not just resend |
| 409 `The change conflicts with an existing name, receipt or referenced record` | `IntegrityError` handler (`app/main.py:139-146`) | duplicate name, FK reference |
| 409 `This operation key already belongs to different content` | `find_receipt` | Same key reused for an edited draft |
| 503 `Local storage is busy` | SQLite busy/locked after the 5 s `busy_timeout` | Another writer held the lock; keep the draft and retry |

Repeatedly clicking Save without understanding a 409 is not a fix. For a 503 or a dropped connection, remember the server may already have committed: inspect the latest record before retrying anything that is not idempotent.

## Test the failure after a file is written

`test_upload_authorization_download_and_rollback_cleanup` (`tests/test_crud_and_files.py:155-223`) is the model to copy. Its last section replaces `services.run_automations` with a function that raises, *after* the attachment has been written:

```python
def fail(*args, **kwargs):
    raise main.HTTPException(status_code=503, detail="Injected after-file failure")

monkeypatch.setattr(main.services, "run_automations", fail)
response = client.post(url + "/reply", data={"body": "Rollback file"},
                       files={"files": ("rollback.txt", b"rollback")},
                       headers=version(client, url))
assert response.status_code == 503 and set(upload_dir.iterdir()) == before
```

It asserts both sides: the response failed *and* the upload directory is byte-for-byte the set it was before. The cleanup comes from the `after_rollback` listener (`app/attachments.py:25-34`), which deletes only paths recorded in `db.info["new_uploads"]` that are `.blob` files directly under the upload root. Testing only the status code would miss an orphan file.

A process crash is different: no listener runs after the process is gone. The [storage audit](../app/storage_audit.py) (`python -m app.storage_audit`) lists unreferenced files and missing or mismatched records without deleting anything; `test_storage_audit_reports_orphans_without_deleting_them` (`tests/test_setup_and_audit.py:50-63`) pins the read-only promise.

## Browser timing bugs

A browser run caught a bug backend tests cannot see. Saving a canned reply accepted the record and rebuilt the editor, which enabled Delete, but the save handler was still running `refreshLookups` (three fetches, `app/static/app.js:767-776`) and `load()`. The handler's `state.busy` guard silently ignored the user's Delete click. The fix routes all control state through `setBusy` → `syncBusyControls` (`app/static/app.js:782-793`), which disables the form, selector, and actions together and is restored only in the save handler's `finally`.

The regression test (`verification/verify_browser.py:216-234`) intercepts the follow-up `/data/bootstrap` request and, before letting it continue, asserts that Delete, the resource selector, and the new Title field are disabled; then it waits for Delete to become enabled and deletes normally. It tests the state transition directly instead of sleeping. When you debug a similar form, compare three things: how the button looks, its DOM `disabled` property, and whether the handler's state would accept the click. They should agree.

`verify_browser.py` creates its own demo dataset, starts a loopback server, drives Chromium through 15 workflow checks, saves screenshots, and stops only the server it started. `verify_rendering.py` pushes hostile strings through the rendering helpers to check DOM safety. They need Playwright and a Chromium install (see [VERIFICATION.md](VERIFICATION.md)); the pytest suite does not.

## Migration checks

[Migration tests](../tests/test_migrations.py) build databases from `verification/fixtures/legacy-schema.sql`, never from a live dataset. They verify the consistent pre-migration backup, additive columns, a repeat startup that does nothing, two concurrent startups performing one migration, refusal of a future `user_version` or unknown layout, rollback after an injected DDL failure, and preservation of an existing orphan reference for manual review. A passing migration suite does not prove power-loss durability on every filesystem or compatibility with schema extensions it has never seen; say so in any change description that touches `app/migrations.py`.

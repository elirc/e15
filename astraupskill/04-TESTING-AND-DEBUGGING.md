# Test behavior, then investigate failures at the right boundary

Run tests only against disposable data. The shared [test fixture](../tests/conftest.py) creates a new SQLite database and upload directory under pytest's temporary directory, overrides the application's database dependency, and disposes the engine afterward. It does not delete or reset the configured application database. It explicitly creates synthetic demo records; server startup itself no longer seeds accounts.

## Start with the smallest relevant suite

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_contracts.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_creation_receipts.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_crud_and_files.py -q
.\.venv\Scripts\python.exe -m pytest -q
```

Contract tests are useful for type, omission, null, length, and unknown-field cases. Receipt tests cover same-key retries, conflicting content, simultaneous requests, legacy receipts, and rollback when the receipt cannot be stored. CRUD tests exercise authorization, stale versions, protected references, timer transitions, attachment download, and file cleanup after an injected failure. The full suite also covers calendar boundaries, migration rollback, report visibility, password parsing, token expiry, and history movement.

Do not replace production verification with a fake “always succeeds” function merely to make tests fast. The fixture caches a real password hash for synthetic identities, reducing repeated setup work while leaving the production password verifier active. This is different from bypassing authentication. Real owner/demo setup still creates password hashes through the normal code path.

## Inspect a request failure

Use browser developer tools to inspect the request method, URL, body, response status, and `If-Match` or `Idempotency-Key` header. Do not copy session cookies or tokens into issue reports. The response includes a request identifier to help correlate an observed failure with server activity.

For 422, compare the submitted value with [the declared contract](../app/contracts.py). Is `member_ids` an array of integers or a comma-separated string? Is the duration zero, blank, or a string? Did a misspelled action name reach the server? For 409, identify the conflicting state: row version, existing name, receipt content, linked identity, or a referenced record. Repeatedly clicking save without understanding the conflict is not a fix.

For 503 storage-busy responses, retain the draft and retry after the competing write finishes. If the response was lost, inspect the latest record before retrying a non-idempotent operation. The UI explains that the server may already have accepted the change.

## Test the failure after a file is written

A particularly useful test uploads a valid attachment and then injects a failure in automation before commit. The database transaction rolls back, and the session rollback listener removes the newly written file. Assert both sides: no accepted message references it, and the upload directory matches its previous contents. Testing only the response code would miss an orphan file.

Process termination is different from an ordinary exception. Cleanup code cannot run after the process has stopped. Use [the storage audit](../app/storage_audit.py) to list unreferenced files and missing or mismatched attachment records. It is read-only and does not automatically delete evidence. A recovery policy needs review before destructive cleanup.

## Browser and migration checks

A browser run caught a timing bug that backend tests cannot expose. Saving a canned reply accepted the record and rebuilt the editor. That rebuild enabled Delete, but the save handler still had three lookup requests and a list refresh to finish. Its internal `busy` guard ignored the user's next click. A fast computer could hide this problem; a slower refresh made it repeatable. The fix keeps the rebuilt fields and related actions disabled until the whole operation finishes, and restores them in `finally` on success or failure.

The browser regression intercepts the follow-up bootstrap request after a save. Before releasing it, the test asserts that Delete, the resource selector, and the new Title field are disabled. It then waits for Delete to become enabled and exercises deletion normally. This tests the state transition directly instead of adding an arbitrary sleep. When debugging similar CRUD forms, compare three things: what the button looks like, what its native `disabled` property says, and whether the handler's state permits the action. Those should agree.

[verify_browser.py](../verification/verify_browser.py) creates its own demo dataset, starts a loopback server, runs real forms in Chromium, saves screenshots, and stops only the server process it created. [verify_rendering.py](../verification/verify_rendering.py) probes dynamic rendering with hostile strings. These serve different purposes: one checks workflows, the other isolates DOM safety.

[Migration tests](../tests/test_migrations.py) use the retained legacy schema fixture, never a user's live database. They verify a consistent backup, additive columns, repeat startup, concurrent startup, unsupported-schema refusal, and rollback after injected DDL failure. A passing migration test does not establish power-loss durability on every filesystem or compatibility with unknown schema extensions. Record those limits in your change description.

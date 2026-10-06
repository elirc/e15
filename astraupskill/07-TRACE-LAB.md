# Trace lab: explain accepted, rejected, and uncertain operations

This lab connects the interface, server, database, and filesystem. Use the explicit disposable demo setup from [the project README](../README.md). Keep developer tools open and use synthetic content. Record request metadata (method, path, status, `x-request-id`, `If-Match`, `Idempotency-Key`) without saving cookies or tokens in your notebook.

## Trace A: a normal staff ticket creation

Create a customer in Administration, then create a ticket for that customer in Staff workspace. In the Network panel, find the `POST /tickets`, its JSON body, and its UUID `Idempotency-Key`. Now open the code:

- Browser: the create form's submit callback (`app/static/app.js:578-596`) takes the key from `creationKey` (`app/static/app.js:108-112`) and only deletes it after success.
- Route: `ticket_create` (`app/main.py:420-460`).
- Receipts: `operation_key`, `find_receipt`, `record_receipt` (`app/receipts.py:13`, `:38`, `:65`).

Write down the order you see in `ticket_create`, and check it against this list: role check (`can_reply_externally`, line 427) → validate (`contracts.TicketCreate`, line 431) → key (line 432) → receipt lookup (line 434) → resolve requester and channel (lines 437-444) → `create_ticket`, which picks `next_ticket_number`, writes the first message, event, audit row, and runs on-create automations (`app/services.py:1194-1276`) → `record_receipt` (line 458) → `db.commit()` (line 459) → serialize.

Then answer: where did the write transaction begin? (Not in this function: `get_db` ran `BEGIN IMMEDIATE` before the route body, `app/db.py:57-60`.) Why must the receipt lookup and `next_ticket_number` (`max(number) + 1`, `app/services.py:276-278`) happen after that? Two concurrent creations without the lock could read the same max and collide on the unique ticket number, or both miss the receipt and create duplicates.

Finally compare `id` and `number` in the response. The id is a database key; the number is a human-facing sequence starting at 1000 (`(current or 999) + 1`). They need not match, so never hard-code either in tests that create their own data.

## Trace B: accepted creation with a lost response

Read the lost-acknowledgment case in the browser verifier (`verification/verify_browser.py:354-371`):

```python
def lose_ack(route):
    if route.request.method == "POST":
        route.fetch()     # forward to the real local server and wait for its response
        route.abort()     # then drop it before the browser sees it
    else:
        route.continue_()
```

The server committed; the browser saw a network error. `fetchJSON` turns that into "Connection interrupted. The server may have saved your change..." (`app/static/app.js:16-20`), and the form keeps both the draft and `data-operation-key`. The verifier then removes the interception and clicks Create again: the same key and content return the original ticket via `find_receipt`, and the flash says "Submitted ticket #...". Changing the draft but keeping the key would produce 409. "Start a separate submission" (`#portal-new-operation`, `app/static/app.js:598-611`) is the only way to get a new key, and it asks for confirmation because it can create a duplicate.

Draw two timelines, server and browser. Mark the commit on the server line and the dropped connection on the browser line. This is why a client-side error can never prove that no server-side change happened.

## Trace C: an internal attachment

As staff, add an internal note with a small text file. Follow `ticket_note` (`app/main.py:533-555`) → `add_message` (`app/services.py:424-498`) → `save_attachments` (`app/attachments.py:37-85`). Read the excerpt for three details:

```python
        name = upload.filename
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 255
            or name in {".", ".."}
            or any(ord(c) < 32 or ord(c) == 127 or c in "/\\:" for c in name)
        ):
            raise HTTPException(status_code=422, ...)
        ...                                   # UTF-8 check, lines 56-61
        path = root / f"{uuid.uuid4().hex}.blob"
        size = 0
        with path.open("xb") as output:
            db.info.setdefault("new_uploads", []).append((root, path))
            while chunk := await upload.read(64 * 1024):
                ...                           # 413 once 5 MiB/file or 10 MiB total is passed
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
```

1. The original filename is validated as *display metadata* and is never used as a path.
2. The stored file gets a generated `.blob` name, opened with `"xb"` so an existing file is an error, not an overwrite.
3. The path is registered for rollback cleanup *before* the first byte is written, so even a 413 halfway through the loop is cleaned up.

Download the file and inspect the headers. `attachment_download` (`app/main.py:1278-1305`) checks the ticket's visibility, refuses customers for non-public messages with 403, and calls `download_path` (`app/attachments.py:88-101`), which requires the resolved path to sit directly in the upload root (404 otherwise) and the size on disk to match the record (409 otherwise). The response is `application/octet-stream` with `Content-Disposition: attachment` and `nosniff`, so an uploaded `.html` file is downloaded, never rendered. Sign in as the demo customer and request the same `/attachments/{id}`: you should get 403.

Then read the rollback-injection test (`tests/test_crud_and_files.py:202-213`). Explain the remaining crash window (process killed after `fsync`, before `commit`) and why [the storage audit](../app/storage_audit.py) lists potential orphans but deletes nothing.

## Trace D: pending, reply, and deadline changes

Place a ticket in `pending`. With the default SLA (`pause_on_pending` is true), `refresh_sla` calls `pause_sla` (`app/services.py:187-207`): the remaining business minutes of each active deadline go into `metadata["sla_pause"]` and the due dates become null. Look at the ticket JSON as staff and find that key.

Now have the customer reply from the portal. `public_reply_state` (`app/services.py:390-421`) moves the ticket back to `open`, then calls `refresh_sla`, which sees `sla_pause` and runs `resume_sla` (`app/services.py:210-236`) to rebuild due dates from the saved minutes. *Then* it overwrites `next_response_due_at` with a fresh window from the customer's message time. The order matters: if the new window were set first, resuming would restore the stale saved value over it. Finally have staff reply: the staff branch resumes as well and then clears `first_response_due_at` and `next_response_due_at`, because staff have now answered.

Read the two regressions in `tests/test_reply_timers.py` (lines 28 and 43). They set up an identical paused ticket with only one minute of next-response time left and assert opposite outcomes: the customer reply produces a *new* full next-response window; the staff reply produces *no* next-response deadline but keeps a resolution deadline.

## Write-up

Finish with one page covering one accepted operation, one rejected operation, and one uncertain operation. For each, state the invariant, the transaction boundary, what the user saw, and the test that pins it. If you can do that without "the framework handles it", you are practicing the reasoning this project is designed to teach.

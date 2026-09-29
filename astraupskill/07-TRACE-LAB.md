# Trace lab: explain accepted, rejected, and uncertain operations

This lab connects the interface, server, database, and filesystem. Use the explicit disposable demo setup from [the project README](../README.md). Keep developer tools open and use synthetic content. Record request metadata without saving authentication cookies or tokens in your notebook.

## The attachment write you follow in Trace C

Trace C ends inside `save_attachments`, `app/attachments.py:37`. Read the excerpt for three details: the filename is validated as display metadata only, the stored path is a generated `.blob` name, and the path is registered for rollback *before* the first chunk is written.

```python
async def save_attachments(db, ticket, message, files, upload_dir):
    files = [item for item in files if item.filename]
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=422, detail="Attach at most three files.")
    root = Path(upload_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    total = 0
    for upload in files:
        name = upload.filename
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 255
            or name in {".", ".."}
            or any(ord(c) < 32 or ord(c) == 127 or c in "/\\:" for c in name)
        ):
            raise HTTPException(
                status_code=422,
                detail="Attachment names must be short filenames without paths or control characters.",
            )
        path = root / f"{uuid.uuid4().hex}.blob"
        size = 0
        with path.open("xb") as output:
            db.info.setdefault("new_uploads", []).append((root, path))
            while chunk := await upload.read(64 * 1024):
                size += len(chunk)
                total += len(chunk)
```

## Trace A: a normal ticket creation

Create a new customer in Administration, then create a ticket for that customer in Staff workspace. In the network panel, identify the POST to `/tickets`, its JSON body, and its UUID `Idempotency-Key`. Find the corresponding code in [app.js](../app/static/app.js), `ticket_create` in [main.py](../app/main.py), and [receipts.py](../app/receipts.py).

Write down the order: validate the payload, look up the receipt, resolve references, create the ticket and initial message, run matching automation, store the receipt, commit, and return the result. Find where the request's write transaction begins. Explain why the ticket number and receipt lookup happen after obtaining the write position.

Now inspect the returned identifier and number. An identifier is a database key; a ticket number is a human-facing sequence. They need not be equal. Do not hard-code either in application logic or tests that create their own data.

## Trace B: accepted creation with a lost response

Read the lost-response case in [the browser verifier](../verification/verify_browser.py). Its route handler forwards the request to the real local server, waits for that response, and then aborts delivery to the browser. This simulates a specific failure: the server accepted the operation, but the client did not receive acknowledgment.

Observe that the form retains both the draft and its operation key. A retry with the same content returns the original ticket, and the server-side search still finds one matching ticket. Changing the draft while retaining that key should conflict. Starting a separate submission is explicit because it can create another ticket.

Draw two timelines, one for the server and one for the browser. Mark the commit on the server timeline and the connection interruption on the browser timeline. This makes it clear why a client-side error cannot prove that no server-side change happened.

## Trace C: an internal attachment

As staff, add an internal note with a small text file. Follow `ticket_note`, `add_message`, and [save_attachments](../app/attachments.py). The file is read in bounded chunks, written under a generated blob name, flushed, and associated with an attachment record. The original filename remains display metadata and is not used as a filesystem path.

Download the file and inspect the response headers. The route checks the ticket's visibility, the message kind for customers, and whether the stored path is contained in the configured upload directory. It returns the file as a download with an octet-stream content type. A customer must receive a rejection for an internal attachment even if they know its identifier.

Next read the rollback-injection test. A file can be written before later transaction work fails. The rollback listener removes only newly tracked blob paths. Explain the remaining crash window and why [the storage audit](../app/storage_audit.py) lists potential orphans without deleting them automatically.

## Trace D: pending, reply, and deadline changes

Place a ticket in pending status. Inspect the paused timer metadata and cleared active deadlines. Have the customer reply, then inspect the reopened status and new next-response deadline. Have staff reply and verify that the outstanding response deadline is cleared.

Trace the ordering in `public_reply_state` and `refresh_sla`. Paused timers must be resumed before applying the new reply's deadline effects; otherwise a restored old deadline can overwrite the correct new result. Read [the focused timer regressions](../tests/test_reply_timers.py) and explain the deliberately different expected outcome for a customer reply and a staff reply.

Finish with a one-page explanation of one accepted operation, one rejected operation, and one uncertain operation. Include the invariant, transaction boundary, user-visible result, and supporting test for each. If you can do that without relying on vague phrases such as “the framework handles it,” you are practicing the reasoning this project is designed to teach.

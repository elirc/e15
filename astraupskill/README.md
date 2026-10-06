# Help Desk: from junior CRUD work to reliable support workflows

This course uses the real Help Desk application in this repository: customers, tickets, messages, teams, channels, business calendars, SLAs, automation rules, and canned replies, built with FastAPI, SQLAlchemy, SQLite, server-rendered page shells, and plain JavaScript. The aim is a change that stays correct when input is wrong, two people edit at once, a connection fails, or existing data needs an upgrade. A working happy-path form is where that work starts.

Start with the [project setup](../README.md). Use a new `HELPDESK_DATA_DIR` for each learning session. Choose `python -m app.setup demo --acknowledge-local-only` if you want staff, customer, and integration identities ready; choose `owner` setup to configure everything yourself. Starting the server creates or upgrades the schema but never creates a login: installation and account authorization are separate responsibilities (`app/main.py:103-106` vs `app/setup.py`).

## Prerequisites and pacing

**Prerequisites:** Python 3.11+ (3.13 was used for verification) in a virtual environment installed from `requirements.lock`, basic SQL, and the HTTP status codes 409, 412/428, and 422.

**Pacing:** map and concepts about 2 h; the worked change about 3 h with the app running; practice exercises 1-3 one short session together, 4-7 one evening each, 8 is a design write-up; the trace lab 1-2 h. **Optional depth:** business-calendar and SLA arithmetic (`app/business_time.py`, Trace D) is not needed for the CRUD core; skip it on a first pass and return after practice exercise 3.

**Not your stack?** Read [08-TRANSLATION.md](08-TRANSLATION.md) after chapter 03. It maps each mechanism here to Express/Prisma and ASP.NET/EF Core.

## Route through the course

| Step | Chapter | You finish able to |
| --- | --- | --- |
| 1 | Use the app (below) | describe what staff and customers each see |
| 2 | [01 Codebase map](01-CODEBASE-MAP.md) | follow a customer edit and a portal submission from form to SQLite with file:line references |
| 3 | [02 Concepts](02-CONCEPTS.md) | explain contracts, visibility, `If-Match` vs `BEGIN IMMEDIATE`, receipts, and timer rules |
| 4 | [03 Worked change](03-WORKED-CHANGE.md) | reproduce a stale edit and name the layer that stops it |
| 5 | [04 Testing and debugging](04-TESTING-AND-DEBUGGING.md) | run a focused test, read a failure by status code, test cleanup after a written file |
| 6 | [05 Practice](05-PRACTICE.md) | ship eight changes from a one-line filter to an outbox design, each with a Check |
| 7 | [06 Solutions and review](06-SOLUTIONS-AND-REVIEW.md) | compare with reference solutions and a reviewer's findings on the current code |
| 8 | [07 Trace lab](07-TRACE-LAB.md) | explain an accepted, a rejected, and an uncertain operation end to end |

Step 1: create a customer in Administration, then a ticket in Staff workspace. Edit its subject, set it pending, reply publicly, and add an internal note. Sign in as the demo customer in a separate browser profile and compare what is visible. Explain why the internal note must be filtered on the server even though the customer UI has no button for it.

A useful milestone is being able to say why a particular rejected request made no durable change, and to point at the test that proves it.

## Your evidence notebook

For every exercise, record a one-line requirement, one accepted and one rejected example, the source functions involved, the smallest meaningful test, and a request/response excerpt. Use synthetic names. Never record real customer text, passwords, session cookies, or tokens.

"Prevent stale customer edits" becomes: Alice reads customer version 4; Bob saves a new note, producing version 5; Alice submits her older draft with `If-Match: 4`; the server returns 409; Bob's note remains stored; Alice's browser keeps her draft. That is reproducible. "Added concurrency support" is not.

## Scope and limits

This is a local learning application. It records email/webhook intake but does not run a mail server, send outbound messages, run a scheduler, or provide production identity management. Customer email changes for linked sign-in accounts are refused because transferring access needs its own verified workflow. Browser drafts live in memory, not localStorage. Read [verification and limits](VERIFICATION.md) before treating any exercise as an operational guarantee.

The mid-level milestone is a reviewable pull-request-sized change: clear requirement, correct boundary behavior, preserved data, understandable code, failure tests that would catch a regression, and an honest list of remaining limitations.

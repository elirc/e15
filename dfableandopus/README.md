# Job-readiness pack: E15 help desk

The `astraupskill/` course next door explains how this application works. This folder converts it into interview material for CRUD and back-end web roles.

## The one-paragraph pitch

E15 is a local help desk: tickets with SLAs, customers, staff roles, canned replies, attachments and a customer-facing portal, built on FastAPI and SQLAlchemy over SQLite. The work worth talking about is the invariants around the CRUD. Ticket visibility is expressed twice, once as a SQL clause and once as a per-object predicate, and a test asserts the two agree for every role, because a list that shows more than the detail page allows is a data leak that no single test catches. Every mutating request must carry the version it reviewed as `If-Match`, answered 428 when absent, 422 when malformed and 409 when stale, and the ORM carries an independent version predicate underneath. Attachments are written to disk inside the request and removed by a SQLAlchemy `after_rollback` listener when the transaction does not commit, with a read-only storage audit for the orphans a crash can still leave. SLA timers are computed in business minutes against a real timezone schedule rather than wall-clock arithmetic. Verification is 176 distinct passing checks: 156 backend cases from 76 test functions, 15 real Chromium workflow checks and 5 rendering probes.

## This is a Python project. Frame it that way.

FastAPI, SQLAlchemy 2, Pydantic. Most target roles are Node/TypeScript or ASP.NET Core, so answer in two beats: what this code does, then the named equivalent on the interviewer's stack. `astraupskill/08-TRANSLATION.md` has the mapping already, including the one that surprises people: the frontend's `detailSequence` and `listSequence` counters are the same race you fix in a React `useEffect` with a `cancelled` flag or an `AbortController`. That chapter also names what does not translate cleanly, notably that Prisma will not run data migrations for you, so the "back up, then add columns and preserve existing rows" upgrade that `app/migrations.py` performs becomes hand-written SQL on that stack.

The sentence to have ready: "The stack is Python, but nothing I decided is Python-specific. The version check is one conditional write in any language, and the visibility clause has to be the same predicate in both places whatever your ORM is."

## Two-week route

- Days 1-2: `01-INTERVIEW-QUESTIONS.md` screening group, with `app/main.py` and `app/services.py` open.
- Days 3-5: deep dive, one subsystem per sitting: visibility, revisions, attachments, business time.
- Days 6-7: `03-CODE-READING-DRILL.md`, answers closed.
- Days 8-9: `02-STORIES-AND-RESUME.md` aloud; re-read `08-TRANSLATION.md` after each story.
- Days 10-12: `04-TAKE-HOME.md` against the real suite.
- Day 13: `05-SYSTEM-DESIGN-FOLLOWUPS.md` on a whiteboard.
- Daily: `06-FLASHCARDS.md`.

## Files

- [01-INTERVIEW-QUESTIONS.md](01-INTERVIEW-QUESTIONS.md)
- [02-STORIES-AND-RESUME.md](02-STORIES-AND-RESUME.md)
- [03-CODE-READING-DRILL.md](03-CODE-READING-DRILL.md)
- [04-TAKE-HOME.md](04-TAKE-HOME.md)
- [05-SYSTEM-DESIGN-FOLLOWUPS.md](05-SYSTEM-DESIGN-FOLLOWUPS.md)
- [06-FLASHCARDS.md](06-FLASHCARDS.md)

When you rerun the browser or rendering verifiers, point `HELPDESK_BROWSER_OUTPUT` or `HELPDESK_RENDER_OUTPUT` at a new directory. The scripts refuse to overwrite an existing verification directory, which is deliberate: evidence is kept, not replaced.

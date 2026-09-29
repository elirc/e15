# Help Desk: from junior CRUD work to reliable support workflows

This course uses the real Help Desk application in this folder. You will work with customers, tickets, messages, teams, channels, business calendars, service level agreements, automation rules, and canned replies. The aim is to become comfortable delivering a change that remains correct when input is wrong, two people edit at once, a connection fails, or existing data needs an upgrade. A working happy-path form is the beginning of that work, rather than its completion.

Start with the [project setup](../README.md). Use a new `HELPDESK_DATA_DIR` for your learning session. Choose explicit demo setup if you want staff, customer, and integration identities already available. Choose owner setup if you want to build the configuration yourself. Merely starting the server creates the known schema; it never creates a known password. This distinction matters because installation and account authorization have different responsibilities.

## Prerequisites and pacing

**Prerequisites:** Python 3.13 with a virtual environment (`python -m venv .venv`, then install from `requirements.lock`), basic SQL, and the HTTP status codes 409/412/428.

**Pacing:** map + concepts about 2 h; the worked change about 3 h with the app running; one evening per practice exercise; the trace lab 1 h. **Optional depth:** the business-calendar and SLA material (calendar arithmetic, timers) is not needed for the CRUD core; skip it on a first pass and return after practice exercise 2.

**Not your stack?** Read [08-TRANSLATION.md](08-TRANSLATION.md) after chapter 03: it maps every mechanism here to Express/Prisma and ASP.NET/EF Core.

## A practical learning route

1. Spend one session using the app. Create a customer in Administration, then create a ticket in Staff workspace. Edit its subject, set it pending, reply publicly, and add an internal note. Sign in as the demo customer in a separate browser context and compare the information visible there. Explain why an internal note must be filtered on the server even if the interface has no button for it.
2. Read the [codebase map](01-CODEBASE-MAP.md) and follow one request from the HTML form to SQLite. Keep a small notebook of the file, function, input, output, and failure case at each boundary.
3. Work through [the concepts](02-CONCEPTS.md) and [the worked change](03-WORKED-CHANGE.md). Repeat their examples yourself. Predict the response before sending a stale version or a duplicate submission.
4. Use [testing and debugging](04-TESTING-AND-DEBUGGING.md) to reproduce a failure without modifying your normal database. Explain what the assertion proves and which assumptions remain untested.
5. Complete [the exercises](05-PRACTICE.md), compare your reasoning with [the review guide](06-SOLUTIONS-AND-REVIEW.md), and finish [the trace lab](07-TRACE-LAB.md).

Allow several focused sessions. Do not measure progress only by files read. A useful milestone is being able to describe why a particular rejected request made no durable change and identify the test demonstrating that fact.

## Your evidence notebook

For every exercise, record a short product requirement, one accepted example, one rejected example, the relevant source functions, the smallest meaningful test, and a screenshot or request/response excerpt. Use synthetic names and messages. Never put real customer conversations, passwords, session cookies, or integration tokens into a learning report.

For example, “prevent stale customer edits” becomes: Alice reads customer version 4; Bob saves a new note and produces version 5; Alice submits her older draft with `If-Match: 4`; the server returns 409; Bob's note remains stored; Alice's browser retains her draft. That is specific enough for another developer to reproduce. “Added concurrency support” is not.

## What this project deliberately teaches

The app uses server-rendered page shells, ordinary JavaScript forms, FastAPI, SQLAlchemy, and SQLite. You do not need a large frontend framework to learn request contracts, authorization, transaction boundaries, migrations, or user-visible failure recovery. The same ideas transfer to other stacks.

It is a local learning application. It records email/webhook intake but does not operate a mail server, deliver outbound messages, run a scheduler, or provide a production identity-management service. Customer identity changes with linked sign-in accounts are refused because transferring access deserves its own verified workflow. Browser drafts stay in memory and are not silently copied into localStorage. Read [verification and limits](VERIFICATION.md) before treating an exercise as an operational guarantee.

Your mid-level readiness milestone is a reviewable pull-request-sized change: clear requirement, correct boundary behavior, preserved data, understandable code, meaningful failure tests, and an honest explanation of the remaining limitations.

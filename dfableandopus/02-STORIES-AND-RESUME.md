# Stories, resume bullets and the spoken summary

## Story 1: one rule, two implementations, one test

**Situation.** A help desk with six roles, where what a staff user may see depends on assignment, team membership and whether they follow the ticket. The rule was needed in two shapes: a SQL predicate for list and report queries, and a per-object check for detail pages.

**Task.** Keep the two from drifting, since a list that shows a ticket whose detail page refuses it is a data leak that neither side's own tests would notice.

**Action.** I rejected the tempting fix of having one implementation, because the only way to use the Python predicate in a list query is to load the whole table. So I wrote both deliberately: `ticket_visibility_clause(user)` at `app/services.py:68` returning a SQLAlchemy boolean expression, and `ticket_is_visible_to_user(ticket, user)` at `app/services.py:101` returning a bool, with the same four staff conditions in both, assigned or no team or in one of my teams or followed by me. Then I made the duplication safe with a parametrized test asserting three-way equality rather than two-way: the set of ticket numbers the query returns, the set the predicate accepts, and a hand-written expected set. Two-way equality would pass if both implementations were wrong the same way.

**Result.** `test_sql_visibility_matches_detail_visibility_for_every_role` at `tests/test_visibility.py:142` holds for every role in the fixture. I then asserted the same scope at the two places where it is easiest to lose: the summary report (`tests/test_visibility.py:158`) and the CSV export, which asserts the agent's export is exactly ticket numbers 1, 2, 4 and 5 (`tests/test_visibility.py:173`).

## Story 2: files are not transactional

**Situation.** Ticket replies accept up to three attachments. Bytes hit the disk during the request, and the request can still be rejected afterwards by validation or authorization.

**Task.** Make an ordinary rejection leave nothing behind, and be honest about the case that cannot be covered.

**Action.** I tied cleanup to the transaction outcome rather than to a `try/except` in one route, by recording each path in `db.info["new_uploads"]` at the moment the file is opened (`app/attachments.py:65`) and hanging listeners on the SQLAlchemy session's `after_rollback` and `after_commit` events (`app/attachments.py:20-34`). Rollback unlinks; commit just forgets. The cleanup re-checks that the resolved parent is the upload root and that the name ends in `.blob` before unlinking, because a delete driven by a data structure should not trust the data structure, and an `OSError` during cleanup is logged with an instruction to run the storage audit rather than swallowed. The upload itself streams in 64 KiB chunks and raises 413 during the read once a per-file or the 10 MiB cumulative limit is passed, so an oversized file is never fully buffered, and the stored name is always a generated `uuid4().hex` plus `.blob` opened with mode `"xb"`, never the client's filename.

**Result.** `test_upload_authorization_download_and_rollback_cleanup` at `tests/test_crud_and_files.py:155` covers rejection, authorization and cleanup together. What I did not claim: abrupt process termination still orphans a file, because no listener runs. That limit is written into `astraupskill/VERIFICATION.md`, and `app/storage_audit.py` reports orphans read-only, because an audit that deleted could remove a file whose row has not committed yet.

## Story 3: the conflict the user could survive

**Situation.** Two administrators editing the same customer record. The original behaviour was last write wins.

**Task.** Reject the stale write without destroying the person's typing.

**Action.** I made the reviewed version part of the contract: `check_expected_version` at `app/main.py:168` answers 428 with no header, 422 for a malformed one and 409 for a stale one, before any submitted field is assigned, with `Versioned` (`app/models.py:21-28`) putting an independent version predicate into the ORM's `UPDATE` underneath. The half that mattered more was the client. The editor stores the reviewed version separately from the field inputs and deliberately does not re-read the current version just before saving, because that would erase the evidence that the person edited an older record. On 409 the form re-enables its controls with the typed values intact, and "Review latest while keeping draft" displays the stored record beside the draft without applying it. Because administration uses full replacement, silently accepting the newer version and saving would overwrite the other administrator's change, so the merge is a human decision.

**Result.** Verified at two layers, which was the point: the API path in `tests/test_crud_and_files.py:17`, and the browser path in the Chromium run, one of the 15 workflow checks, which demonstrates the retained draft and the review interaction. A correct API can still sit behind a frontend that clears the user's work on 409, and only one of those two layers can tell you.

## Resume bullets

- Enforced ticket visibility for six roles in two required forms, a SQL clause for list and report queries and a per-object predicate for detail access, and guaranteed they cannot drift with a role-parametrized test asserting three-way equality against a hand-written expected set.
- Implemented conditional updates across the CRUD surface with `If-Match`, returning 428, 422 and 409 for the three distinct client situations, backed by an independent ORM-level version predicate via a `Versioned` declarative mixin.
- Tied attachment cleanup to transaction outcome using SQLAlchemy `after_rollback` and `after_commit` session listeners, with path revalidation before unlink, streaming 413 enforcement during the read, and generated opaque storage names opened exclusively.
- Closed CSV formula injection in the reporting export by neutralising leading `=`, `+`, `-`, `@`, tab, carriage return and newline after whitespace stripping, covered by a seven-case parametrized test plus an assertion that ordinary text and numbers are unchanged.
- Built SLA timers on a timezone-aware business-hours calculator with a bounded day horizon, explicit `ScheduleError` messages instead of silent looping, and a `type(minutes) is not int` guard that rejects a boolean duration.
- Hardened the pre-framework HTTP boundary to reject duplicate JSON object keys, non-finite numbers, non-object bodies and cross-site state changes, with a 1 MiB JSON and 12 MiB general body cap enforced while reading.

## 60-second spoken summary

"E15 is a help desk: tickets with SLAs, customers, six roles (four of them staff), canned replies, attachments and a customer portal, on FastAPI and SQLAlchemy. The CRUD is the easy part; what I would talk about is three decisions. First, visibility is written twice, as a SQL clause and as an object predicate, because you need both and you cannot derive one from the other, so I wrote a role-parametrized test that asserts the two agree with each other and with a hand-written expected set. Second, every mutating request carries the version it reviewed, and the three failure cases get three codes: 428 if you never loaded the record, 422 if the header is broken, 409 if the record moved. On a 409 the client keeps the draft and shows the stored record beside it, because the app uses full replacement and merging text automatically would hide a product decision. Third, attachments are files, and files are not transactional, so cleanup hangs off the session's rollback event rather than a try block, and I say out loud that a crash can still orphan a file, which is why there is a read-only storage audit. Verification is 176 distinct checks: 156 backend cases from 76 test functions, 15 real browser workflows and 5 rendering probes."

## What I would do next

1. Field-level merge assistance for the conflict flow, with per-field rules written down first. The course names it as a future exercise and says the condition explicitly: explicit rules and tests, not a heuristic.
2. A reconciliation step for the storage audit that proposes deletions for review instead of only reporting, keeping the audit itself read-only.
3. Cursor pagination on the ticket list. The current list orders by `updated_at DESC, id DESC` (`app/services.py:96`), which is already a keyset-friendly ordering, so the cursor is nearly free to add.
4. The variations at the end of `astraupskill/03-WORKED-CHANGE.md`: an unknown field, a duplicate customer email, an inactive assignee and a delete of a referenced customer, predicting the status and the unchanged state before running each.

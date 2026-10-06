# Take-home: ticket watchers as a first-class resource

Budget: 3 to 4 hours, in this repository.

## Setup

Use the virtual environment described in the project `README.md`. Do not point the app at an existing dataset; use a disposable one. When you run either verifier, set `HELPDESK_BROWSER_OUTPUT` or `HELPDESK_RENDER_OUTPUT` to a new directory, because the scripts refuse to overwrite an existing verification directory.

## Context you are given

Ticket visibility is written twice on purpose: `ticket_visibility_clause(user)` at `app/services.py:68` produces the SQL predicate used by list and report queries, and `ticket_is_visible_to_user(ticket, user)` at `app/services.py:101` produces the same decision for a loaded object. Both already treat followers as a visibility grant: the SQL side via `Ticket.followers.any(TicketFollower.user_id == user.id)` (`app/services.py:79`) and the Python side via `any(follower.user_id == user.id for follower in ticket.followers)` (`app/services.py:111-112`).

Every mutating request is conditional through `check_expected_version` (`app/main.py:168`), and every versioned model inherits the `Versioned` mixin (`app/models.py:21-28`).

## The assignment

Today a staff user can only follow or unfollow a ticket *as themselves*: `POST /tickets/{ticket_id}/follow` and `POST /tickets/{ticket_id}/unfollow` (`app/main.py:558`, `:590`) always use the caller's own id, already require `If-Match`, and already run `require_ticket_access` before inserting. Read them first; they are your precedent. Make **followers a managed sub-resource of a ticket** that can name any staff user, with add and remove endpoints, and make the change without weakening either half of the visibility rule.

### Acceptance criteria

1. **Endpoints.** `POST /tickets/{ticket_id}/followers` with a body naming the user to add, and `DELETE /tickets/{ticket_id}/followers/{user_id}`.
2. **Authorization, stated explicitly.** Decide and write down who may add a follower: any staff user who can already see the ticket, or only the assignee, a support manager and an instance admin. Both are defensible; an unstated choice is not. Whatever you choose, adding a follower must not be a way to grant yourself visibility of a ticket you cannot currently see, so the permission check must run against the caller's *current* visibility, before the follower row exists.
3. **Conditional request.** Both endpoints are mutating, so both require `If-Match` against the ticket's version and answer 428, 422 and 409 exactly as `check_expected_version` does. Adding or removing a follower must advance the ticket's version, because a client holding the old version is now looking at a stale follower list.
4. **Idempotence.** Adding a follower who is already following is not an error and does not create a duplicate row. Decide whether it advances the version and justify the choice in your notes; "no change means no new version" and "every accepted request produces a receipt" are both defensible.
5. **Removal.** Removing a follower who is not following returns 404. Removing the last follower must not change the ticket's other visibility grants.
6. **Visibility parity preserved.** After your change, `ticket_visibility_clause` and `ticket_is_visible_to_user` must still agree for every role. If you touch either one, you touch both.
7. **Customer role.** A `CUSTOMER`-role user may never be added as a follower, because followers are a staff-visibility mechanism and the customer path is governed by `requester_id`. Reject with 422.

### Tests you must write

Add them to `tests/test_visibility.py`, which already has the fixture and the parity test, and to `tests/test_crud_and_files.py` for the HTTP-level cases.

At minimum:

- Extend the role-parametrized parity test at `tests/test_visibility.py:142` so that adding a follower changes the expected set for that role, and the SQL result and the object predicate both change with it. This is the central test of the exercise: an implementation that updates one side and not the other must fail here.
- A staff user who cannot see a ticket gets 403 or 404 when trying to add themselves as a follower. State which in your notes and be consistent with how the codebase treats unreachable records elsewhere.
- The three `If-Match` outcomes on `POST .../followers`: absent, malformed, stale.
- Adding an existing follower twice produces one row.
- Removing a non-follower is 404.
- Adding a `CUSTOMER`-role user is 422.
- The summary report and the CSV export reflect the new visibility for the newly added follower. The scope assertions already exist at `tests/test_visibility.py:158` and `:170`; extend rather than duplicate them.

### Commands

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q tests/test_visibility.py tests/test_crud_and_files.py
.\.venv\Scripts\python.exe -m pytest --collect-only -q | tail -1
```

The last one is how the project states its own counts, and your submission should report the new collected total. The suite before your change is 76 test functions expanding to 156 collected cases through 17 `parametrize` decorators. A full backend run took 411 pytest seconds on the recorded machine, so run the two focused files while you work.

The browser and rendering verifiers are optional for this exercise and are not required in your submission.

## What to submit

- A branch with your commits.
- `NOTES.md`: your authorization decision from criterion 2 and why; your idempotence decision from criterion 4; the status code you chose for an unreachable ticket and the precedent you followed; and anything you chose not to do.
- The output of the three commands, including the new collected-case count.

## Grading rubric

| Criterion | Strong | Weak |
|---|---|---|
| Visibility parity | Both implementations changed together; the parity test extended so it would fail if only one were | One side updated; parity test left untouched or weakened to two-way equality |
| Escalation guard | Permission evaluated against visibility *before* the follower row exists, with a test for a staff user who cannot see the ticket | Permission checked after insert, or checked against a query that already includes the new follower, making the endpoint a self-grant |
| Conditional requests | Both endpoints require `If-Match`, produce all three codes, and advance the ticket version | Mutating endpoints with no version check, or a version that does not advance so clients keep a stale follower list |
| Idempotence | Repeat add produces one row; the version decision is stated and tested | A unique-constraint error surfaced as a 500, or duplicate rows created |
| Test quality | Parametrized parity extended; report and CSV scope assertions extended; the negative cases present | Only a happy-path add and remove |
| Error contract | Codes consistent with the rest of the codebase (422 for unprocessable content, 409 for a version conflict, 404 for unreachable) | New ad-hoc codes, or 400 where the codebase uses 422 |
| Honesty in notes | Names the choice made at each fork and what is untested, for example concurrent adds of the same follower | Presents one defensible option as if it were the only one |

## Reviewer's notes

Opened first, in this order:

1. **The diff to `tests/test_visibility.py:142`.** If the parity test is unchanged, the submission has missed the point of the exercise regardless of how clean the endpoint code is. This decides most of the outcome.
2. **Where the permission check sits relative to the insert.** An endpoint that adds the row and then checks whether the caller can see the ticket is a privilege-escalation hole with a passing test suite. Look at the order of statements, not the test names.
3. **Whether the ticket version advances.** Followers change what the client sees, so the version has to move. A submission that treats followers as "not really a change to the ticket" has not thought about what the version is for.
4. **Whether both visibility functions were touched.** `app/services.py:79` and `app/services.py:111-112` are the two lines; if the diff shows one, ask why.
5. **`NOTES.md` at the forks.** Criteria 2 and 4 both have two defensible answers. What is being assessed is whether the candidate noticed the fork, not which branch they took.
6. **The collected-case count.** A submission that reports the new total from `pytest --collect-only -q | tail -1` has read `astraupskill/VERIFICATION.md`; one that says "all tests pass" has not.

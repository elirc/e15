# Code reading drill

Six drills for a screen-share round. Answers closed, ten minutes each.

## Drill 1: explain this function

`app/main.py:168-184`

```python
def check_expected_version(request: Request, entity, header: str = "if-match") -> None:
    raw = request.headers.get(header)
    if raw is None:
        raise HTTPException(
            status_code=428,
            detail=f"Send {header} with the version you reviewed before changing this record.",
        )
    match = re.fullmatch(r'"?([1-9][0-9]{0,9})"?', raw)
    if not match or (raw.startswith('"') != raw.endswith('"')):
        raise HTTPException(
            status_code=422, detail="If-Match must contain one positive row version."
        )
    if int(match.group(1)) != entity.version:
        raise HTTPException(
            status_code=409,
            detail="This record changed since you loaded it. Reload and review your retained draft.",
        )
```

Explain the three outcomes, then explain why the second condition on the `if not match` line is not redundant.

<details>
<summary>Answer</summary>

Three different client situations:

- **428**: no header. The client never loaded the record, so it is not stale, it is unconditional. 428 Precondition Required exists to say "make this request conditional", which tells a client library what to do next.
- **422**: the header exists and is not a usable version. The client is broken and reloading will not help.
- **409**: the header parses and disagrees. The client did nothing wrong, the record moved, and the detail string says what to do: reload and review your retained draft, not reload and resubmit.

The regex: `"?` on both ends makes the quotes optional, because the browser client and someone using curl write it differently and both are reasonable. `[1-9]` rejects a leading zero, `{0,9}` bounds the value at ten digits so the input cannot be arbitrarily long, and `fullmatch` forbids trailing content.

**Why the second condition is needed.** `"?...."?` is satisfied by `"4` and by `4"`, because each optional group independently matches zero or one quote. `raw.startswith('"') != raw.endswith('"')` is a parity check: true exactly when one end has a quote and the other does not. Without it a half-quoted header is silently accepted, which is a small thing that becomes a large thing when a client is generating headers by string concatenation and losing one. This is a good example to give when asked about testing regular expressions: the bug is in what the regex permits, not in what it rejects.
</details>

## Drill 2: spot the bug

A **mutated** copy of the visibility clause. The real code is `app/services.py:68-80`. Find the defect and say who gains what.

```python
def ticket_visibility_clause(user: User):
    if user.role in {Role.INSTANCE_ADMIN, Role.SUPPORT_MANAGER}:
        return true()
    if user.role == Role.CUSTOMER:
        return Ticket.requester_id == user.customer_id
    if user.role not in STAFF_ROLES:
        return false()
    return or_(
        Ticket.assignee_id == user.id,
        Ticket.team_id.is_(None),
        Ticket.team_id.in_(team_ids_for_user(user)),
        Ticket.followers.any(TicketFollower.user_id == user.id),
    )
```

<details>
<summary>Answer</summary>

The customer branch has lost its guard. The real line is:

```python
return Ticket.requester_id == user.customer_id if user.customer_id else false()
```

A customer-role user whose `customer_id` is `None` now produces `Ticket.requester_id == None`, which SQLAlchemy compiles to `tickets.requester_id IS NULL` (not `= NULL`; you can confirm with `print(Ticket.requester_id == None)`). Because `requester_id` is declared `nullable=False` (`app/models.py:225`), no ticket matches, so at first glance the mutation looks harmless.

It is not harmless for two reasons. First, the safety now depends on an unrelated schema constraint: relax that column (for example to allow tickets from deleted customers) and an unlinked customer account suddenly sees every requester-less ticket. Second, the Python-side twin `ticket_is_visible_to_user` handles the same case explicitly at `app/services.py:106-107` with `bool(user.customer_id and ...)`, which returns a hard `False`. The two implementations are now reasoning differently about the same input. Note that the parity test at `tests/test_visibility.py:142` would *not* catch this mutation as written: its fixture links the customer user to a customer, so the `None` branch is never exercised. Adding an unlinked customer user to that fixture is the test this drill should leave you wanting.

The lesson to state: when one rule is written twice, the edge cases have to be written twice too, and "the database happens to do the right thing with NULL" is not a written edge case.
</details>

## Drill 3: predict the status code

For each request. The record is customer id 12, version 4, and the caller is an administrator unless stated.

1. `PUT /manage/customers/12` with no `If-Match`.
2. `PUT /manage/customers/12` with `If-Match: "4` (opening quote only).
3. `PUT /manage/customers/12` with `If-Match: 04`.
4. `PUT /manage/customers/12` with `If-Match: 3`.
5. `POST` a JSON body containing `{"name": "a", "name": "b"}`.
6. `POST` a JSON body containing `{"score": NaN}`.
7. `POST` a JSON body that is the array `[1, 2, 3]`.
8. A `POST` from a page on a different origin, with `Sec-Fetch-Site: cross-site`.
9. A reply with four attached files.
10. A `GET` of an attachment whose file on disk is one byte shorter than its recorded size.

<details>
<summary>Answers</summary>

1. **428**, `app/main.py:170-174`.
2. **422**. The regex alone would accept it; the parity check at `app/main.py:176` rejects it.
3. **422**. `[1-9]` forbids the leading zero, `app/main.py:175`.
4. **409**, `app/main.py:180-184`.
5. **422**, and from the boundary, not from Pydantic: `unique_object` raises on the duplicate key and the boundary answers 422 (`app/http_boundary.py:13-19`, `:101-105`).
6. **422**, same place, via `parse_constant=reject_constant` (`app/http_boundary.py:22-23`).
7. **422**, same place. The body must be an object (`app/http_boundary.py:99-100`).
8. **403**, `app/http_boundary.py:64-67`. Note this is checked only for state-changing methods (`app/http_boundary.py:41`), so a cross-site `GET` is not blocked here.
9. **422**, "Attach at most three files", `app/attachments.py:39-40`. The check runs after filtering out entries with no filename (`app/attachments.py:38`), so three real files plus an empty field is fine.
10. **409**, `app/attachments.py:96-100`. Not 404 and not a 200 with truncated bytes: the database and the disk disagree, and the response says so and tells the operator to preserve the file.

The pattern to name: the ASGI boundary owns the envelope and the JSON document shape, the route owns the conditional-request contract, and the domain modules own their own resource limits. Three layers, and each answers for what it can actually see.
</details>

## Drill 4: explain this function

`app/attachments.py:25-34`

```python
@event.listens_for(Session, "after_rollback")
def cleanup_rejected_uploads(db):
    for root, path in db.info.pop("new_uploads", []):
        try:
            if path.resolve().parent == root and path.name.endswith(".blob"):
                path.unlink(missing_ok=True)
        except OSError:
            log.exception(
                "Could not remove an uncommitted upload; run the storage audit."
            )
```

Why an event listener rather than a `finally` block, why the two conditions before unlinking, and why is the `OSError` not re-raised?

<details>
<summary>Answer</summary>

**Why an event listener.** The cleanup belongs to the transaction's outcome, not to one function's control flow. A `finally` in the upload function would run on success too, and a `try/except` in the route would have to be repeated in every route that can accept an upload and would miss a rollback triggered anywhere else, for example by a database constraint at commit. Hanging it off the session means every path that rolls back is covered, including ones written later. The matching `after_commit` listener at `app/attachments.py:20-22` pops the same key without deleting, so the list does not leak across requests on a pooled session.

**Why the two conditions.** This code deletes files, driven by a list in a mutable dictionary. `path.resolve().parent == root` re-establishes that the file is inside the upload directory, and `path.name.endswith(".blob")` re-establishes that it is one of ours, since every stored file is named `uuid4().hex + ".blob"` (`app/attachments.py:62`). Neither should ever fail. That is the point: a destructive operation revalidates its own preconditions rather than trusting state assembled earlier.

**Why the `OSError` is swallowed.** This runs during rollback, and the request is already failing for some other reason. Raising here would replace the real error, the one the user needs to see, with a filesystem error. So it logs with `log.exception`, which keeps the traceback, and the message names the recovery action: run the storage audit. The cost is an orphan file, which is exactly what the audit reports, so the failure has somewhere to go.

**`missing_ok=True`** because a file that is already gone is the desired state, not an error.
</details>

## Drill 5: review this diff

A colleague wants faster CSV exports. Find the defects.

```diff
--- a/app/services.py
+++ b/app/services.py
@@
 def csv_cell(value):
-    if isinstance(value, str) and (
-        value.lstrip(" \t\r\n").startswith(("=", "+", "-", "@"))
-        or value[:1] in ("\t", "\r", "\n")
-    ):
-        return "'" + value
-    return value
+    if isinstance(value, str) and value.startswith("="):
+        return value.replace("=", "")
+    return value
 
 
 def report_csv(db: Session, user: User) -> str:
     output = io.StringIO()
     writer = csv.writer(output)
     tickets = db.scalars(
         select(Ticket)
         .options(
             joinedload(Ticket.requester),
             joinedload(Ticket.team),
             joinedload(Ticket.assignee),
         )
-        .where(Ticket.deleted.is_(False), ticket_visibility_clause(user))
+        .where(Ticket.deleted.is_(False))
         .order_by(Ticket.id)
     ).all()
```

<details>
<summary>Answer: three defects</summary>

**1. The export lost its visibility scope.** The real query at `app/services.py:1165-1174` filters on `Ticket.deleted.is_(False)` **and** `ticket_visibility_clause(user)`; the second predicate is gone. Every user who can reach the export now downloads every ticket in the system. This is the worst defect in the diff and it is easy to miss in a review that focuses on the `csv_cell` change, because the two edits are in one commit. `test_csv_uses_the_same_scope_and_neutralizes_formula_text` (`tests/test_visibility.py:170`) asserts an agent's export is exactly `{1, 2, 4, 5}` and goes red.

**2. The injection guard was narrowed to one prefix out of seven.** The real check covers `=`, `+`, `-` and `@` after stripping leading whitespace, plus a value whose first character is a tab, carriage return or newline. The replacement misses `+`, `-`, `@`, all three whitespace-prefixed forms, and any value with a leading space before the `=`, which a spreadsheet trims before evaluating. The parametrized test at `tests/test_visibility.py:204-208` covers all seven and fails on all seven: the six missed prefixes come back unchanged, and `=1+1` comes back as `1+1` instead of `'=1+1`.

**3. Stripping is the wrong remedy.** `value.replace("=", "")` corrupts the data: a legitimate subject like `status=open` becomes `statusopen`, and the export silently misreports what the ticket says. The apostrophe prefix is the correct fix precisely because it is non-destructive; the spreadsheet treats the cell as text and the original characters survive. What stops a "fix" like this is the `=1+1` case at `tests/test_visibility.py:204-208` and the `rows[0]["subject"] == "'=1+1"` assertion at `tests/test_visibility.py:174`, both of which pin the apostrophe form. The test at `tests/test_visibility.py:211-213` (ordinary text and an integer pass through untouched) still passes against this mutation, because none of its inputs contain `=`; it guards against over-escaping, not against stripping.

Also note what the diff does not do: it claims to be a performance change and removes no work. The export already loads only three relationships (`app/services.py:1167-1171`), far fewer than the staff list query does at `app/services.py:86-94`, so the expensive part is not the one being changed. If the export genuinely needed to be faster, the change would be to stream rows rather than materialise them with `.all()`, keeping the visibility clause.

Verdict: request changes, and ask for the scope change and the escaping change to be two commits.
</details>

## Drill 6: predict the output

`add_business_minutes` at `app/business_time.py:109`. Assume business hours are Monday to Friday, 09:00 to 17:00, in a single timezone.

1. `add_business_minutes(Friday 16:30, 60, bh)` returns what day and time?
2. `add_business_minutes(Saturday 11:00, 0, bh)` returns what?
3. `add_business_minutes(now, True, bh)` does what?
4. `add_business_minutes(now, 60 * 24 * 365 * 100, bh)` does what?
5. `business_minutes_between(Tuesday 10:00, Tuesday 09:00, bh)` returns what?

<details>
<summary>Answers</summary>

1. **Monday 09:30.** The loop takes the 30 minutes available before Friday's 17:00, decrements `remaining`, finds no intervals on Saturday or Sunday, and finishes the remaining 30 minutes in Monday's first interval (`app/business_time.py:128-135`).
2. **Saturday 11:00, unchanged.** The zero case returns `current` before the loop runs at all (`app/business_time.py:117-118`). Worth noticing that zero does *not* advance to the next business instant, which is a defensible choice and one you should be able to state as a choice.
3. **Raises `ScheduleError`.** The guard is `type(minutes) is not int` (`app/business_time.py:110`), not `isinstance`. `isinstance(True, int)` is `True` in Python because `bool` subclasses `int`, so an `isinstance` check would accept `True` and silently treat it as one minute. This is the single best line in the module to be asked about.
4. **Raises `ScheduleError`**, but from the *first* guard, not the horizon: 52,560,000 minutes exceeds `MAX_MINUTES` (525,600, one year), so the message is "SLA durations must be whole minutes from 0 through 525600." (`app/business_time.py:110-113`). The horizon error, "The requested SLA exceeds the 3660-day calendar horizon" (`app/business_time.py:136-138`), is reached only by an *in-range* duration on a sparse calendar, for example 525,600 minutes against a schedule with one minute of work per week (`test_sparse_calendar_rejects_a_duration_beyond_the_finite_horizon`, `tests/test_business_time.py:92`, pins this with 10,000 minutes on a one-minute Monday calendar). Either way it does not loop forever and it does not return a wrong answer. The `OverflowError` catch at `app/business_time.py:124-127` covers the other end, where the date arithmetic itself fails.
5. **0.** `business_minutes_between` returns 0 when `end <= start` (`app/business_time.py:149-150`) rather than a negative number, because a negative elapsed time in a report is a display bug waiting to happen. It also returns `None` when `end` is `None` (`app/business_time.py:144-145`), which is how an unresolved ticket is represented, and that distinction between `None` and `0` is worth stating: one means "not yet", the other means "immediately".
</details>

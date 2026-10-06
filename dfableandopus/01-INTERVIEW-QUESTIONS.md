# Interview questions: E15 help desk

Marked **J** (junior) or **M** (mid). Since the code is Python and most target roles are not, several answers close with the equivalent on Node or .NET, drawn from `astraupskill/08-TRANSLATION.md`.

## Screening

### Q1 (J). Describe the domain model.

Tickets are the centre. A ticket has a requester (a `Customer`), an optional assignee (a `User`), an optional team, a channel, an SLA, tag links, followers and messages, with attachments hanging off messages. Users carry a role from the `Role` enum at `app/models.py:31-37`: `INSTANCE_ADMIN`, `SUPPORT_MANAGER`, `AGENT`, `LIGHT_AGENT`, `CUSTOMER` and `INTEGRATION_BOT`. Six roles is more than a toy app needs, and that is the point: the visibility rules only get interesting once roles differ.

### Q2 (J). What does the request path look like?

Starlette runs the most recently added middleware outermost, so the order is the reverse of the source. Outermost is `attach_request_id` at `app/main.py:188` (registered by its decorator after lines 110-112), which accepts a client-supplied `x-request-id` only if it matches `[A-Za-z0-9._-]{1,64}` and otherwise mints one, then stamps security headers on the response (`app/main.py:196-200`). Next is `TrustedHostMiddleware` (`app/main.py:111-112`, loopback hosts only). Innermost is the pure-ASGI `HttpBoundary.__call__` at `app/http_boundary.py:37`, which checks origin and body size before FastAPI parses the body. Because the request-id middleware wraps the boundary, even a boundary 403 carries `x-request-id` and the security headers (check with `print([m.cls.__name__ for m in app.user_middleware])`). Then the dependency-injected current user, then the route in `app/main.py`, which delegates to `app/services.py` or `app/management.py`.

### Q3 (J). Where does versioning live?

In a mixin. `class Versioned` at `app/models.py:21-28` declares a `version` column defaulting to 1 and returns `{"version_id_col": cls.version}` from a `@declared_attr.directive` `__mapper_args__`, so every model that inherits it gets SQLAlchemy's optimistic concurrency without repeating itself. On Prisma that becomes `version Int @default(1)` incremented inside a conditional `updateMany`; on EF Core it becomes `[ConcurrencyCheck] public int Version` or `[Timestamp] byte[] RowVersion`, and you map `DbUpdateConcurrencyException` to 409.

### Q4 (J). What are the status codes for a conditional update?

`check_expected_version` at `app/main.py:168` gives three. No `If-Match` header is **428**. A header present but not matching the pattern is **422**. A header that parses but disagrees with `entity.version` is **409**. Note that the third is the only one where the client did nothing wrong, which is why its detail string tells the user what to do: reload and review your retained draft.

### Q5 (J). What does the HTTP boundary reject before FastAPI sees the request?

Only for state-changing methods, which is the first thing to notice: `changing` is true for anything outside `GET`, `HEAD` and `OPTIONS` (`app/http_boundary.py:41`). Then an `Origin` header that does not exactly match scheme and host, with no credentials, no path beyond `/`, no query and no fragment, is 403 (`app/http_boundary.py:43-63`); `Sec-Fetch-Site: cross-site` is 403 (`app/http_boundary.py:64-67`); and the body is capped at 1 MiB for JSON and 12 MiB otherwise (`app/http_boundary.py:9-10`, `:74`), returning 413 as soon as the running total passes the limit rather than after buffering everything.

### Q6 (M). The boundary parses JSON itself and then hands it on. Why?

To reject three JSON-level ambiguities that a normal parser accepts. `object_pairs_hook=unique_object` (`app/http_boundary.py:13-19`) rejects a duplicate field name, which otherwise silently takes the last value and is a classic parser-differential bug. `parse_constant=reject_constant` rejects `NaN` and `Infinity`, which Python's `json` accepts by default and which no database column wants. And `parse_float=finite_float` catches a float literal that overflows to infinity. A top-level array or string is also refused: the body must be an object (`app/http_boundary.py:99-100`).

The cost is that the body is consumed, so the boundary replays it through a wrapped `receive` callable at `app/http_boundary.py:108-113` with a `first` flag. That is the mechanic worth being able to explain: you cannot read an ASGI body twice without putting it back.

### Q7 (M). How is ticket visibility decided?

Twice, deliberately. `ticket_visibility_clause(user)` at `app/services.py:68` returns a SQLAlchemy boolean expression used in the list query, and `ticket_is_visible_to_user(ticket, user)` at `app/services.py:101` returns a Python bool used on a loaded object. Admins and support managers see everything; a customer sees only tickets whose `requester_id` is their `customer_id` and `false()` if they have no customer link; a staff user sees tickets assigned to them, tickets with no team, tickets in their teams, and tickets they follow.

### Q8 (M). Two implementations of one rule is usually a bug waiting to happen. How is that handled?

With a test that asserts they agree. `test_sql_visibility_matches_detail_visibility_for_every_role` at `tests/test_visibility.py:142` is parametrized over roles and asserts `listed == detailed == expected`: the set of ticket numbers returned by `staff_ticket_query` equals the set for which `ticket_is_visible_to_user` returns true, and both equal a hand-written expectation. The third term matters. Comparing the two implementations to each other alone would pass if both were wrong in the same way.

The reason for two implementations at all is that you cannot use a Python predicate in a `WHERE` clause without loading every row, and you cannot use a SQL expression on an object you already hold. The choice is between duplicating the rule and making the list endpoint load the table.

## Deep dive

### Q9 (M). Explain the version check's regular expression.

`re.fullmatch(r'"?([1-9][0-9]{0,9})"?', raw)` at `app/main.py:175`, followed by `raw.startswith('"') != raw.endswith('"')` at `app/main.py:176`. Both quotes optional, which accepts `4` and `"4"`, because the browser client and a curl user write it differently. The second condition is the interesting one: it rejects the half-quoted `"4` and `4"`, which the optional-quote regex would otherwise accept. `[1-9]` first means no leading zeros; `{0,9}` bounds the number at ten digits so the input cannot be arbitrarily long. And `fullmatch`, so there is no trailing content.

### Q10 (M). Walk me through the conflicting-edit change.

Two administrators open the same customer. Tab A changes the staff note and saves; tab B changes the company and saves with the version it loaded. Tab B gets 409, before any field is assigned. The frontend's `bindForm` catches it, re-enables the controls and leaves the typed values intact, which is the half of the feature that an API-only test cannot verify.

The part I would emphasise in an interview is the product decision, not the code. The editor keeps the reviewed version separately from the field inputs and deliberately does **not** re-read the current version just before saving, because that would erase the evidence that the person edited an older record. And "Review latest while keeping draft" shows the stored record beside the draft without applying it, because administration uses full replacement, so silently accepting the new version and saving would clobber tab A's note. Automatic merging of arbitrary text would hide a product decision behind a heuristic.

### Q11 (M). What is the second protection behind the 409, and why have both?

The `version_id_col` on the mixin. SQLAlchemy adds the loaded version to the `UPDATE`'s `WHERE` clause, so even if the header check passed, a commit that landed in between causes the write to affect zero rows and raise. The course states the reason plainly: it matters for code paths with independent sessions, and for future changes to transaction behaviour. The header check is about the user's view being old; the column is about the process's read being old. Delete one and you still have a guard, which is exactly why you keep both.

### Q12 (M). Explain the attachment upload path.

`save_attachments` at `app/attachments.py:37` streams each upload in 64 KiB chunks, tracking per-file and cumulative size and raising 413 the moment either passes `MAX_ATTACHMENT_SIZE` or the 10 MiB `TOTAL_LIMIT` (`app/attachments.py:66-73`). Note it checks **during** the read, not after, so an oversized upload is not fully buffered first. Filenames are validated before anything is opened: string, 1 to 255 characters, not `.` or `..`, no control characters and none of `/`, `\` or `:` (`app/attachments.py:46-55`), and separately must encode as UTF-8. The stored name is never the client's: files land at `root / f"{uuid.uuid4().hex}.blob"` (`app/attachments.py:62`), opened with mode `"xb"` so an existing path is an error rather than an overwrite, and `os.fsync` is called before the handle closes.

### Q13 (M). Files are not transactional. How do you keep the database and the disk consistent?

With SQLAlchemy session events. Every path written is appended to `db.info["new_uploads"]` as a `(root, path)` pair at the moment the file is opened (`app/attachments.py:65`). A listener on `after_rollback` pops that list and unlinks each file (`app/attachments.py:25-34`), and a listener on `after_commit` pops it without deleting (`app/attachments.py:20-22`). So the rollback of a request that failed validation after writing bytes leaves no orphan.

Two details worth pointing out unprompted. The cleanup re-checks that `path.resolve().parent == root` and that the name ends in `.blob` before unlinking, so a corrupted list cannot make the cleanup delete something else. And an `OSError` during cleanup is logged with a message telling you to run the storage audit rather than swallowed.

### Q14 (M). What does the storage audit exist for, given the rollback listener?

The case the listener cannot cover: abrupt process termination. If the process dies between writing the file and the rollback, no listener runs and the file is orphaned. `astraupskill/VERIFICATION.md` states this as a known limit, and `app/storage_audit.py` is the read-only reporter for it. Read-only is the design decision: an audit that deletes could delete a file whose database row simply has not committed yet.

### Q15 (M). Downloads have two checks. What are they?

`download_path` at `app/attachments.py:88`. First, the resolved path's parent must equal the resolved upload root and the file must exist, otherwise 404 (`app/attachments.py:91-95`). That is path containment done on resolved paths, which is the version that survives symlinks and `..`. Second, `path.stat().st_size != attachment.size` is a **409** (`app/attachments.py:96-100`), with a detail telling the operator to preserve the file for review. A size mismatch means the database and the disk disagree, and answering 409 rather than serving the bytes is the honest response.

### Q16 (M). Why is SLA arithmetic its own module?

Because "four business hours from now" is not four hours. `add_business_minutes` at `app/business_time.py:109` walks day by day from the start date, intersecting each day's configured intervals with the remaining budget and returning the instant where the budget runs out (`app/business_time.py:121-135`). It validates that the duration is an `int` using `type(minutes) is not int`, deliberately not `isinstance`, because `isinstance(True, int)` is true in Python and a boolean SLA duration is a configuration error rather than zero minutes. It bounds the search at `MAX_DAYS` and raises a `ScheduleError` naming the horizon rather than looping (`app/business_time.py:136-138`), and it catches `OverflowError` on date arithmetic.

`business_minutes_between` at `app/business_time.py:141` is the inverse, used for reporting, and it returns 0 rather than a negative when `end <= start`.

### Q17 (M). What breaks if I delete the `.where(Ticket.deleted.is_(False))` at `app/services.py:95`?

Soft-deleted tickets reappear in the staff list (`GET /tickets`, the only caller of `staff_ticket_query`, `app/main.py:385`). The reports are unaffected, because `report_summary` and `report_csv` each carry their own `Ticket.deleted.is_(False)` predicate (`app/services.py:1046`, `:1172`) rather than reusing this query. The detail path would still exclude them, because `get_ticket` filters `deleted` in its own `WHERE` (`app/services.py:841`) and `ticket_is_visible_to_user` checks it again (`app/services.py:102-103`), so the symptom is a list showing tickets whose detail pages 404. The parity test at `tests/test_visibility.py:142` is what catches this, which is the argument for having written it.

### Q18 (M). Your CSV export has a three-line function that does something non-obvious. Explain it.

`csv_cell` at `app/services.py:1141-1147`. If a string value, after stripping leading whitespace, starts with `=`, `+`, `-` or `@`, or begins with a tab, carriage return or newline, it is prefixed with an apostrophe. That is CSV formula injection: a spreadsheet opening the export will evaluate a cell beginning with `=`, and the payload can reach external content or shell out depending on the application. The leading-whitespace strip matters because `" +formula"` is still evaluated once the spreadsheet trims it. The parametrized test at `tests/test_visibility.py:204-208` covers all seven prefixes, and `tests/test_visibility.py:211-213` asserts ordinary text and integers pass through untouched, which is the assertion that stops someone "fixing" this by quoting everything.

### Q19 (M). The CSV and the summary report use the same visibility scope. Prove it.

`test_csv_uses_the_same_scope_and_neutralizes_formula_text` at `tests/test_visibility.py:170` asserts the exported ticket numbers for an agent are exactly `{1, 2, 4, 5}`, the same set the list query gives that agent, and in the same test asserts the neutralised subject. Pairing those two assertions in one test is deliberate: an export is the place where both a scope bug and an injection bug hide, because nobody looks at a CSV in a browser.

### Q20 (M). Customer-facing serialization. What is excluded and how do you know?

`serialize_ticket(ticket, staff_view=False)` drops `metadata`, `custom_fields`, `followers`, `tags`, `assignee`, `channel` and `first_response_due_at`, and drops `author_user_id` and `author_customer_id` from each message, leaving only public message bodies. `tests/test_visibility.py:177-201` asserts the absence of each key by set intersection and then asserts that `staff_view=True` **does** expose `metadata["private"] == "routing-secret"`, which is the assertion that makes the test meaningful: without it, a serializer that returned an empty object would pass.

## Behavioral

### Q21 (M). Tell me about a rule you implemented twice on purpose.

**S**: Ticket visibility across six roles, needed both as a SQL filter for lists and reports and as a per-object check for detail pages and authorization. **T**: Avoid the classic failure where the list shows a ticket the detail page refuses. **A**: I accepted the duplication rather than making the list load every row and filter in Python, and then I made the duplication safe with a test instead of a comment. `test_sql_visibility_matches_detail_visibility_for_every_role` is parametrized over roles and compares three things: what the query returns, what the predicate accepts, and a hand-written expected set. The third term is what makes it a test rather than a tautology. **R**: The parity holds for every role in the fixture, and the same scope is asserted again where it is easiest to forget, in the CSV export and the summary report.

### Q22 (M). Tell me about handling a failure that a database transaction could not.

**S**: Attachments are bytes on disk, and a request that writes them can still be rejected afterwards. **T**: No orphan files from ordinary rejections. **A**: I recorded every path at the moment it was opened into `db.info["new_uploads"]` and hung listeners on the session's `after_rollback` and `after_commit` events, so the cleanup is tied to the transaction outcome rather than to a `try/except` in one route. The cleanup revalidates the parent directory and the `.blob` suffix before unlinking, because a delete driven by a data structure should not trust the data structure. **R**: `test_upload_authorization_download_and_rollback_cleanup` at `tests/test_crud_and_files.py:155` covers it. What I did not claim is crash safety: abrupt termination still orphans a file, so there is a read-only storage audit that reports them and deliberately does not delete.

### Q23 (J). Tell me about a time verification changed what you shipped.

The browser runs kept finding things unit tests structurally could not. An ambiguous administration selector label; a Playwright assertion still using the five-second default and timing out; low-contrast list text and stretched sidebar controls found by opening the screenshots rather than by asserting on them; a mobile screenshot captured before the form had initialized; and a Delete control that was enabled while its handler was still refreshing after a save. That last one is a real bug, not a test artifact. The final run verifies that newly rendered fields and related actions stay disabled until the operation completes. The lesson I would offer is that "the tests pass" and "a person can use it" are different claims, and the second one needs screenshots someone actually opened.

### Q24 (J). Tell me about a number you corrected.

The backend test count. The honest statement is two numbers: 76 test functions under `tests/`, expanding through 17 `parametrize` decorators to 156 collected cases, checkable with `pytest --collect-only -q | tail -1`. The delivery total of 176 distinct checks is those 156 plus 15 browser workflow checks and 5 rendering probes, with repeated regression and clean-environment runs counted once rather than inflating the figure. A count you cannot reproduce with a command is not evidence.

## Follow-ups an interviewer asks next

### F1. "428 and 422 for the header, 409 for the version. Justify 422 over 400."

422 Unprocessable Content says the syntax was understood and the content was not usable, which is what a malformed version string is. It is also consistent with the rest of this codebase: `build_ticket_filters` answers 422 for an unknown status or priority (`app/services.py:893`, `:899`), and the boundary answers 422 for invalid JSON (`app/http_boundary.py:104`). Consistency inside one API is worth more than winning the argument about which code the RFC prefers.

### F2. "You refuse to auto-merge. What would change your mind?"

Field-level rules with tests. The course names it as a future exercise, and the condition is explicit: merge assistance needs stated rules per field, not a heuristic. For a text note, "both edited, ask" is the only safe answer. For an enum like priority, last-write-wins is defensible. I would take it field by field rather than turning it on globally.

### F3. "Your business-time code walks day by day. Isn't that slow?"

It is bounded by `MAX_DAYS` and each day does a handful of interval intersections, so the worst case is small and the common case is one or two days. The alternative, closed-form arithmetic over a weekly schedule, is faster and much harder to get right across daylight-saving transitions, which is where these bugs actually live. I would keep the loop and revisit only if a profile showed it mattered.

### F4. "The `x-request-id` header is client-supplied. Is that safe?"

Only because it is validated. `app/main.py:192` requires `[A-Za-z0-9._-]{1,64}` and falls back to a generated hex id otherwise, so a client cannot inject newlines into logs or an enormous string into every response header. Accepting a client id at all is a deliberate trade: it lets a caller correlate across systems, at the cost of a caller being able to reuse one id for many requests, which you have to remember when reading logs.

### F5. "Port the version check to Express. What is the shape?"

A middleware reading `req.header("if-match")` that answers 428 when absent and parses it otherwise, and then one conditional write: `updateMany({ where: { id, version }, data: { ..., version: { increment: 1 } } })`, treating `count: 0` as the 409. The instruction in `astraupskill/08-TRANSLATION.md` is the part to repeat out loud: the check should be one conditional write, never a read-then-compare, because a read-then-compare has a window between the read and the write.

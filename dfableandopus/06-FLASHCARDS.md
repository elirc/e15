# Flashcards

Thirty-seven cards. Cover the right column.

| Question | Answer |
|---|---|
| The six roles in this application | `INSTANCE_ADMIN`, `SUPPORT_MANAGER`, `AGENT`, `LIGHT_AGENT`, `CUSTOMER`, `INTEGRATION_BOT` (`app/models.py:31-37`) |
| Which function gives the SQL visibility predicate? | `ticket_visibility_clause(user)`, `app/services.py:68` |
| Which function gives the per-object visibility decision? | `ticket_is_visible_to_user(ticket, user)`, `app/services.py:101` |
| Why are there two? | A Python predicate cannot go in a `WHERE` clause without loading every row; a SQL expression cannot be applied to an object you already hold |
| What stops the two from drifting? | `test_sql_visibility_matches_detail_visibility_for_every_role`, `tests/test_visibility.py:142`, parametrized by role |
| Why is that test three-way rather than two-way? | Comparing the two implementations only would pass if both were wrong in the same way; the hand-written expected set is the third term |
| The four staff visibility grants | Assigned to me, no team, in one of my teams, or I am a follower |
| What does a `CUSTOMER` with no `customer_id` see? | Nothing. The clause returns `false()` explicitly rather than relying on `requester_id IS NULL` matching no rows because the column is `NOT NULL` |
| Which function enforces conditional requests, and where? | `check_expected_version`, `app/main.py:168` |
| Its three status codes | 428 absent, 422 malformed, 409 stale |
| The `If-Match` pattern | `"?([1-9][0-9]{0,9})"?` with `re.fullmatch`, plus a quote-parity check |
| Why the quote-parity check? | The optional-quote regex alone accepts `"4` and `4"`; `startswith('"') != endswith('"')` rejects the half-quoted forms |
| Which mixin gives optimistic concurrency? | `Versioned`, `app/models.py:21-28`, returning `{"version_id_col": cls.version}` from a `@declared_attr.directive` |
| Why keep both the header check and the version column? | The header catches a client with an old view; the column catches a commit between this request's read and its commit |
| Why does the editor not re-read the version just before saving? | That would erase the evidence that the person edited an older record |
| Why is conflict resolution manual? | Administration uses full replacement, so accepting the newer version and saving would clobber the other editor's change; merging arbitrary text would hide a product decision |
| Which class is the pre-framework HTTP boundary? | `HttpBoundary`, `app/http_boundary.py:33` |
| Which methods does it inspect? | Only state-changing ones: anything outside `GET`, `HEAD`, `OPTIONS` (`app/http_boundary.py:41`) |
| Body limits, and when enforced | 1 MiB for `application/json`, 12 MiB otherwise, checked while reading, 413 (`app/http_boundary.py:9-10`, `:82-86`) |
| Three JSON-level rejections the boundary adds | Duplicate object keys, non-finite numbers (`NaN`/`Infinity`), a body that is not an object |
| Why does the boundary need a `replay` callable? | It consumed the ASGI body to parse it, so it must put the bytes back for the app downstream (`app/http_boundary.py:108-113`) |
| The two CSRF signals used | An `Origin` that must match scheme and host exactly, and `Sec-Fetch-Site: cross-site` refused; both 403 |
| The `x-request-id` rule | Accepted only if it matches `[A-Za-z0-9._-]{1,64}`, otherwise a fresh `uuid4().hex` (`app/main.py:190-194`) |
| Four response headers stamped on every response | `x-request-id`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Cache-Control: no-store`, plus a CSP |
| Attachment limits | At most 3 files, 5 MiB each, 10 MiB combined (`app/attachments.py:16-17`, `app/config.py:25`) |
| When is the size limit checked? | During the 64 KiB chunk loop, so an oversized upload is never fully buffered (`app/attachments.py:66-73`) |
| What is a stored attachment named? | `uuid.uuid4().hex + ".blob"`, opened with mode `"xb"`, never the client's filename |
| Which filename characters are rejected? | Control characters, `/`, `\`, `:`, plus `.` and `..` and anything outside 1 to 255 characters |
| How is upload cleanup tied to the transaction? | `after_rollback` unlinks the recorded paths, `after_commit` forgets them (`app/attachments.py:20-34`) |
| What does the rollback listener revalidate before unlinking, and why? | Resolved parent equals the upload root and the name ends in `.blob`; a destructive operation should not trust a list assembled earlier |
| Why is the `OSError` in cleanup logged and not raised? | It runs during a rollback that is already reporting a different error; raising would replace the error the user needs |
| What can still orphan a file, and what reports it? | Abrupt process termination; `app/storage_audit.py`, read-only on purpose |
| Status when an attachment's file size differs from its record | 409, with a detail asking the operator to preserve the file (`app/attachments.py:96-100`) |
| Why `type(minutes) is not int` rather than `isinstance`? | `isinstance(True, int)` is true in Python, so a boolean SLA duration would be silently accepted as one minute (`app/business_time.py:110`) |
| What does `add_business_minutes` do when the budget exceeds the horizon? | Raises `ScheduleError` naming the day horizon rather than looping (`app/business_time.py:136-138`) |
| What does `business_minutes_between` return for `end is None` versus `end <= start`? | `None` versus `0`: "not yet" versus "immediately" |
| Which characters does `csv_cell` neutralise, and how? | `=`, `+`, `-`, `@` after stripping leading whitespace, plus a leading tab, CR or LF; prefixed with an apostrophe, non-destructively (`app/services.py:1141-1147`) |
| Which test would fail if someone "fixed" that by stripping characters? | The `=1+1` case of `test_csv_dangerous_prefixes_are_text` (`tests/test_visibility.py:204-208`) and the `'=1+1` subject assertion at `tests/test_visibility.py:174`. `test_csv_keeps_ordinary_text_and_numbers` (`:211-213`) guards the opposite mistake, over-escaping |
| Which keys does the customer serializer drop? | `metadata`, `custom_fields`, `followers`, `tags`, `assignee`, `channel`, `first_response_due_at`, plus message author ids |
| The verification totals | 176 distinct checks: 156 backend cases (76 test functions, 17 `parametrize` decorators), 15 browser workflow checks, 5 rendering probes |
| How do you reproduce the backend count? | `pytest --collect-only -q \| tail -1` |
| What do the browser verifiers refuse to do? | Overwrite an existing verification directory; set `HELPDESK_BROWSER_OUTPUT` or `HELPDESK_RENDER_OUTPUT` to a new path |

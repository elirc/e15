# Practice, ordered from small changes to mid-level work

Use a separate git branch for each exercise. Put new tests in a file of your own, for example `tests/test_practice.py`, so they can import the existing fixtures and helpers:

```python
import pytest
from app.services import build_ticket_filters, staff_ticket_query
from test_mvp import login                      # tests/test_mvp.py:18
from test_crud_and_files import version         # tests/test_crud_and_files.py:11 -> {"If-Match": "<n>"}
from test_visibility import fixture  # noqa: F401  (role/ticket fixture, tests/test_visibility.py:34)
```

Run one exercise at a time with `python -m pytest tests/test_practice.py -k <name> -q`, then the full suite before you call it done. Every **Check** below was run against this repository on 2026-10-06: the "fails today" tests failed on the unmodified code and passed after a reference implementation. Read [the solutions](06-SOLUTIONS-AND-REVIEW.md) only after writing your own design notes.

Useful facts about the `fixture` data (`tests/test_visibility.py:34-128`): tickets are numbered 1-7; tickets 3 and 4 are `resolved`; ticket 6 is soft-deleted; the users are `admin`, `agent`, `solo`, `light`, `customer`, `bot`; their visible ticket numbers are pinned at `tests/test_visibility.py:131-140`.

## 1. Warm-up: characterize the queue filter

**Goal.** Before changing behavior, write down what the current code does. The staff queue sends `view` from the `#queue-view` selector (`app/templates/staff.html:21-28`, sent by `loadTickets` at `app/static/app.js:352-361`) to `list_tickets` (`app/main.py:373-404`), which passes it to `build_ticket_filters` (`app/services.py:861-917`).

**Hints.** Read the `if/elif` chain at `app/services.py:870-888`. What happens to a `view` value that matches none of the branches? Compare with `status_value` at lines 889-894.

**Check (passes today).**

```python
def test_unknown_view_is_currently_ignored(client):
    login(client, "admin@example.com")
    plain = client.get("/tickets").json()["total"]
    bogus = client.get("/tickets", params={"view": "bogus"})
    assert bogus.status_code == 200 and bogus.json()["total"] == plain
```

Then add a second test proving the API *already* supports resolved filtering through `status_value`, without any UI:

```python
def numbers(db, user, **kw):
    args = dict(view=None, status_value=None, priority=None, search=None)
    args.update(kw)
    stmt = build_ticket_filters(staff_ticket_query(user), user=user, **args)
    return {t.number for t in db.scalars(stmt).unique().all()}

def test_status_value_resolved_already_works(fixture):
    db, users, tickets = fixture
    assert numbers(db, users["agent"], status_value="resolved") == {4}
    assert numbers(db, users["admin"], status_value="resolved") == {3, 4}
```

Write one sentence explaining why the agent sees only ticket 4 even though ticket 3 is also resolved.

## 2. Add a "Resolved" queue view

**Goal.** Staff can pick "Resolved" in the queue selector and see only resolved tickets they are already allowed to see, with a total that matches the rows.

**Hints.** Two files: an `<option>` in `app/templates/staff.html` and a branch in `build_ticket_filters`. Do not build a new query; add a `.where` to the statement you were given, which already carries `ticket_visibility_clause` from `staff_ticket_query` (`app/services.py:83-98`). `list_tickets` computes `total` from the same `stmt` (`app/main.py:392`), so the count stays consistent for free. Ask yourself whether `status_value=resolved` (exercise 1) would have been a better wiring for the UI than a new `view`, and write down your choice.

**Check (fails today, passes after).**

```python
@pytest.mark.parametrize("name,expected", [
    ("admin", {3, 4}), ("agent", {4}), ("solo", {3}), ("light", set()),
])
def test_resolved_view_respects_visibility(fixture, name, expected):
    db, users, tickets = fixture
    assert numbers(db, users[name], view="resolved") == expected
```

Then open the staff workspace, choose Resolved, and confirm the list matches. The `light` row is the authorization invariant: a filter must never widen what a role can see.

## 3. Reject unknown queue views

**Goal.** `GET /tickets?view=bogus` returns 422, consistent with an unknown `status_value` or `priority`.

**Hints.** The browser always sends `view`, and "All visible" is the empty string (`app/static/app.js:359` uses `params.set("view", $("#queue-view").value)`). `""` must keep working. Your exercise 1 characterization test should now fail; delete it and say in your commit message that the behavior change is intentional.

**Check (fails today, passes after).**

```python
def test_unknown_view_rejected_but_all_visible_kept(client):
    login(client, "admin@example.com")
    assert client.get("/tickets", params={"view": "bogus"}).status_code == 422
    assert client.get("/tickets", params={"view": ""}).status_code == 200
    assert client.get("/tickets").status_code == 200
```

## 4. Keep the selected customer during a slow lookup

**Goal.** In the staff "create ticket" panel, typing in the customer search must never drop a customer the user has already selected, and the result list should say how many matches there are or that there are none.

**Hints.** The search handler (`app/static/app.js:465-485`) already uses `customerSequence` so an older response cannot overwrite a newer one. But `fillSelect` (`app/static/app.js:274-284`) rebuilds `#create-requester` from scratch, so a selected customer who is not in the new result set disappears. Decide: keep the selected option pinned at the top, or refuse to replace the list while a selection exists? Search text, selected id, and the stored customer profile are three separate pieces of state; never write search text into a customer record.

**Check (manual, browser).** On the demo dataset: select a customer, then type a search that does not match them. The selection must still be present and selected, and the panel must say "0 matching customers" (or your wording). In DevTools, set network throttling to "Slow 3G", type `a`, then quickly `ab`; the final list must reflect `ab`. Write down which line prevents the `a` response from winning.

## 5. Field-level conflict assistance

**Goal.** After a 409 in Administration, show a table of "originally loaded", "my draft", and "latest stored" per field, highlight fields changed on both sides, and require an explicit choice for those. Never auto-overwrite either side.

**Hints.** You need three snapshots: `state.item` (what was loaded), the current form values (`payload(new FormData(form))`), and `state.reviewed` (set by the review handler, `app/static/app.js:996-1014`). Keep the comparison a pure function `(original, draft, latest) -> rows` so it is easy to reason about. The save must still send the reviewed version from `state.reviewed`, not a freshly fetched one.

**Check (manual, browser).** Reproduce [the worked change](03-WORKED-CHANGE.md) twice: once where tabs edit different fields (table suggests both, no conflict rows), once where both edit `notes` (one conflict row, Save blocked until resolved). Then, with the comparison open, save from a *third* tab and confirm your Save still gets a 409. A comparison screen does not remove concurrency.

## 6. Restore a deleted ticket as a reviewed operation

**Goal.** `POST /tickets/{id}/restore`, admin/manager only, requires `If-Match`, restores a soft-deleted unmerged ticket, keeps its messages, records an audit event, and decides what happens to status and SLA deadlines.

**Hints.** `get_ticket` filters out deleted rows (`app/services.py:841`), so you need a separate lookup. Copy the shape of `ticket_delete` (`app/main.py:1252-1275`): dependency, version check, mutation, `refresh_sla`, `audit`, commit. Write the policy before the code: previous status or `open`? New resolution window? What about a ticket that was merged (`merged_into_id`)? `transition_status` (`app/services.py:358-387`) already knows how to start a new window when leaving a terminal state.

**Check (fails today because the route does not exist, passes after).**

```python
def test_restore_is_manager_only_versioned_and_preserves_history(client):
    login(client, "admin@example.com")
    before = client.get("/tickets/1").json()
    deleted = client.delete("/tickets/1", headers={"If-Match": str(before["version"])})
    assert deleted.status_code == 200
    v = {"If-Match": str(deleted.json()["version"])}
    assert client.post("/tickets/1/restore", headers={"If-Match": "1"}).status_code == 409
    restored = client.post("/tickets/1/restore", headers=v)
    assert restored.status_code == 200, restored.text
    after = client.get("/tickets/1").json()
    assert len(after["messages"]) == len(before["messages"])
    again = {"If-Match": str(after["version"])}
    assert client.post("/tickets/1/restore", headers=again).status_code == 409   # not deleted
    client.post("/auth/logout")
    login(client, "agent@example.com")
    assert client.post("/tickets/1/restore", headers=again).status_code == 403
```

Add one more test of your own: a creation retry with the original `Idempotency-Key` after delete-and-restore must return the same ticket, not a new one.

## 7. Turn the storage audit into a reviewable recovery plan

**Goal.** `inspect_storage` (`app/storage_audit.py:14-37`) also returns a `recovery_plan` list with, per problem, the file, record id if any, problem, observed size, and a suggested action. It still changes nothing.

**Hints.** Keep the existing `record_issues` and `unreferenced_files` keys exactly as they are: `test_storage_audit_reports_orphans_without_deleting_them` (`tests/test_setup_and_audit.py:50-63`) asserts their shape, and other tools may read them. Add, do not reshape. Cover orphans, missing files, size mismatches, and paths outside the upload root.

**Check (fails today with `KeyError`, passes after; the existing audit test must still pass).**

```python
def test_audit_reports_observed_size_and_suggestion(tmp_path):
    from sqlalchemy.orm import Session
    from app.db import create_db_engine
    from app.migrations import migrate_database
    from app.storage_audit import inspect_storage
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    migrate_database(engine, tmp_path / "backups")
    root = tmp_path / "uploads"; root.mkdir()
    (root / "x.blob").write_bytes(b"12345")
    with Session(engine) as db:
        result = inspect_storage(db, root)
    orphan = result["recovery_plan"][0]
    assert orphan["observed_size"] == 5 and orphan["suggested_action"]
    assert (root / "x.blob").read_bytes() == b"12345"      # still read-only
    engine.dispose()
```

If you later add a cleanup command, it must take a previously generated plan and re-check every entry immediately before acting. A database restore can make valid newer files look orphaned.

## 8. Design an outbound delivery boundary

**Goal.** A written design (no real provider) for sending public replies as email: an outbox table, a worker contract, retries, and honest handling of uncertain results.

**Hints.** The reply and its outbox row must commit in the same transaction as `add_message` (`app/services.py:424-498`). The worker must not hold SQLite's write lock while talking to a provider (`get_db` takes `BEGIN IMMEDIATE` for every write request, `app/db.py:57-60`, so a worker needs its own short transactions). Define states such as `pending`, `sending`, `sent`, `failed`, `unknown`, a per-message idempotency id sent to the provider, bounded backoff, and a terminal state. Model a fake adapter that can accept, reject, time out before acceptance, and accept but lose the acknowledgment.

**Check (review).** Your design document answers each of these with a specific table column or state transition: What row exists if the process dies right after the reply commits? What does the worker do with a row stuck in `sending` after a restart? Which result is `unknown` and who resolves it? What is guaranteed locally, and what depends on the provider honoring your idempotency id? A reviewer should be able to trace each fake-adapter outcome to exactly one end state.

# Solutions, tradeoffs, and a review standard

This chapter has two parts. The first gives reference solutions for [the exercises](05-PRACTICE.md); the code shown is the reference implementation that made each Check pass on 2026-10-06, applied to a scratch copy (it is not committed here, so the exercises stay open). The second part is a senior-reviewer read of the code as it stands, with evidence you can reproduce.

## Part 1: exercise solutions

### 1. Characterize the queue filter

The `if/elif` chain at `app/services.py:870-888` has no `else`, so any unrecognized `view` falls through and the statement is returned unfiltered. `status_value` and `priority` are parsed through their enums and answer 422 on failure (`app/services.py:889-900`). The agent sees only ticket 4 for `status_value=resolved` because ticket 3 is in team B and unassigned, and the agent is only in team A: the status filter is added to a statement that already carries `ticket_visibility_clause`.

### 2. Resolved queue view

```python
    elif view == "awaiting_customer":
        stmt = stmt.where(Ticket.status == TicketStatus.PENDING)
    elif view == "resolved":                                   # new
        stmt = stmt.where(Ticket.status == TicketStatus.RESOLVED)
```

plus `<option value="resolved">Resolved</option>` in `app/templates/staff.html`. That is the whole change, and it is small *because* `staff_ticket_query` (`app/services.py:83-98`) applies visibility unconditionally and `list_tickets` derives both `total` (`app/main.py:392`) and the page from the same `stmt`. Never build a second "simpler" query for counts; it can leak hidden records or disagree with the page.

Wiring the option to `status_value` instead is equally valid and needs no server change, but it would mean the selector sometimes sets `view` and sometimes `status_value`. Pick one and say why. Test with actual ticket numbers, not counts: two queries can return the same count while containing different tickets.

### 3. Reject unknown views

```python
    elif view == "overdue":
        ...
    elif view:                                                  # new
        raise HTTPException(status_code=422, detail="Unknown queue view.")
```

`elif view:` rather than `else:` is the detail that matters: "All visible" sends `view=` (empty string), which must remain valid. A safer long-term shape is a `Literal[...]` query parameter type on `list_tickets`, which documents the allowed values in OpenAPI too; if you do that, keep accepting `""` or change the `<option value="">` and the JS together.

### 4. Customer lookup

Keep the selected id before rebuilding, then restore it:

```js
const chosen = $("#create-requester").value;
fillSelect($("#create-requester"), data.items, "Select a matching customer");
if (chosen && !data.items.some((c) => String(c.id) === chosen)) {
  // re-add the selected customer as the first option, then reselect it
}
$("#create-requester").value = chosen;
```

The existing `customerSequence` check (`app/static/app.js:468-475`) already invalidates older responses at the moment the user types, before the 250 ms debounce fires, which is the right place. An `AbortController` would also save bandwidth but is not enough alone: a response can resolve before the abort is processed. The sequence check is what guarantees correctness.

### 5. Conflict assistance

Keep three snapshots (`state.item`, the draft from the form, `state.reviewed`). Per field: if only the draft changed, keep the draft; if only latest changed, propose latest; if both changed to the same value, done; if both changed differently, require a choice. Send `If-Match` from `state.reviewed.version`. A second 409 is legitimate; preserve the resolved draft again rather than treating it as impossible.

### 6. Restoration

```python
@app.post("/tickets/{ticket_id}/restore")
def ticket_restore(ticket_id: int, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(get_admin_user)):
    ticket = db.get(Ticket, ticket_id)                 # get_ticket would hide it
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    check_expected_version(request, ticket)
    if not ticket.deleted or ticket.merged_into_id is not None:
        raise HTTPException(status_code=409, detail="Only a deleted, unmerged ticket can be restored.")
    ticket.deleted = False
    services.transition_status(ticket, TicketStatus.OPEN)
    services.refresh_sla(ticket, db)
    audit(db, entity_type="ticket", entity_id=str(ticket.id), action="restored",
          details={}, actor_user=user, request_id=request.state.request_id)
    db.commit()
    return serialize_ticket(get_ticket(db, ticket.id))
```

Policy chosen: restore as `open` and start a new resolution window only if the ticket was in a terminal state (`transition_status` records `sla_reopened_at` when leaving resolved/closed/spam; for a ticket that was `open` when deleted, `refresh_sla` recomputes the cleared deadlines from the original `created_at`, so they may already be overdue; decide whether that is what you want). That is a product rule; "restore the previous status" is also defensible if you write it down and test it. `get_admin_user` makes the agent case a 403 before any lookup, so a non-manager cannot even probe which ids are deleted.

The idempotency retry test passes with or without restoration, because `find_receipt` loads the ticket with `db.get` (`app/receipts.py:56`), which ignores `deleted`. See finding R3 below.

### 7. Recovery plan

```python
    plan = [
        {"file": path, "record_id": None, "problem": "unreferenced file",
         "observed_size": Path(path).stat().st_size,
         "suggested_action": "review before any deletion"}
        for path in orphans
    ]
    return {"recovery_plan": plan, "record_issues": issues, ...}
```

Extend the same idea to `issues` (record id set, file possibly missing, observed size `None` or the actual size). The reference above handles only orphans, which is enough for the Check; a complete answer covers all four categories. A plan is evidence captured at a point in time, so any future executor re-checks containment, size, and reference state immediately before acting, and keeps a recoverable copy when an action would destroy the only copy.

### 8. Outbox

One transaction writes the public message and an outbox row (`pending`, attempt 0, a UUID idempotency id). A worker claims a row in a short transaction (`pending` → `sending`, `claimed_at = now`), commits, then calls the provider *outside* any transaction. A second short transaction records `sent`, `failed` (with `next_attempt_at` and bounded backoff), or `unknown` for timeouts after the request left the process. On restart, `sending` rows older than a lease become `unknown`, not `pending`, because the provider may have accepted them. `unknown` rows are retried with the same idempotency id only if the provider deduplicates on it; otherwise a human reviews them. Exactly-once delivery to an inbox is not something a local table can promise.

## Part 2: senior review of the current code

Each finding names the evidence and how to reproduce it. All reproductions below were run on 2026-10-06 with the pytest `client` fixture.

**R1. Unknown queue views are silently ignored (inconsistent contract).** `build_ticket_filters` has no `else` for `view` (`app/services.py:870-888`) but answers 422 for an unknown status or priority (`app/services.py:889-900`). `GET /tickets?view=bogus` returns 200 with the unfiltered total. Low severity (no data leak, visibility still applies), but a client typo becomes a wrong-but-plausible list. Fix: exercise 3.

**R2. Idempotent creation returns two different response shapes.** A first `POST /tickets` returns the full serialized ticket (27 keys); a same-key retry returns only `{"id", "number", "duplicate": true}` (`app/main.py:435-436`). The bundled UI reads only `number` and `duplicate` (`app/static/app.js:590-593`), so it works, but an API client that reads `version` or `status` from the response breaks exactly on the retry path, which is the path least likely to be tested. Options: return `serialize_ticket(get_ticket(...))` in both cases with a `duplicate` flag, or document the minimal shape as the contract for both.

**R3. A retry after deletion returns a receipt for a deleted ticket.** `find_receipt` loads with `db.get(Ticket, receipt.ticket_id)` (`app/receipts.py:56`), which does not filter `deleted`. Reproduction: create with key K, `DELETE /tickets/{id}`, retry with K → 200 `{"id": ..., "duplicate": true}` for a ticket every other route now 404s. This is arguably the right *idempotency* answer (do not create a second ticket), but the client is told "existing submission" for something it cannot open. Decide explicitly and add a test either way.

**R4. A no-op PATCH still bumps the version and fires automations.** `apply_ticket_updates` records `changed["subject"]` whenever `subject` is present and non-empty, without comparing it to the current value (`app/services.py:520-522`); `type` likewise (lines 548-550). Sending the current subject moved version 4 → 5 in the reproduction, and the `if changed:` block (line 557) then writes an event, an audit row, and runs `ON_UPDATE` automations. Status, priority, team, and assignee already compare before recording (lines 525, 530, 538, 544). Consequence: another editor gets an avoidable 409, and automations may fire on nothing. Fix: compare like the other fields.

**R5. Follow/unfollow responses do not return the new version.** `ticket_follow` and `ticket_unfollow` (`app/main.py:558-619`) require `If-Match`, change `updated_at` (so the ticket's version advances through `Versioned`), and return `{"ok": True}`. A client must re-fetch before its next edit or it will 409 on its own change. The bundled UI never calls these routes, so nothing is broken today; an API consumer would hit it. Compare `ticket_delete`, which returns `version` (`app/main.py:1275`).

**R6. Visibility is duplicated, and the guard is a test.** `ticket_visibility_clause` (`app/services.py:68-80`) and `ticket_is_visible_to_user` (`app/services.py:101-115`) must change together. The parity test (`tests/test_visibility.py:131-155`) compares both to a hand-written expected set per role, which is the right design. Its gap: the fixture's customer user always has a `customer_id`, so the `customer_id is None` branch of each function is never exercised. Adding an unlinked customer user to the fixture is a cheap improvement.

**R7. Tickets without a team are visible to every staff role, including light agents.** `Ticket.team_id.is_(None)` (`app/services.py:77`) is one of the OR terms. The fixture pins this (`light` sees ticket 1, `tests/test_visibility.py:137`), so it is intentional, but it is a product rule worth stating in onboarding: routing a ticket to "no team" makes it public to all staff.

**R8. Customer validation exists in two places.** Portal intake validates with `contracts.PortalIntake`, then `get_or_create_customer` re-validates name, email, lengths, and control characters by hand (`app/services.py:1286-1312`). The rules are close but not identical (for example the hand-written email regex vs the `Email` type). Duplicated validation drifts; prefer one contract and have the helper trust its typed input, or make the helper the single source and test it directly.

**What is solid and worth copying.** `BEGIN IMMEDIATE` at the dependency level (`app/db.py:57-60`) closes read-then-write races without per-route discipline. Receipts and tickets share one commit. Upload cleanup is tied to transaction outcome by session events rather than per-route `try/except`, and re-validates paths before deleting. The boundary rejects ambiguous JSON before Pydantic sees it. Error handlers map ORM and SQLite failures to stable, user-actionable messages instead of 500s.

## Review your own change

A reviewer should be able to answer from your PR description alone: What user problem changed? Which roles and records are affected? What happens on invalid input, stale state, duplicate requests, and interruption? How was existing data preserved? Which tests demonstrate each claim, and which command runs them? Which limitations remain?

Prefer a few tests that would fail if the behavior regressed over many tests that mirror assignment statements. Include one accepted and one rejected example with real status codes. That is the difference between code that works on your screen and a change another engineer can maintain.

# Solutions, tradeoffs, and a useful review standard

This guide gives reasoning and test expectations for [the exercises](05-PRACTICE.md). It intentionally does not provide a paste-and-submit replacement for the work. Your goal is to explain why an implementation satisfies a requirement under failure, rather than reproduce a particular syntax.

## The statement the queue exercise starts from

This is `staff_ticket_query`, `app/services.py:83`. The visibility predicate is applied last and unconditionally, which is exactly why the resolved-status filter and the count should both be derived from this statement rather than from a new one.

```python
def staff_ticket_query(user: User) -> Select[tuple[Ticket]]:
    stmt = (
        select(Ticket)
        .options(
            joinedload(Ticket.requester),
            joinedload(Ticket.assignee),
            joinedload(Ticket.team),
            joinedload(Ticket.channel),
            joinedload(Ticket.sla).joinedload(SLA.business_hours),
            joinedload(Ticket.tag_links).joinedload(TicketTagLink.tag),
            joinedload(Ticket.followers).joinedload(TicketFollower.user),
        )
        .where(Ticket.deleted.is_(False))
        .order_by(Ticket.updated_at.desc(), Ticket.id.desc())
    )
    return stmt.where(ticket_visibility_clause(user))
```

## Queue filtering

Start from `staff_ticket_query(user)`, because that statement already contains the visibility predicate. Add the resolved-status condition to the existing statement. Build the count and the paginated rows from the same filtered query. Avoid creating a second “simpler” query for totals, since that can reveal hidden records or display a page count inconsistent with the list.

A good assertion compares actual ticket identifiers, not only the number of results. Two queries can return the same count while one contains an unauthorized ticket. Also check an empty page and a search string containing `%` or `_`; those characters should be literal user input, not accidental SQL wildcard control. See [visibility tests](../tests/test_visibility.py) and [the list implementation](../app/management.py).

## Customer lookup races

Keep an increasing request sequence or use an abort controller plus a result-generation check. When the user changes search text, invalidate the older request before waiting for the debounce timer. An aborted request alone is not enough: it may have already produced a result. Applying a result should also verify that it still belongs to the current search and selection state.

The test should control response ordering rather than sleep and hope for a race. Hold response A, finish response B, then release A. Assert that the interface still shows B's choices and preserves a deliberate customer selection. This turns a timing bug into a reproducible behavioral test.

## Conflict assistance

Keep three snapshots: the original accepted record, the current editable draft, and the newly fetched stored record. For each field, compare original-to-draft and original-to-latest. If only one side changed, suggest that change. If both changed to the same value, the choice is straightforward. If both changed differently, ask the user to choose or edit a combined value.

The resolved form is still just a proposal. Send the version attached to the reviewed latest snapshot; never fetch and substitute a newer version immediately before save. Another 409 is a legitimate outcome. Preserve the resolved draft again rather than treating a second conflict as an exceptional impossibility. The [worked customer example](03-WORKED-CHANGE.md) shows why full PUT replacement makes this visible.

## Restoration and historical records

A reasonable policy is to restore only a normally deleted, unmerged ticket, leave its historical messages intact, mark it open, and start a new resolution window at restoration time. That is a proposed product rule, not an existing feature. Another policy can be valid if it is explicit and consistent with reporting.

Authorize the deleted-record lookup before returning its content. Protect the mutation with the record's version. Preserve receipt mappings so a retried old creation cannot become a new ticket. Record who restored it and the previous state in the audit log. Test the policy at the API and service layers; hiding a button does not protect the route.

## Recovery and outbox design

Recovery proposals should capture evidence, not only filenames. A plan created at noon may be stale by the time it is executed. Recheck identifiers, sizes, containment, and reference state before moving or deleting anything. Keep a recoverable copy when the action can destroy the only remaining evidence. The current [read-only audit](../app/storage_audit.py) deliberately stops before that decision.

For an outbox, use one database transaction for the message and delivery intent, then a separate worker transaction for attempts and results. Do not hold SQLite's write lock while waiting for a provider. A unique operation identifier helps avoid duplicate delivery, but external exactly-once behavior requires support from the provider; a local table cannot guarantee it alone.

## Review your final change

A reviewer should be able to answer: What user problem changed? Which records and roles are affected? What happens on invalid input, stale state, duplicate requests, and interruption? How was existing data preserved? Which tests demonstrate the claims? Which limitations remain?

Prefer a short, concrete explanation supported by a few meaningful tests over a large test count that mirrors every assignment statement. Include before-and-after examples and a reproducible command. That is the difference between code that happens to work on your screen and a change another engineer can confidently maintain.

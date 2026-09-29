# The concepts behind reliable CRUD

CRUD means create, read, update, and delete, but each verb carries a contract. “Update this customer” must specify which fields may change, who may change them, which previous version the user reviewed, and what happens when another request wins first. Read [the contracts](../app/contracts.py) alongside [the management service](../app/management.py) while working through these examples.

## Validate shape before changing state

The server accepts actual integers for identifier fields and actual booleans for switches. A JSON boolean is not an acceptable identifier even though Python's `bool` is a subclass of `int`. Unknown fields are rejected: misspelling `resolution_minutes` should not produce a successful response that quietly preserves the old setting. Business minutes include zero, so `value or default` is the wrong way to choose a default. It treats a valid zero as missing.

PATCH ticket updates preserve omission. Sending `{"subject":"New subject"}` does not clear the assignee. Sending `{"assignee_id":null}` explicitly removes the assignee. Administration uses full PUT replacement: its form submits all editable fields, and omitted optional values use their defaults. That difference is intentional and should appear in your API documentation and tests.

## Authentication, authorization, and visibility

Authentication identifies the caller. Authorization decides whether that caller may perform the operation. Visibility decides which records and fields the caller can read. These are related but not interchangeable. An integration bot can submit authenticated intake and still have no staff queue access. A light agent can add an internal note but cannot send a public response. A customer can read public messages on their own tickets but cannot read a private attachment merely by guessing its numeric identifier.

[services.py](../app/services.py) uses the same visibility policy for list queries, detail checks, and reporting. This prevents a common information leak: securing the detail route while allowing aggregate counts or CSV exports to include hidden records. The customer serializer is an explicit smaller representation, excluding internal notes, routing metadata, followers, and staff actor identifiers.

## Optimistic concurrency and transaction serialization

Suppose a ticket has version 8. Two people read it. The first PATCH includes `If-Match: 8`, succeeds, and advances the version. The second PATCH still includes 8 and receives 409. Its browser retains the draft and offers a latest-record review. The application never silently updates the header and resends an old draft over someone else's work.

SQLite also permits one writer at a time. `BEGIN IMMEDIATE` obtains that write position before the application chooses the next ticket number or checks a creation receipt. This serialization protects operations within the current request. The version header protects a human's earlier review across requests. You need both ideas; a write lock acquired today cannot tell you what a person read five minutes ago.

The [Versioned mixin](../app/models.py) gives SQLAlchemy a database-level compare-and-swap condition. If a row changes between an ORM read and flush, a stale update fails instead of overwriting it. Versions are monotonic identifiers, not timestamps, and may advance more than once during a complex transaction with multiple flushes.

## Idempotency and uncertain outcomes

Imagine the server commits a new ticket, but the network drops before the browser receives its identifier. Retrying with a new UUID can create a second ticket. Retrying the same normalized content with the same UUID allows [the receipt service](../app/receipts.py) to return the first ticket. Editing the content while retaining that UUID produces 409, because it is now a different proposed operation.

Replies use a reviewed ticket version rather than a creation receipt. If a reply succeeded but its response was lost, repeating the old version fails. The user reviews the conversation to determine whether the message already exists before accepting a fresh version. A timeout does not mean “nothing happened.” Good interfaces make that uncertainty understandable.

## Deletion and time are domain decisions

Deleting a ticket removes it from active access but preserves its conversation and receipt history. Deleting referenced configuration is refused. Terminal ticket states clear active deadlines; reopening begins a new resolution window. Pending states pause selected timers according to policy. [The calendar module](../app/business_time.py) calculates elapsed business time in an explicit timezone, handles weekends and split shifts, and rejects ambiguous configuration rather than silently falling back to UTC.

These choices are not universal laws. They are documented product rules for this app. Mid-level engineering includes making those rules explicit and applying them consistently in manual edits, automation, reports, and tests.

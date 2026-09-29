> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../astraupskill/README.md) for the improved implementation.

# Review Checklists

These checklists are tailored to this repo, but they are also reusable for similar small modern web applications with a service layer, an ORM, and browser code that calls JSON/form endpoints.

## Business logic / services

### What to look for
- Are important invariants preserved when a ticket changes?
- Does the change update all related fields together?
- Does it use the existing service-layer patterns instead of introducing a side path?

### Common failure modes
- Updating `status` without updating related timestamps.
- Creating a message without updating SLA or reply metadata.
- Mutating a ticket directly in a route and skipping audit/event logic.
- Forgetting that one helper may trigger automations.

### Good questions to ask
- What else becomes true when this field changes?
- Should this operation write an audit log or ticket event?
- Is this logic supposed to run for staff, customer, integration, or all three?

### Subtle bugs a junior dev might miss
- A customer reply accidentally clearing the wrong SLA timer.
- Merge or split operations moving messages but not preserving related context.
- A "small" refactor breaking note visibility or ticket visibility rules.

## API routes / controllers

### What to look for
- Does the route authenticate correctly?
- Does it authorize correctly for both role and object-level access?
- Does it validate required input before passing to services?
- Does it commit at the right time?

### Common failure modes
- Route has auth but no ticket-level access check.
- Route trusts client-provided IDs too much.
- Route duplicates business logic that already exists in services.
- Route returns the wrong projection for portal versus staff users.

### Good questions to ask
- Why is this logic in the route instead of `services.py`?
- What happens if the requested object does not exist?
- What happens if the current user is authenticated but not allowed?

### Subtle bugs a junior dev might miss
- Using the staff serializer for a customer-facing route.
- Returning stale state because the object is not reloaded after mutation.
- Allowing an integration token to reach a route intended only for browser sessions.

## Database schema and persistence logic

### What to look for
- Are uniqueness constraints protecting important invariants?
- Are relationships clear enough for the reads this code performs?
- Does persistence code rely on ORM-loaded relationships being present?

### Common failure modes
- Missing uniqueness constraint for deduplication or many-to-many records.
- Reading JSON fields as if keys are guaranteed when they are not.
- Introducing nullable fields where the domain really expects a value.

### Good questions to ask
- Is this field canonical data or derived data?
- Should this be normalized into its own table, or is JSON acceptable here?
- What queries will become common once this feature is used heavily?

### Subtle bugs a junior dev might miss
- SQLite behaving differently from a larger production database.
- Naive versus aware datetimes producing incorrect comparisons.
- Forgetting that `flush()` is needed before child rows can safely reference a new parent.

## Frontend state and UI behavior

### What to look for
- Does the UI reflect server truth after writes?
- Is local state minimal and predictable?
- Are page-specific behaviors isolated clearly?

### Common failure modes
- Updating the DOM optimistically without re-fetching the server response.
- Letting one page initializer assume elements from another page exist.
- Forgetting to reset forms or clear stale state after actions.

### Good questions to ask
- Is the browser the source of truth here, or is the server?
- What happens if the network request fails?
- What state can go stale if another actor changes the same ticket?

### Subtle bugs a junior dev might miss
- Queue list and ticket detail drifting out of sync.
- Search/filter state accidentally lost after refresh.
- A UI change exposing an action the backend still correctly rejects, creating confusion.

## Async code / concurrency / race conditions

### What to look for
- Are multiple writes meant to be part of one conceptual operation?
- Could two actors change the same ticket in conflicting ways?
- Does attachment handling or reply handling assume exclusive access?

### Common failure modes
- Two agents acting on stale ticket state.
- Duplicate inbound payloads racing before deduplication is persisted.
- Reading state, making decisions, then writing without re-checking assumptions.

### Good questions to ask
- What if this endpoint is called twice quickly?
- What if another user changed the ticket between load and submit?
- Is this operation idempotent, or does it need to be?

### Subtle bugs a junior dev might miss
- A public reply arriving after automation has already moved the ticket to another status.
- SLA pause/resume logic behaving incorrectly if multiple status updates happen close together.

## Auth / permissions / security-sensitive paths

### What to look for
- Does the code distinguish authentication from authorization?
- Are secrets hashed before storage?
- Are customer-facing routes guaranteed to stay customer-scoped?

### Common failure modes
- Checking role but not ownership.
- Exposing internal notes or audit data in portal responses.
- Storing or comparing raw tokens directly.
- Forgetting that light agents should not send external replies.

### Good questions to ask
- Who is allowed to call this?
- Who is allowed to see the returned data?
- What is the worst-case leak if this check is wrong?

### Subtle bugs a junior dev might miss
- A helper reused by both portal and staff paths without filtering sensitive fields.
- Accepting bearer tokens on routes where cookie-based browser assumptions were expected.

## Realtime or event-driven code

This repo does not have websockets or a separate event bus, but it does have event-driven behavior in the form of automations, audit logging, and ticket events.

### What to look for
- Does the event-producing action write all required side effects?
- Are automations deterministic enough for current expectations?
- Is event order meaningful?

### Common failure modes
- Trigger firing twice when a route and service both call it.
- Event log saying one thing while ticket state says another.
- Automation conditions matching more often than expected.

### Good questions to ask
- What event causes this automation to run?
- Could this same business change trigger multiple handlers?
- If an automation mutates state, what tests prove that is safe?

### Subtle bugs a junior dev might miss
- A canned reply automation accidentally acting like a user reply in later logic.
- Event payloads becoming inconsistent after a schema change.

## Error handling and observability

### What to look for
- Are error paths returning useful HTTP responses?
- Are important operations leaving enough audit or event breadcrumbs?
- Does the code preserve request context where it matters?

### Common failure modes
- Generic 500 instead of a domain-meaningful 400/403/404.
- Swallowing useful detail in the frontend and making debugging harder.
- Mutation succeeds but audit/event logging is skipped.

### Good questions to ask
- If this fails in production, how would we diagnose it?
- Does the caller get enough information to recover?
- Should this error be visible to the end user or only staff?

### Subtle bugs a junior dev might miss
- Inconsistent audit coverage making some changes effectively invisible during debugging.
- Frontend `fetchJSON(...)` turning server errors into vague messages if response shapes drift.

## Types, contracts, and validation

### What to look for
- Are route inputs validated enough for the code paths they drive?
- Do enum-like values stay aligned between frontend and backend?
- Are JSON field assumptions defensive enough?

### Common failure modes
- Route accepts raw dicts and silently trusts shape.
- Frontend sends string IDs where backend logic assumes numbers.
- New enum values added in one place but not the other.

### Good questions to ask
- What invalid input could still get through here?
- Would a Pydantic model or helper make this contract safer?
- Are we converting types explicitly or relying on coincidence?

### Subtle bugs a junior dev might miss
- Blank form values becoming empty strings instead of `null`.
- Status/priority strings reaching enum constructors and raising at runtime.

## Tests and missing coverage

### What to look for
- Does the change affect a core invariant that should have a test?
- Are you extending an existing behavior test or inventing a narrow unit test that misses the real flow?

### Common failure modes
- Route changes without any integration-style assertion.
- Tests only cover happy paths.
- Security-sensitive behavior is tested for success but not denial.

### Good questions to ask
- Which existing test is closest to this behavior?
- What is the failure mode if this code is wrong?
- Can I write one test that proves the invariant instead of many shallow ones?

### Subtle bugs a junior dev might miss
- Portal and staff behavior diverging because only one side was tested.
- Duplicate ingestion still returning 200 but silently creating extra rows.

## A useful review habit for this repo

For any non-trivial change, ask:
1. Which route enters this flow?
2. Which service function is the real source of behavior?
3. Which model fields should change together?
4. Which users should and should not be allowed to do this?
5. Which test would catch the most embarrassing bug here?

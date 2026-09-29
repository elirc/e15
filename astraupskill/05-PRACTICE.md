# Practice projects, ordered from small changes to mid-level work

Use a separate branch or copy for each exercise and a fresh learning data directory. Keep the accepted implementation available so you can compare behavior. Each exercise below asks for a small product change and evidence that it preserves an existing rule. Read [the solution discussion](06-SOLUTIONS-AND-REVIEW.md) only after writing your own design notes.

## 1. Add a useful queue filter

Add a “Resolved” option to the staff queue selector. Follow the option through the URL query into `build_ticket_filters` in [services.py](../app/services.py). The filter must still respect the existing user's visibility and pagination. Create visible and hidden resolved tickets in a test fixture. Verify that the filtered result contains only visible resolved records, and that the reported total uses exactly the same filter.

Acceptance examples: an agent sees their team's resolved ticket; a customer cannot call the staff queue; an agent does not gain access to another team's ticket by using the filter. This is a good first exercise because the change is small but the authorization invariant is substantial.

## 2. Improve customer lookup without changing identity

The staff ticket form searches customers by name or email. Add a clear result count and an empty-state explanation. Retain the selected customer if a background search finishes after the user has already selected a result. Include a browser test that deliberately delays one search response, starts a second search, and confirms the older result cannot replace the newer choices.

Do not implement this by changing the customer's stored name to match the latest search text. Search inputs, draft inputs, and persisted profiles are separate state. Use the sequence checks already present in [app.js](../app/static/app.js) as a starting point, and explain exactly what each sequence invalidates.

## 3. Add field-level conflict assistance

Administration currently shows the latest record beside the retained full-replacement draft. Add a comparison table with “originally loaded,” “my draft,” and “latest stored” values. Highlight fields changed in both the draft and the stored record. Offer an explicit choice for conflicting fields; do not automatically overwrite either value.

Use the customer example in [the worked change](03-WORKED-CHANGE.md). A meaningful test has two editors change different fields, then two editors change the same note. Verify that the resolved submission still includes the reviewed latest version, and that another intervening write can produce another conflict. A comparison screen does not eliminate concurrency.

## 4. Add ticket restoration as a reviewed operation

Ticket deletion currently preserves history and receipts while hiding the ticket from active access. Design a manager-only restoration workflow. It needs a separate deleted-record query, an explicit version check, an audit event, and a decision about status and SLA deadlines after restoration. Do not expose the deleted queue through ordinary customer routes.

Write the behavior before the code. Should restoration return the previous state or reopen the ticket? What happens to a merged source? Which deadline origin is appropriate? Test unauthorized access, stale restoration, repeated restoration, preserved messages, and creation-receipt retries after deletion and restoration.

## 5. Make attachment recovery reviewable

Extend the read-only [storage audit](../app/storage_audit.py) into a proposed recovery report. Include the file, record identifier if any, problem category, observed size, and a suggested action. The first version should still make no changes. Add tests for missing files, unexpected size, paths outside the configured directory, and orphan blobs left by a simulated interrupted request.

If you later implement cleanup, require an explicit selected plan whose inputs are rechecked immediately before action. Never infer that every unreferenced file is disposable. A database restore can temporarily make valid later files appear orphaned.

## 6. Design an outbound delivery boundary

The app records replies but does not send email. Design an outbox table and a worker contract without connecting a real provider. The reply and outbox entry should commit together. The worker needs a retry identifier, bounded backoff, a terminal failure state, and a way to distinguish accepted delivery from uncertain transport results.

Use a fake adapter that can accept, reject, time out before acceptance, and accept before losing its acknowledgment. Document what is guaranteed locally and what depends on the external provider. This exercise combines transactions, idempotency, observability, and operational judgment—the kind of reasoning expected beyond basic CRUD implementation.

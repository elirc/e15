# Read the code by following a request

Begin with [the application entry point](../app/main.py), but do not try to memorize every route. Trace one operation, then generalize. Creating a customer is a useful first path because it has a form, a strict contract, a resource service, a database transaction, an audit event, and an accepted response.

## The main pieces

| File                       | Responsibility                                            | Question to ask while reading                     |
| -------------------------- | --------------------------------------------------------- | ------------------------------------------------- |
| `app/templates/admin.html` | Page structure, labels, list and editor containers        | Can a keyboard user identify each field?          |
| `app/static/app.js`        | Fetching, form capture, drafts, versions, rendering       | What happens if the response never arrives?       |
| `app/main.py`              | HTTP routes, authentication dependencies, error responses | Who may call this operation?                      |
| `app/contracts.py`         | Bounded types and cross-field validation                  | Is omitted data different from explicit null?     |
| `app/management.py`        | Configuration CRUD and relationship checks                | Can this edit break a referenced record?          |
| `app/services.py`          | Ticket lifecycle, visibility, reports, intake and history | Which business invariants must all callers share? |
| `app/models.py`            | Tables, relationships, versioned rows                     | Which constraints does the database enforce?      |
| `app/db.py`                | Connections and request transaction lifetime              | When is the write lock obtained and released?     |

Open [the browser code](../app/static/app.js) at `bindForm`. It creates `FormData` before disabling the form controls. Disabled controls are excluded from normal form submission, so reversing that order can accidentally send an empty request. It also retains the original form element before awaiting network work; an event's `currentTarget` is not a durable reference to use after an asynchronous pause.

Follow `initAdmin` into its save callback. A new customer uses POST. An existing customer uses PUT and includes the version originally loaded into the editor. `payload` converts a number field to a number, a checkbox to a boolean, and an optional blank field to null. The server still validates those values; browser conversion improves usability but does not establish trust.

The route calls [management.save_record](../app/management.py). That function selects an explicit resource specification, validates the body, checks duplicates and references, assigns known fields, flushes, and creates an audit entry. The route commits before returning the accepted record. A successful flush alone is not a successful transaction: later work can still fail and roll back everything.

## A second path: public intake

Public intake starts in the portal form and reaches `portal_ticket_create`. Its UUID operation key is checked by [receipts.py](../app/receipts.py). The normalized payload is hashed so a later retry can be compared with the original operation. A matching receipt returns the existing ticket identifier. Different content with the same key returns a conflict. The customer helper does not overwrite an existing profile just because someone supplied its email address.

The ticket and receipt share a database transaction. This is the crucial connection between idempotency and persistence: a receipt without a ticket is unusable, and a ticket without its retry receipt can lead to duplicate work after a lost response. The request dependency obtains SQLite's write transaction before reading either the next ticket number or an existing receipt.

## Supporting boundaries

[http_boundary.py](../app/http_boundary.py) bounds incoming bodies, rejects duplicate JSON keys and non-finite numbers, and checks browser origins. [references.py](../app/references.py) resolves team and assignee relationships before mutation. [attachments.py](../app/attachments.py) streams bounded files, tracks new paths for rollback cleanup, and checks download containment. [business_time.py](../app/business_time.py) owns calendar arithmetic so routes do not each invent their own time rules.

Startup calls [migrations.py](../app/migrations.py), which recognizes the known SQLite layouts and preserves a consistent backup before upgrading a legacy database. Account creation belongs to [setup.py](../app/setup.py), not ordinary server startup. Read these two paths separately: changing a schema does not imply permission to create identities or replace data.

As an exercise, draw a five-box sequence for a reply: form, HTTP route, authorization/version checks, message/timer service, commit/response. Add the attachment file beside the database transaction and explain why a process crash can leave an unreferenced file even though ordinary rollback cleanup works. That explanation is more useful than copying an entire class diagram.

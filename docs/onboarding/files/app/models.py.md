> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../../../astraupskill/README.md) for the improved implementation.

# What This File Is For

`app/models.py` defines the application's ORM schema and core enums. It is the authoritative description of what persistent entities exist and how they relate to each other.

This file is primarily:
- a domain model definition
- a persistence schema module
- a contract file for the rest of the application

# Why This File Matters

You cannot reason well about the service layer until you understand the shape of the data it is mutating. This file teaches the core nouns of the system and the relationships that make ticket workflows possible.

Studying it teaches:
- how ticket-centered systems are modeled
- which data is first-class versus derived
- where correctness is enforced by schema constraints instead of application code

# Key Exports / Main Units

- Enums: `Role`, `TicketStatus`, `TicketPriority`, `ChannelType`, `MessageKind`, `AutomationEvent`
  Shared controlled vocabularies used throughout the app.

- Core business entities:
  - `User`
  - `Customer`
  - `Team`
  - `Channel`
  - `SLA`
  - `Ticket`
  - `TicketMessage`

- Supporting entities:
  - `TicketEvent`
  - `TicketTag`, `TicketTagLink`
  - `TicketFollower`
  - `Attachment`
  - `AutomationRule`, `AutomationRun`
  - `Macro`, `CannedReply`
  - `Report`
  - `Webhook`
  - `AuditLog`
  - `Session`
  - `ApiToken`
  - `InboundMessage`

# How It Works

The file starts with enums, then defines ORM classes using SQLAlchemy 2 style typing with `Mapped[...]` and `mapped_column(...)`.

The most important structural pattern is that `Ticket` sits in the middle of the model:
- every ticket has a requester
- tickets can belong to a team and assignee
- messages, events, followers, and tags are attached to tickets
- SLA deadlines and reply timestamps are stored on the ticket row

Important modeling choices:

- `TicketMessage` vs `TicketEvent`
  Messages represent conversation content.
  Events represent system/history actions.
  That separation keeps "what was said" distinct from "what changed."

- `TicketMessage.kind`
  This is how the code distinguishes public replies from internal notes. That single field has major product consequences because portal serialization depends on it.

- Join-table pattern for tags and followers
  `TicketTagLink` and `TicketFollower` make many-to-many style relationships explicit.

- JSON columns
  Fields like `custom_fields_json`, `metadata_json`, `conditions_json`, and `actions_json` allow flexible iteration without fully normalized sub-schemas.

- Idempotency model
  `InboundMessage` has a uniqueness constraint on `(source, external_id)`, which is a core protection against duplicate external ingestion.

# How It Connects To Other Files

Inbound relationships:
- `app/services.py` reads and mutates these models heavily.
- `app/main.py` queries these models directly in routes and uses enum values in input handling.
- Tests assert behavior that depends on these fields and constraints.

Outbound relationships:
- `app/db.py` supplies the declarative base and timestamp helper.
- The rest of the app depends on the relationships and enum values defined here.

Important contracts:
- Role values must stay aligned with permission logic and UI assumptions.
- Message kinds must stay aligned with portal filtering and staff behavior.
- Unique constraints support important correctness paths, especially deduplication and linking tables.

# Important Design Choices

- Ticket-centric schema
  This keeps workflow state discoverable and makes serialization straightforward.

- Some denormalized/derived fields on `Ticket`
  Reply timestamps and deadline fields trade extra write complexity for simpler reads.

- JSON for flexible configuration
  Useful for MVP speed, especially for automation rules and custom metadata.
  Tradeoff: less structural validation and easier drift over time.

- Separate `Session` and `ApiToken`
  Good distinction between browser sessions and integration credentials.

# Things A Junior Dev Should Notice

- Not every relationship is symmetrical in business meaning.
  Example: `TicketMessage` is customer-visible only sometimes, while `TicketEvent` is never treated like conversation content.

- `Ticket.deleted` and `Ticket.archived` both exist.
  That suggests the code distinguishes soft hiding from historical state, even if the current UI is still simple.

- `Webhook` exists in the schema, but there is not much runtime behavior around it yet.
  That is a clue that the product surface may be ahead of the implementation depth in some areas.

- JSON fields are powerful but easy to misuse.
  Code that assumes a key always exists should be reviewed carefully.

# Code Review Lens

If this file appears in a PR, focus on:
- whether schema changes preserve existing invariants
- whether nullability matches business truth
- whether new enums require downstream updates
- whether uniqueness constraints are missing for correctness-sensitive relationships
- whether JSON fields are being used as a shortcut for data that now deserves structure

Subtle risks:
- adding a new `MessageKind` without updating serialization logic
- changing a uniqueness rule and breaking ingestion or follower/tag behavior
- adding a field whose meaning overlaps awkwardly with an existing one

Testability concerns:
- schema changes should usually trigger at least one behavior test
- deduplication and visibility-related schema changes deserve explicit coverage

# Common Change Scenarios

## Add a new ticket attribute

Before editing:
- Inspect `serialize_ticket(...)` in `app/services.py`.
- Check whether the attribute should affect filtering, reporting, or automations.
- Decide whether it belongs as a real column or inside `custom_fields_json`.

## Add a new role

Before editing:
- Inspect `app/permissions.py`.
- Inspect `app/main.py` dependency helpers.
- Inspect UI behavior that branches on role in `app/static/app.js`.

## Add a new automation capability

Before editing:
- Inspect `AutomationRule.actions_json` consumers in `app/services.py`.
- Decide whether a loosely typed JSON action is still acceptable or if structure is getting too implicit.

## Change ticket visibility rules

Before editing:
- Inspect `ticket_is_visible_to_user(...)` and any portal serializers in `app/services.py`.
- Re-check tests for permission boundaries and internal note isolation.

# Suggested Exercises

- Draw the relationships around `Ticket` and explain which ones are content, which ones are workflow state, and which ones are audit/history.
- Find every model that directly supports auth or security behavior.
- Pick one JSON field and argue whether it should stay JSON or become a dedicated table in a future version.
- Identify one uniqueness constraint that protects correctness rather than just convenience.

# Observed Facts vs Inference

## Observed from code

- `Ticket` is the most connected model in the file.
- The schema has explicit models for audit logs, sessions, API tokens, and inbound deduplication.
- Public/internal conversation separation is represented directly in `TicketMessage.kind`.
- Automation rules and reports are currently modeled with JSON-backed configuration fields.

## Inference / likely intent

- The schema is optimized for shipping a coherent MVP quickly.
- The author appears to prefer keeping product concepts explicit as tables, while allowing variable configuration data to remain flexible in JSON.
- Some models, such as `Webhook` and `Report`, look prepared for future expansion beyond the current UI depth.

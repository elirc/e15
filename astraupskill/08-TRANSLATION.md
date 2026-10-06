# 08. Translation: the same mechanisms in JS/TS and C#/.NET

[Course index](README.md)

This project is Python (FastAPI + SQLAlchemy + Pydantic). Every mechanism it teaches has an equivalent on the stacks you are training for. Read this after chapter 03 and keep it open during the practice exercises.

| here (Python) | Express / Prisma (TypeScript) | ASP.NET Core / EF Core (C#) |
|---|---|---|
| `check_expected_version` (`app/main.py:168-184`): missing `If-Match` is 428, malformed 422, mismatch 409 | a middleware or helper that reads `req.header("if-match")`, answers 428 when absent and 422 when unparsable, and passes the number to the service; `updateMany({ where: { id, version } })` returning `count: 0` is the 409 | `[FromHeader(Name = "If-Match")] string? ifMatch` on the action; `Results.StatusCode(428)` when absent; the concurrency token below produces the 409 |
| `Versioned` mixin (`app/models.py:21-28`): `version_id_col` adds `AND version = ?` to every ORM update and bumps it | `version Int @default(1)` in the Prisma schema, incremented in the same conditional `updateMany` (`data: { ..., version: { increment: 1 } }`) | `[ConcurrencyCheck] public int Version` (incremented by you) or `[Timestamp] byte[] RowVersion` on SQL Server; EF throws `DbUpdateConcurrencyException`, which you map to 409 |
| `StaleDataError` → 409 handler (`app/main.py:124-131`) | catch `count === 0` (or Prisma `P2025` on `update`) in an error middleware | an exception filter or `app.UseExceptionHandler` mapping `DbUpdateConcurrencyException` |
| `build_ticket_filters` (`app/services.py:861-917`) applied to `staff_ticket_query`: one statement reused for the count and the page | one `where` object passed to both `prisma.ticket.count({ where })` and `prisma.ticket.findMany({ where, skip, take })`, ideally in one `$transaction` so total and rows agree | one `IQueryable<Ticket>` built once, then `.CountAsync()` and `.Skip().Take().ToListAsync()` from it |
| `ticket_visibility_clause` + `ticket_is_visible_to_user` + parity test | a Prisma `where` fragment function plus a plain predicate, with the same parity test | an `Expression<Func<Ticket,bool>>` usable both in `.Where(...)` and, compiled, on a loaded object; or `HasQueryFilter` for the list side |
| `StrictBody` (`app/contracts.py:90-97`): `extra="forbid"`, `strict=True` | Zod `.strict()` (unknown keys) with no `z.coerce`; the service receives the parsed type, never `req.body` | DTO records with `JsonSerializerOptions { UnmappedMemberHandling = Disallow }`; `System.Text.Json` does not coerce `"60"` to `int` by default |
| `HttpBoundary` duplicate-key / NaN rejection (`app/http_boundary.py:13-30`) | a custom `express.json({ reviver })` is not enough for duplicate keys; you need a streaming parser or a pre-check | no built-in duplicate-key rejection in `System.Text.Json`; a custom converter or `JsonDocument` pre-scan |
| `get_db` with `BEGIN IMMEDIATE` (`app/db.py:54-65`) | `prisma.$transaction(async (tx) => ...)` with every write of the operation through `tx` (SQLite serializes writers; on Postgres choose the isolation level) | one `DbContext` per request; `Database.BeginTransactionAsync()` around read-then-write sequences |
| Idempotency receipts (`app/receipts.py`): key + payload fingerprint in the same transaction as the ticket | an `idempotency_keys` table with a unique `(source, key)` written inside the same `$transaction` | the same table via EF, inside the same transaction; a unique index turns the race into `DbUpdateException` |
| `app/static/app.js` sequence invalidation (`detailSequence`, `listSequence`, `customerSequence`): a late response for an old request is ignored | the same race in a React `useEffect`: a `let cancelled = false` flag or an `AbortController`, checked before `setState` | the same idea in Blazor with a `CancellationTokenSource` per navigation |
| `app/migrations.py`: hand-written startup migration with a verified backup and refusal of unknown layouts | `prisma migrate` for schema; data-preserving steps are hand-written SQL in the migration file | EF Core migrations; data steps via `migrationBuilder.Sql(...)` |

## What does not translate directly

- **Dependency injection of the current user.** FastAPI's `Depends(get_staff_user)` has no one-to-one Express equivalent; the closest is a middleware that sets `req.user` plus per-route guard middleware. ASP.NET's `[Authorize(Roles = ...)]` plus policies is closer.
- **Migrations.** This repo does not use a migration framework (no Alembic). `migrate_database` (`app/migrations.py:64`) checks `PRAGMA user_version`, compares every table's columns to the models, takes a backup with SQLite's online backup API, and adds the missing `version`/`fingerprint` columns in one transaction. Prisma and EF generate schema migrations, but neither verifies an unknown existing layout or takes a backup for you; that part stays hand-written on every stack.
- **Session events for file cleanup.** SQLAlchemy's `after_rollback` listener (`app/attachments.py:25-34`) has no Prisma equivalent. On Node you would track written paths in the request and delete them in a `catch` around the transaction; in EF Core, a `TransactionScope` completion callback or explicit try/finally.

## Exercise

Take the rejected-update walkthrough in chapter 03 and write it twice: an Express route with Zod plus Prisma, and an ASP.NET minimal API with EF Core. Both must answer 428, 422, 409, and 200 for the same four requests (no header, `If-Match: "4`, `If-Match: 3`, `If-Match: 4`).

Then notice a subtlety in this repo: `check_expected_version` is itself a read-then-compare. It is safe here only because the request already holds SQLite's write lock (`BEGIN IMMEDIATE`) and the ORM's `version_id_col` makes the eventual `UPDATE` conditional anyway. In your Prisma version, make the *write* the check (`updateMany` with `version` in the `where`, `count === 0` → 409) rather than relying on a prior read; in EF Core, let the concurrency token do it.

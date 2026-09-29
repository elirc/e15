# 08. Translation: the same mechanisms in JS/TS and C#/.NET

[Course index](README.md)

This project is Python (FastAPI + SQLAlchemy). Every mechanism it teaches has a direct equivalent on the stacks you are training for. Read this after chapter 03 and keep it open during the practice exercises.

| here (Python) | Express / Prisma (TypeScript) | ASP.NET Core / EF Core (C#) |
|---|---|---|
| `check_expected_version` (`app/main.py:168`): missing `If-Match` is 428, mismatch is 409 | a middleware that reads `req.header("if-match")`, answers 428 when absent, and passes the parsed version to the service; the service's `updateMany({ where: { id, version } })` returning `count: 0` is the 409 | an action filter or `[FromHeader(Name = "If-Match")] string? ifMatch` on the action; `Results.StatusCode(428)` when absent; the concurrency token check below produces the 409 |
| `Versioned` mixin (`app/models.py:21`): a `version` column bumped on every update | `version Int @default(1)` in the Prisma schema, incremented in the same conditional `updateMany` (`data: { ..., version: { increment: 1 } }`) | `[Timestamp] public byte[] RowVersion` (SQL Server) or `[ConcurrencyCheck] public int Version`; EF throws `DbUpdateConcurrencyException`, which you map to 409 |
| `build_ticket_filters` (`app/services.py:861`): one filter object reused for the count and the page | one `where` object passed to both `prisma.ticket.count({ where })` and `prisma.ticket.findMany({ where, skip, take })`, ideally inside one transaction so total and rows agree | one `IQueryable<Ticket>` built once, then `.CountAsync()` and `.Skip().Take().ToListAsync()` from the same query |
| `app/static/app.js` sequence invalidation (`detailSequence`, `listSequence`): a late response for an old request is ignored | the identical race in a React `useEffect`: keep a `let cancelled = false` flag (or an `AbortController`) and ignore the response after cleanup | the same idea in Blazor with a `CancellationTokenSource` per navigation |
| Pydantic request models rejecting unknown fields | Zod `.strict()` at the route; the service receives the parsed type, never `req.body` | explicit DTO classes bound by the model binder; unknown JSON members are ignored unless you enable `UnmappedMemberHandling.Disallow` |
| SQLAlchemy session as the unit of work | `prisma.$transaction(async (tx) => ...)`: every write of one operation through `tx` | `DbContext.Database.BeginTransactionAsync()` or one `SaveChangesAsync()` for all tracked changes |

## What does not translate

FastAPI dependency injection of the current user has no one-to-one Express equivalent; the closest is a middleware that sets `req.user` and route-level guards. Alembic migrations map to `prisma migrate` and EF Core migrations, with one difference worth remembering: Prisma will not run data migrations for you, so a "preserve existing rows" step (chapter 03) is a hand-written SQL migration on that stack.

## Exercise

Take the rejected-update walkthrough in chapter 03 and write it as an Express route with Zod plus Prisma, then as an ASP.NET minimal API with EF Core. Both versions must answer 428, 409 and 200 for the same three requests. Compare the line count of the version check in each; the check should be one conditional write, never a read-then-compare.

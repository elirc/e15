> Historical original-code notes. Setup, transaction handling, request contracts, and UI behavior have changed. Use the [current learning course](../../../../astraupskill/README.md) for the improved implementation.

# What This File Is For

`app/security.py` holds the application's small set of cryptographic and session-lifetime helpers.

This file is primarily:
- a security helper module
- a credentials utility layer

# Why This File Matters

The file is short, but it teaches an important lesson: small security files often have outsized importance. A junior developer should learn to treat code like this as "tiny surface area, high consequence."

Studying it teaches:
- the difference between password hashing and token hashing
- why security helpers should be simple and boring
- how much application behavior can depend on a handful of low-level functions

# Key Exports / Main Units

- `hash_password(password, salt=None)`
  Creates a PBKDF2-based password hash with a random salt by default.
- `verify_password(password, stored_hash)`
  Recomputes the password hash and compares it using constant-time comparison.
- `new_token()`
  Generates a session-style random token.
- `hash_token(token)`
  Hashes opaque tokens before storing or comparing them.
- `session_expiry()`
  Computes the session expiration timestamp from config.

# How It Works

The file separates two credential styles:

- Passwords
  Passwords are hashed with PBKDF2-HMAC-SHA256 plus a random salt. The resulting stored string is a base64 encoding of `salt + digest`.

- Tokens
  Session and API tokens are treated differently. The app generates random tokens, but stores only a SHA-256 hash of the token. Later comparisons hash the presented token and compare hashes.

This distinction matters:
- passwords need slow hashing because humans choose weak, guessable secrets
- generated tokens are high-entropy already, so fast hashing is acceptable for lookup/storage protection

`session_expiry()` is simple, but it matters because the auth layer in `app/main.py` depends on it when creating sessions.

# How It Connects To Other Files

Inbound relationships:
- `app/main.py` uses `verify_password(...)`, `new_token(...)`, `hash_token(...)`, and `session_expiry(...)`.
- `app/services.py` uses `hash_password(...)` and `hash_token(...)` during seed creation.

Outbound relationships:
- Depends on `app.config` for `SESSION_TTL_DAYS`.
- Depends on `app.db.utcnow()` for time calculations.

Important contracts:
- Stored session and API token values elsewhere in the app are hashed, not raw.
- Password hashes must remain compatible with `verify_password(...)`.

# Important Design Choices

- Store combined salt + digest in one encoded value
  Simple and self-contained.

- Use constant-time comparison for password verification
  Good defensive habit even in a small app.

- Token hashing is separate from password hashing
  Correct separation for two different threat models.

- Keep the module small
  Security helpers are often safer when they are easy to audit.

# Things A Junior Dev Should Notice

- Not every secret should be handled the same way.
- If you change the password-hash format, you also change the verification contract.
- If you start storing raw tokens for convenience, you increase blast radius if the database leaks.
- Time calculations in auth code are still security behavior, even if they look harmless.

# Code Review Lens

If this file appears in a PR, focus on:
- whether the cryptographic approach got weaker
- whether backward compatibility was considered
- whether raw secrets might now be logged or stored
- whether comparison logic stays constant-time where appropriate

Questions to ask:
- Are we mixing up password-style and token-style handling?
- Is the output format stable and parseable?
- Could this change lock out existing users or invalidate all sessions unexpectedly?

Subtle bugs a junior dev might miss:
- accidentally changing encoding format and breaking verification
- shortening token length in a way that weakens entropy
- introducing naive datetime logic into session expiry calculations

# Common Change Scenarios

## Change password hashing parameters

Before editing:
- Inspect login behavior in `app/main.py`.
- Decide whether existing stored hashes remain valid.
- Consider whether a migration or dual-read strategy is needed.

## Add password reset or token rotation logic

Before editing:
- Reuse these helpers instead of inventing alternate hashing rules.
- Check how sessions and API tokens are currently represented in the schema.

## Add signed webhook verification

Before editing:
- This file is a likely home for low-level secret comparison helpers, but only if the responsibility stays clear and small.

# Suggested Exercises

- Explain why `hash_token(...)` can be fast while `hash_password(...)` should be slow.
- Sketch how a login request in `app/main.py` depends on this file.
- Propose one test that would catch a backward-incompatible password-hash change.
- Identify one kind of "convenience refactor" here that would actually be dangerous.

# Observed Facts vs Inference

## Observed from code

- Passwords use PBKDF2-HMAC-SHA256 with a random 16-byte salt.
- Password verification uses `hmac.compare_digest(...)`.
- Session/API tokens are hashed with SHA-256 before storage/comparison.
- Session expiry is derived from a configured number of days.

## Inference / likely intent

- The author wanted straightforward, no-surprises credential handling appropriate for a small app.
- This file is intentionally narrow so security behavior is easy to inspect and hard to duplicate incorrectly elsewhere.

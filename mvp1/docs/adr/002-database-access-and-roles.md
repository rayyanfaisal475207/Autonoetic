# 002 — Database access, roles and row-level security

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-25 |
| Deciders | rayyanfaisal475207 |
| Workstream | Platform |
| Related | Implementation plan: *Conventions → Tenancy*, *Cross-user isolation suite*, *Technology Decisions* (ORM row); mvp1/README.md §4 A6 |

## Context

Foundation 7 needs tenant isolation enforced by PostgreSQL, not only by application code. Some steps run before a tenant is known: registration, password lookup and session resolution. The plan lists SQLAlchemy 2.0 as async for the API and sync for Celery, and puts Alembic migrations in `services/backend/migrations/`.

## Decision

1. **Roles.**
   - Migration `0001_roles` creates NOLOGIN group roles: `app_rw` (API and workers), `eval_ro` (read-only, synthetic users only) and `outbox_relay` (reads and marks outbox rows only). None has BYPASSRLS.
   - `python -m autonoetic.db.bootstrap` creates one login role per group (`autonoetic_api`, `autonoetic_eval`, `autonoetic_relay`) with passwords from the environment.
   - Migrations run as the database owner, which the application never uses.
2. **Tenant context.** Every user-scoped transaction runs `set_config('app.user_id', …, true)`, through `tenant_transaction`. Policies compare against `app_user_id()`, which returns NULL when the setting is missing or empty, so a missing tenant sees nothing and can write nothing.
3. **Pre-authentication.** `auth_identities` has RLS enabled with no policies and no grants. It is reachable only through three SECURITY DEFINER functions: `auth_register_password_user`, `auth_password_lookup` and `auth_resolve_session`. Each has a fixed `search_path` and `EXECUTE` granted only to `app_rw`.
4. **Append-only tables.**
   - `audit_log` is INSERT-only for `app_rw`, hash-chained by a trigger, and blocks UPDATE and DELETE even for the owner.
   - `outbox_events` is INSERT-only for `app_rw`.
   - Both ORM mappings disable implicit `RETURNING`, because RETURNING needs SELECT privilege.
5. **Synchronous SQLAlchemy for now.** The API uses sync SQLAlchemy 2.1 with psycopg 3 and sync FastAPI routes, which run in a thread pool. psycopg's async mode does not work on Windows' default Proactor event loop, and the team develops on Windows. Switching later is contained to `autonoetic/db/engine.py` and the route functions.
6. **Migrations live in the package** (`autonoetic/db/migrations/`), not `services/backend/migrations/`, so the installed image can run them without copying extra paths.
7. **Sessions.**
   - A random 256-bit token goes in an `HttpOnly`, `SameSite=Strict` cookie, marked `Secure` outside local and test environments.
   - Only its SHA-256 hash is stored.
   - IP and user agent are stored hashed.
   - Passwords use argon2id.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| Application-only tenant filters | A single missed `WHERE user_id = …` leaks data; the plan requires RLS. |
| A BYPASSRLS service role for auth | Wider blast radius than three narrow definer functions. |
| `FORCE ROW LEVEL SECURITY` on owner tables | Would also restrict the definer functions; the owner is never used by the application. |
| Async psycopg now | Fails on Windows' default event loop. Revisit when workers and load testing need it. |

## Consequences

- Every new user-scoped table needs RLS, a tenant policy, an `eval_ro` policy if evaluation reads it, least-privilege grants, and a case in the isolation suite.
- The isolation suite enumerates API paths from the OpenAPI document. A new route with a path ID fails the suite until a foreign ID for it is added.
- Account deletion must use a dedicated, audited mechanism, because `audit_log` rejects DELETE. Retention purge is designed in MVP4 6.

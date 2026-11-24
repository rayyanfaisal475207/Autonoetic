# 001 — MVP 1 code lives in `mvp1/` of the Autonoetic repository

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-24 |
| Deciders | rayyanfaisal475207 |
| Workstream | Platform |
| Related | Gate 1 decision record E-10; Plan, *Repository and Engineering Process* |

## Context

The plan describes a monorepo but did not say which repository holds it. The existing repository `rayyanfaisal475207/Autonoetic` contains only planning documents.

## Decision

Code is developed in the existing repository, under `mvp1/`, using the plan's monorepo layout inside that folder. Later MVPs continue in the same tree. CI workflows live in the repository-root `.github/workflows/` and are scoped to `mvp1/**`.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| A separate code repository | The team asked to keep code and plans together in the existing GitHub repository |
| Monorepo at the repository root | Mixes code with the planning documents at the top level |

## Consequences

- All paths in the plan (for example `services/backend/`) are relative to `mvp1/`.
- The extension plan's temporary location `extension/app/` can move to `mvp1/apps/extension/` when that work starts.
- If the folder is renamed later (for example to `app/`), use `git mv` so history is kept, and update the CI path filters.

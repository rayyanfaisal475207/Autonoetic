## Epic and module

- Epic: <!-- e.g. F7 Security skeleton -->
- Module / planned commit: <!-- the commit message from mvp1/README.md §7 -->
- Decision IDs (if any): <!-- e.g. A1, D-07 -->

## What changed and why

## Tests run

<!-- Commands and results, e.g. `uv run pytest` → 42 passed. Name any evaluation run ID. -->

## Evidence

<!-- Screenshots, metrics or links needed by the epic's "done when". -->

## Checklist (Definition of Done)

- [ ] Tests added or updated, and they pass locally and in CI
- [ ] Cross-user isolation suite still green (once it exists)
- [ ] Contracts regenerated if a schema changed
- [ ] No real personal data, secrets or tokens in code, fixtures or logs
- [ ] Logs and traces contain no sensitive content
- [ ] ADR or docs updated if a decision changed
- [ ] Second approval requested if this touches `migrations/`, `packages/contracts-*`, `auth/`, `policy/` or `deletion/`
- [ ] Commits authored as an allowed author, with no Claude/Anthropic co-author or AI attribution

# autonoetic-contracts

Shared Pydantic contracts for every Autonoetic service, tool and test (Foundation 6). Generated JSON Schemas live in [`../contracts-ts/schemas`](../contracts-ts/schemas). CI fails if they drift from these models.

| Module | Contract |
|---|---|
| `enums` | Shared enums: claim status, stability, verification, retention tier, info type, source authority, connection and retained-data states, sensitivity, privacy level, data class |
| `errors` | `ProblemDetails` (RFC 9457 `application/problem+json`), stable `ErrorCode`s, the shared `ErrorClass` and `classify_http_status`, retry constants |
| `events` | `EventEnvelope` for outbox → queue events, the `EventType` catalogue and the idempotency-key rule |
| `sse` | Chat and job-status server-sent events, workflow identifiers |
| `connectors` | `SourceItemEnvelope` returned by every connector's `normalize()`, with participants as raw identity observations |
| `ids` | UUIDv7 canonical IDs, UUIDv5 chunk IDs, `sha256:` content hashes |
| `extraction` | `ExtractionResult` (structured model output), proposals for entity mentions, claims, commitments and goals, evidence spans, the controlled predicate vocabulary |
| `facts` | `FactProposal` and the `claim_key` rule |
| `compat` | `MAJOR.MINOR` schema versions and the N / N−1 rule |
| `ext` | Browser-extension contract `ext-contract 1.0.0`: events, content, feedback, scoring context, config, privacy rules, commands, deletion, disconnect, status, activity, memory and identity review, auth. Versioned with three-part semver; `/ext/v1` must raise its 403 codes with `ProblemError`. The extension generates its TypeScript types and validators from the exported `ext-*` schemas (`npm run gen:contract` in `apps/extension`). |

## Rules

- **Versions.** The package version (`CONTRACTS_VERSION`) follows semver. Event payloads carry their own `schema_version` (`MAJOR.MINOR`).
- **Compatibility.** Additive changes (new optional fields, new enum values, new predicates) are minor. Removing or renaming a field, or tightening a validation rule, is major. Consumers accept the current major and the previous one (`compat.consumer_accepts`). Record every change in [`CHANGELOG.md`](CHANGELOG.md).
- **IDs.** Canonical keys are UUIDv7, generated in the application from `clock.now()`, and reused as the Chroma document ID and the Neo4j `canonical_id`. Chunk IDs are UUIDv5 over `document_version_id:ordinal:sha256(text)`. Never change `AUTONOETIC_NAMESPACE` or `CHUNK_NAMESPACE`: a test pins their values.
- **Events never carry content text.** Payload strings are limited to 128 characters.
- **No fact without evidence.** Every extraction proposal needs at least one `EvidenceSpan`, and every `FactProposal` needs at least one evidence ID.
- **Errors.** Foreign or unknown resource IDs return 404, never 403, so existence isn't leaked.

## Extension fixtures

[`fixtures/ext/`](fixtures/ext/) holds 29 shared ext-contract fixtures. Each one states whether its payload is schema-valid, whether the extension's AJV validators agree (they differ only on cross-field rules), and what the backend must answer. They are used by:

- the contract tests here;
- the extension's tests;
- the mock extension backend;
- later the real `/ext/v1`.

The fixtures are generated, not hand-edited:

```powershell
uv run --package autonoetic-contracts python packages/contracts-py/scripts/build_ext_fixtures.py
```

A test fails when the committed files are stale.

## Commands

From `mvp1/` (the uv workspace root):

```powershell
uv run --package autonoetic-contracts pytest packages/contracts-py
```

Regenerate the JSON Schemas after changing a model, then commit them:

```powershell
uv run --package autonoetic-contracts python -m autonoetic_contracts.schema_export --out packages/contracts-ts/schemas
```

Check for drift, the same way CI does:

```powershell
uv run --package autonoetic-contracts python -m autonoetic_contracts.schema_export --check packages/contracts-ts/schemas
```

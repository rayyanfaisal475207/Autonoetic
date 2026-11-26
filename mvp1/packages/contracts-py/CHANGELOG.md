# Changelog — autonoetic-contracts

Record every contract change here, with its compatibility class (major / minor / patch).

## 1.1.0 — 2026-11-27 (minor: additive)

Adds the browser-extension contract **`ext-contract 1.0.0`** (extension plan module M01), versioned separately with three-part semver (`ext.EXT_CONTRACT_VERSION`).

- `ext.events`: `MetadataEvent`, `ContentEvent`, `BatchRequest` (≤ 50), `BatchResult`, `EventResult`, `FeedbackEvent`.
  - `private` is not a wire privacy level.
  - A metadata-only event cannot carry content.
  - `content_version_id` must be the sha256 of `readable_text`, which is capped at 100 KB of UTF-8.
- `ext.sync`: `ScoringContext` (labels and keywords only), `ExtConfig` with the spec's weights and bands, `PrivacyRuleSet`, `Command`, `CommandAck`, `DisconnectChoice`.
- `ext.lifecycle`: `DeletionRequest` (item / site / period / all), `DeletionStatus`, `DisconnectRequest` and `DisconnectResult` (choice → `retained_data_policy`), `SyncStatus` (no payloads), `ActivityPage` with `deletion_state`.
- `ext.review`: memory review and actions; identity review restricted to the 50–90% "ask the user" band.
- `ext.auth`: PKCE authorization-code and refresh-token grants, `TokenResponse`, `RevokeRequest`, `RegisterCheckResponse`, `Compat`.
- `ext.compat`: semver parsing; the backend serves the current and previous minor version.
- `errors.ErrorCode`: `device_revoked`, `consent_withdrawn`, `contract_unsupported`, `metadata_missing`, `privacy_violation`, `tombstoned`, `consent_epoch_stale`.
- `schema_export`: exports 26 `ext-*.schema.json` files, including `ext-event-result` (the answer of `POST /content` and `POST /feedback`).

## 1.0.0 — 2026-11-24 (Foundation 6)

First frozen version.

- `enums`: shared enums from the implementation plan.
- `errors`: `ProblemDetails` (RFC 9457), `ErrorCode`, `ErrorClass`, `classify_http_status`, retry constants.
- `events`: `EventEnvelope` (schema version 1.0), `EventType` catalogue, idempotency-key rule, payload limits.
- `sse`: chat and job-status events, `Workflow` identifiers.
- `connectors`: `SourceItemEnvelope`, `ParticipantObservation`, `Provider`, `ItemKind`.
- `ids`: UUIDv7, UUIDv5 chunk IDs, `sha256:` content hashes.
- `extraction`: `ExtractionResult`, entity-mention, claim, commitment and goal proposals, `EvidenceSpan`, `TemporalValue`, the controlled predicate vocabulary. Adds `event_location` and `assessment_weight` to the plan's initial vocabulary, for the MVP 1 worlds' version changes.
- `facts`: `FactProposal`, `claim_key`.
- `compat`: `MAJOR.MINOR` versions and the N / N−1 rule.

Not included yet: the extension contract (`ext-contract 1.0.0`, extension workstream), identity candidate and decision schemas (MVP 2), and relation and preference proposals (MVP 2–3). Each can be added as a minor version.

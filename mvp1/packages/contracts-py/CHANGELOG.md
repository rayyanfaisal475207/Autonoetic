# Changelog — autonoetic-contracts

Record every contract change here, with its compatibility class (major / minor / patch).

## 1.3.0 — 2026-11-25 (MVP1 4) — minor, additive

- `extraction.ExtractionTask.COMBINED`: one extraction pass over a chunk batch that proposes entity mentions, claims, commitments and goals together (MVP 1).

## 1.2.0 — 2026-11-25 (F2) — minor, additive

- `worlds`: synthetic world schemas for the dataset lane: `WorldSpec`, `Persona` (people with an intentional name collision and a role mailbox), `LedgerFact` with `FactStatement`s (value, display text, stating document versions, authority), `TimelineStep`, `EvalCase` (§5.5 fields; gold evidence is a document span, a calendar event or a user correction), `ExtractionGoldSpan` (DS2) and `SplitManifest`. Locked-test worlds can only be recorded as `custodian_only`.

## 1.1.0 — 2026-11-25 (MVP1 1) — minor, additive

- `errors.ErrorCode.CONSENT_REQUIRED`: data endpoints return 403 `consent_required` while product-use consent is withdrawn.
- `enums.SourcePurpose`: chat, proactive, planning, actions, research_export (`source_permissions`).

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

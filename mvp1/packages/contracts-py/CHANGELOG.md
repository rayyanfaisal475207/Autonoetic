# Changelog — autonoetic-contracts

Record every contract change here, with its compatibility class (major / minor / patch).

## 1.6.0 — 2026-12-15 (MVP2 2) — minor, additive

- `events.EventType.CONFLICT_OPENED` (`conflict.opened`) and `CONFLICT_RESOLVED` (`conflict.resolved`), written by the world-state service in the same transaction as the `conflict_groups` transition (mvp2/README.md §7.3). Aggregate type `conflict_group`, aggregate version the group's `row_version`.
- Typed payloads for the two events, checked by `EventEnvelope` (`events.EVENT_PAYLOADS`): `ConflictOpenedPayload` (group ID, fact ID, claim key, predicate, `ConflictGroupKind`, opening reason code, `needs_review`, the version IDs involved) and `ConflictResolvedPayload` (the same IDs, the opening reason, `ConflictGroupResolution`, the selection reason code and the selected version ID). IDs, the claim-key hash and codes only: the values involved are named by their fact version IDs, never by their text. Exported as `conflict-opened-payload` and `conflict-resolved-payload`.
- New enums `events.ConflictGroupKind` and `events.ConflictGroupResolution` (the `conflict_groups` columns of migration 0030). Every other event type keeps the generic payload; MVP 1 events validate unchanged.

## 1.5.0 — 2026-12-13 (MVP2 2, MVP2 7, MVP2 8 handoff contracts) — minor, additive

- `extraction.RelationProposal` (`kind = "relation"`, prompt `relations/v1`, REQ-4.8-07): subject, relation predicate, object and **owner** ("Ali's supervisor" belongs to Ali), `status` current/former/possible, optional `valid_from`/`valid_until`, qualifier and info type. The predicate must be in `RELATION_PREDICATES` (`supervised_by`, `member_of`, `works_on`); the owner is the subject ("Ali supervised_by Dr Noor" belongs to Ali, the one supervised). Added to the `ExtractionProposal` union; `ExtractionResult` checks its references. New `ExtractionTask.RELATIONS`.
- `extraction.CommitmentProposal` fields v2 (prompt `commitments/v2`, REQ-4.12-08): optional `status` (open, done or cancelled; default open). `uncertain` is never proposed: the world-state service sets it when there is no owner or `owner_confidence` is below its policy threshold. Existing commitment proposals validate unchanged.
- `enums.RelationStatus` (current, former, possible) and `enums.CommitmentStatus` (open, done, cancelled, uncertain).
- `briefs` (new): `MeetingBrief` v1 (schema version 1.0, REQ-4.12-01 to -17) and `MeetingBriefDraft` (the generation step's output, prompt `brief/v1`). Every item cites at least one evidence ID except a `missing_evidence` question; an ownerless commitment must be `uncertain`; a fact change cites its before and after versions; participants carry only a short cited role context; a brief is for an event, a project or both; `missing_access` names the source, the reason and the effect. Exported as `meeting-brief` and `meeting-brief-draft`.

## 1.4.0 — 2026-12-10 (F13) — minor, additive

- `worlds`: MVP 2 evaluation cases fit `EvalCase`. New gold evidence kinds `email` (a span of an email's new text), `email_header` (an address in a header) and `drive` (a span of a Drive version's transcript); `document` and `calendar` evidence take an optional `source` reference. New `CaseCategory` values for the §5.5 families (`cross_source_factual`, `identity`, `relationship`, `conflict`, `memory`). Optional `EvalCase` fields for those families: `asked_at`, `metric`, `facts`, `source_kinds`, `reason_code`, `relation_status`, `people`, `withheld_by`, `current_value`, `superseded_at`, `learned_at`, `learned_session`, `asked_session` and `injection` (`InjectionCaseInfo`). MVP 1 cases validate unchanged.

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

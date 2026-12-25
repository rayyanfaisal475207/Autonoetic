# autonoetic-contracts

Shared Pydantic contracts for every Autonoetic service, tool and test (Foundation 6). Generated JSON Schemas live in [`../contracts-ts/schemas`](../contracts-ts/schemas). CI fails if they drift from these models.

| Module | Contract |
|---|---|
| `enums` | Shared enums: claim status, stability, verification, retention tier, info type, source authority, connection and retained-data states, sensitivity, privacy level, data class |
| `errors` | `ProblemDetails` (RFC 9457 `application/problem+json`), stable `ErrorCode`s, the shared `ErrorClass` and `classify_http_status`, retry constants |
| `events` | `EventEnvelope` for outbox → queue events, the `EventType` catalogue and the idempotency-key rule |
| `events` (MVP 2) | `conflict.opened` / `conflict.resolved` with typed payloads (`ConflictOpenedPayload`, `ConflictResolvedPayload`), checked by the envelope |
| `sse` | Chat and job-status server-sent events, workflow identifiers |
| `connectors` | `SourceItemEnvelope` returned by every connector's `normalize()`, with participants as raw identity observations |
| `ids` | UUIDv7 canonical IDs, UUIDv5 chunk IDs, `sha256:` content hashes |
| `extraction` | `ExtractionResult` (structured model output), proposals for entity mentions, claims, commitments and goals, evidence spans, the controlled predicate vocabulary |
| `extraction` (MVP 2) | `RelationProposal` with owner and status (`relations/v1`); commitment fields v2 with `status` (`commitments/v2`) |
| `briefs` | `MeetingBrief` v1 and `MeetingBriefDraft` for the primary workflow (MVP2 8, prompt `brief/v1`) |
| `facts` | `FactProposal` and the `claim_key` rule |
| `goals` (MVP 3) | `Goal`, `GoalMilestone`, `Checkpoint`, the canonical `Task` with `due_precision`, the goal state machine and `check_milestones` |
| `planning` (MVP 3) | `PlanProposal` v1 with `PlanSession`, conflicts, infeasible milestones, the runner-up and assumptions |
| `behaviour` (MVP 3) | `ActivityEvent`, `BehaviourFeature` and `Observation` with their allow-lists |
| `proactive` (MVP 3) | `NeedPrediction` v1, `SuggestionCandidate` v1 (`CandidateSet`) and `TimingDecision` v1: one record per stage |
| `notifications` (MVP 3) | `NotificationSchedule` with its deterministic ID, modes, delivery levels, gates and receipt states |
| `events` (MVP 3) | Envelope 1.1: goal, milestone, checkpoint, plan, task, activity, observation and notification events with typed payloads; `accept_event` (N and N−1 accepted, an unknown major refused) |
| `compat` | `MAJOR.MINOR` schema versions and the N / N−1 rule |

## Rules

- **Versions.** The package version (`CONTRACTS_VERSION`) follows semver. Event payloads carry their own `schema_version` (`MAJOR.MINOR`).
- **Compatibility.** Additive changes (new optional fields, new enum values, new predicates) are minor. Removing or renaming a field, or tightening a validation rule, is major. Consumers accept the current major and the previous one (`compat.consumer_accepts`). Record every change in [`CHANGELOG.md`](CHANGELOG.md).
- **IDs.** Canonical keys are UUIDv7, generated in the application from `clock.now()`, and reused as the Chroma document ID and the Neo4j `canonical_id`. Chunk IDs are UUIDv5 over `document_version_id:ordinal:sha256(text)`. Never change `AUTONOETIC_NAMESPACE` or `CHUNK_NAMESPACE`: a test pins their values.
- **Events never carry content text.** Payload strings are limited to 128 characters.
- **No fact without evidence.** Every extraction proposal needs at least one `EvidenceSpan`, and every `FactProposal` needs at least one evidence ID.
- **Errors.** Foreign or unknown resource IDs return 404, never 403, so existence isn't leaked.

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

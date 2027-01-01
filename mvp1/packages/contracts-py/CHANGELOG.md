# Changelog — autonoetic-contracts

Record every contract change here, with its compatibility class (major / minor / patch).

## 1.12.0 — 2027-01-01 (MVP 1–3 completion, R6) — minor, additive

- `extraction.Extractor` (`model`, `deterministic`) and `extractor` on every proposal, defaulting to `model`, so every stored proposal validates unchanged. A claim added by a pattern extractor (dates, email addresses, URLs, course codes, durations) says `deterministic` (REQ-4.7-01).
- `extraction.Predicate`: `url_of` (an entity's web address; stable) and `duration_of` (how long an event or piece of work lasts; time-sensitive). Migration 0062 adds them to the `facts` predicate check.
- `extraction.PreferenceProposal` (`kind: "preference"`; REQ-4.7-02): `subject_ref`, `preference_kind` (`format`, `notification_style`), `value_text`, `polarity` (`prefers`, `avoids`), confidence and evidence. It is in the `ExtractionProposal` union, and its subject must be a mention of the same result. Preferences stay `prefers_*` claims: `PreferenceProposal.as_claim()` gives the claim and `preference_of(claim)` reads one back. `avoids` is the claim qualifier `avoid` (`AVOID_QUALIFIER`); a `prefers_*` claim without a qualifier, as every one before 1.12.0, is `prefers`.

## 1.11.0 — 2027-01-01 (MVP 1–3 completion, R5) — minor, additive

- `planning.PlanTrigger.EVIDENCE_CHANGED` (`evidence_changed`): a fact a proposed plan cites was corrected, replaced or deleted, so the plan is made again (REQ-4.7-16). Migration 0061 adds it to the `plan_proposals` and `plan_triggers` checks. Every existing envelope and plan validates unchanged.

## 1.10.0 — 2027-01-01 (MVP 1–3 completion, R2) — minor, additive

- `feedback` (new):
  - `FeedbackTargetType` and `FeedbackType`, with the new types `save`, `ignore`, `acted`, `completed` and `not_completed` (REQ-4.17-02).
  - `FeedbackHandlerStatus`: `pending`, `applied`, `rejected` and `dead`.
  - `FEEDBACK_STATUS_MOVES`: pending → applied, rejected or dead; dead → pending, which is the user's retry; applied and rejected are final.
  - `FeedbackRejectReason` (REQ-4.17-04).
  - `FEEDBACK_HANDLER_RETRIES = 5` (REQ-4.17-07).
- `events`: the typed payload `FeedbackAcceptedPayload` for `feedback.accepted`, which has been reserved since 1.0.0 and was never produced until now. It holds IDs, enums and the round only, never the value or the note. The envelope stays at schema version 1.1, and every existing envelope validates unchanged (N/N−1).
- `behaviour.ActivityType`: `app.suggestion_acted`, `app.suggestion_completed` and `app.suggestion_not_completed`. These are the behaviour inputs of the action outcomes.
- `schema_export`: the new `feedback-accepted-payload` schema.

## 1.9.0 — 2026-12-31 (MVP 3, M3-04) — minor, additive

- `connectors.ItemKind.RELEASE` (`release`): a GitHub release, beside the `issue`, `pull_request` and `commit` kinds reserved since 1.0.0 (REQ-4.6-05). Every existing envelope validates unchanged.

## 1.8.0 — 2026-12-30 (MVP 3, M3-13) — minor, additive

- `sse`: `NotificationCreated` (`notification.created`), sent on the notification stream when a new insight-feed item reaches the client (REQ-4.16-01): its ID, kind, need type and whether it was delivered as an interruption, never its text. Added to the `SseEvent` union (`sse-event` schema). `notifications.badge` is unchanged.

## 1.7.0 — 2026-12-26 (MVP 3, M3-00) — minor, additive

Contracts and the event catalogue for MVP 3 (mvp3/WORK_PLAN.md §3 M3-00). Fields from SRS v1.4 (4.6, 4.13 to 4.16), SDS v1.1 (5.1.11 to 5.1.14, 7.2, 8.3.2) and the main plan (*Output — PlanProposal v1*, *Canonical activity event schema*, *Observation schema*, *Proactivity and Notification Architecture*, *Goals, planning, time*). Nothing that exists changes meaning; every MVP 1 and MVP 2 model and event validates unchanged.

- `goals` (new): `Goal` (statuses draft, active, paused, completed, changed, abandoned; active, paused and completed need a confirmed completion condition, REQ-4.13-02; a goal confirmed from extraction cites evidence), `GOAL_TRANSITIONS` (the main plan's state machine), `GoalMilestone` (positive estimate, due matching its precision, no self-dependency, `status_actor` on done or skipped; `check_milestones` returns the cross-milestone problems of REQ-4.13-03: duplicate titles, unknown dependencies, cycles, dates outside the goal window), `Checkpoint` (report done, partly, not done, skip mapped to met, partially_met, missed, not_applicable; provider-verified only as done with evidence, REQ-4.13-12) and the canonical `Task` (`due_precision`: a date-only due never gains a time, REQ-4.6-02; done exactly when `completed_at` is set; `is_overdue` never implies completion, REQ-4.13-13). The goal's milestone is named `GoalMilestone` because `briefs.Milestone` already names a component in the API.
- `planning` (new): `PlanProposal` v1 (schema version 1.0, REQ-4.13-17) with `PlanSession`, `PlanConflict`, `InfeasibleMilestone`, `PlanRunnerUp` and `PlanAssumption`. Every session has reason codes and evidence IDs (REQ-4.13-09), lies in the horizon, belongs to a considered goal and does not overlap another; infeasible milestones carry the shortfall in hours and only extend, reduce scope and defer other (REQ-4.13-10); a goal competition names two goals and every conflict a suggested resolution (REQ-4.13-15); the runner-up keeps its losing factors; the plan's status follows the per-session decisions (REQ-4.13-11).
- `behaviour` (new): `ActivityEvent` (the allow-listed event types per source, no content text, never `private`, duration kind and duration agreeing, REQ-4.14-01), `BehaviourFeature` (the 13 feature keys, one duration kind per feature, REQ-4.14-02) and `Observation` (the 11 observation types, `confidence = support × consistency × recency` with each stored, REQ-4.14-04; `behavioural`, `unverified` or `user_confirmed` only; a user correction records its reactivation block, REQ-4.14-07). Features and observations are about the user or the user's own goal or project only (REQ-4.14-09).
- `proactive` (new): `NeedPrediction` v1 (the nine need types, `need_confidence = rule_strength × evidence_confidence × entity_confidence`, reason codes, evidence IDs, `valid_until`, REQ-4.15-01, -03), `SuggestionCandidate` v1 (typed templates, evidence IDs per field, the five action affordances, P and its seven components, need confidence, duplicate risk, action-safety confidence, runner-up and losing factors, REQ-4.15-05, -06), `CandidateSet` (1 to 3 per need, ranked 1..n) and `TimingDecision` v1 (deliver_now, schedule_at, bundle_into, in_app_only, suppress, each with exactly its field; `timing_confidence = window_fit × receptiveness_prior × (1 − conflict_penalty)`; `receptiveness_applied` is the MVP 4 hook, off, REQ-4.15-09).
- `notifications` (new): `NotificationSchedule` (the durable schedule, REQ-4.16-04; its ID is `notification_id_for(suggestion, channel, scheduled_for)`, UUIDv5 in the pinned `NOTIFICATION_NAMESPACE`, REQ-4.16-08; cancelled exactly with a reason such as `STATE_CHANGED`, REQ-4.16-06) and the enums `NotificationChannel`, `NotificationMode`, `DeliveryLevel`, `DeliveryGate` (with `GATE_ORDER`, REQ-4.15-07), `ScheduleStatus` and `ReceiptStatus` (REQ-4.16-07).
- `events`: envelope schema version **1.1** (new event types, additive). New types `goal.created`, `plan.proposed`, `plan.session_decided`, `plan.status_changed`, `task.changed`, `notification.scheduled`, `notification.cancelled` and `notification.receipt`. Typed payloads (IDs, counts, flags and small enums only, SRS 3.4) for those and for the five types reserved since 1.0.0 and never produced: `goal.status_changed`, `milestone.changed`, `checkpoint.reported`, `activity_event.created` and `observation.changed`. New enums `MilestoneChange`, `TaskChange` and `ObservationChange`.
- `events.accept_event` and `UnsupportedSchemaVersionError`: a consumer accepts its own major and the one before (N and N−1) and refuses any other major before reading the body (SDS 7.5, 8.4; TC-QUAL-01). The backend's event workers use it and do not retry a refused event.
- `schema_export`: 27 new JSON Schemas (the models above and the new payloads); `MVP3_API_COMPONENTS`, the contracts the API's OpenAPI document carries as components so the TypeScript client has them before their routes exist.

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

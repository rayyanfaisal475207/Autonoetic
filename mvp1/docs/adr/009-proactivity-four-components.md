# 009 — Proactivity in four components: need, suggestion, timing, delivery

| Field | Value |
|---|---|
| Status | Accepted (SDS v1.1 §14.1; implemented in MVP 1 Phase 4 and MVP 3) |
| Date | 2026-12-31 |
| Deciders | rayyanfaisal475207, zarshamwaleed |
| Workstream | Intelligence / Platform |
| Related | SRS REQ-4.15-01 to -17, REQ-4.16-01 to -08; SDS §14.1 (ADR 009), C23–C25; Test Plan E17–E20; `mvp3/WORK_PLAN.md` M3-10 to M3-13, G-10; migrations 0023, 0039, 0041, 0044, 0050 |

## Context

- A proactive assistant has to decide four separate things for each possible interruption: is there a need, what should be suggested, when is the right moment, and how (or whether) the user hears about it.
- If one model or one function makes all four decisions, a wrong outcome cannot be traced to a cause. A missed reminder could be a need that went undetected, a weak suggestion, a bad slot or a mode that suppressed it. The Test Plan scores each separately (E17 need detection, E19 suggestion quality, E18 timing, E20 interruption burden), and REQ-4.15-17 asks for a record of each decision.
- The SDS lists this split as ADR 009 and says ADRs are "added to the repository with the increment that implements them". The split was built over MVP 1 Phase 4 (MC5) and MVP 3 (M3-10 to M3-13) without the ADR file (WORK_PLAN G-10).

## Decision

1. **Four components, one record each, in this order:**

   | Component | Decides | Record (table) | Built in |
   |---|---|---|---|
   | Need Detector | whether there is a need, its type, subject and confidence | `need_predictions` | MC5 (0023), M3-10 (0039) |
   | Suggestion Generator | what to propose, with cited evidence and the action's permission | `suggestion_candidates` | MC5 (0023), M3-11 (0044) |
   | Timing Engine | when it should reach the user (now, a scheduled slot, in-app only, bundled, or suppressed) and at what level | `timing_decisions` | MC5 (0023), M3-12 (0041) |
   | Notification service | delivery under the mode, budgets, quiet hours and same-topic rule, revalidated at the slot | `scheduled_notifications`, `notifications`, `delivery_receipts` | MC5 (0023), M3-13 (0050, 0056) |

2. **Each record names its writer and version** (detector, generator, engine, policy), its inputs by reference and its reason codes, so a decision can be replayed and scored alone.
3. **The components are separate stages.** Each reads the earlier records, never recomputes them, and may stop the chain with a reason code (no need, below the insight band, mode Off, budget, same topic). Silence is a decision with a reason, not the absence of a record.
4. **Evaluation follows the split.** The MVP 3 replay can feed any stage from the gold upstream (`timing_upstream: gold`), so E18 measures timing even when need detection is imperfect.
5. **Delivery revalidates.** A scheduled item is checked again at its slot: if the goal, task, event, source or fact it rests on has changed, it is cancelled (`STATE_CHANGED`, with a `notification.cancelled` event) instead of delivered.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| One model decides need, content and timing in a single call | One output cannot be scored per decision (E17–E20). A wrong interruption cannot be traced to a cause, and the timing rules (quiet hours, budgets) would depend on a model following instructions. |
| Two stages: detect, then deliver | Merges suggestion and timing, which change for different reasons (evidence versus the user's calendar and mode). E18 and E19 would not be separable. |
| Records only for delivered items | Suppressions and silence could not be audited or scored (E20, silence cases), and REQ-4.15-17 asks for a record of each decision. |

## Consequences

- Each stage can be replaced or tuned on its own (for example timing-v1 config) and is scored on its own in the MVP 3 eval.
- More tables and joins: every new proactive table must be covered by the deletion suite (E12) and the isolation suite (SEC-02, SEC-03). M3-26 checks both.
- Each record carries its writer (`detector`, `generator`, `engine`), `config_version` and `reason_codes` (the `NeedPrediction`, `SuggestionCandidate` and `TimingDecision` contracts in `packages/contracts-py`), so a changed rule shows in the data, not only in the code.
- Tested by: the per-stage unit and integration suites (need detector, suggestion generator, timing engine, notifications v1); the MVP 3 eval stages (E17–E20, E22, E23); TC-4.16-04 (revalidation and cancellation).

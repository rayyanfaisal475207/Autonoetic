# MVP 3 — Defendable FYP: Reasoning, Planning, Cold-Start Onboarding & Goal Hygiene

**Objective:** reach the minimum bar for a strong, confidently defendable FYP — goal-oriented planning, coordinated multi-agent reasoning, and cold-start onboarding bootstrapping — while making sure the goal-completion metric can't be gamed by silently stale goals, and that the system is useful from day one rather than only after weeks of passive data collection. Grounded Interview Mode (Could Have, see [../02-moscow.md §2.3](../02-moscow.md#23-could-have)) is targeted for this MVP if time allows, reusing the same guided-Q&A infrastructure, but is not required to hit the defendable-FYP bar.

## Included

- Goal-Oriented Planning Agent: decomposes stated goals into ordered, deadline-bound steps with a user-confirmed "done" condition; generalizes to recurring/habit goals.
- 3-agent coordination (LangGraph): Memory Agent, Planning Agent, Orchestrator Agent, with explicit handoff contracts and a hard iteration cap.
- Behavior Prediction Engine upgraded to pattern-based (recurring routines, deadline proximity, document-completion state).
- Goal Drift / Abandonment Detection: notices when a previously stated goal has gone quiet (no related activity, deadline passed with no completion) and proactively asks whether to archive, adjust, or re-commit — protects the goal-completion-rate metric from being gamed by abandoned-but-never-closed goals.
- Cold-Start Bootstrapping via Guided Onboarding Interview: a short guided onboarding conversation (5–10 targeted questions, typed or spoken) seeds the world model with high-confidence facts on day one — directly mitigates the cold-start weakness this project already admits ("cold-start users will see materially weaker predictions"). Builds the baseline guided-Q&A + Whisper STT/TTS infrastructure that the optional Grounded Interview Mode below extends into open-ended persona-grounded conversation.
- Adaptive Notification Timing (basic, part 1 of 2): begins learning receptive vs. ignored suggestion windows from the daily-suggestion feedback already being collected since MVP 1; the full adaptive model completes in [MVP 4](mvp4.md).

## Others (Could Have / at risk if time compresses)

- **Personal Knowledge Gap Detector (Could Have):** when a stated goal needs a skill/topic that doesn't appear anywhere in the knowledge graph (e.g. goal "publish a paper," no research-methodology documents on file), flags the gap instead of assuming it away — cheap on top of the existing graph and Planning Agent.
- **Grounded Interview Mode (Could Have):** spoken/typed Q&A answering as the user, grounded in the user's own documents/graph/style; Whisper STT + open-source TTS, extending the guided-Q&A infrastructure built for onboarding above. Persona conditioning via prompting only — fine-tuning remains a lower-priority stretch item ([../02-moscow.md §2.4](../02-moscow.md#24-out-of-scope-for-the-current-timeline)). Targeted for this MVP if time allows; not required for the defendable-FYP bar.

If MVP 3's timeline compresses, these two are the first candidates to cut — nothing else in this MVP depends on them.

## Evaluation

% self-defined milestones completed by self-defined deadline; audited sample of Orchestrator delegation decisions; Interview Mode grounding accuracy ≥ 85% against source documents (if built — Could Have, see above); goal-drift catch rate (% of manually-seeded stale goals correctly flagged, with a tracked false-positive rate on genuinely active goals); cold-start effectiveness (reduction in weeks-to-useful-prediction for an onboarded test user vs. a non-onboarded baseline); notification-timing data pipeline confirmed functioning (full effectiveness measured in MVP 4); knowledge-gap detector precision if built.

# MVP 4 — Advanced Research System: Behavioral Profile, Vision, Reflection, Action & Trust Gating

**Objective:** move from "good FYP" to genuinely impressive research value — measurable behavioral modeling, multimodal input, self-reflection, real assistant-initiated action, and ensuring that automated actions are gated by source reliability, not just user-confirmation defaults.

## Included

- Behavioral Profile ("scoped digital twin"): a checkable profile from logged data (e.g. "prefers night sessions (87%)"), validated same-day against real logs.
- Image/screenshot understanding: OCR/VLM extraction feeding the MVP 1 extraction pipeline.
- Personal AI Reflection Engine: weekly auto-generated activity/productivity summary.
- Learning/Working Style Modeling: adapts output format to observed engagement patterns.
- "Catch Me Up" Session Handoff: when the user returns after a 3+ day gap, the assistant proactively generates a short structured briefing — what changed, what's due, what you were last working on — an event-triggered version of the Reflection Engine above.
- Assistant-Initiated Calendar & Task Automation: the Orchestrator can write to the user's calendar (create, reschedule, cancel events) and manage a task list (create, update, complete tasks) on the user's behalf — not just generate reminders/prep notes. Scoped and guardrailed per [../05-risks.md](../05-risks.md).
- Source-Level Trust Weighting: facts get a source-trust weight (formal syllabus > pasted email > low-confidence OCR extraction) that affects how strongly they're used in reasoning — and, critically, whether they're allowed to trigger an automated action. A low-confidence OCR read can never trigger an automated calendar write without confirmation, directly strengthening the automation safety story ([../05-risks.md](../05-risks.md)).
- Cross-Goal Conflict Detection: the Planning Agent notices when two active goals compete for the same time block or deadline window and proactively surfaces the conflict with a suggested resolution, using data already collected — no new data source required.
- Adaptive Notification Timing (full, part 2 of 2): completes the model started in [MVP 3](mvp3.md) — suggestion timing now genuinely adapts per-user instead of firing at a fixed time.

## Others

None — every feature above is committed (Must Have / Should Have). See [../02-moscow.md](../02-moscow.md) for the full tier list.

## Automation Scope Note

All core write functionality (create/reschedule/cancel calendar events, task create/update/complete), the confirm-by-default guardrails, and source-trust gating are fully built and functionally complete in this MVP. [MVP 5](mvp5.md) adds no new automation functionality — it only extends the automation-safety evaluation (action-success audit, security review) as part of the full-system evaluation pass, alongside every other metric tracked since MVP 1.

## Evaluation

Behavioral Profile agreement ≥ 90% against logs; OCR/VLM extraction accuracy against ground truth; reflection usefulness rating; 100% of automation actions logged, reversible, and audited; source-trust gating test (100% of low-trust-sourced facts blocked from auto-triggering an action without confirmation); cross-goal conflict precision/recall against manually-seeded conflicting goals; catch-me-up usefulness rating (post-gap-return survey); adaptive notification timing measured engagement-rate improvement vs. MVP 1's fixed-time baseline.

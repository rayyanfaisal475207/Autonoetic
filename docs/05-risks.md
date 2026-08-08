# 5. Project Risk Register

## 5.1 Calendar & Task Automation Risks

This feature was added at the team's request to make the assistant genuinely act ("schedule everything for me and do my tasks as well") rather than only advise. It sits deliberately between the excluded "open-ended autonomous actions" and a narrower "limited action set" (reminders/prep notes only). The guardrails below — strengthened by Source-Level Trust Weighting ([04-mvp-roadmap/mvp4.md](04-mvp-roadmap/mvp4.md)) — are what make this expansion safe to commit to without reopening the reliability risk a narrower scope would otherwise avoid.

| Category | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| Reliability | Incorrect calendar write causes a real scheduling conflict or double-booking | Medium | High | Confirm-by-default for destructive/ambiguous actions (delete, reschedule, overwrite); auto-execute only for clearly additive actions (create a new event/task) with a one-click undo; low-trust-sourced facts ([MVP 4](04-mvp-roadmap/mvp4.md)) can never auto-trigger an action |
| Trust | User loses trust after one bad autonomous action | Medium | High | Every action logged in a visible, reversible action log; first 2–4 weeks default to confirm-before-execute for all actions, relaxing only for action types the user has approved repeatedly |
| Scope creep | Automation quietly expands toward open-ended autonomous actions on external accounts | Low | Medium | Hard-cap the action set to calendar + task manager only for MVP 4/5; any additional integration requires an explicit scope-change decision, not an incremental add |
| Evaluation | "Does what I asked" is harder to quantify than the existing metrics | Medium | Medium | Track action-success rate (action matches user intent, sampled/audited) and 100%-logged-and-reversible as a hard evaluation bar, consistent with the MVP 4 evaluation section |

## 5.2 General Project Risks

| Category | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| Timeline | 8-month build compressed by coursework/exam load for a 4-person team | Medium | High | Explicit per-MVP load-balancing already applied ([04-mvp-roadmap/](04-mvp-roadmap/)); Could Have items are pre-identified demotion candidates per MVP, agreed in advance rather than decided under deadline pressure |
| Third-party dependency | Hosted LLM API cost, rate limits, or pricing changes disrupt development or evaluation | Medium | Medium | Provider-agnostic LLM wrapper ([03-architecture-pipeline.md §3.3](03-architecture-pipeline.md#33-technology-stack)) allows swapping providers without redesign; the Offline/Local Privacy Mode ([MVP 5](04-mvp-roadmap/mvp5.md)) also provides a cost/availability fallback path |
| Technical | Neo4j graph query performance degrades as facts accumulate over 8 months of real usage | Low | Medium | Entity resolution ([MVP 2](04-mvp-roadmap/mvp2.md)) keeps the graph from fragmenting; graph health is reviewed at each MVP evaluation checkpoint, with pruning/consolidation applied as needed |
| Reproducibility | Cited papers' reported numbers (e.g. Mem0's 26% recall improvement) may not transfer to this project's smaller-scale personal-data setting | Medium | Low | Cited numbers are used as directional benchmarks only, never as guaranteed targets; the project's own MVP 1 baseline (stateless-chatbot comparison) is the actual evaluation anchor |
| Team availability | 4-person team creates a single point of failure per component owner | Medium | High | Role assignment tracked in GitHub (issue assignees / `CODEOWNERS`) plus shared documentation (this `docs/` folder, inline code comments, and per-MVP demo recordings) so any member can pick up another's component if needed |
| Data loss | Local dev databases (Postgres/Neo4j/Redis/ChromaDB) not backed up during active development | Medium | Medium | `infra/docker-compose` volumes backed up before each MVP milestone demo; `pilot-data/` already gitignored per the repository structure ([03-architecture-pipeline.md §3.2](03-architecture-pipeline.md#32-repository--folder-structure-proposed)) |

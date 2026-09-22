# MVP 5 — Exceptional FYP: Unified World Model, Causal Evaluation, Continuous Learning & Privacy Options

**Objective:** deliver the complete vision — one continuously-updated world model, a rigorous, causally grounded evaluation suite, and the polish needed to stand as a genuine research contribution, including a real offline privacy option for users who want it.

## Included

- Unified Personal World Model: fusion of memory, graph, behavioral profile, and prediction/planning state into one queryable representation, with a memory-visualization panel.
- Evaluation Dashboard: consolidates every metric tracked since MVP 1 (memory accuracy, prediction accuracy, personalization improvement, goal-completion rate, Interview Mode grounding, automation-action safety, and all evaluation additions below).
- Counterfactual Evidence Auditing: periodically masks a fact used in a past suggestion and re-runs it to check whether the system would still have made the same suggestion without that evidence — a real, citable causal-grounding evaluation method.
- Continuous Explainability Trust Calibration (longitudinal): the MVP 2 trust-rating signal is reported as a trend line across the full pilot period rather than a one-time survey.
- Memory Confidence & Decay Scoring (full model): confidence scores now decay over time unless reinforced by repeated evidence, replacing the MVP 2 static repetition-count version.
- Grounded Session Plan Generator: given a goal, deadline, the user's documents, and the behavioral profile already built in MVP 4, generates an actual grounded session plan ("Tonight 8–10pm: review Chapter 3 methodology — you haven't touched this in 9 days, and this is your usual study window") instead of a generic productivity template — the strongest single demo moment in the roadmap, visibly fusing memory + graph + behavioral profile + planning.
- Offline/Local Privacy Mode: opt-in fully local inference using a quantized open-weight model (e.g. Mistral 7B via llama.cpp/Ollama) for extraction, retrieval, and chat — zero data egress, at the cost of reduced reasoning quality versus the hosted mode, clearly disclosed to the user when enabled.
- Continuous Learning Pipeline: new data automatically triggers pattern-detection and memory/graph updates without manual reprocessing.
- Privacy & Security hardening: encryption at rest, enforced per-source permissions, security review of the full data flow including the automation action layer.
- Personal Research Assistant Mode: tracks papers read, recommends related work, summarizes literature — reuses the existing extraction/graph pipeline.

## Others (Could Have / at risk if time compresses)

- **Explainable Graph Diffing (Could Have):** a visual week-over-week diff of the knowledge graph shown alongside the Reflection Engine's weekly summary.
- **Cross-Document Contradiction Detection (Could Have):** flags contradicting facts across ingested documents (e.g. an updated syllabus changing a known deadline) instead of silently overwriting or duplicating — placed here rather than MVP 4 to keep MVP 4's load manageable; see the load-balancing note below.

## Notes

**Load-balancing note:** MVP 5 carries the largest feature count of any phase. This is by design, not an oversight — MVP 5 is the polish/evaluation-completion phase, and no later MVP depends on any of these. Explainable Graph Diffing, Cross-Document Contradiction Detection, and — if the timeline slips — the Offline/Local Privacy Mode are Could Have or lower-dependency items with no other feature depending on them. If the 8-month timeline compresses, these three are the pre-agreed first candidates to demote to post-submission stretch work, in that order, without weakening the core MVP 5 evaluation story.

**External pilot group note:** an external (non-team) pilot group of 3–5 users remains a Could Have (see [../02-moscow.md §2.3](../02-moscow.md#23-could-have)), not a commitment. The evaluation criteria below are written so the full evaluation story holds on internal (team) data alone; an external pilot, if time allows, strengthens generalization claims but is not required for MVP 5 to be complete.

## Evaluation

Full-system evaluation against every metric defined since MVP 1, reported as a single evaluation story; continuous-learning latency (minutes, not hours); security review checklist; end-user satisfaction survey (team members, plus any recruited pilot users per the note above); counterfactual audit pass rate (% of a sampled set of past suggestions correctly reproduced, or correctly not reproduced, under evidence-masking); trust-calibration trend reported as a graph across the pilot period; decay-model validation (decayed confidence scores correlate with actual recency of reinforcing evidence); graph-diff usefulness rating and contradiction-detection precision/recall against seeded contradictory document pairs (both if built); session-plan adoption rate (% of generated plans the user self-reports actually following); offline-mode parity check (response-quality delta between hosted and offline mode on a fixed test query set, measured offline latency, and confirmed zero-network-call behavior via traffic capture).

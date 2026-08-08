# MVP 2 — Functional Prototype: Knowledge Graph, Explainability & Feedback Quality

**Objective:** introduce the project's actual research differentiator early, make every recommendation explainable, and build the feedback/confidence mechanisms that make explainability and personalization measurably trustworthy rather than asserted.

## Included

- Self-updating knowledge graph (Neo4j): LLM-based entity/relationship extraction from documents/events, growing automatically — no manual schema.
- Explainable AI layer: every recommendation shown with specific evidence (e.g. "suggested because: exam in 5 days + you studied this topic before at night").
- Contrastive "Why Not X" Explanations: the evidence layer also shows a near-miss alternative the system considered and rejected, and why.
- Continuous Explainability Trust Calibration: one-tap "was this evidence convincing? yes/no/partial" on every suggestion, feeding a running trust metric (tracked longitudinally through MVP 5).
- Permission management: per-source toggles (documents, calendar, email), enforced at the data-access layer, not just the UI.
- Memory review/edit, extended: the baseline correct-a-stored-fact UI shipped in [MVP 1](mvp1.md) now also updates the corresponding knowledge-graph node/edges, since the graph exists from this MVP onward.
- Memory Confidence & Decay Scoring (basic): every stored fact/edge gets an initial confidence score based on repetition count; the full time-decay model is built out in [MVP 5](mvp5.md).
- Feedback-Driven Retrieval Reranking: a "not relevant" signal on a suggestion or retrieved memory actively reweights future retrieval ranking for similar queries, not just gets logged — this closes the gap where the personalization-improvement metric would otherwise have no mechanism actually producing personalization.
- Entity resolution pass: canonicalize references to the user ("I" / "me" / a name / "the user") to a single graph node — built here rather than deferred, since it compounds if left unaddressed.

## Others

None — every feature above is committed (Must Have / Should Have). See [../02-moscow.md](../02-moscow.md) for the full tier list.

## Evaluation

Graph extraction precision/recall against manual annotation; explainability-usefulness survey; permission-enforcement test (toggling a source off actually blocks it from influencing new suggestions); contrastive-explanation coverage (% suggestions including a rejected alternative); trust-calibration response rate (target ≥ 50% of suggestions rated during the internal pilot); confidence-score sanity check (manually-verified high-repetition facts score higher than single-mention facts in ≥ 90% of sampled cases); retrieval-reranking effect (measurable relevance-rating improvement on repeated similar queries after ≥ 1 "not relevant" signal).

# G6 (c) on DEV: E15 with the simulated user rating both ways

2026-12-23. DEV-01..03 replayed with the extraction from the cache. Each world's 10 reranking pairs were asked under C, with R9's simulated user rating the first answer's citations through `POST /feedback` before the second question, as in [G8](../gate4-g8-dev-a/README.md). The one change, from the team decision of 2026-12-23 (`840d08a`): each cited item is rated "relevant" if it states the current value (graded 2 in the pair's second state), else "not relevant". Before, the user only gave "not relevant".

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `c5626d2` |
| Model | Qwen3.5-4B: 58 answer and 116 judge calls, none failed; no transport retries |
| Ratings given | 63, all "not relevant", all accepted (HTTP 200); **0 "relevant"** |

## Results (target: relevance@5 +10% with feedback; provisional)

| Relevance@5, second question (30 pairs) | Value |
|---|---|
| No feedback ([G6 (b)](../gate4-g6-dev-nofb/README.md); repeated today, 0.374) | 0.374 |
| Demote-only feedback ([G8](../gate4-g8-dev-a/README.md)) | 0.3755 |
| **Both ways (this run)** | **0.3755** |
| Scorer's lift (against the gold's baseline, 0.652) | −0.424 |

Per world: DEV-01 0.324, DEV-02 0.396, DEV-03 0.407.

**The decision changed nothing measurable, because no "relevant" rating ever arose.** In every pair, no item the first answer cited still states the current value in the second state. The new value is in a source the first answer could not have cited, since it holds the earlier value or arrived after it. So feedback on the first answer can demote the old items but has nothing current to promote. The second ranking's shortfall against the gold (0.374 against 0.652, with or without feedback) comes from retrieval for the second question, not from feedback.

**What this means for E15's +10%:** with this gold, the protocol change cannot reach it. The remaining options are the two the team did not pick: measure the lift against the product's own no-feedback answer (now +0.4%: 0.3755 against 0.374), or re-accept E15 as not met, with this cause recorded. Either is the team's call.

Files: [results.json](results.json). The host's address and key are not in it.

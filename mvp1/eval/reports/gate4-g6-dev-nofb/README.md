# G6 (b) and G4 (b) on DEV: E15 without feedback, and the commitment owner rules

2026-12-23 00:21–00:39 UTC. DEV-01..03 replayed with the G1 extraction from the cache (no misses). Each reranking pair's two questions were asked under C **with no feedback given** (57 answer calls through the tunnel, none failed, no transport retry). This is the product's own no-feedback comparison for [G8's](../gate4-g8-dev-a/README.md) E15 run, on the same code. The commitments are scored with the owner rules built after G8's run.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `44a768f`: G8's run's code plus the own-list owner (`6919759`) and an email's "I will" and a to-do for someone (`44a768f`) |
| Not in this run | the history pattern (`0f60863`) |
| Model, settings | as G8 |

## Commitments (target F1 ≥ 0.7; provisional): **met on DEV**

| World | F1: G1 → G2 (c) → **now** |
|---|---|
| DEV-01 | 0.597 → 0.627 → **0.776** |
| DEV-02 | 0.382 → 0.500 → **0.625** |
| DEV-03 | 0.739 → 0.739 → **0.826** |
| **DEV** | 0.590 → 0.637 → **0.753** (P 0.730, R 0.778; 115 stored, 108 gold rows) |

Owner accuracy where the gold names the owner is 0.988 (82 right, 1 wrong; G2 (c): 0.831). Silent assignments 0: every owner the text doesn't name is kept uncertain (8). G2 (c) had 16 owner errors (7 wrong, 7 left uncertain where the gold names the owner, 2 namesakes); 3 remain (1 wrong, 2 namesakes). The rules that fixed them:
- an ownerless item on the user's own to-do list is the user's;
- in an email, "I will …" is the sender's;
- on the user's list, a to-do for someone is the user's, with that person as the counterparty.

DEV-02 stays below 0.7. In G2 (c) it had 9 stored commitments that stand for no gold row ("Fix colour contrast…", "look at the billing page"), which no owner rule changes. VAL is measured once at G9.

## E15 against the product without feedback

| Relevance@5, second question (30 pairs) | Z4 | Now |
|---|---|---|
| No feedback (this run) | 0.324 | **0.374** |
| With feedback ([G8](../gate4-g8-dev-a/README.md)) | 0.217 | **0.376** |
| Feedback's effect | −33% | **+0.5%** |
| Scorer's lift (against the gold's baseline, 0.652) | −0.668 | −0.427 (this run), −0.424 (G8) |

Target (+10% with feedback): **not met**. G6 removed the harm. A "not relevant" on an old version no longer demotes the document's new version. But feedback adds almost nothing. R9's simulated user only gives "not relevant", to the cited items that no longer hold the current value, so feedback can only demote; it is not yet checked how many of those items the second question's top 5 holds. A +10% lift needs feedback that promotes something, or a change in what is rated. That is R9's protocol and the metric (Z5/Zarsham and the supervisor), recorded in the close-out plan; no product change is proposed here.

Files: [results.json](results.json). The host's address and key are not in it.

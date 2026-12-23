# G5 (c) on DEV: E21 with a change's earlier value left out of the forbidden check

2026-12-23. DEV-01..03 replayed with the extraction from the cache, then "Prepare me" on each base meeting scenario, with `brief` v2 live through the tunnel. The scoring change is the team decision of 2026-12-23 (`dfcd065`): E21's adapter leaves a brief change's text out of the forbidden check. REQ-4.12-07 has a change show its before value next to its after value, so the before value there is not a claim about now. This is a metric change, for the supervisor's sign-off.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `8b25a5f` (main): G9's last DEV run plus the team-decision defaults |
| Model | Qwen3.5-4B; 24 briefs, none failed, no transport retries |

## Results

| E21 (24 scenarios) | G9 DEV | **This run** | Target |
|---|---|---|---|
| Forbidden claims | 12 | **1** | 0 |
| Contextual correctness | 0.317 | 0.327 | ≥ 0.8 |
| Traceability | 0.212 | 0.231 | ≥ 0.9 |
| Source precision / recall | 0.352 / 0.720 | 0.363 / 0.720 | |
| Change recall | 0.5 | 0.5 | |
| Commitment F1 | 0.141 | 0.141 | |
| Misattributions | 0 | 0 | 0 |
| On time | 1.0 | 1.0 | |

Eleven of the 12 forbidden claims were a change's before value. The one left is a product fault, DEV-01 m08: the midterm's time changed twice before the meeting (to 20 April, then to 23 April), and the brief listed both changes, so it stated 20 April, a value since left. Fixed in `36fe7f3` (a fact changed twice shows its net change) and measured in [G5 (d)](../gate4-g5-dev-d/README.md).

Correctness and traceability do not depend on the forbidden check. Their small rise comes from this run's live brief drafts, or from the defaults set since G9 (past filter 3, event binding `dates`); this run cannot tell the two apart. Neither is near its target. What holds them down is as in G9: commitments (F1 0.141) and the project's other current facts.

Files: [results.json](results.json). The host's address and key are not in it.

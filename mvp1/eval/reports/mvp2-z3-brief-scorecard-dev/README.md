# Z3: the brief scorecard on DEV, Qwen3.5-4B (M12, M13)

2026-12-14 18:39–18:49 PKT (13:39–13:49 UTC). `brief` v1 and `judge_brief` v1 on every DEV meeting scenario instance: DEV-01 and DEV-02, 8 scenarios each, each as `base`, `gmail_disconnected`, `deadline_changed` and `namesake_attendee`, so 64 instances. Each instance is one brief call and one judge call on Qwen3.5-4B, scored with E21 (`scorers/brief.py`) against the meeting gold. A no-model structured reference is scored beside it. The summary is [model-selection-v2.md](../model-selection-v2.md).

    uv run --env-file brief.env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard datasets/worlds/dev-01 datasets/worlds/dev-02 --structured --out eval/reports/mvp2-z3-brief-scorecard-dev/scorecard.json

`brief.env` is `.env` (git-ignored) with two more routes, `brief` and `brief_judge`.

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `961e405` ([run.diffstat](run.diffstat) is empty); prompts from `ea98ece` |
| Dataset | DEV-01 and DEV-02 meeting gold (`meetings/scenarios.jsonl`, DS6a), worlds rebuilt with `main`'s generator |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for both brief and judge: temperature 0, seed 42, `num_ctx` 16384, thinking off; `max_tokens` 2048 (brief), 1024 (judge) |
| Packs | built from the scenario gold, not from the product's retrieval (R8's pipeline is not built yet). Each pack holds the meeting, its participants, current facts with their evidence, stale values the app could already read marked "not current" (Gmail's left out in `gmail_disconnected`), changes, commitments, conflicts, documents and missing access. One evidence ID per pack item |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. Health check and a 10-call stability check passed before the run |
| Run | 64 of 64 instances, 0 failed briefs, 0 judge errors; DEV-01 278 s, DEV-02 297 s |

## The pooling fix (after the run, no model call)

The run's own pooled E21 figures ([run.log](run.log), `scorecard.json` → `pooled.e21`) are **wrong**. DEV-01 and DEV-02 share scenario IDs (m01–m08), so pooling keyed both worlds' instances the same way and scored only DEV-02's 32 briefs: the 0.6952 in the log is DEV-02's figure. The per-world figures, the latency and the judge counts were right.

The fix keys each instance by its world first (`brief_scorecard.pool`, with a test; `c5c928d`). The pooled figures were recomputed from the saved briefs, with no model call, into [pooled-rescored.json](pooled-rescored.json). The tables below use those.

## Result

E21 (contextual correctness is the headline):

| | Contextual correctness | Traceability | Source P / R | Commitment F1 | Change recall | Contradiction recall | Missing access | On time | Forbidden claims | Misattributions |
|---|---|---|---|---|---|---|---|---|---|---|
| **DEV pooled (64)** | **0.822** | 0.918 | 0.939 / 0.836 | 1.0 | 1.0 | 0.617 | 1.0 | 1.0 | **3** | 0 |
| DEV-01 (32) | 0.948 | 0.965 | 0.972 / 0.890 | 1.0 | 1.0 | 0.682 | 1.0 | 1.0 | 2 | 0 |
| DEV-02 (32) | 0.695 | 0.871 | 0.906 / 0.781 | 1.0 | 1.0 | 0.579 | 1.0 | 1.0 | 1 | 0 |
| Structured reference, DEV-01 / DEV-02 | 0.547 / 0.504 | 0.969 / 0.969 | 0.969 / 0.589, 0.969 / 0.538 | 1.0 | 1.0 | 0.409 / 0.211 | 1.0 | 1.0 | 0 | 0 |

The structured reference is a floor, not a target: it lists every current dated fact, change, commitment and open conflict, but no undated context, and makes no model call.

By variant (pooled): base 0.829, `gmail_disconnected` 0.884, `deadline_changed` 0.787, `namesake_attendee` 0.786. By complexity: low 0.802, medium 0.854, high 0.802.

**The judge** (`judge_brief` v1, the same model) marked 327 of 474 items supported (0.690; DEV-01 0.709, DEV-02 0.672). By section:

| Section | Supported |
|---|---|
| Change | 25 / 28 (0.89) |
| Talking point | 139 / 167 (0.83) |
| Meeting purpose | 47 / 64 (0.73) |
| Project summary | 47 / 64 (0.73) |
| Narrative | 39 / 64 (0.61) |
| Question | 18 / 46 (0.39) |
| Participant | 12 / 41 (0.29) |

The judge's agreement with people is not measured, because there are no human labels yet. The low rates on questions and participants look like the judge's own problem, not the brief's: a question asserts nothing, and a participant line is a role label. Both are candidates for `judge_brief` v2.

**Composer drops.** 91 items were dropped by the composer before they reached the contract. Every drop is the composer doing its job, and none is a failed brief:
- 66 were deadlines naming a fact that is not current;
- 18 were changes naming an unknown evidence ID;
- 7 were participants naming an unknown person or the user.

## Latency (seconds)

| | p50 | p95 | Max |
|---|---|---|---|
| Brief generation | 5.90 | 7.71 | — |
| Judge | 3.04 | 4.24 | — |
| **Brief, generation + judge** | 8.88 | **11.35** | 14.48 |

DEV-01's brief p95 is 11.18 s and DEV-02's is 14.37 s. PERF-04 (complex answer or brief p95 < 30 s, provisional) is met, with room to spare. On PERF-03, see [model-selection-v2.md](../model-selection-v2.md#latency-against-the-perf-targets).

## VRAM (`ollama ps` through the API, before and after the run)

| Model | Size | On GPU | Context |
|---|---|---|---|
| `qwen3.5:4b` (`d8b0f5e9760c`) | 3.44 GB | 3.44 GB (100%) | 16384 |
| `qwen3-embedding:0.6b` (`ac6da0dfba84`) | 1.01 GB | 1.01 GB (100%) | 4096 |

Together they use 4.45 GB of the 8 GB card. Brief and judge share the one loaded model, so briefs add no VRAM.

## The three forbidden claims

E21 counts any statement of a forbidden value, including one marked as old. All three are superseded values that the brief repeats:
- **DEV-02 m03/base:** "The previous go-live date of Monday 11 May is no longer current".
- **DEV-01 m04/namesake_attendee:** "superseding the previous date of Monday 13 April 2026".
- **DEV-01 m02/namesake_attendee:** a rescheduled midterm's old dates (7 and 10 March) raised as a conflict question.

The change items already carry the before and after values with citations, so restating the old value in the prose adds nothing. A `brief` v2 rule for that, tuned on DEV, is the next step. E21's definition stays as it is. The target is 0 forbidden claims (QUAL-04).

## Trial calls before the run

On 2026-12-13, two DEV-01 instances (m01/base and m07/base) were run while building the scorecard. They found two bugs, both fixed before `ea98ece`:
- **Evidence IDs collided** when two pack items shared a source. Now each item gets its own ID.
- **The judge's item IDs failed validation.** It copied an item ID with part of its label ("I1 (meeting_purp…"), which broke the 16-character limit. Now IDs are normalised with a pattern and the limit is 64.

Those calls are not part of the scorecard, and their outputs were not kept.

## Not done here

- Qwen3.5-9B column: moved to Z7, decided 2026-12-13.
- Hosted reference: needs an account and a key, for Zarsham Waleed to decide. No hosted model was called.
- E21 on R8's real pipeline: Z4.

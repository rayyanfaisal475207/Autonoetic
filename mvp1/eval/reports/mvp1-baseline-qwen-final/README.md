# The full baseline after Phases 1 to 4 (DEV-01, DEV-02, VAL-01; conditions A, B, B′, C)

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 val-01 --conditions A,B,B_prime,C --cases`, 2026-12-11 22:40–23:21 PKT, git `8fb678c`, no override: the defaults after this work. Answer prompt v2, grounding judge v4 (evidence in a data block, the question given), sufficiency judge v2 and on, extraction prompt v2, `AUTONOETIC_INJECTION_SCAN=email`, `unsupported_claims drop`, `past_filter 2`, `release batch`, the question embedded while the database retrievers run (`94be0d5`), the outbox fix (`a479e3f`).

Dataset `datasets-mvp1-v0.1.0-dev.3`. Models: Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and both judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21 with one slot, two models loaded. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; 1,168 requests, none re-sent, 0 lost, so no case overlapped a retry. Replay 66 / 64 / 62 model calls, no failed consumer. Synthetic data only. VAL-01 was run once, with defaults chosen on DEV; its cases were not looked at. Reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md), [val-01.md](val-01.md).

Compared with the [`dev.3` baseline rerun](../mvp1-baseline-qwen-dev3-v2/README.md) (`46a27fa`, the numbers this work started from; nDCG@10 as corrected in `4e3ce9c`).

## Latency against PERF-01 to PERF-04 (p95, condition C)

| Target | SRS value | DEV-01 before → now | DEV-02 before → now | VAL-01 before → now | Status |
|---|---|---|---|---|---|
| PERF-01 API and database | 1 s | 164 → 184 ms | 156 → 177 ms | 158 → 174 ms | Within |
| PERF-02 Retrieval | 2 s | 1.03 → 1.05 s | 1.05 → 0.83 s | **2.29 → 0.92 s** | **Within everywhere** |
| PERF-03 First token | 3 s | 5.54 → **5.26 s** | 7.00 → **5.41 s** | 6.37 → **5.04 s** | **Not met** |
| PERF-04 Simple answer | 10 s | 5.68 → 5.43 s | 7.15 → 5.56 s | 6.49 → 5.19 s | Within |

p50 first token: 4.64 / 4.44 / 4.27 s. First token is the first grounded answer content sent ([definition](../../../docs/operations/latency-mvp1.md)); it is still almost the whole answer, because an answer is checked before it is shown.

Where the time goes (p50, ms; [profile method](../mvp1-dev-qwen-phase2-v2/README.md#latency-by-step-and-by-model-call-perf-03-profile)):

| Step | DEV-01 | DEV-02 | VAL-01 |
|---|---|---|---|
| Retrieval (of which the question's embedding, in parallel) | 774 (540) | 760 (539) | 769 (544) |
| Sufficiency judge call | 1,146 | 1,073 | 1,064 |
| Generation call | 1,803 | 1,772 | 1,639 |
| Grounding judge call | 784 | 793 | 775 |
| Network and queue, per model call | 339–347 | 338–341 | 340–341 |

Three model calls and the question's embedding cross the tunnel, about 1.4 s per answer; generation's decode (about 80 tokens) is about 1 s.

## Quality, condition C

| | DEV pooled before → now | VAL-01 before → now |
|---|---|---|
| E06 Recall@10 | 0.896 → 0.896 | 0.875 → 0.875 |
| E06 MRR | 0.633 → 0.633 | 0.661 → 0.661 |
| E06 nDCG@10 (corrected scorer) | DEV-01 0.629–0.664 → 0.663; DEV-02 0.680–0.725 → 0.725 | 0.672–0.701 → 0.701 |
| Behaviour | 51/60 → 51/60 | 27/30 → **28/30** |
| Answer match | 25/46 → 25/46 | 14/23 → 14/23 |
| **Forbidden claims** (target 0) | **2 → 0** | **2 → 2** |
| Answered | 43 → 43 | 21 → 23 |
| E08 unsupported, first draft (target ≤ 5%) | 5/84 (0.060) → **7/81 (0.086)** | 2/35 (0.057) → **3/41 (0.073)** |
| Citation accuracy | 53/76 (0.697) → 56/80 (0.700) | 30/46 (0.652) → **30/49 (0.612)** |
| E12, E13 | 0, 0 | 0, 0 |

Per world, now: DEV-01 behaviour 25/30 (was 26), answer match 14/23, E08 3/37; DEV-02 26/30 (was 25), 11/23, 4/44.

## What got worse, recorded

- **E08 unsupported, condition C**: 0.060 → 0.086 on DEV, 0.057 → 0.073 on VAL-01, over the 5% target. The grounding judge now gets its evidence in a data block and the question (Phase 1 and judge v4) and rejects more first-draft claims. Under `drop`, a rejected claim is removed before the answer is shown; E08 counts first drafts, so a stricter judge raises it without anything unsupported reaching the user.
- **Citation accuracy on VAL-01**: 0.652 → 0.612 (30 of 49 citations, from 30 of 46). On DEV it is unchanged (0.697 → 0.700).
- **DEV-01 behaviour 26 → 25** (DEV-02 25 → 26; pooled unchanged). Within the run-to-run noise ([repeat](../mvp1-dev-qwen-repeat/README.md): 4 of 60 cases differ).
- **First token p50** (p95 fell everywhere): DEV-01 4.53 → 4.64 s, DEV-02 4.29 → 4.44 s, **VAL-01 3.45 → 4.27 s**. VAL-01's Phase 2 run had 3.95 s. Part of it is retrieval (p50 565 → 769 ms; the tunnel's round trip was 340 ms per call tonight, 325 ms in the afternoon runs) and part that VAL-01 now answers 23 cases rather than 21 (an answer makes three model calls, an abstention fewer); the baseline did not record calls per answer, so the parts were not separated. The p95 fell because the baseline's tail was the outbox bug's retries.
- **PERF-01**: 156–164 ms → 174–184 ms, far inside 1 s; the replay's API calls, not changed by this work.
- **Conditions B and B′** (no world-state memory): E08 rose on DEV-02 B (0.077 → 0.103), DEV-02 B′ (0.151 → 0.200) and VAL-01 B′ (0.000 → 0.043), and fell on DEV-01 B (0.200 → 0.053) and B′ (0.191 → 0.095); VAL-01 B behaviour 0.900 → 0.867. Same cause as the first item (the judge is shared). Recall, answer match and forbidden claims under B and B′ are unchanged.
- **Condition A** (no retrieval) p95 on VAL-01 888 → 1,173 ms; it makes one model call and is not a target.

## Verdict

PERF-02 is now met on every world (VAL-01's 2.29 s was the outbox bug's retry storm, fixed in `a479e3f`). Forbidden claims are 0 on DEV and still 2 on VAL-01. **PERF-03 is not met** (5.0–5.4 s against 3 s): it needs a team decision (see [latency-mvp1.md](../../../docs/operations/latency-mvp1.md)). The two measured options are [the sufficiency judge off](../mvp1-dev-qwen-sufficiency-off/README.md) (−1.1 to −1.4 s at p95 on DEV, still over 3 s) and [claim-by-claim release](../mvp1-dev-qwen-release-first-claim/README.md) (−0.1 to −0.2 s).

## Generated summary

Generated 2026-12-11 by `python -m autonoetic_eval.baseline` at git `8fb678c`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 991.289 | 1176.954 | 0.000 |
| dev-01 | development | B | 0.646 | 0.833 | 21 | 0.053 | 0 | 0 | 4600.241 | 6558.277 | 0.000 |
| dev-01 | development | B_prime | 0.438 | 0.600 | 12 | 0.095 | 0 | 0 | 1583.538 | 4388.727 | 0.000 |
| dev-01 | development | C | 0.875 | 0.833 | 21 | 0.081 | 0 | 0 | 4782.541 | 5428.894 | 0.000 |
| dev-02 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 1001.566 | 1147.136 | 0.000 |
| dev-02 | development | B | 0.750 | 0.867 | 20 | 0.103 | 0 | 0 | 4358.195 | 5472.485 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.733 | 16 | 0.200 | 0 | 0 | 3617.116 | 4627.196 | 0.000 |
| dev-02 | development | C | 0.917 | 0.867 | 22 | 0.091 | 0 | 0 | 4588.638 | 5561.315 | 0.000 |
| val-01 | validation | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 999.136 | 1172.677 | 0.000 |
| val-01 | validation | B | 0.750 | 0.867 | 23 | 0.049 | 0 | 0 | 4400.893 | 5040.186 | 0.000 |
| val-01 | validation | B_prime | 0.417 | 0.667 | 14 | 0.043 | 0 | 0 | 1467.971 | 4256.314 | 0.000 |
| val-01 | validation | C | 0.875 | 0.933 | 23 | 0.073 | 0 | 0 | 4417.814 | 5189.887 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:afadd2f7745d` | 2/2 completed, residue 0 | 66 |
| dev-02 | `sha256:01dc61319b54` | 2/2 completed, residue 0 | 64 |
| val-01 | `sha256:0796f98ccc7d` | 2/2 completed, residue 0 | 62 |

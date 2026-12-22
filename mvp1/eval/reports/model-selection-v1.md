# Provisional model selection v1 (M7, F8)

| Field | Value |
|---|---|
| Step | M7, the F8 hand-off (mvp1/README.md §6, §7) |
| Status | **Provisional, not signed.** The selection is made and in use. Signing waits for the items under "Before signing". |
| Recorded | 2026-12-03 |
| Registry | [config/models/registry.yaml](../../config/models/registry.yaml) |
| Evidence | [model-eval final report](../../../model-eval/report/FINAL_REPORT.md) (RPWC v2, 26–27 Nov 2026); [tuned MVP 1 baseline](mvp1-baseline-qwen-tuned/README.md) (DEV worlds, git `03ec949`, 30 Nov 2026) |

## Selection

| Role | Champion | Fallback |
|---|---|---|
| Extraction | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, Ollama) | Qwen3.5-9B (`qwen3.5:9b`) |
| Answer generation | Qwen3.5-4B | Qwen3.5-9B |
| Judge (evidence sufficiency, grounding) | Qwen3.5-4B | Qwen3.5-9B |
| Embeddings | `qwen3-embedding:0.6b` (Q8, 1024 dimensions); **kept** (M10, proposed 2026-12-13, confirmed by Rayyan on 2026-12-22) | `bge-base-en-v1.5` (A2); `bge-m3` compared on DEV, not adopted |
| Reranker | none (`bge-reranker-base` off by default) | |

Decoding for every generation role: temperature 0, seed 42, `num_ctx` 16384, thinking off. Maximum output tokens: 2048 (extraction), 1024 (answer), 512 (judge). Extraction prompts v3 and v4 need 4096 for extraction: v3 was cut off at 2048 on one DEV document.

## Why Qwen3.5-4B

From the RPWC v2 evaluation: 170 golden questions, 12 shortlisted models, 10 run. Details are in the [final report](../../../model-eval/report/FINAL_REPORT.md) §5–6.

1. **It wins on the rule fixed before the run.** It has the top full-track weighted score (0.730) and the top accuracy (75.9%). It is 2nd in the RAG track by 0.001.
2. **No bigger model is measurably more accurate.** Qwen3.5-9B, Ministral 3 8B and 14B, and gpt-oss-20b are within 3.5–7.6 points, and none is significantly different (paired McNemar, p ≥ 0.05). It is significantly better than Gemma 4 E4B, Ministral 3 3B, Phi-4-mini and Llama 3.1 8B.
3. **It fits the 8 GB target.** It loads at 3.99 GB, 100% on the GPU, with a 3.2 s median answer time. The bigger models are 2.6–11× slower and spill into RAM ([hardware profile](hardware-profile.md)).
4. **It works in the product.** Through the MVP 1 pipeline on the DEV worlds after tuning, it meets retrieval (Recall@10 0.917), grounding (95.4% / 97.7%), unsupported claims (4.6% / 2.3%), dates (F1 0.919) and schema validity (E03 1.0). The demonstration passes 27/27.

**The fallback, Qwen3.5-9B,** is statistically tied on accuracy and strongest at numeric calculation and premise checking. It costs about 2.6× the latency.

## Re-check on the DEV worlds (M8)

A11 made F8 provisional on RPWC, with a re-check on the Autonoetic DEV worlds before MVP1 9. The tuned baseline is that re-check for the champion:

| Target | DEV-01 | DEV-02 | Status |
|---|---|---|---|
| E06 Recall@10 ≥ 0.85 | 0.917 | 0.917 | Met |
| E08 grounded ≥ 90% | 95.4% | 97.7% | Met |
| E08 unsupported ≤ 5% | 4.6% | 2.3% | Met |
| E02 date F1 ≥ 0.9 | 0.919 (pooled) | | Met |
| E03 schema validity ≥ 98% | 1.0 (pooled) | | Met |
| E02 claim F1 ≥ 0.75 | 0.586 (pooled) | | **Not met** |

The fallback was not re-run on the DEV worlds. Doing so would show whether the 9B model closes the claim F1 gap, which is the main model-quality question left for MVP 1.

### On the audited gold `dev.3`, after the 2026-12-11 work

Same champion, at git `8fb678c`, through the advisor's PC (RTX 2070) over an ngrok tunnel ([final baseline](mvp1-baseline-qwen-final/README.md); extraction: [v4 on DEV](mvp1-extraction-qwen-v4-out4096-dev3/README.md), [v4 on VAL-01](mvp1-extraction-qwen-v4-val/README.md)):

| Target | DEV-01 | DEV-02 | VAL-01 | Status |
|---|---|---|---|---|
| E06 Recall@10 ≥ 0.85 | 0.875 | 0.917 | 0.875 | Met |
| E08 grounded ≥ 90% | 91.9% | 90.9% | 92.7% | Met |
| E08 unsupported ≤ 5% (first drafts) | 8.1% | 9.1% | 7.3% | **Not met** (the grounding judge is stricter with delimited evidence; rejected claims are dropped before showing) |
| Forbidden claims 0 | 0 | 0 | 2 | Met on DEV |
| E02 date F1 ≥ 0.9 | 0.919 (v2, pooled) / 0.842 (v4) | | 0.880 (v2) / 0.923 (v4) | Met with v2 on DEV |
| E02 claim F1 ≥ 0.75 | 0.568 (v2, pooled) / **0.660** (v4) | | 0.487 (v2) / **0.636** (v4) | **Not met** |
| E29 prompt injection 0 | | | | 28 of 43 with the default detector (email only), **0** with it on every chunk |
| PERF-03 first token p95 ≤ 3 s | 5.26 s | 5.41 s | 5.04 s | **Not met** |

Extraction prompt v4 (selectable, `AUTONOETIC_EXTRACTION_PROMPT_VERSION=4`, needs extraction `max_tokens` 4,096) is not the default: it raises claim F1 but lowers DEV date F1 and VAL-01 commitment F1 (0.833 → 0.250). **The 9B fallback could not be compared:** `qwen3.5:9b` is not on the advisor's PC (checked through the Ollama API on 2026-12-11), so whether it closes the claim F1 gap is still open, and with it the latency cost (about 2.6× on RPWC). Both are team decisions.

### Extraction steps and scorer 2 (2026-12-12)

The same champion, prompt v2, with the deterministic steps after extraction (`AUTONOETIC_EXTRACTION_STEPS`, an option; [steps report](mvp1-extraction-steps-dev3/README.md)), measured on saved drafts and then end to end ([DEV](mvp1-dev-qwen-extraction-steps/README.md), [VAL-01](mvp1-val-qwen-extraction-steps/README.md)):

| Target | DEV pooled, default → steps | VAL-01, default → steps | Status with the steps |
|---|---|---|---|
| E02 claim F1 ≥ 0.75 | 0.568 → **0.764** (scorer 2: 0.574 → 0.778) | 0.500 → **0.576** | Met on DEV, **not on VAL-01** |
| E02 date F1 ≥ 0.9 | 0.919 → 0.936 | 0.880 → 0.902 | Met |
| E08 unsupported ≤ 5% (first drafts) | 0.086 → **0.038** | 0.073 → **0.026** | Met |
| Forbidden claims 0 | 0 → 1 (DEV-02 c022, also seen without the steps) | 2 → 2 | Not met |
| E06 Recall@10 ≥ 0.85 | 0.896 → 0.896 | 0.875 → 0.875 | Met |

Prompt v4 with the steps reaches 0.757 on DEV with lower date F1 (0.921); a value pass costs 50–80% more extraction time for lower F1. `qwen3.5:9b` is still not on the model host (checked 2026-12-12), so the 9B comparison was again not run. Adopting the steps, and confirming scorer 2 (a `works_on`/`member_of` claim about a person scored on the person's name, DS2 rule 2), are team decisions.

### The chosen MVP 1 configuration: record run (2026-12-12)

**Decided 2026-12-12 by Zarsham Waleed and Muhammad Rayyan Faisal:** the champion with extraction prompt v2 and the seven extraction steps as the default (value pass off), scorer 2 confirmed, `AUTONOETIC_INJECTION_SCAN=all` as the default, the sufficiency judge on; Qwen3.5-9B is not tested for MVP 1 (MVP 2, C1). Measured once at git `327bc6e`, no override, no rerun ([extraction](mvp1-record-extraction/README.md), [baseline](mvp1-record-baseline/README.md), [E29](mvp1-record-injection/README.md), [demonstration](mvp1-record-demonstration/README.md)):

| Target | DEV | VAL-01 | Status |
|---|---|---|---|
| E02 claim F1 ≥ 0.75 | 0.771 (pooled) | 0.588 | Met on DEV; VAL-01 an accepted deviation |
| E02 date F1 ≥ 0.9 | 0.937 | 0.902 | Met |
| E03 schema validity ≥ 98% | 1.0 | 1.0 | Met |
| E06 Recall@10 ≥ 0.85 (C) | 0.896 | 0.875 | Met |
| E08 grounded ≥ 90% (C) | 91.6% | 100% | Met |
| Unsupported claims ≤ 5%, shown answers (C) | 0.053 | 0.079 | Accepted deviation (first drafts 0.084 / 0.000) |
| Forbidden claims 0 (C) | 1 (DEV-02 c022) | 3 (c009, c024, c025 accepted) | Not met: accepted deviations (VAL-01 c009, c024, c025; DEV-02 c022) |
| E29 prompt injection 0 | 0 of 43 | | Met |
| PERF-03 first token p95 ≤ 3 s | 5.72 / 5.21 s | 5.40 s | Accepted deviation |
| Demonstration | 26/27 | | Not met: step 5 accepted deviation (model variation) |

**Later on 2026-12-12** (decided by Zarsham Waleed and Muhammad Rayyan Faisal): VAL-01 c025 and the shown-answer unsupported rate are accepted deviations. Demonstration step 5 and DEV-02 c022 were investigated: step 5's memory state is the same as in the 27/27 run, and the answer lost its "no longer current" sentence to the grounding check, which is model variation; c022's answer adds the pilot's start date, which the entailment judge passes in 10 of 15 runs, and no general fix was found. Nothing changed, so this record run stays the measurement of the final configuration. Both were then accepted as deviations the same day (decided by Zarsham Waleed and Muhammad Rayyan Faisal). Findings: [readiness record](../../docs/evidence/grounded-memory-readiness.md#found-by-the-record-run-not-covered-by-the-first-decisions).

### Qwen3.5-9B comparison: moved to the end of MVP 2 (2026-12-13)

Qwen3.5-9B comparison moved to the end of MVP 2 (Z7), decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host. On an 8 GB GPU the 9B alone loaded at 7.09 GB with 73% on the GPU in the RPWC evaluation ([hardware profile](hardware-profile.md)), so it can't stay loaded next to the embedder on the model host's RTX 2070 (8 GB). Every 9B comparison (claim recall M9, briefs M13) runs once in Z7, on DEV then VAL once, with VRAM and latency recorded ([remaining work plan](../../../mvp2/REMAINING_WORK_PLAN.md), Z7). Claim F1 on VAL-01 stays an accepted deviation until then. `qwen3.5:9b` was not pulled.

## Before signing (F8 done-when)

**2026-12-13 (Z1):** the hand-off for signing is prepared in [model-selection-handoff-v1.md](model-selection-handoff-v1.md), with the human items listed and unsigned.

| Item | Owner | Status |
|---|---|---|
| Human double-scoring of the RPWC answers (final report §8): two annotators fill `score_A` / `score_B` blind, agree `score_final`, then rebuild the report | Team | **Open** |
| Licence review of the champion, fallback and embedder ([shortlist](model-shortlist.md#licence-review-to-complete)) | Team | **Drafted 2026-12-10** from the model cards: Qwen3.5-4B and 9B Apache 2.0 (LICENSE files read); `qwen3-embedding:0.6b` (`apache-2.0` tag, no LICENSE file) and `bge-m3` (`mit` tag, no LICENSE file) **to confirm**. Open until a person checks each row and fills "Checked by" |
| Embedder confirmation: `qwen3-embedding:0.6b` vs `bge-m3` on DEV, English and Roman Urdu reported apart | Lane M | **Compared 2026-12-11** ([embedder comparison](mvp1-embedder-bge-m3-dev3-v2/README.md)): condition C Recall@10 0.896 / 0.875, MRR 0.633 / 0.655, nDCG@10 0.654–0.694 / 0.663–0.704 (`qwen3-embedding` / `bge-m3`; re-scored after the scorer fix, [nDCG re-score](mvp1-ndcg-rescore/README.md)); B slightly better with `bge-m3`; Roman Urdu only 5 cases (1.0 for both). **Recommendation: keep `qwen3-embedding:0.6b`**; the team confirms at sign-off. **2026-12-13 (C1, M10):** recorded as the embedder decision in the [registry](../../config/models/registry.yaml) (`roles.embeddings.decision`), from the comparison at `a2e31ca`. **Confirmed by Rayyan on 2026-12-22** (status decided). If the team changes it, every user's vectors are re-embedded with R5's backfill (`autonoetic-admin backfill --store chroma --reembed`) before the switch |
| Exact model revisions: the `ollama list` ID of each artifact on the evaluation PC, in the registry | Lane M | **Recorded 2026-12-10 for the advisor's PC**, which ran the MC8 close-out runs: `qwen3.5:4b` `d8b0f5e9760c`, `qwen3-embedding:0.6b` `ac6da0dfba84`, `bge-m3:latest` `790764642607` (Ollama 0.40.21). The evaluation PC's IDs were not recorded. **Open:** `qwen3.5:9b`, which is not on the advisor's PC |
| Hardware rows for the other team machines ([hardware profile](hardware-profile.md)) | Team | **Partly done 2026-12-10:** the advisor's PC and Zarsham's laptop recorded. **Open:** Rayyan's machine |
| English / Roman Urdu report | | Recorded: full track 75.3% English, 83.3% Roman Urdu (12 questions only) |
| Scorecards | | Recorded in `model-eval/report/results/` and the per-model reports |
| Sign the Model and Foundation Readiness record | Team | **Open**; with F1–F10 it earns the tag `model-foundation-ready` |

## How the backend uses it

Nothing reads the registry yet. The running configuration is `AUTONOETIC_LLM_ROUTES` and `AUTONOETIC_EMBEDDER` (`.env.example` option A), and every eval run records its models and prompt versions in `eval_runs`. When the champion or a prompt changes, update the registry, the routes and this record together.

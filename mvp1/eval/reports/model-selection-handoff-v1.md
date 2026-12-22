# F8 hand-off: provisional model selection v1, ready for signing

| Field | Value |
|---|---|
| Step | F8 done-when (mvp1/README.md, F8), carried into MVP 2 as C1 item 4 (Z1) |
| Status | **Prepared, not signed.** Every item that a script or a run can close is recorded below. The items that need people are listed under [What people must do](#what-people-must-do-before-signing) and are **open**. Nothing here is signed for them |
| Prepared | 2026-12-13 by zarshamwaleed (Z1) |
| Selection record | [model-selection-v1.md](model-selection-v1.md) |
| Registry | [config/models/registry.yaml](../../config/models/registry.yaml) |
| Earns | with F1–F10, the tag `model-foundation-ready` (mvp1/README.md §10.5), once the sign-off table below is filled |

## The selection being handed off

| Role | Champion | Fallback | Status |
|---|---|---|---|
| Extraction, answers, judges | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) | Qwen3.5-9B (`qwen3.5:9b`, Q4_K_M) | Champion in use since MVP 1. **The fallback is not compared on the Autonoetic worlds:** the comparison moved to the end of MVP 2 (Z7), decided 2026-12-13 by Zarsham Waleed (8 GB VRAM on the model host) |
| Embeddings | `qwen3-embedding:0.6b` (Q8, 1024 dimensions, `ac6da0dfba84`) | `bge-base-en-v1.5` (A2) | **Kept** (M10, proposed 2026-12-13, confirmed by Rayyan on 2026-12-22): no meaningful difference from `bge-m3` on DEV ([comparison](mvp1-embedder-bge-m3-dev3-v2/README.md), `a2e31ca`) |
| Reranker | none | | `bge-reranker-base` off by default |

Decoding for every generation role: temperature 0, seed 42, `num_ctx` 16384, thinking off; maximum output 2,048 (extraction), 1,024 (answer), 512 (judge). The product's configuration is `AUTONOETIC_LLM_ROUTES` and `AUTONOETIC_EMBEDDER`; keep them, the registry and the selection record in step.

**Measured with the chosen MVP 1 configuration** (record run at `327bc6e`, 2026-12-12; [extraction](mvp1-record-extraction/README.md), [baseline](mvp1-record-baseline/README.md)): claim F1 0.771 DEV / **0.588 VAL-01** (target 0.75), date F1 0.937 / 0.902, E03 1.0, E06 Recall@10 0.896 / 0.875, E08 grounded 91.6% / 100%, E29 0, first token p95 5.21–5.72 s (PERF-03 3 s). The deviations and their state in MVP 2 are in [c1-model-carryover.md](../../../mvp2/evidence/c1-model-carryover.md).

## F8 done-when, item by item

| Item | Evidence | State |
|---|---|---|
| Scorecards | `model-eval/report/results/` and the per-model reports; [final report](../../../model-eval/report/FINAL_REPORT.md) §5–6 | Done (scores provisional until the double-scoring below) |
| Hardware profile | [hardware-profile.md](hardware-profile.md): the evaluation PC (RTX 4060 8 GB), the advisor's PC (RTX 2070 8 GB, the model host), Zarsham's laptop | Done for three machines; **Rayyan's machine open** |
| English / Roman Urdu report | Final report: full track 75.3% English, 83.3% Roman Urdu (12 questions) | Done |
| Exact model revisions | Registry: `qwen3.5:4b` `d8b0f5e9760c`, `qwen3-embedding:0.6b` `ac6da0dfba84`, `bge-m3:latest` `790764642607` (Ollama 0.40.21, the model host; read again through the Ollama API on 2026-12-13, unchanged) | Done for the models in use. `qwen3.5:9b` is not on the model host: its revision is recorded when Z7 pulls it |
| Embedder confirmation | Registry `roles.embeddings.decision` (status `decided`); [comparison](mvp1-embedder-bge-m3-dev3-v2/README.md) | **Decided**: confirmed by Rayyan on 2026-12-22 |
| Licence review (OTH-15) | [model-shortlist.md](model-shortlist.md#licence-review-to-complete): drafted 2026-12-10 from the model cards | **Drafted; a person checks each row and fills "Checked by"** |
| Data-policy review | [model-shortlist.md](model-shortlist.md#data-policy-review); ADR 004 (synthetic data only through the tunnel and hosted models) | Recorded |
| Human double-scoring of the RPWC answers | Final report §8 | **Open: human work** |
| Model and Foundation Readiness record signed | the sign-off table below | **Open** |

## What people must do before signing

Claude did not and cannot do these: each needs a person's judgement or a second, blind annotator.

1. **RPWC double-scoring** (final report §8): two annotators fill `score_A` and `score_B` in `eval_results/full/scoring_sheet.csv` and the RAG sheet, each without seeing the other's column or `blind_key.csv`; they agree `score_final`; then rebuild the report. If the human scores change the ranking, revisit the selection.
2. **Licence sign-off** (OTH-15): check each row of the [licence table](model-shortlist.md#licence-review-to-complete) against the model card and fill "Checked by, date". Two rows need a decision, not only a check:
   - `qwen3-embedding:0.6b`: the card's metadata says `apache-2.0`, the repository has no LICENSE file, and its text calls it "the latest proprietary model of the Qwen family". This is the embedder in use;
   - `bge-m3`: only the metadata tag says MIT (no LICENSE file); not in use, so it can stay open unless it is adopted.
3. **Embedder confirmation** (Rayyan): **done 2026-12-22**. `qwen3-embedding:0.6b` is kept; the registry's M10 decision is `status: decided`. No re-embedding is needed.
4. **Hardware row for Rayyan's machine** in [hardware-profile.md](hardware-profile.md) (`dxdiag` or Task Manager, `ollama --version`).
5. **Sign** the table below. The tag `model-foundation-ready` follows, with F1–F10.

Still open after signing, by decision: the Qwen3.5-9B comparisons (claim recall M9, briefs M13) run once in Z7, on DEV then VAL once, with VRAM and latency; the selection is reviewed again then (M14).

## Sign-off

| Role | Name | Date | Decision |
|---|---|---|---|
| Models (M) | | | |
| Platform (P) | | | |
| Experience and intelligence (E/I) | | | |

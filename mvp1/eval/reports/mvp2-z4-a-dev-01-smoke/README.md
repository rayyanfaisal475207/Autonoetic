# Z4 (a) on DEV-01, first attempt: stopped (adapter bug)

2026-12-15 11:34–11:52 UTC. The first real-model run of `autonoetic_eval.mvp2.real_model` (parts `e11` and `commitments`) on DEV-01. It was **stopped by hand at step 15 of 128**, before any score was produced, because of a bug in the evaluation code, not in the product or the model.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts e11,commitments --out-dir eval/reports/mvp2-z4-a-dev-01-smoke

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` from `main` at `41ba777`, with the uncommitted runner (committed afterwards with the first Z4 report) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`) on the model host; `qwen3-embedding:0.6b` |
| Settings | `z4.env`: `.env`'s routes plus `brief` and `brief_judge`; email section 1, commitments 1, relations off, brief prompt 2 (D-20) |

## Why it was stopped

The first E11 observation (`dev-01-x007`, the FYP co-supervisor, at step 13) found no stored fact for the gold fact, although the product had stored `supervised_by` → Dr. Nadia Rauf from `meeting-notes-2`. Checked by hand on the run's database, that version's evidence places on the gold fact. The runner's reader had copied the replay's document map (world `doc_id` → stored item) when it was created, before any upload, so no uploaded document could be placed in the world. The reader now reads the live map. Nothing was scored. The extraction calls made (steps 1–15) stay in the run's cache and are reused by the next run.

No score from this run is reported.

# Failed attempt: relations v2 on VAL-01 (stopped by a bug in the runner, no result)

2026-12-14 22:28 PKT (17:28:17–17:28:47 UTC). The single VAL-01 run of `relations/v2`: the relation call on the saved main answers of [the Z2 VAL-01 run](../mvp2-z2-val-01/README.md), so that only the relation prompt differs from v1's.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/mvp2-z2-val-01/mvp2-extraction.json --call-relations eval/reports/mvp2-z2-relations-v2-val-01/mvp2-extraction-relations.json --relations-version 2 --out eval/reports/mvp2-z2-relations-v2-val-01/relations.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at the commit in [run.head](run.head), plus relations v2 uncommitted ([run.diffstat](run.diffstat)) |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel; a 10-call stability check passed before the run |

## What happened

**No result.** The relation call ran on the first 8 of 101 sources, then the runner stopped with a `ValidationError`. It read the saved main answers with MVP 1's draft schema, but the VAL-01 run had commitments v2 on, and its commitments carry a `status`. Nothing was written, and no VAL-01 relation score was produced or read ([run.log](run.log)).

**Fix, before the run was repeated:** `call_relations` reads the drafts with the schema of the report's own options (`draft_class`), as the replay already did. A test covers it: `test_the_relation_call_reads_commitments_v2_drafts`. The DEV run was unaffected, because its saved drafts come from a run with commitments v1. The repeat is [mvp2-z2-relations-v2-val-01](../mvp2-z2-relations-v2-val-01/README.md).

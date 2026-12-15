# Z2 on VAL-01, once (M11)

2026-12-14 18:18–18:34 PKT (13:18–13:34 UTC). The single VAL-01 run of Z2: the email section, `relations/v1` and commitments v2 all on, on VAL-01's documents and email, through the engine as the worker runs them. Everything was chosen on DEV first ([email section](../mvp2-z2-email-section-dev/README.md), [relations v1](../mvp2-z2-relations-v1-dev-rev2/README.md), [commitments v2](../mvp2-z2-commitments-v2-dev-saved/README.md)). Only the scores were read and nothing was changed afterwards. The [first attempt](../mvp2-z2-val-01-attempt1/README.md) was stopped by a host outage before it produced any score.

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 AUTONOETIC_EXTRACTION_RELATIONS=1 AUTONOETIC_EXTRACTION_COMMITMENTS=2 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/val-01 --sources emails,documents --out eval/reports/mvp2-z2-val-01/mvp2-extraction.json
    uv run --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/mvp2-z2-val-01/mvp2-extraction.json --out eval/reports/mvp2-z2-val-01/relations.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `ea98ece`, no uncommitted code ([run.diffstat](run.diffstat) is empty) |
| Dataset | VAL-01 rebuilt with `main`'s generator: 31 document versions (DS2 gold), 70 messages (DS5 email gold), DS5b relation gold (18 relations, 28 commitments with an owner) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | prompt v2, all seven steps, value pass off, injection scan `all`; email section v1, relations v1, commitments v2 (owner threshold 0.6) |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. Two 15-call stability checks passed (30/30) before the run |
| Run | 101 of 101 sources succeeded, 0 provider retries, E03 1.0; 940 s (documents 418 s, p50 11.5 s; email 519 s, p50 8.5 s) |

## Result

E02 on VAL-01, beside DEV's pooled figures for the same settings:

| | Claim F1 (P, R) | Date F1 | Commitment F1 (P, R) | Entity F1 |
|---|---|---|---|---|
| **VAL-01 email** | 0.417 (0.357, 0.500) | 0.833 | **0.913** (0.875, 0.955) | 0.054 |
| DEV email (section on, commitments v2) | 0.259 | 0.855 | 0.875 (0.792, 0.977) | 0.043 |
| **VAL-01 documents** | 0.588 (0.745, 0.486) | 0.902 | 0.636 (0.467, 1.000) | 0.662 |
| DEV documents (main answers as MVP 1, commitments v2) | 0.771 | 0.936 | 0.480 (0.414, 0.571) | — |

Relations and commitment owners against DS5b's relation gold ([relations.json](relations.json)):

| | P | R | F1 | Wrong owner |
|---|---|---|---|---|
| MVP 1's relation claims (this run) | 0.250 | 0.167 | 0.200 | 4 |
| **`relations/v1`** | 0.222 | 0.111 | **0.148** | 3 |
| DEV, `relations/v1` (for reference) | 0.533 | 0.471 | 0.500 | 9 |

| Commitment owners | Text names the owner: correct / wrong / uncertain | Text names nobody: kept uncertain / owner given silently |
|---|---|---|
| Documents | 2 / 1 / 3 | — (1 ambiguous, named) |
| Email | 17 / 1 / 0 | 2 / 0 |
| VAL-01 total | 19 / 2 / 3 (named-owner accuracy 0.79) | 2 / 0 |

*Note 2026-12-15: the owner threshold here is commitments v2's own 0.6. At the joint merge R7's design was adopted (an `uncertain` flag beside the status, `OWNER_CONFIDENCE_MIN` 0.7), so these owner figures were measured at 0.6, before 0.7 was adopted. Not re-run; commitment F1 at 0.7 is measured in Z4.*

## What it shows

- **The email section holds on VAL-01.** Email commitment F1 is 0.913 and date F1 0.833, both at DEV's level. Claim F1 0.417 rests on only 10 gold claims, so it moves in large steps. Entity F1 stays near zero, as on DEV: the email gold holds 17 entities and 90 proposed ones match none of them.
- **Commitments v2 on documents behaves as on DEV:** every gold commitment is found (recall 1.0), but half of what is listed is not a gold commitment (precision 0.467). No owner was given silently, on email or documents.
- **`relations/v1` does not generalise.** F1 is 0.148 against MVP 1's 0.200 from the same run. DEV's gain (0.375 → 0.500) is not repeated. All 18 gold relations come from documents, and the misses group as follows:
  - `works_on`: 0 of 9 found, as on DEV-02 (0 of 6). "Teaching assistants: Usama Qadir and Farah Baig" became `member_of` with the course as subject (the direction reversed), and the paper outline's author list gave no relation.
  - `supervised_by`: 2 of 9. Several readings are wrong in kind, for example "Split the scripts with Farah Baig" as supervision and "hosted by Noor Fatima" as the talk's supervisor. "The annotation study led by Usama Qadir" is not mapped to the thesis.
  - Email gave no relation proposals: all 38 relation calls on email answered with an empty list. On documents, 12 of 28 gave relations, and 20 passed the verifier.
- **Fresh-run caveat.** This run makes the commitment call inside the engine between main calls. On DEV that changed the main answers (documents claim F1 varied by about 0.05; [mvp2-z2-commitments-v2-call-dev-rev2](../mvp2-z2-commitments-v2-call-dev-rev2/README.md)). So VAL-01's document claim F1 is not a clean measurement of the main prompt. MVP 1's VAL-01 figures ([v2 0.487, v4 0.636](../mvp1-extraction-qwen-v4-val/README.md)) were taken on an earlier build of the world without the new settings, so they are not compared here.

## Decisions this leaves to the team (MVP2 7)

- **Email section:** keep it on for email. It holds on DEV and VAL.
- **`relations/v1`:** it is not better than MVP 1's claims on VAL-01, so it stays off by default. Relations are not persisted by Z2. *(Corrected 2026-12-14: R4 needs no migration. Relations are stored as claims with a relation predicate through R4's `apply_relation` (status current/possible/former), which R4 connects to the relations prompt when it switches from scripted models.)*
- **Commitments v2:** about even on email and worse on documents, on DEV and VAL. It stays off by default. Turning it on only for email is the open option.

Nothing was tuned on VAL-01.

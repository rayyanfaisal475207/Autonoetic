# Z2 round 2: relations v2 on VAL-01, once (M11)

2026-12-14 22:32–22:34 PKT (17:32–17:34 UTC). The single VAL-01 run of `relations/v2`, chosen on DEV ([mvp2-z2-relations-v2-dev](../mvp2-z2-relations-v2-dev/README.md)). The relation call runs on the saved main answers of the [Z2 VAL-01 run](../mvp2-z2-val-01/README.md), whose own relation call was v1's, so v1 and v2 are compared on the same main answers. Only the scores were read, and nothing was changed afterwards. The [first attempt](../mvp2-z2-relations-v2-val-01-attempt1/README.md) stopped on a runner bug before producing any score.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/mvp2-z2-val-01/mvp2-extraction.json --call-relations eval/reports/mvp2-z2-relations-v2-val-01/mvp2-extraction-relations.json --relations-version 2 --out eval/reports/mvp2-z2-relations-v2-val-01/relations.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `964ab7d` plus relations v2 and the runner fix, uncommitted then ([run.diffstat](run.diffstat)); committed in `feat(extraction): add relation extraction prompt v2` with no change |
| Dataset | VAL-01, DS5b relation gold (18 relations, all stated in documents) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off) |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. A 10-call stability check passed before the run |
| Run | 101 sources, every relation call answered; 2 min |

## Result (same saved main answers)

| | P | R | F1 | Wrong owner | `supervised_by` | `works_on` |
|---|---|---|---|---|---|---|
| MVP 1's relation claims | 0.250 | 0.167 | 0.200 | 4 | 3/9 | 0/9 |
| `relations/v1` ([Z2 VAL-01 run](../mvp2-z2-val-01/README.md)) | 0.222 | 0.111 | 0.148 | 3 | 2/9 | 0/9 |
| **`relations/v2`** | **0.444** | **0.222** | **0.296** | 5 | 1/9 | **3/9** |
| DEV, `relations/v2` (for reference) | 0.786 | 0.647 | 0.710 | 5 | 10/21 | 9/10 |

Errors for v2:
- **Missed `supervised_by`:** 5 wrong owners, 3 not proposed.
- **Missed `works_on`:** 6 not proposed.
- **False positives:** 5, all `supervised_by`.

The recall any version can reach on VAL-01 is 15 of 18, because three gold pairs repeat with another role (see the DEV README).

## What it shows

- **v2 doubles v1 on VAL-01** (0.148 → 0.296) and beats MVP 1's claims (0.200). `works_on` goes from 0 to 3 of 9: the course's teaching assistants are now `works_on`, not `member_of`.
- **It does not reach DEV's level.** The gap is wide (0.710 on DEV), so v2's DEV gain is partly specific to DEV's documents. The 14 misses are of these kinds:
  - **The repeated-pair limit (3):** cs201 supervised_by Dr. Tariq Mehmood, Farah Baig works_on cs201, and Usama Qadir works_on the thesis were each proposed and matched once, but each appears twice in the gold with another role.
  - **Not proposed (4):** the paper outline's four authors.
  - **Wrong owners in `supervised_by` (5):**
    - an approval reference ("ERC-2026-041") as the subject, twice;
    - a date as the subject ("Thursday 30 April 2026");
    - the guest talk as the subject, where the gold has the lab;
    - in the thesis plan, the student as the subject of the supervisor (Usama Qadir supervised_by Dr. Rubina Shah where the gold has the thesis). v1 got that one right.
  - **Not proposed (2):** the thesis committee's two other members.
- **For the team:** the decision of 2026-12-14 (D-20) keeps relations off. *(Corrected 2026-12-14: R4 needs no migration. Relations are stored as claims with a relation predicate through R4's `apply_relation` (status current/possible/former), which R4 connects to the relations prompt when it switches from scripted models.)* v2 is the better prompt on both DEV and VAL-01, so if relations are turned on, use v2 (`AUTONOETIC_EXTRACTION_RELATIONS=2`). Its VAL-01 F1 (0.296) is still low.

Nothing was tuned on VAL-01.

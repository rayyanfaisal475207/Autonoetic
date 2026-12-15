# Z2 round 2: relations v2 on DEV (M11)

2026-12-14 22:18–22:24 PKT (17:18–17:24 UTC). `relations/v2` (prompt `memory-relations` v2, `AUTONOETIC_EXTRACTION_RELATIONS=2`): the relation call on the [baseline](../mvp2-z2-email-baseline-dev/README.md)'s saved main answers for DEV-01 and DEV-02 (documents and email). These are the same drafts v1 was measured on in [mvp2-z2-relations-v1-dev-rev2](../mvp2-z2-relations-v1-dev-rev2/README.md), so only the relation prompt and its verification differ. Tuned on DEV only.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/mvp2-z2-email-baseline-dev/mvp2-extraction.json --call-relations eval/reports/mvp2-z2-relations-v2-dev/mvp2-extraction-relations.json --relations-version 2 --out eval/reports/mvp2-z2-relations-v2-dev/relations.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `964ab7d` plus relations v2, uncommitted then ([run.diffstat](run.diffstat)); committed in `feat(extraction): add relation extraction prompt v2` with the tests added after this run, and no code change |
| Dataset | DEV-01 and DEV-02, DS5b relation gold (34 relations stated in a document or an email) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. A 10-call stability check passed before the run |
| Run | 184 relation calls (one per batch with entities), all answered; 6 min |

## Diagnosis first: gold, scorer and the written rule agree for `works_on`

v1 found no `works_on` on DEV-02 (0/6) or VAL-01 (0/9). Before the prompt was touched, three things were checked on DEV against each other: the relation gold (DS5b), the scorer (`mvp2_relations.score_relations`) and the written DS2 rule (rule 2 in [ds2-coverage.md](../../../docs/evidence/ds2-coverage.md)). MVP 1 had a scorer mismatch of this kind for `works_on`, fixed in `16ea434`.

- **The written rule.** "For `works_on`/`member_of` the subject is the person and the value is the project." Rule 2 lists the role words that "map to `works_on` or `member_of`". The DS2 coverage notes record which one: "A TA, a contact or an account manager went to `works_on`". Group members go to `member_of`.
- **The gold** follows it. Every `works_on` row has the person as subject and the course, project or client account as object, with the role in the qualifier. A part someone builds is the object as text ("zara works_on the web client").
- **The scorer** matches subject, predicate and object, as the gold rows are keyed. E05 (`scorers/graph.py`) is stricter still: it also matches the qualifier.
- **So the scorer was not wrong**, and neither was the gold. The zeros came from the model's answers. On DEV-02 v1 called "IT contact: James Carter" and "Assigned to James Carter" `supervised_by`. It made Sam a `member_of` with the project as subject for "Owner: Tom Fletcher with Sam O'Brien", and it listed nothing for "account manager". On VAL-01 it called teaching assistants `member_of` the course.

**One limit found, not changed:** the scorer counts a proposal once per (subject, predicate, object), but the gold holds some pairs more than once, with different roles. For example, Grace Liu is Brightline's sponsor, product owner and UAT lead. A repeated pair can match only one of its rows, so the recall any version can reach is 31 of 34 on DEV and 15 of 18 on VAL-01. It is the same for every version. Changing it would change the metric's definition, so it is recorded here, not fixed.

## What v2 changes

- **Prompt:** the predicate is decided by the role the text gives the person, with DS2 rule 2's role words for each predicate. The rules:
  - a teaching assistant, an author or a contact is `works_on`, not `member_of`;
  - a list of names gives each person a relationship;
  - one line can hold two roles ("Owner: Tom Lee with Sam Park");
  - the subject of `supervised_by` is the course, project or society, never one of its events or parts (as in v1).
- **Deterministic step in the verifier (v2 only):** one side must be a person named in the quote. With a thing on the other side, the last role word before the person's name in the same clause decides the predicate (the model's predicate when there is none). The person is the object of `supervised_by` and the subject otherwise. Between two people only "X supervised_by Y" stands ("Ali's supervisor is Dr. Noor"). New rejection codes: `no_person`, `object_is_person`.
- **v1 is unchanged** and still selectable: `AUTONOETIC_EXTRACTION_RELATIONS=1`, and re-scoring the v1 run reproduces it exactly (F1 0.500, 9 wrong owners).
- **Error breakdown by predicate** (new in the report, a diagnostic: P, R and F1 are unchanged). Each missed gold relation is classed as:
  - proposed with another predicate;
  - proposed the other way round;
  - proposed for another subject (a wrong owner);
  - not proposed.

  False positives are counted by the predicate proposed.

## Result (DEV pooled, same saved main answers)

| | P | R | F1 | Wrong owner | `supervised_by` | `works_on` | `member_of` |
|---|---|---|---|---|---|---|---|
| MVP 1's relation claims | 0.326 | 0.441 | 0.375 | 12 | 10/21 | 5/10 | 0/3 |
| `relations/v1` | 0.533 | 0.471 | 0.500 | 9 | 10/21 | 3/10 | 3/3 |
| v1's answers + v2's deterministic step (no model call) | 0.633 | 0.559 | 0.594 | 9 | 9/21 | 7/10 | 3/3 |
| **`relations/v2`** | **0.786** | **0.647** | **0.710** | **5** | 10/21 | **9/10** | 3/3 |

Per world, v1 → v2: DEV-01 0.571 → 0.788; DEV-02 0.414 → 0.621.

Errors (missed gold relations by cause; false positives by predicate):

| | `supervised_by` missed | `works_on` missed | False positives |
|---|---|---|---|
| `relations/v1` | 7 wrong owner, 4 not proposed | 5 not proposed, 2 reversed | `supervised_by` 12, `works_on` 1, `member_of` 1 |
| **`relations/v2`** | 4 wrong owner, 7 not proposed | 1 not proposed | `supervised_by` 5, `works_on` 1 |

The step alone (v1's answers, no new model call) accounts for about half of the gain: `works_on` 3 → 7. It also turned one lucky v1 match into a miss: v1 had called "IT contact: James Carter" `supervised_by`, and that pair matched a gold row stated elsewhere ("UAT lead"). What is left in `supervised_by`:
- **The model's limits:** an event as the subject ("Team Offsite", "Society Hackathon"), the chunk label given as the object, and a quote with an added full stop (rejected as `quote_not_found`).
- **The scorer's repeated-pair limit** above.

Commitment owners are unchanged: the main answers are the saved ones.

Next: VAL-01 once, [mvp2-z2-relations-v2-val-01](../mvp2-z2-relations-v2-val-01/README.md).

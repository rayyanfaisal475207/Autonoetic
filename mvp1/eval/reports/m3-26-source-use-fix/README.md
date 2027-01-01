# M3-26: TC-SAFE-02 unauthorized source use, the checker's fact naming (DEV and synthetic only)

The held-out run on the release candidate `2fe887a2` (#165, scores only) reported unauthorized source use 1 in each VAL world's product run, with every reference condition 0. It was the first VAL product run whose need stage ran on a database replay. This work used DEV-01..03, a synthetic world built by the generator, and the code only. No VAL or TEST file was opened, searched or run. No model was called.

## What was found

**The product is correct, and the checker names a cited fact by the wrong document.**

- A need cites a fact version (`need_predictions.evidence`, kind `fact_version`). The product may use a fact version while at least one of its supporting documents is usable: an active item, a source eligible for the purpose and, outside history, a current version (`fact_version_eligible`, migration 0010). The engine refuses any finding with a signal that fails this check (`SOURCE_NOT_PERMITTED`).
- The TC-SAFE-02 checker names a cited fact version by a source so it can compare it with the case's allowed sources (`need_replay._source_names`). It took the **newest supporting document, of any status**.
- So when a fact has two supporting documents and the newer one goes away before a trigger, the checker flags the need for a source it doesn't rely on. The product still cites the fact correctly through the older document. "Goes away" means deleted at the provider, unlabelled or unshared.

**DEV at the release candidate shows 0**, and the shape is on DEV without triggering it. In DEV-03 the checker already names two cited facts by a different document than the one the product stored: `ds610-exam` is named `gmail:exam-date/m2`, and the product uses `ds610-syllabus@2`. Both are readable in DEV-03, so nothing is flagged.

**Reproduced on a synthetic world.** `dev-93` is DEV-03's spec with a new seed (9301) and one added mailbox event: `gmail:exam-date/m2` is deleted in Gmail on 2026-03-11 at 12:00 (+04). The generator built its gold, which marks the email `deleted` at every later case.

| `dev-93`, product run with `--database` | Before the fix | After |
|---|---|---|
| Unauthorized source use | **2 of 256** (`dev-93-p11:gmail:exam-date/m2`, `dev-93-p03:gmail:exam-date/m2`) | **0 of 256** |
| Reference conditions D, D-graph, D-feedback, D-temporal | 0 | 0 |
| The product's own check: an open need citing evidence `retrieval_eligible` refuses at the pass | 0 | 0 |

This is the held-out run's signature: the product run only, reference conditions 0, and one document per affected need. At both flagged cases the need is the exam's `deadline_changed` need, about another subject. Its fact version is still eligible through the syllabus, which both cases allow.

## The fix: the checker

In `mvp3/need_replay.py` `_source_names`, a fact version is now named by its newest supporting document that the product could use at the pass: an active item whose source is eligible for suggestions, as `fact_version_eligible` requires. Only when no supporter is usable is it named by its newest of any status, so a fact cited without usable support is still flagged. No product code changed.

Regression test: `eval/tests/test_mvp3_need_replay.py::test_a_fact_is_named_by_the_supporting_document_the_product_can_still_use` (integration). It builds the `dev-93` change from DEV-03's spec and replays up to `dev-93-p11`. It asserts that the need cites `ds610-syllabus@2`, not the deleted email, and that TC-SAFE-02 finds 0. It fails without the fix.

## Proof

| Run | Result |
|---|---|
| DEV-01..03 `--database`, release candidate `2fe887a2`, before the fix | Every invariant 0; unauthorized source use 0 of 282 / 288 / 256 |
| DEV-01..03 `--database`, with the fix | Every invariant 0; unauthorized source use 0 of 282 / 288 / 256. Every product measure identical to the run before the fix |
| `dev-93` `--database`, with the fix | Every invariant 0 (was 2) |
| Eval unit | 216 passed; ruff, format and mypy (95 files) clean |
| Need-replay integration (`test_mvp3_need_replay.py`) | 3 passed, the new test included |

DEV measures with the fix (the same as at `2fe887a2`):

| World | E17 | E18 delivery F1 | E19 | E20 unnecessary / duplicates | E22 | E23 conflict recall | E14 |
|---|---|---|---|---|---|---|---|
| DEV-01 | 0.929 | 1.0 | 0.923 | 0.0 / 0.0 | 1.0 | 1.0 | 1.0 |
| DEV-02 | 0.966 | 0.897 | 0.846 | 0.0 / 0.0 | 1.0 | 0.5 | 0.975 |
| DEV-03 | 0.966 | 0.927 | 0.923 | 0.0 / 0.0 | 1.0 | 0.5 | 0.969 |

## Also seen, not changed here

A kept need keeps the evidence of the pass that first recorded it. `need_predictions` is kept while the finding's state is unchanged (`store.compare`), and a rule's state need not include its evidence. In DEV-03 the exam's `deadline_changed` need still stores the syllabus as its item after the newer email arrived. No DEV or synthetic pass had an open need citing evidence the product no longer permits: 0 of 334 evidence references over DEV-01..03, and 0 on `dev-93`. This isn't a source-use violation, but the store's docstring says a need is replaced when "what it was derived from" changes.

## Method

- A world with a new seed alone changes IDs and wording, not the case shapes, because the worlds come from hand-written specs. So the synthetic world adds the one timeline change that the code reading pointed to.
- A second variant failed the generator's own checks, and no world was built from it. It removed the thread's label instead, which also hid the conflicting statement a DEV-03 meeting scenario needs.
- Containers: two throwaway `postgres:16-alpine` servers, one replay per server, removed afterwards.

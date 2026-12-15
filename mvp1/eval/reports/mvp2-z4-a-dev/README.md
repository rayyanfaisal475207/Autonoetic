# Z4 (a) on DEV: commitment F1 and E11 with real extraction

2026-12-15 11:50–12:50 UTC. The first Z4 real-model run: DEV-01, DEV-02 and DEV-03 replayed through the product with the real extraction model, then **commitment F1 (owner, action, due)** (MVP2 7) at R7's owner policy (`OWNER_CONFIDENCE_MIN` 0.7) and **E11 with real extraction** (MVP2 2) read from what the product stored. The [first attempt](../mvp2-z4-a-dev-01-smoke/README.md) was stopped by an adapter bug before any score.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts e11,commitments --out-dir eval/reports/mvp2-z4-a-dev

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` from `main` at `41ba777`, plus the uncommitted Z4 runner, committed with this report (`autonoetic_eval/mvp2/real_model.py`, `places.py`, `model_cache.py`, `scorers/commitments.py`) |
| Product | everything as on `main`: the API, workers, Gmail and Drive connectors against the mock Google provider, R4's world state, R7's commitments |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048); embeddings `qwen3-embedding:0.6b` |
| Settings | the decided MVP 2 settings (D-20): extraction prompt v2, email section 1, commitments 1 (MVP 1's rule; owner policy R7's 0.7), relations off |
| Hardware | the model host (RTX 2070 8 GB, Ollama 0.40.21) through the evaluation tunnel; health check passed before the run, both models loaded |
| Run | 128 + 113 + 144 steps, no step rejected; 702 extraction calls, 3 failed at the provider (2 extraction runs with one failed batch); no transport retry needed; 1197 + 1161 + 1262 s |

## How it is measured

Each world is replayed as a user and the web app drive it (R10's replay): documents and the calendar through the API, Gmail (selected labels) and Drive (picked files) through the product's connectors, in time order on a simulated clock, the workers draining after each step. The extraction model, the embeddings and everything after them are the product's. A world `correct` step is the user correcting the stored fact that stands for the world fact.

The product's IDs are placed in the world by where its evidence lies ([places.py](../../autonoetic_eval/mvp2/places.py)): a stored excerpt is found in the world text of its item, and a world fact is its fact when the fact's span lies inside it (a commitment: IoU ≥ 0.5). A stored value counts as a gold value only when it states it (same source, the same date or the same words); otherwise its own text is scored, which matches no gold value. The scorers are unchanged.

- **Commitment F1 (owner, action, due)** ([scorers/commitments.py](../../autonoetic_eval/scorers/commitments.py), new): E21's commitment key on DS5b's commitment rows the app can read. Owner is a world person or *uncertain* (R7's `uncertain` flag, set below 0.7 or with no owner); the gold expects *uncertain* where the text names nobody or a name two people share. The action is the world commitment the stored one's evidence states. Due is the date.
- **E11** (`scorers/conflicts.py`, unchanged): at each gold conflict's moment, the stored fact that stands for the gold fact; detected when it has a conflict group; its current value, the latest decided group's reason and every live value. Every other stored fact with a conflict group is a false detection.

## Result: commitment F1 (target ≥ 0.7, provisional): **not met, 0.575**

| World | Gold | Stored | **F1** (P, R) | Action F1 | Due accuracy | Named owner: correct / wrong / uncertain | Named-owner accuracy | Nobody named: kept uncertain / **owner given** |
|---|---|---|---|---|---|---|---|---|
| DEV-01 | 34 | 30 | 0.531 (0.567, 0.500) | 0.813 | 0.962 | 17 / 2 / 3 | 0.773 | 1 / 2 |
| DEV-02 | 29 | 41 | 0.372 (0.317, 0.448) | 0.771 | 0.778 | 19 / 3 / 2 | 0.792 | 0 / 3 |
| DEV-03 | 45 | 47 | 0.761 (0.745, 0.778) | 0.848 | 1.000 | 33 / 1 / 2 | 0.917 | 2 / 0 |
| **Pooled** | 108 | 118 | **0.575** (0.551, 0.602) | 0.814 | 0.924 | 69 / 6 / 7 | 0.842 | 3 / **5** |

Of the 118 stored commitments, 65 match a gold row on owner, action and due. The rest:

- **26 stand for no gold commitment.** Some are no commitment at all ("keep to the syllabus"), some are stated intentions the gold does not count ("meet an hour early"), and one is a commitment the model placed on a span the gold's quote doesn't cover.
- **20 have the wrong owner.** Most are named owners where the gold has another person; 7 are left uncertain where the text names the owner (R7's flag: owner confidence below 0.7).
- **7 have the wrong due date.**
- **5 owners given where the text names nobody** (REQ-4.12-08 says never silently). All five have the same shape: "Someone should book Seminar Room B…", "We'll update the README…", "The team will demo the billing flow…". Commitments v1 (MVP 1's rule, the decided default) names an owner for them with owner confidence 0.75–0.9, above R7's 0.7, so R7's policy cannot catch them. Commitments v2, off by default (D-20), had no silent assignment on DEV or VAL-01 in Z2 (at its own 0.6). The commitment screen still asks the user to confirm every owner before any reminder (R7: 0 reminders before confirmation), so no reminder goes out for them.

## Result: E11 with real extraction (targets: selection ≥ 0.9, detection recall ≥ 0.8, provisional): **not met, 0.158**

| World | Conflicts | **Selection** | Detection recall | Detection precision | Reason accuracy | Without calendar conflicts | "Newest wins" |
|---|---|---|---|---|---|---|---|
| DEV-01 | 12 | 0.250 | 0.250 | 0.429 | 0.167 | 0.273 | 0.583 |
| DEV-02 | 14 | 0.071 | 0.071 | 0.143 | 0.071 | 0.077 | 0.571 |
| DEV-03 | 12 | 0.167 | 0.167 | 0.250 | 0.167 | 0.167 | 0.667 |
| **Pooled** | 38 | **0.158** | 0.158 | 0.273 | 0.132 | 0.167 | 0.605 |

With oracle extraction the same product scores 1.0 on every one of these ([MVP2 2 evidence](../../../../mvp2/evidence/mvp2-2-conflicts.md)). So the conflict hierarchy works, and extraction doesn't give it the two sides of a conflict. The [re-run](../mvp2-z4-a-dev-rerun/README.md) recorded where each gold value went, for the 26 conflicts of DEV-01 and DEV-02:

| What extraction left the hierarchy | Conflicts |
|---|---|
| **Only one of the gold values stated anywhere** in the product: the other source's value was not extracted, or not as this fact's value | 14 |
| **Every gold value stated, each in a different stored fact** (another subject, qualifier or predicate), so no conflict group can form | 11 |
| One value missing and the rest in separate stored facts | 1 |

For example, `dev-02-x005` (Brightline's UAT lead, Grace Liu in minutes 2, James Carter in minutes 3) was stored as "Brightline portal rebuild supervised_by Grace Liu" with no qualifier, plus a nonsensical "Grace Liu supervised_by Grace Liu"; James Carter was never stored as UAT lead. `dev-01-x007` (the FYP co-supervisor) was stored as "scheduling algorithm supervised_by Dr. Nadia Rauf", and Dr. Kamran Aslam was not stored at all. Of the 6 detected conflicts, 5 were found only because the user corrected the fact (`user_correction`); one was a real disagreement between sources (reason `recency`). The product also opened 16 conflict groups on facts the gold has no conflict for (detection precision 0.273): 9 on world facts with no gold conflict, mostly relations (`supervised_by` 4, `works_on` 2), where several people under one key (a supervisor and a co-supervisor, say) count as disagreeing values; 7 on stored facts that place on no world fact (`due_date` 5).

## Likely cause and who it goes to

Both misses come from extraction, not from the world-state code (oracle extraction scores 1.0):

1. **Fact identity.** A conflict needs both sources' values on one stored fact (subject, predicate, qualifier). The model names the subject and qualifier differently from source to source ("scheduling algorithm" vs the FYP, no qualifier vs "UAT lead"), and the claim key is taken as given. Grouping claims by meaning is a world-state and extraction change (R4 with Z2's prompts), not a threshold to tune.
2. **Extraction recall** of the second source's value (14 of 26): the claim was not extracted, or was extracted with another value.
3. **Commitment owners:** commitments v1 is confident about owners the text doesn't name. Commitments v2 is the prompt built for this (Z2); turning it on is a team decision (D-20).

Per the plan (§4, Z4), these go back to the owners of the code modules (R4 and R7, with Z2's prompts) with this evidence before anyone treats them as deviations. No fix was tuned in this run.

## Run-to-run variation

The [re-run](../mvp2-z4-a-dev-rerun/README.md) was meant to replay from the cache, but the cache missed (the replay user's address was random and is in the prompt; fixed afterwards), so it called the model again: DEV-01 E11 0.250 again, DEV-02 0.143 (here 0.071); commitment F1 0.585 and 0.348 (here 0.531 and 0.372). Single-run figures on 12–14 conflicts per world move by one or two conflicts between runs.

Files: [results.json](results.json) (scores, every output, diagnostics, model calls).

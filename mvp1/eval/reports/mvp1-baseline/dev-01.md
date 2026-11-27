# Evaluation — dev-01

- Git SHA: `95c938152558dc43f528918b8f12c4d69370c812`
- Models: extraction: `stub/stub-v1`, answer: `stub/stub-v1`
- Prompts: grounded-answer v1, memory-extraction v1
- Cases: 30 at their timeline steps
- Replay digest: `sha256:321a31047f9b042ba091461cf6ef5dd1da83436c55eccae4b3ca44ab32521b33`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.667 | 0.340 | 0.424 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B_prime | 30 | 0.479 | 0.331 | 0.362 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| C | 30 | 0.792 | 0.531 | 0.592 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 225.479 | 363.723 | 30 | 14034 | 0.000 |
| B | 482.401 | 784.029 | 29 | 35803 | 0.000 |
| B_prime | 406.612 | 671.110 | 27 | 34690 | 0.000 |
| C | 612.753 | 885.040 | 29 | 35061 | 0.000 |

Replay (extraction and embeddings): 34 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

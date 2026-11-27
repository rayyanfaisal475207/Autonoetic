# Evaluation — val-01

- Git SHA: `95c938152558dc43f528918b8f12c4d69370c812`
- Models: extraction: `stub/stub-v1`, answer: `stub/stub-v1`
- Prompts: grounded-answer v1, memory-extraction v1
- Cases: 30 at their timeline steps
- Replay digest: `sha256:91201ba1e0782e0f81c268fd177e96e416a38fd6de781d16e26b1d4c897ffcb7`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.708 | 0.407 | 0.470 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B_prime | 30 | 0.417 | 0.315 | 0.328 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| C | 30 | 0.875 | 0.561 | 0.628 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 203.402 | 274.167 | 30 | 14024 | 0.000 |
| B | 434.330 | 611.075 | 27 | 29192 | 0.000 |
| B_prime | 399.377 | 597.580 | 27 | 29656 | 0.000 |
| C | 550.027 | 689.538 | 28 | 29640 | 0.000 |

Replay (extraction and embeddings): 31 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

# Evaluation — dev-02

- Git SHA: `95c938152558dc43f528918b8f12c4d69370c812`
- Models: extraction: `stub/stub-v1`, answer: `stub/stub-v1`
- Prompts: grounded-answer v1, memory-extraction v1
- Cases: 30 at their timeline steps
- Replay digest: `sha256:35e8c42fe053bb14043d7a75e1af9264c83a86007cc0d84a9adb13d729c6eb6f`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.562 | 0.357 | 0.382 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B_prime | 30 | 0.500 | 0.408 | 0.422 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| C | 30 | 0.792 | 0.605 | 0.640 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 237.046 | 414.905 | 30 | 14051 | 0.000 |
| B | 457.986 | 934.573 | 29 | 32770 | 0.000 |
| B_prime | 381.893 | 1428.736 | 28 | 32055 | 0.000 |
| C | 569.045 | 1306.232 | 29 | 32347 | 0.000 |

Replay (extraction and embeddings): 32 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

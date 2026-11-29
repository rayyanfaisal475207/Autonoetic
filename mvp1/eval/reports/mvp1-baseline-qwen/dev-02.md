# Evaluation — dev-02

- Git SHA: `621c3730b3989fac702b1cfc96664306de12a213`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v1, memory-extraction v1
- Cases: 30 at their timeline steps
- Replay digest: `sha256:af005f6d98d8342821baa201c4ca85c9051174d4c747503bc8832f45b8ca27ad`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.708 | 0.556 | 0.592 | 0.621 | 0.391 | 5 | 13 | 1.000 | 0.000 | 0.556 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.408 | 0.422 | 0.448 | 0.174 | 2 | 7 | 1.000 | 0.000 | 0.700 | 0 | 0 |
| C | 30 | 0.896 | 0.662 | 0.782 | 0.655 | 0.348 | 0 | 14 | 0.806 | 0.194 | 0.750 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1197.166 | 1653.390 | 30 | 17089 | 0.000 |
| B | 20448.687 | 29059.840 | 58 | 54239 | 0.000 |
| B_prime | 1509.012 | 4609.581 | 42 | 37756 | 0.000 |
| C | 21826.632 | 28099.726 | 68 | 60343 | 0.000 |

Replay (extraction and embeddings): 342 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

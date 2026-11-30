# Evaluation — dev-01

- Git SHA: `03ec9497b551ec8518a4742220b68cfb92310992`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:742a3cd61cf076060b2336098bee0d4fc939b26cf212effea9f83f71a3f5da62`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 8 |
| B | 30 | 0.458 | 0.178 | 0.245 | 0.655 | 0.348 | 4 | 15 | 0.926 | 0.074 | 0.500 | 0 | 0 |
| B_prime | 30 | 0.354 | 0.269 | 0.286 | 0.517 | 0.217 | 1 | 9 | 0.875 | 0.125 | 0.636 | 0 | 6 |
| C | 30 | 0.667 | 0.432 | 0.551 | 0.690 | 0.478 | 1 | 18 | 0.935 | 0.065 | 0.710 | 0 | 7 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1150.195 | 1938.042 | 30 | 16154 | 0.000 |
| B | 3943.566 | 9423.434 | 57 | 62727 | 0.000 |
| B_prime | 1824.996 | 6271.482 | 56 | 56604 | 0.000 |
| C | 5529.309 | 8362.779 | 76 | 69349 | 0.000 |

Replay (extraction and embeddings): 65 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

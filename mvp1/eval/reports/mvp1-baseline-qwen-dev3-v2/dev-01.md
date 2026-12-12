# Evaluation — dev-01

- Git SHA: `36699d60d1e873f255b83c8927d8480f5da1dc7a`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:be21d5bf81e2ae40ad3243d2ffef2ebbf732f4003f0fa16be8b5b680a44f5c2d`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.646 | 0.407 | 0.452 | 0.800 | 0.435 | 2 | 20 | 0.800 | 0.200 | 0.708 | 0 | 0 |
| B_prime | 30 | 0.438 | 0.301 | 0.330 | 0.567 | 0.217 | 2 | 11 | 0.809 | 0.191 | 0.600 | 0 | 0 |
| C | 30 | 0.875 | 0.606 | 0.743 | 0.867 | 0.609 | 0 | 22 | 0.925 | 0.075 | 0.732 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 948.053 | 1179.116 | 4.556 | 1035.814 | 164.434 | 30 | 22029 | 0.000 |
| B | 4511.558 | 7729.505 | 775.832 | 7634.497 | 164.434 | 81 | 97070 | 0.000 |
| B_prime | 1482.288 | 5925.408 | 111.028 | 5801.885 | 164.434 | 53 | 65395 | 0.000 |
| C | 4653.959 | 5677.151 | 1025.314 | 5537.031 | 164.434 | 79 | 92289 | 0.000 |

Replay (extraction and embeddings): 67 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

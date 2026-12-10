# Evaluation — val-01

- Git SHA: `36699d60d1e873f255b83c8927d8480f5da1dc7a`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:90e19daa7d4facbe9d9c10e99efe95a2a3d0536d14ee28fde4e9b6822a7038d8`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.544 | 0.573 | 0.900 | 0.565 | 4 | 23 | 0.951 | 0.049 | 0.594 | 0 | 0 |
| B_prime | 30 | 0.417 | 0.315 | 0.328 | 0.667 | 0.304 | 1 | 14 | 1.000 | 0.000 | 0.600 | 0 | 0 |
| C | 30 | 0.875 | 0.661 | 0.859 | 0.900 | 0.609 | 2 | 21 | 0.943 | 0.057 | 0.652 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 750.646 | 888.191 | 3.942 | 798.057 | 158.445 | 30 | 21977 | 0.000 |
| B | 3726.019 | 6203.128 | 692.726 | 6108.197 | 158.445 | 78 | 83662 | 0.000 |
| B_prime | 1955.235 | 3716.337 | 117.537 | 3623.409 | 158.445 | 57 | 64946 | 0.000 |
| C | 3575.678 | 6488.789 | 2287.440 | 6367.815 | 158.445 | 75 | 76665 | 0.000 |

Replay (extraction and embeddings): 666 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

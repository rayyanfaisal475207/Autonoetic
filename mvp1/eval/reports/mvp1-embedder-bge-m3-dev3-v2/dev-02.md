# Evaluation — dev-02

- Git SHA: `46a27fa20ccaec4434ec74e5bcb1c085b5875a50`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:e3b16a0b7ebc384b43d1504ec54b5e98e0afa4162f9a6f4c6efa9619dc450749`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.708 | 0.597 | 0.622 | 0.767 | 0.478 | 1 | 18 | 0.939 | 0.061 | 0.667 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.429 | 0.437 | 0.700 | 0.261 | 2 | 15 | 0.906 | 0.094 | 0.667 | 0 | 0 |
| C | 30 | 0.875 | 0.654 | 0.746 | 0.867 | 0.478 | 1 | 20 | 0.878 | 0.122 | 0.758 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 881.881 | 1107.150 | 3.941 | 935.090 | 179.327 | 30 | 22021 | 0.000 |
| B | 3963.177 | 7378.905 | 669.503 | 7250.385 | 179.327 | 69 | 81572 | 0.000 |
| B_prime | 3476.978 | 6052.183 | 118.425 | 5933.933 | 179.327 | 71 | 79345 | 0.000 |
| C | 4018.710 | 7397.017 | 830.567 | 7261.812 | 179.327 | 79 | 85862 | 0.000 |

Replay (extraction and embeddings): 208 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

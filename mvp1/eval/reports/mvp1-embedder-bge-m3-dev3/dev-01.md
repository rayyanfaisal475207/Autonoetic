# Evaluation — dev-01

- Git SHA: `ddb62fd5e04082c6167803fb38cfc6a185c78003`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:1f2dfcef6eee71a26444843ff5f81c9bc317802a77218f0f3d4c58946f227139`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.708 | 0.500 | 0.531 | 0.767 | 0.391 | 3 | 19 | 0.868 | 0.132 | 0.615 | 0 | 0 |
| B_prime | 30 | 0.438 | 0.301 | 0.330 | 0.567 | 0.217 | 2 | 11 | 0.809 | 0.191 | 0.643 | 0 | 0 |
| C | 30 | 0.812 | 0.649 | 0.757 | 0.800 | 0.609 | 0 | 20 | 0.767 | 0.233 | 0.788 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 962.749 | 1169.209 | 6.661 | 1000.473 | 183.808 | 30 | 22032 | 0.000 |
| B | 4589.865 | 6879.680 | 796.561 | 6744.035 | 183.808 | 74 | 93031 | 0.000 |
| B_prime | 1563.706 | 6455.938 | 124.473 | 6291.130 | 183.808 | 55 | 67570 | 0.000 |
| C | 4749.017 | 7331.859 | 998.109 | 7175.951 | 183.808 | 85 | 100949 | 0.000 |

Replay (extraction and embeddings): 76 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

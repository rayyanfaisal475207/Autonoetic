# Evaluation — dev-02

- Git SHA: `ddb62fd5e04082c6167803fb38cfc6a185c78003`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:569f6fc53e2c1e51aa20c38d6ba6b95c8e1fd19c2c416e9f4fcbf0cf2cfae25e`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.708 | 0.597 | 0.622 | 0.833 | 0.522 | 1 | 20 | 0.919 | 0.081 | 0.621 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.429 | 0.437 | 0.700 | 0.304 | 2 | 15 | 0.939 | 0.061 | 0.632 | 0 | 0 |
| C | 30 | 0.792 | 0.630 | 0.723 | 0.767 | 0.435 | 1 | 17 | 0.780 | 0.220 | 0.700 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 964.699 | 1067.006 | 4.627 | 903.599 | 172.277 | 30 | 22022 | 0.000 |
| B | 4373.323 | 7964.732 | 807.660 | 7812.314 | 172.277 | 75 | 88499 | 0.000 |
| B_prime | 1507.459 | 6669.695 | 121.329 | 6539.297 | 172.277 | 68 | 76848 | 0.000 |
| C | 4447.165 | 7985.615 | 1118.067 | 7853.720 | 172.277 | 75 | 82106 | 0.000 |

Replay (extraction and embeddings): 484 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

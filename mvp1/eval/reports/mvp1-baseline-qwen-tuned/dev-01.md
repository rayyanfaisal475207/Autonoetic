# Evaluation — dev-01

- Git SHA: `03ec9497b551ec8518a4742220b68cfb92310992`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:fe5496cfaaed8c86557c6fc429d695ed20ff353f72fef46e9642555ccca0df7e`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.667 | 0.317 | 0.401 | 0.793 | 0.478 | 4 | 20 | 0.892 | 0.108 | 0.567 | 0 | 0 |
| B_prime | 30 | 0.479 | 0.331 | 0.362 | 0.621 | 0.261 | 1 | 13 | 0.913 | 0.087 | 0.588 | 0 | 0 |
| C | 30 | 0.917 | 0.646 | 0.808 | 0.862 | 0.609 | 1 | 24 | 0.954 | 0.046 | 0.674 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1094.652 | 1342.754 | 30 | 22027 | 0.000 |
| B | 5569.107 | 8826.226 | 77 | 84306 | 0.000 |
| B_prime | 2598.314 | 7109.514 | 60 | 76332 | 0.000 |
| C | 5636.273 | 7989.652 | 81 | 89765 | 0.000 |

Replay (extraction and embeddings): 67 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

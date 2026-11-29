# Evaluation — dev-01

- Git SHA: `621c3730b3989fac702b1cfc96664306de12a213`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v1, memory-extraction v1
- Cases: 30 at their timeline steps
- Replay digest: `sha256:e3378e5f6054a4648cb8e7d38cab22a6e356313011ef171bbb982e4b118eb92b`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.667 | 0.317 | 0.401 | 0.621 | 0.304 | 4 | 17 | 0.967 | 0.033 | 0.500 | 0 | 0 |
| B_prime | 30 | 0.479 | 0.331 | 0.362 | 0.552 | 0.217 | 4 | 10 | 0.809 | 0.191 | 0.600 | 0 | 0 |
| C | 30 | 0.833 | 0.628 | 0.743 | 0.690 | 0.435 | 2 | 16 | 1.000 | 0.000 | 0.562 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1206.547 | 1830.140 | 30 | 17131 | 0.000 |
| B | 19274.142 | 27017.982 | 65 | 56552 | 0.000 |
| B_prime | 1853.846 | 10897.921 | 51 | 53191 | 0.000 |
| C | 19977.249 | 26108.851 | 61 | 58055 | 0.000 |

Replay (extraction and embeddings): 94 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

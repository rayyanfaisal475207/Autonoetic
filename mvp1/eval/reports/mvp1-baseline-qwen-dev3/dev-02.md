# Evaluation — dev-02

- Git SHA: `2d42c88b182637bdace142c840b01b3c9a8d8ba2`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:6f84ab3142b20a537fb1ce4832a0230328851e26587e769baba06eecfca3f71e`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.533 | 0.591 | 0.833 | 0.478 | 2 | 19 | 0.950 | 0.050 | 0.606 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.429 | 0.437 | 0.700 | 0.261 | 2 | 15 | 0.909 | 0.091 | 0.647 | 0 | 0 |
| C | 30 | 0.792 | 0.631 | 0.722 | 0.767 | 0.391 | 1 | 19 | 0.954 | 0.046 | 0.647 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 1157.658 | 1281.159 | 4.099 | 1121.649 | 183.505 | 30 | 22010 | 0.000 |
| B | 13846.270 | 18537.018 | 6979.591 | 18382.756 | 183.505 | 74 | 82591 | 0.000 |
| B_prime | 3860.594 | 7985.015 | 119.205 | 7823.186 | 183.505 | 66 | 74786 | 0.000 |
| C | 13833.092 | 18680.280 | 6850.812 | 18519.586 | 183.505 | 75 | 82123 | 0.000 |

Replay (extraction and embeddings): 196 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

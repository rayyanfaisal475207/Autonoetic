# Evaluation — val-01

- Git SHA: `2d42c88b182637bdace142c840b01b3c9a8d8ba2`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:77ab78d5770e237fd1915c5eb1007910b2179ac04988ab3e7b99a81cd1d31ce1`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.544 | 0.573 | 0.867 | 0.565 | 4 | 22 | 0.978 | 0.022 | 0.514 | 0 | 0 |
| B_prime | 30 | 0.417 | 0.315 | 0.328 | 0.667 | 0.304 | 1 | 14 | 1.000 | 0.000 | 0.562 | 0 | 0 |
| C | 30 | 0.833 | 0.650 | 0.872 | 0.967 | 0.652 | 1 | 23 | 0.974 | 0.026 | 0.733 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 1140.204 | 1422.046 | 4.125 | 1287.867 | 181.977 | 30 | 21974 | 0.000 |
| B | 13633.740 | 18359.592 | 6826.505 | 18223.486 | 181.977 | 74 | 80558 | 0.000 |
| B_prime | 1621.399 | 4284.105 | 127.844 | 4101.229 | 181.977 | 56 | 63276 | 0.000 |
| C | 13751.685 | 18705.774 | 6911.600 | 18525.161 | 181.977 | 77 | 78123 | 0.000 |

Replay (extraction and embeddings): 344 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

# Evaluation — dev-01

- Git SHA: `8fb678c0071dbb2d72b52738cce185e0ab331cc2`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:afadd2f7745d5b01de2bb04eec6e9efbfa26df26d2b74ef9406f1042d7127dea`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.646 | 0.407 | 0.452 | 0.833 | 0.435 | 2 | 21 | 0.947 | 0.053 | 0.643 | 0 | 0 |
| B_prime | 30 | 0.438 | 0.301 | 0.330 | 0.600 | 0.217 | 2 | 12 | 0.905 | 0.095 | 0.588 | 0 | 0 |
| C | 30 | 0.875 | 0.606 | 0.663 | 0.833 | 0.609 | 0 | 21 | 0.919 | 0.081 | 0.732 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 991.289 | 1176.954 | 6.258 | 1038.109 | 183.570 | 30 | 22027 | 0.000 |
| B | 4600.241 | 6558.277 | 765.344 | 6389.312 | 183.570 | 74 | 90848 | 0.000 |
| B_prime | 1583.538 | 4388.727 | 123.372 | 4216.296 | 183.570 | 50 | 62921 | 0.000 |
| C | 4782.541 | 5428.894 | 1052.719 | 5263.077 | 183.570 | 75 | 90402 | 0.000 |

Replay (extraction and embeddings): 66 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

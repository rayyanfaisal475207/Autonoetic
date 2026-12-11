# Evaluation — val-01

- Git SHA: `8fb678c0071dbb2d72b52738cce185e0ab331cc2`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:0796f98ccc7dd4c4f811d062cc2cba1bc048c8778b6262b1c953129af30f0ec5`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.544 | 0.573 | 0.867 | 0.565 | 4 | 23 | 0.951 | 0.049 | 0.545 | 0 | 0 |
| B_prime | 30 | 0.417 | 0.315 | 0.328 | 0.667 | 0.304 | 1 | 14 | 0.957 | 0.043 | 0.600 | 0 | 0 |
| C | 30 | 0.875 | 0.661 | 0.701 | 0.933 | 0.609 | 2 | 23 | 0.927 | 0.073 | 0.612 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 999.136 | 1172.677 | 3.639 | 1009.692 | 173.857 | 30 | 21980 | 0.000 |
| B | 4400.893 | 5040.186 | 738.015 | 4884.210 | 173.857 | 74 | 82563 | 0.000 |
| B_prime | 1467.971 | 4256.314 | 116.334 | 4088.241 | 173.857 | 56 | 64738 | 0.000 |
| C | 4417.814 | 5189.887 | 916.103 | 5039.201 | 173.857 | 75 | 79775 | 0.000 |

Replay (extraction and embeddings): 62 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

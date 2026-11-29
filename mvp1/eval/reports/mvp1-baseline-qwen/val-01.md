# Evaluation — val-01

- Git SHA: `621c3730b3989fac702b1cfc96664306de12a213`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v1, memory-extraction v1
- Cases: 30 at their timeline steps
- Replay digest: `sha256:007aafc27b9564245d02836d0a39e7c3b517c8c8d60283e6df1b36bacb3c84a6`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.545 | 0.575 | 0.759 | 0.522 | 4 | 18 | 1.000 | 0.000 | 0.536 | 0 | 0 |
| B_prime | 30 | 0.417 | 0.315 | 0.328 | 0.621 | 0.304 | 2 | 12 | 0.864 | 0.136 | 0.529 | 0 | 0 |
| C | 30 | 0.875 | 0.640 | 0.835 | 0.759 | 0.565 | 1 | 17 | 1.000 | 0.000 | 0.794 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1139.923 | 1514.607 | 30 | 17069 | 0.000 |
| B | 20416.041 | 25699.810 | 64 | 56150 | 0.000 |
| B_prime | 1585.946 | 7549.047 | 57 | 51727 | 0.000 |
| C | 20507.983 | 28246.836 | 62 | 51557 | 0.000 |

Replay (extraction and embeddings): 384 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

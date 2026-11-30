# Evaluation — val-01

- Git SHA: `03ec9497b551ec8518a4742220b68cfb92310992`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:609c3eea3336ded767a424a5a77c61a7c921fa186a3f72af4f601d760f6721a2`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 12 |
| B | 30 | 0.375 | 0.246 | 0.278 | 0.621 | 0.261 | 4 | 14 | 0.920 | 0.080 | 0.389 | 0 | 0 |
| B_prime | 30 | 0.250 | 0.219 | 0.226 | 0.552 | 0.174 | 1 | 10 | 1.000 | 0.000 | 0.455 | 0 | 10 |
| C | 30 | 0.542 | 0.290 | 0.430 | 0.621 | 0.391 | 0 | 12 | 0.889 | 0.111 | 0.778 | 0 | 11 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1005.861 | 1500.170 | 30 | 13192 | 0.000 |
| B | 3151.805 | 8220.220 | 49 | 52221 | 0.000 |
| B_prime | 1398.789 | 4984.680 | 59 | 41354 | 0.000 |
| C | 2706.042 | 8537.294 | 67 | 45803 | 0.000 |

Replay (extraction and embeddings): 364 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

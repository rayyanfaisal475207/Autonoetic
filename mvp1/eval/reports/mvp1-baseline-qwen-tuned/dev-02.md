# Evaluation — dev-02

- Git SHA: `03ec9497b551ec8518a4742220b68cfb92310992`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:8267b5bbd69718e039051e46049213059d86262424853c029614f26a3fbe759b`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.560 | 0.604 | 0.828 | 0.522 | 3 | 19 | 0.972 | 0.028 | 0.645 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.408 | 0.422 | 0.690 | 0.304 | 1 | 15 | 0.906 | 0.094 | 0.706 | 0 | 0 |
| C | 30 | 0.917 | 0.656 | 0.838 | 0.862 | 0.522 | 0 | 20 | 0.977 | 0.023 | 0.610 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|
| A | 1057.641 | 4597.491 | 30 | 22022 | 0.000 |
| B | 5530.459 | 8915.529 | 69 | 77003 | 0.000 |
| B_prime | 2615.876 | 7508.996 | 69 | 77898 | 0.000 |
| C | 5386.529 | 7874.280 | 70 | 75100 | 0.000 |

Replay (extraction and embeddings): 208 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

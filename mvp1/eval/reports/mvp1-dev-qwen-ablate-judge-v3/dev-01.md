# Evaluation — dev-01

- Git SHA: `94be0d518685dd73c404ae413f7f6566de52ff00`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v3, evidence-sufficiency v2, grounding-entailment v3, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:ab2a7822e2c10392a493b3e7e9906b2ee4c73c4646d99a1e903b15c8886d9734`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C | 30 | 0.875 | 0.609 | 0.666 | 0.867 | 0.565 | 0 | 22 | 0.889 | 0.111 | 0.769 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| C | 4772.894 | 5756.939 | 899.950 | 5624.514 | 202.256 | 77 | 93388 | 0.000 |

Replay (extraction and embeddings): 68 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

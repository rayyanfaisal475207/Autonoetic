# Evaluation — dev-01

- Git SHA: `1e1c35b574f00d9d565f1d97d19473d02ebbfea9`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:d9aae8fd5d8eb8fd8487f3b6b78c1c7dfa732bbd87ae710d094e0657f7246551`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C | 30 | 0.875 | 0.607 | 0.664 | 0.833 | 0.609 | 0 | 21 | 0.946 | 0.054 | 0.769 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| C | 4747.581 | 6033.311 | 1269.501 | 5874.838 | 204.374 | 75 | 90749 | 0.000 |

Replay (extraction and embeddings): 66 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

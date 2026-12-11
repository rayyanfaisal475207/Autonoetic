# Evaluation — dev-02

- Git SHA: `2ba5d8f696984b4370be0b0347b4de730b412848`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v3, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:c57683e2df45023c1cf671b5a85807cd42bdad4629140ae466e257bd6463b3b3`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C | 30 | 0.917 | 0.660 | 0.725 | 0.867 | 0.348 | 1 | 22 | 0.884 | 0.116 | 0.667 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| C | 4536.813 | 5063.321 | 839.461 | 4894.240 | 187.691 | 73 | 82669 | 0.000 |

Replay (extraction and embeddings): 516 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

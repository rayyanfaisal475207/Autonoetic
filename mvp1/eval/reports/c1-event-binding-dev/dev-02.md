# Evaluation — dev-02

- Git SHA: `49ee5eb12ca30412bb8a42ee0f5a0f607fe7f202`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:20211c7732a8e7d31263d8ae12bc0188377ec532a3f19635f8e6a50fca58a934`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | E08 unsupported shown | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C | 30 | 0.917 | 0.660 | 0.725 | 0.867 | 0.435 | 0 | 22 | 0.911 | 0.089 | 0.024 | 0.691 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| C | 4719.806 | 5959.045 | 1254.756 | 5830.104 | 187.338 | 73 | 80041 | 0.000 |

Replay (extraction and embeddings): 64 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding, and E08 unsupported the share that did not (first drafts). E08 unsupported shown is the share of claims in the answers shown to the user that the gold marks unsupported (every claim of an answer the case says must not be given, and each forbidden claim stated; values the gold does not name are not counted). Citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

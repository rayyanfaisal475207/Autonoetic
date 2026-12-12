# Evaluation — dev-01

- Git SHA: `327bc6ed8c4942d5f5ec257c02359639e70dad80`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, evidence-sufficiency v2, grounding-entailment v4, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:5f4476de9944d6f2c55b75a73744a1a565170a108424423e87e7297e42dd586d`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | E08 unsupported shown | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | – | 0 | 0 |
| B | 30 | 0.646 | 0.407 | 0.452 | 0.767 | 0.435 | 2 | 19 | 0.868 | 0.132 | 0.121 | 0.720 | 0 | 0 |
| B_prime | 30 | 0.438 | 0.301 | 0.330 | 0.633 | 0.217 | 2 | 13 | 0.826 | 0.174 | 0.105 | 0.647 | 0 | 0 |
| C | 30 | 0.875 | 0.606 | 0.663 | 0.867 | 0.609 | 0 | 22 | 0.900 | 0.100 | 0.056 | 0.784 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 965.339 | 1194.993 | 5.862 | 1027.504 | 187.624 | 30 | 22029 | 0.000 |
| B | 4798.244 | 6865.567 | 1207.614 | 6718.793 | 187.624 | 71 | 87815 | 0.000 |
| B_prime | 1541.686 | 4335.777 | 112.767 | 4159.847 | 187.624 | 52 | 64696 | 0.000 |
| C | 4817.569 | 5846.048 | 1222.416 | 5717.147 | 187.624 | 77 | 92646 | 0.000 |

Replay (extraction and embeddings): 67 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding, and E08 unsupported the share that did not (first drafts). E08 unsupported shown is the share of claims in the answers shown to the user that the gold shows unsupported (an answer the case says must not be given, or a forbidden claim stated): a lower bound, since every shown claim passed grounding. Citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

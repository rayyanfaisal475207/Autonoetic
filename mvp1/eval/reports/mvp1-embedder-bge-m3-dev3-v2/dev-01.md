# Evaluation — dev-01

- Git SHA: `46a27fa20ccaec4434ec74e5bcb1c085b5875a50`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:b59cb568e3146523d4710b405c6407618802b93b84da9c3204780422161311cd`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.708 | 0.453 | 0.498 | 0.767 | 0.391 | 3 | 19 | 0.821 | 0.179 | 0.654 | 0 | 0 |
| B_prime | 30 | 0.438 | 0.301 | 0.330 | 0.567 | 0.217 | 2 | 11 | 0.809 | 0.191 | 0.600 | 0 | 0 |
| C | 30 | 0.875 | 0.656 | 0.754 | 0.800 | 0.565 | 0 | 20 | 0.780 | 0.220 | 0.794 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 919.718 | 1160.363 | 6.577 | 958.326 | 189.979 | 30 | 22029 | 0.000 |
| B | 4450.637 | 6948.576 | 1109.901 | 6786.087 | 189.979 | 78 | 97623 | 0.000 |
| B_prime | 1507.693 | 5668.098 | 120.876 | 5518.555 | 189.979 | 53 | 65396 | 0.000 |
| C | 4465.643 | 6737.543 | 945.815 | 6574.934 | 189.979 | 83 | 98016 | 0.000 |

Replay (extraction and embeddings): 75 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

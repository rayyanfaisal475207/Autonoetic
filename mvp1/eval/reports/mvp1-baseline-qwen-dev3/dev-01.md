# Evaluation — dev-01

- Git SHA: `2d42c88b182637bdace142c840b01b3c9a8d8ba2`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:295c4d01e2a05fc37dd5246b3387f01fa27fb6d96aa13258c7917e3986a15a21`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.646 | 0.449 | 0.478 | 0.800 | 0.435 | 2 | 20 | 0.917 | 0.083 | 0.720 | 0 | 0 |
| B_prime | 30 | 0.438 | 0.301 | 0.330 | 0.567 | 0.217 | 2 | 11 | 0.809 | 0.191 | 0.600 | 0 | 0 |
| C | 30 | 0.812 | 0.600 | 0.738 | 0.800 | 0.522 | 0 | 20 | 0.833 | 0.167 | 0.750 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 1123.869 | 1300.142 | 5.917 | 1148.979 | 185.242 | 30 | 22032 | 0.000 |
| B | 13888.132 | 18710.345 | 6758.576 | 18522.857 | 185.242 | 73 | 88214 | 0.000 |
| B_prime | 1555.780 | 6448.802 | 114.067 | 6342.001 | 185.242 | 55 | 67564 | 0.000 |
| C | 14234.216 | 18844.621 | 7039.963 | 18659.453 | 185.242 | 80 | 94109 | 0.000 |

Replay (extraction and embeddings): 65 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

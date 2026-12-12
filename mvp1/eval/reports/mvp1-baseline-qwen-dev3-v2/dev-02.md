# Evaluation — dev-02

- Git SHA: `36699d60d1e873f255b83c8927d8480f5da1dc7a`
- Models: extraction: `ollama/qwen3.5:4b`, answer: `ollama/qwen3.5:4b`
- Prompts: grounded-answer v2, memory-extraction v2
- Cases: 30 at their timeline steps
- Replay digest: `sha256:e315fe25902ee6322d3bb98cd12847e6d79e5a4398fe986d70e16db9c2084f6e`
- E12 deletion: 2/2 requests completed, residue **0**

| Condition | Cases | E06 Recall@10 | E06 MRR | E06 nDCG@10 | Behaviour | Answer match | Forbidden claims | Answered | E08 grounded | E08 unsupported | Citation accuracy | E13 violations | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 30 | 0.000 | 0.000 | 0.000 | 0.200 | 0.000 | 0 | 0 | – | – | – | 0 | 0 |
| B | 30 | 0.750 | 0.533 | 0.591 | 0.833 | 0.478 | 2 | 19 | 0.923 | 0.077 | 0.645 | 0 | 0 |
| B_prime | 30 | 0.500 | 0.429 | 0.437 | 0.700 | 0.261 | 2 | 15 | 0.849 | 0.151 | 0.647 | 0 | 0 |
| C | 30 | 0.917 | 0.660 | 0.766 | 0.833 | 0.478 | 2 | 21 | 0.955 | 0.045 | 0.657 | 0 | 0 |

| Condition | E26 p50 ms | E26 p95 ms | E26 retrieval p95 ms | E26 first token p95 ms | E26 API p95 ms | E28 model calls | E28 tokens | E28 cost (USD) |
|---|---|---|---|---|---|---|---|---|
| A | 925.987 | 1032.951 | 4.206 | 898.736 | 156.131 | 30 | 22013 | 0.000 |
| B | 4304.157 | 7080.367 | 805.755 | 6976.786 | 156.131 | 76 | 84408 | 0.000 |
| B_prime | 3607.341 | 6498.512 | 118.710 | 6406.588 | 156.131 | 71 | 79866 | 0.000 |
| C | 4387.399 | 7145.098 | 1053.283 | 6995.040 | 156.131 | 76 | 82601 | 0.000 |

Replay (extraction and embeddings): 218 model calls, cost USD 0.000000. E26 is the API time to answer one question end to end; E28 counts the gateway calls made while answering.

E08 grounded is the share of the first draft's claims that passed grounding; citation accuracy is the share of cited items that are gold evidence. With the stub model the service abstains, so these are empty; a scripted model tests the harness, not a model.

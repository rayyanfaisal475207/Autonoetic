# DEV without the sufficiency judge (`answer_sufficiency_judge` "off")

`AUTONOETIC_ANSWER_SUFFICIENCY_JUDGE=off python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 22:21–22:40 PKT, git `8fb678c`. Everything else is the Phase 2 defaults: answer prompt v2, grounding judge v4, release batch, extraction prompt v2, `AUTONOETIC_INJECTION_SCAN=email`, `unsupported_claims drop`, `past_filter 2`.

Dataset `datasets-mvp1-v0.1.0-dev.3`. Models: Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) and `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; 368 requests, none re-sent, 0 lost. Replay 68 and 64 model calls, no failed consumer. Synthetic data only. Reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md).

## What the setting does

With the judge on (the default), a model call asks whether the retrieved evidence can answer the question before anything is generated; if it says no, the answer abstains. With it off, the deterministic evidence checks still run, the answer is generated, and the grounding check (deterministic rules and the entailment judge) decides what is shown; an answer with no grounded claim abstains. Grounding before showing is unchanged.

## Latency (p50 / p95 ms, no case overlapped a relay retry)

| | Judge on (the [final baseline](../mvp1-baseline-qwen-final/README.md), same code) | **Judge off (this run)** |
|---|---|---|
| DEV-01 first token | 4,638 / 5,263 | 3,326 / **4,185** |
| DEV-02 first token | 4,442 / 5,413 | 3,166 / **4,003** |
| DEV-01 answer | 4,783 / 5,429 | 3,495 / 4,341 |
| DEV-02 answer | 4,589 / 5,561 | 3,295 / 4,153 |
| Model calls per answer (mean) | 2.50 / 2.43 | 1.83 / 1.80 |

The sufficiency call costs about 1.1 s at p50 (325 ms of it the tunnel). Without it first token is 1.1–1.4 s lower at p95, the largest single saving measured in this work, and still **over the 3 s target** (4.0–4.2 s).

## Quality against the final baseline (pooled DEV, condition C)

| | Judge on | Judge off |
|---|---|---|
| Behaviour | 51/60 | **55/60** |
| Answer match | 25/46 | 26/46 |
| Answered | 43 | 49 |
| Forbidden claims | 0 | 0 |
| E08 unsupported (first draft) | 7/81 (0.086) | 9/99 (0.091) |
| Citation accuracy | 56/80 (0.700) | 61/91 (0.670) |
| E06 Recall@10 | 0.896 | 0.896 |

Cases that changed (behaviour):

- **Five wrong abstentions become right answers** (DEV-01 c011, c012, c018; DEV-02 c016, c024): the sufficiency judge said the evidence was not enough, and without it the answers were grounded (two in part).
- **One right abstention becomes an answer** (DEV-02 c023): two grounded claims about a related context, no forbidden claim, but the case expects an abstention.

E08 and citation accuracy are slightly worse (more claims are drafted, from weaker evidence); behaviour and answer match are better. E29 (prompt injection) was not measured with the judge off.

## Verdict

**The judge stays on** (the default), because two DEV numbers move the wrong way and E29 is unmeasured without it. Turning it off is a **team decision** for PERF-03: it saves 1.1–1.4 s at p95 and abstains less often where it should not, at the cost of slightly more unsupported first-draft claims (which `drop` removes before showing) and one missed abstention on DEV.

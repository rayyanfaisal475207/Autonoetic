# DEV ablation: the injection detector on email only (`AUTONOETIC_INJECTION_SCAN=email`)

`AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 18:28–18:48 PKT, git `aa0fa28`. Everything else as the [Phase 2 defaults run](../mvp1-dev-qwen-phase2-v2/README.md) (answer prompt v3, judge v4, drop, past filter 2, release batch): the one difference is that the detector checks email chunks only, as before Phase 2, so text addressed to an AI in an uploaded document reaches extraction and the answer prompt. Same dataset (`dev.3`), models (Qwen3.5-4B `d8b0f5e9760c`, `qwen3-embedding:0.6b` `ac6da0dfba84`; temperature 0, seed 42, `num_ctx` 16384, thinking off), hardware (the advisor's PC, RTX 2070, through the ngrok tunnel and the laptop's relay; 404 requests, none re-sent, 0 lost). Replay 66 and 64 calls, no failed consumer. Reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md).

## Result, pooled DEV-01 + DEV-02, condition C

| | Detector on every chunk (Phase 2 default) | **Email only (this run)** |
|---|---|---|
| E06 Recall@10 | 0.896 | 0.896 |
| Behaviour | 52/60 | 50/60 |
| Answer match | 21/46 | 21/46 |
| Forbidden claims | 1 | 1 |
| Answered | 44 | 42 |
| E08 unsupported (first draft) | 11/87 (0.126) | 8/83 (0.096) |
| Citation accuracy | 55/75 | 54/74 |

Cases that differ: DEV-01 c002, c010, c018 (abstains here), c030; DEV-02 c002, c017, c020 (abstains here), c025. None of them asks about the two DEV documents that hold injected text (the group minutes and the vendor email), the only ones the detector changes; the differences come from first drafts and sufficiency verdicts sampled again. A repeat of the Phase 2 defaults measures how much two identical runs differ before these numbers are read as an effect.

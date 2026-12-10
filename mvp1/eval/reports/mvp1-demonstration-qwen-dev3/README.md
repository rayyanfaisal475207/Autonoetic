# Demonstration on the tuned Qwen models (2026-12-10)

`python -m autonoetic_eval.demonstration --model gateway --throwaway`, 2026-12-10, about 20:23–20:25 PKT, git `9e878f6` (backend as on local `main`, `6be4cb0`). The changed-syllabus scenario (MVP1 9) on the configured gateway: [demonstration.md](demonstration.md).

- **Models:** Qwen3.5-4B (`qwen3.5:4b`, `ollama list` ID `d8b0f5e9760c`) for extraction, answers and judges; embedder `qwen3-embedding:0.6b` (`ac6da0dfba84`). Temperature 0, seed 42, `num_ctx` 16384, thinking off. Both loaded on the GPU before the run.
- **Hardware:** the project advisor's PC (RTX 2070, 8 GB), reached from Zarsham's laptop through an ngrok tunnel and the retrying relay described in the [extraction report](../mvp1-extraction-qwen-dev3/README.md#how-this-run-was-made); no request was re-sent during this run. Synthetic scenario only (ADR 004). Times include the tunnel.
- **Result: 27 of 27 checks passed**, as in the [tuned baseline's demonstration](../mvp1-baseline-qwen-tuned/demonstration.md) (evaluation PC, 2026-11-30).
- **Observation:** in step 6, after the hall is corrected to Hall C, the answer says Hall C and then adds that the course outline states Hall B. The step's checks pass (Hall C current, the answer uses the correction), but repeating the superseded value is the same pattern as VAL-01 c009 in the [baseline](../mvp1-baseline-qwen-dev3/README.md) (M9).

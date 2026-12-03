# Hardware profile (M4)

| Field | Value |
|---|---|
| Step | M4, part of F8 (mvp1/README.md §6) |
| Status | **Draft.** The evaluation PC is measured. The other team machines, and any rented GPU, are still to add. |
| Recorded | 2026-12-03, from `model-eval/eval_results/check.txt` and each model's `run_info.json` |

The model must run locally on a consumer GPU with 8 GB of VRAM ([model-eval final report](../../../model-eval/report/FINAL_REPORT.md) §2). This file records the machines the models were measured on, so timings can be read in context.

## Evaluation PC (measured)

All model evaluations and the MVP 1 baselines ran on this machine.

| Item | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 4060, 8 GB (8,188 MiB), driver 616.64 |
| System RAM | 31.2 GB |
| OS | Windows 11 Pro (build 26200) |
| Disk | 79.3 GB free on the drive holding `model-eval`; the Ollama models need about 100 GB on the drive that holds them |
| Runtime | Ollama 0.40.18 |
| Ollama settings | `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1` (model evaluation) |
| Python | 3.12.10 |

**What fits on it** (Q4_K_M, from `run_info.json`):

| Model | Loaded size | On GPU | Median latency (full track) |
|---|---|---|---|
| Qwen3.5-4B (champion) | 3.99 GB | 100% | 3.2 s |
| Qwen3.5-9B (backup) | 7.09 GB | 73% | 8.3 s |
| Ministral 3 8B | | 55% | 22.1 s |
| Ministral 3 14B | | 39% | 35.7 s |
| gpt-oss-20b | | 40% | 6.7 s |
| Phi-4 14B | did not load (Ollama crashed with exit 0xc0000409) | | |
| Gemma 4 26B-A4B | did not load (CUDA out of memory) | | |

**MVP 1 runtime set-up.** For the tuned baseline (git `03ec949`), the chat model and the embedder (`qwen3-embedding:0.6b`) were both loaded on the GPU, with no swapping: about 68 tokens/s, and condition C answered in a median of 5.3–5.6 s ([tuned baseline](mvp1-baseline-qwen-tuned/README.md)). Model jobs run one at a time: two at once queue on the PC and time out.

**Access.** The backend reaches the PC's Ollama through a public tunnel (ngrok). Under ADR 004 (D-04, accepted) that route carries **synthetic data only**. The `ollama` adapter treats a tunnel as local, so this is a rule the team follows, not one the code enforces.

## Team machines (to add)

Fill one row per developer machine and any rented GPU. On Windows, `dxdiag` and Task Manager → Performance show the GPU and RAM; `ollama --version` shows the runtime.

| Owner | CPU | RAM | GPU / VRAM | Disk free | OS | Runs models? |
|---|---|---|---|---|---|---|
| | | | | | | |
| | | | | | | |

## What this means for MVP 1

- **The 8 GB target holds.** The champion leaves about 4 GB for the embedder, the OS and a browser.
- **The backup costs about 2.6× the latency** and spills into system RAM on this GPU.
- **Absolute timings are specific to this PC**, Q4 quantisation, Ollama 0.40.18 and the q8_0 KV cache. The relative order of the models is more reliable than the times.

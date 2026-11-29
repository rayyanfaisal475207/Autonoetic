# Gemma 4 26B-A4B (`gemma4:26b`)

- **Run order:** 12 of 12   **Predicted FYP rank:** 3   **VRAM class:** 12GB+ (MoE)
- **Position (weighted score):** Full-context track: not run; RAG track: not run

## Assessment

**Could not be evaluated on this PC.** This 26B mixture-of-experts model failed to load with `CUDA error: out of memory` at both context sizes (57,344 and 16,384 tokens), including retries on its own with nothing else on the GPU. The PC has an 8 GB GPU and 31 GB RAM, so the runbook's 32 GB RAM requirement was just missed. No answers, so no score. Predicted 3rd.

## Status per track

- **Full-context track:** Did not run on this PC: `CUDA error: out of memory` while loading at num_ctx 57,344 (two attempts, one of them on its own).
- **RAG track:** Did not run on this PC: `CUDA error: out of memory` while loading at num_ctx 16,384 (two attempts, one of them on its own).

No results: the model could not be evaluated on this PC (RTX 4060 8 GB, 31 GB RAM, Ollama 0.40.18).

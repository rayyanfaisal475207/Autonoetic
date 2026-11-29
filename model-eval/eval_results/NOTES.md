# Notes on changes and deviations

## Changes to models, prompts or settings

None. `tools/models.json` and `tools/model_eval.py` are unchanged: every tag in the runbook pulled fine, and no settings were changed for any model.

## Things to know when reading the results

- **Prompt size.** The full-track prompt is 42-51K tokens depending on the tokenizer (qwen3.5: 48,753; gemma4: 50,571; ministral-3: 47,824; llama3.1 / gpt-oss / phi4-mini: about 42.2K), much more than the chars/4 estimate in `check.txt` (~34.6K). The script raised `num_ctx` automatically (to 53248 or 57344) where needed.
- **Skipped in the full track:** `qwen3:14b` (trained context 40,960, too short) and `phi4:14b` (16,384). Both are expected by the runbook. For phi4:14b, Ollama's llama-server crashed on load (exit 0xc0000409) instead of refusing cleanly; the effect is the same.
- **`gemma4:26b` does not run on this PC in the full track.** It failed to load twice: a CUDA "shared object initialization failed" error during the full run, then `CUDA error: out of memory` when run on its own at num_ctx 57344. Its `full/gemma4_26b/SKIPPED.txt` says "prompt does not fit", which is the script's generic message; the real cause is the out-of-memory load failure.
- **RAG track:** 10 of 12 models ran. `phi4:14b` crashed on load (llama-server exit 0xc0000409, a crash inside Ollama's model server) in every attempt, including a solo retry, even at num_ctx 16384, so **phi4:14b has no results in either track** (does not run on this PC with Ollama 0.40.18). `gemma4:26b` hit `CUDA error: out of memory` at num_ctx 16384 too, in the run and in a solo retry, so **gemma4:26b has no results in either track**. Both `rag/.../SKIPPED.txt` files show the script's generic "prompt does not fit" text; the real causes are these load failures.
- **`qwen3:14b`** has RAG-track results only.
- **`gemma4:e4b` GPU figure is unreliable.** `run_info.json` says 0.61 GB loaded / 100% GPU, which cannot be the whole 6.6 GB model. The answers themselves look normal. Check with `ollama ps` before quoting its GPU share.
- **`gpt-oss:20b` empty answers (full track):** G029, G074 and G168 used all 2048 output tokens on thinking (think = "low", the lowest level) and wrote no answer. G058 stopped normally with an empty answer. The output limit was not raised, per the runbook.
- **Answers cut at 2048 tokens (full track):** llama3.1:8b G047, G112, G116 (~250 s each); gpt-oss:20b G029, G074, G168.
- **Judge caveats.** The judge is `qwen3.5:9b`, which is also one of the models under test, and the Qwen3.5 models rank at or near the top in both provisional summaries. A same-family bias is possible, so check the Qwen rows carefully when scoring by hand. One RAG judgement (ministral-3:8b G136) could not be parsed and is unscored.
- **Roman Urdu has few questions** (accuracy steps are 8.3% apart, so about 12 questions). Treat per-language differences with care.
- **Background programs.** About 27 Python outreach scripts and Steam stayed open during the runs. They were idle when checked (0 CPU, GPU 0%), but they were not closed.

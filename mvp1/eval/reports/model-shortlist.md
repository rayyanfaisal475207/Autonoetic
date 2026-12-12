# Model shortlist, licence and data-policy review (M5)

| Field | Value |
|---|---|
| Step | M5, part of F8 (mvp1/README.md §6) |
| Status | **Draft.** The shortlist and its results are recorded. The **licence column is still to be checked** against each model card, and the review needs the team's sign-off. |
| Recorded | 2026-12-03, from `model-eval/scripts/models.json` and the [final report](../../../model-eval/report/FINAL_REPORT.md) |

## How the shortlist was made

The team's method: define the requirements, shortlist models from public leaderboards, then run a custom evaluation (`model-eval/datasets/README.md`). The requirements were:

- runs **locally** on an 8 GB consumer GPU (RTX 4060), quantised (mostly Q4_K_M), served by **Ollama**;
- long enough context for the full-context track (about 42–51K tokens) or at least the RAG track (about 12–14K);
- **open weights**, so the model runs on our own machines and real user data never leaves them (ADR 004).

The plan's M5 guide named 7–14B instruct models. The shortlist widened that to 3.8B–20B dense models plus two mixture-of-experts models, because the 8 GB target favours smaller models. The evaluation showed this was right: the 4B model won.

## Generation, extraction and judge candidates

| # | Model | Ollama tag | Class | Full-track accuracy | Result |
|---|---|---|---|---|---|
| 1 | Qwen3.5-4B | `qwen3.5:4b` | 4 GB | 75.9% | **Champion** |
| 2 | Qwen3.5-9B | `qwen3.5:9b` | 8 GB | 72.4% | **Backup** |
| 3 | Gemma 4 E4B | `gemma4:e4b` | 8 GB | 65.9% | Evaluated |
| 4 | Ministral 3 8B | `ministral-3:8b` | 8 GB | 71.2% | Evaluated |
| 5 | gpt-oss-20b | `gpt-oss:20b` | 12 GB+ (MoE) | 68.2% | Evaluated |
| 6 | Ministral 3 14B | `ministral-3:14b` | 12 GB | 70.0% | Evaluated |
| 7 | Ministral 3 3B | `ministral-3:3b` | 4 GB | 53.5% | Evaluated |
| 8 | Phi-4-mini | `phi4-mini:3.8b` | 4 GB | 41.8% | Evaluated |
| 9 | Llama 3.1 8B | `llama3.1:8b` | 8 GB | 48.8% | Evaluated |
| 10 | Qwen3-14B | `qwen3:14b` | 12 GB | RAG only (66.5%) | Context too short for the full track |
| 11 | Phi-4 14B | `phi4:14b` | 12 GB | – | Did not load |
| 12 | Gemma 4 26B-A4B | `gemma4:26b` | 12 GB+ (MoE) | – | Out of memory |

All scores come from an LLM judge and are **provisional** until the human double-scoring (final report §8).

## Embedding candidates

| Model | On the M5 list | Status |
|---|---|---|
| `qwen3-embedding:0.6b` (Q8, 1024 dimensions) | No | **In use, provisional.** Recall@10 0.917 on DEV-01, DEV-02 and VAL-01 (condition C, [tuned baseline](mvp1-baseline-qwen-tuned/README.md)) |
| `bge-m3` (1024 dimensions) | Yes | **To compare.** Multilingual, which matters for Roman Urdu |
| `bge-base-en-v1.5` | Yes | The plan's fallback (A2); English only |
| `bge-small-en-v1.5`, `multilingual-e5-base` | Yes | Not run |
| `bge-reranker-base` (reranker) | Yes | Off by default; not run |

The embedder decision needs one more run: condition C on DEV-01 and DEV-02 with `bge-m3`, compared on Recall@10, with English and Roman Urdu reported separately.

## Licence review (to complete)

**Open weights are not the same as open source.** Each licence must allow our use: a university final-year project now, and possibly a product later, with the weights on our own machines. Record what the model card says. Don't assume the licence from the model family, because licences differ between versions.

| Model | Licence (from the model card) | Commercial use | Attribution or notice | Use restrictions | Checked by, date |
|---|---|---|---|---|---|
| Qwen3.5-4B (champion) | Apache 2.0: card metadata `apache-2.0` and the full Apache 2.0 text in the repository's [LICENSE](https://huggingface.co/Qwen/Qwen3.5-4B/blob/main/LICENSE) ("Copyright 2026 Alibaba Cloud"). Ollama's [`qwen3.5:4b`](https://ollama.com/library/qwen3.5:4b) page shows the same Apache 2.0 licence. [Card](https://huggingface.co/Qwen/Qwen3.5-4B) | Allowed: Apache 2.0 has no field-of-use limit | Ship a copy of the licence; keep the copyright and attribution notices; mark files we change (Apache 2.0 §4). No NOTICE file was checked for | None on the card (no use policy or extra terms). No trademark rights (§6) | |
| Qwen3.5-9B (backup) | Apache 2.0: card metadata `apache-2.0` and the full Apache 2.0 text in the repository's [LICENSE](https://huggingface.co/Qwen/Qwen3.5-9B/blob/main/LICENSE) ("Copyright 2026 Alibaba Cloud"). Ollama's `qwen3.5:9b` page was not checked. [Card](https://huggingface.co/Qwen/Qwen3.5-9B) | Allowed: Apache 2.0 | As for the 4B | None on the card | |
| `qwen3-embedding:0.6b` (embedder in use) | Card metadata `apache-2.0`, but **the repository has no LICENSE file** (404), and the card's text calls it "the latest proprietary model of the Qwen family". Ollama's [`qwen3-embedding`](https://ollama.com/library/qwen3-embedding) page shows no licence. [Card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | Allowed if Apache 2.0 applies; **to confirm** | As for Apache 2.0, if it applies | None on the card | |
| `bge-m3` (embedder candidate) | Card metadata `mit`. **The repository has no LICENSE file** (404; none in the file list), and the README was not read. Ollama's [`bge-m3`](https://ollama.com/library/bge-m3) page shows no licence. [Card](https://huggingface.co/BAAI/bge-m3) | Allowed if MIT applies; **to confirm** | MIT: keep the copyright and permission notice. The card asks for a citation | None on the card | |

Read from the cards on 2026-12-10, through a page fetch rather than the browser extension. **Before signing "Checked by", a person must confirm each row**, in particular: whether the "proprietary" wording on the Qwen3-Embedding card changes anything given its `apache-2.0` tag and missing LICENSE file; and the licence text for `bge-m3` (its README, or BAAI's FlagEmbedding repository), since only the metadata tag says MIT.

The other candidates were only evaluated, so they need no review unless one is chosen later.

Where to look: the model's page in the Ollama library (it shows the licence file) and the original model card on Hugging Face. Ollama itself is MIT-licensed.

## Data-policy review

| Route | Data allowed | Why |
|---|---|---|
| Local models (Ollama on our machines: champion, backup, embedder) | Synthetic data now; real data only after D-08 and with the PC under our control | Weights and inference stay on our hardware; nothing goes to a provider |
| Ollama through a public tunnel (ngrok) | **Synthetic only** | ADR 004: a tunnel is a public route; the code treats it as local, so the team must keep real data off it |
| Hosted APIs (Gemini, Groq, OpenRouter, Claude) | **Synthetic only** | ADR 004 (D-04, accepted 2026-12-03). Free tiers may train on prompts; every hosted model needs a price or the gateway refuses it |
| Stub | Anything | Deterministic, no model |

MVP 1 uses synthetic data only (`AUTONOETIC_ALLOW_REAL_DATA=false`). The planted gateway test proves that a real-data document is never sent to a hosted model ([readiness record](../../docs/evidence/grounded-memory-readiness.md)).

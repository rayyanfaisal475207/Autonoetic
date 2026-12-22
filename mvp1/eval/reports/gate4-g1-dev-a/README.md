# G1 baseline on DEV: E11 and commitment F1 before the Gate 4 fixes

2026-12-22 20:00–20:41 UTC. Gate 4 close-out module G1 ([plan](../../../../mvp2/GATE4_CLOSEOUT_PLAN.md)): Z4 (a)'s parts `e11` and `commitments` on DEV-02 and DEV-03 with `main`'s product code, the baseline every later module is compared with. DEV-01's baseline is the [G0 run](../gate4-g0-dev-01-smoke/README.md), same code and settings.

    uv run --env-file <run settings> --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model <DEV-02> <DEV-03> --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir <cache outside git> --parts e11,commitments --out-dir eval/reports/gate4-g1-dev-a

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `4e8e239`: `main`'s product code (`0c0edd8`) and G0's retry change |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`) through the evaluation tunnel; `qwen3-embedding:0.6b` |
| Settings | the decided MVP 2 settings (D-20), as in Z4 (a) |
| Data | DEV-02 and DEV-03 built from spec; synthetic only |
| Run | 113 + 144 steps, none rejected; one failed extraction batch on DEV-03; no transport retry needed; 1182 + 1276 s |

## Result (with DEV-01 from G0)

| World | E11 selection (conflicts) | E11 detection P / R | Commitment F1 (P, R) | Action F1 | Due accuracy | Owner: named correct / wrong / uncertain | Nobody named: kept uncertain / given |
|---|---|---|---|---|---|---|---|
| DEV-01 | 0.167 (12) | 0.250 / 0.167 | 0.597 (0.606, 0.588) | 0.806 | 1.000 | 18 / 4 / 1 | 2 / 1 |
| DEV-02 | 0.143 (14) | 0.286 / 0.143 | 0.382 (0.333, 0.448) | 0.765 | 0.769 | 19 / 2 / 2 | 0 / 3 |
| DEV-03 | 0.167 (12) | 0.286 / 0.167 | 0.739 (0.723, 0.756) | 0.870 | 1.000 | 32 / 3 / 2 | 2 / 0 |
| **DEV** | **0.158** (6 of 38) | — | **0.590** (0.563, 0.620), 67 of 108 gold rows | — | — | — | 4 / 4 |

Targets: E11 selection ≥ 0.9, detection ≥ 0.8; commitment F1 ≥ 0.7 (provisional). Both missed, as in Z4 (a) (E11 0.158, commitment F1 0.575): the baseline reproduces Z4.

What it shows for the next modules:

- **E11 (G2, G3):** in most misses both gold values are stored, each on a different stored fact, so no conflict group can form (`stored_facts_holding_them` in [results.json](results.json)).
- **Commitments (G4):** four commitments whose words name nobody were given an owner. On DEV-01 the model gave a room ("Seminar Room B", typed `resource`) as the owner of "Book Seminar Room B". DEV-02's precision is the loss: 13 of 39 stored commitments stand for no gold row, among them statements that are not commitments ("be off sick on Monday", "asked the agency again", "needs the test tenant details") and owners on the two James that identity can't tell apart.

Files: [results.json](results.json) (scores, every output, diagnostics, model calls). The host's address and key are not in it.

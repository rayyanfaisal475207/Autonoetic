# G3 on DEV: extraction prompt v5 (the changed-value section) with the real model

2026-12-22 21:23–22:23 UTC. DEV-01..03 replayed through the product with the real extraction model and **`AUTONOETIC_EXTRACTION_PROMPT_VERSION=5`**: prompt v2 plus a section on a changed value. That section asks for a claim keyed like the old one would be (the course or project as subject, the event or role as qualifier), with an example whose names appear in no world. Every other setting is D-20's. E11 and the commitments are scored as in [G1](../gate4-g1-dev-a/README.md).

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `961a1a7` (G4, G6, aliases, self-relations, re-anchoring, prompt v5), with G8 then uncommitted (later `4e283b2`; it touches answers only) |
| Model | Qwen3.5-4B (`qwen3.5:4b`) on the `extraction` route (temperature 0, seed 42, `num_ctx` 16384, thinking off) through the evaluation tunnel |
| Run | 385 steps, none rejected; 704 extraction calls (all new: the prompt changed), 7 failed after retries; no batch lost |
| Re-run | [G2 (v5, c)](../gate4-g2-dev-v5c/README.md): the same extraction from the cache, with the later world-state rules (`13433b7`, `b384dea`) and the intention filter (`89a6d4e`) |

## Result

| World | E11 selection: v2 (G2 b) → v5 | E11 detection recall | Commitment F1: v2 (G2 b) → v5 |
|---|---|---|---|
| DEV-01 | 0.167 → 0.167 | 0.167 | 0.627 → **0.478** |
| DEV-02 | 0.071 → **0.143** | 0.143 | 0.471 → 0.476 |
| DEV-03 | (G2 a: 0.167) → **0.250** | 0.333 | (G2 a: 0.739) → **0.761** |
| **DEV** | G1 0.158 → **0.184** (7 of 38) | 0.211 | G2 (a) 0.617 → 0.595 (P 0.579, R 0.611) |

The cached re-run with the later rules gives the same E11 and commitment F1 (0.597: the intention filter takes one stored commitment out).

- **E11:** v5 puts DEV-01's CS-401 midterm on one fact ("CS-401 | event_time | midterm"). That is the subject the change section asks for. The four conflicts on it (`x001`–`x004`) are still not detected, because v5 extracts only the syllabus's date. It drops the lecture notes' "Tuesday 10 March" and the email's "14 March at 11:00", both of which v2 extracted. The remaining misses still have their value on a person, a room or a component ("Dr. Ayesha Malik | has_deadline | midterm evaluation", "Seminar Room B | event_location | midterm demo", "scheduling algorithm | supervised_by").
- **Commitments:** DEV-01's owner accuracy fell (named owners wrong: 3 → 6). DEV-03 rose.
- **Verdict:** v5 is no clear gain. It lifts E11 by one conflict and lowers commitment F1 by 0.02, both within run-to-run spread on these numbers. Neither target is met. v2 stays the default; this is the team decision "prompt v5 as the extraction default", recorded with this evidence.

Files: [results.json](results.json). The host's address and key are not in it.

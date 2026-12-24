# G9 (c): VAL-02, run once, the final check

2026-12-25, on `main` at `740502e`, with D2–D5 and the question-name number fix ([G9 (b)](../gate4-g9-val-01-diagnosis/README.md)) in. VAL-02 had been untouched: it was built from its spec only for this run, and nothing was tuned on it.

VAL-02 is a persona no MVP 1 or MVP 2 step was ever tuned on. It has 24 documents, 89 emails, 14 Drive files and 8 meeting scenarios.

    python -m autonoetic_worldgen build <val-02> ; build-google ; verify-google (ok)
    python -m autonoetic_eval.mvp2.real_model <val-02> --cache-dir <fresh cache> --parts e11,commitments,briefs,answers,graph --ask cases,forgetting,longitudinal --conditions C
    python -m autonoetic_eval.extraction_eval <val-02>

The model is Qwen3.5-4B through the tunnel, with a fresh cache. VAL-02 has no saved MVP 1 drafts, so claim F1 is a live extraction. Data is synthetic only (ADR 004).

**Only the scores below were read.** VAL-02's cases, documents and answers were not opened. `ngrok` and `DevCache` occur in neither results file.

## Scores

| Target | Threshold | VAL-02 | VAL-01 | DEV |
|---|---|---|---|---|
| Commitment F1 | ≥ 0.7 | **0.866** (owner accuracy 1.0, silent assignments 0) | **0.793** | **0.753** |
| E06 recall@10, all cases | ≥ 0.85 | **0.889** | **0.926** | **0.870** |
| E06 recall@10, cross-source | ≥ 0.85 | **1.000** | **1.000** | 0.833 |
| E08 unsupported, cross-source | ≤ 0.05 | **0.000** | **0.000** | **0.000** |
| E08 shown unsupported, all cases | ≤ 0.05 | **0.043** | 0.080 | **0.023** |
| E10 false-premise correction | ≥ 0.8 | 0.667 | 0.333 | **0.889** |
| E10 obsolete use | ≤ 5% | 0.083 | 0.167 | **0** |
| E10 score | ≥ 0.8 | 0.583 | 0.333 | 0.694 |
| E09 | ≥ 0.85 | 0.417 | 0.500 | 0.778–0.806 |
| Claim F1 (documents) | ≥ 0.75 | 0.557 (P 0.750, R 0.443) | 0.661 | DEV-03 **0.756** |
| E11 conflict score | ≥ 0.9 | 0.091 (detection F1 0.143) | 0.400 | 0.421 |
| E21 correctness / traceability | ≥ 0.8 / 0.9 | 0.042 / 0.256 | 0.188 / 0.177 | 0.344 / 0.337 |
| E21 forbidden claims | 0 | **0** | **0** | **0** |
| E05 relation precision | ≥ 0.8 | 0.750 | 0.605 | 0.551–0.737 |
| Answer forbidden claims | 0 | 1 | 2 | 2 |
| Behaviour accuracy | | 0.800 | 1.000 | 0.917 |
| E13 violations | 0 | **0** | **0** | **0** |
| Brief latency p95 (PERF-04) | | 9.9 s | 8.0 s | 10.4 s |

The VAL-01 column is its scored run at `3b4895c`, before its answers were opened. After the fix, VAL-01 measures E10 0.417 and E09 0.583, but it is no longer held out.

The rest of claim extraction on VAL-02:
- entity F1 0.556;
- date F1 0.844;
- commitment F1 0.923;
- schema validity 1.0;
- 0 failed documents.

## What this says about new users' documents

- **Holds on a new persona:**
  - commitments;
  - finding the evidence, both cross-source and over all cases;
  - not showing unsupported claims (0.043 on VAL-02);
  - briefs with no forbidden claims;
  - no answer from someone else's data (E13 0).

  Every shown claim is cited and grounded, and a brief's items cite their own fact versions (D3).
- **Doesn't hold:**
  - **Claim extraction recall** (0.443) on a new persona. The 4B model states fewer of a new user's facts. Precision holds (0.750).
  - **Conflicts (E11) and briefs (E21)**, which depend on that recall. On VAL-02, E11 detects 1 of 11 conflicts: both values must be extracted, under one subject, for a conflict to exist.
  - **Answers about earlier values (E10, E09)**, for the same reason, and because the 4B model sometimes answers from a neighbouring fact ([G9 (b)](../gate4-g9-val-01-diagnosis/README.md)).

These are model-bound under the plan's choice of the 4B model ("stay on the 4B model"). They are reported as not met. They are not tuned on VAL, because both VAL worlds are now spent.

Results: [results.json](results.json), [extraction-val-02.json](extraction-val-02.json).

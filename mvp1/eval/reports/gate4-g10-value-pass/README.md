# G10 (c): the value pass, without its project titles, on DEV and on DEV-03 (not adopted)

2026-12-23. DEV-03's largest claim misses are `topic_of` and `project_status` ([G10 (b)](../gate4-g10-dev03-model/README.md)). The value pass (`AUTONOETIC_EXTRACTION_VALUE_PASS`, one more call per batch for the value predicates; [MVP 1, not adopted](../mvp1-extraction-qwen-v2-valuepass-dev3/README.md)) asks for exactly those. Model and settings as the [MVP 1 record run](../mvp1-record-extraction/README.md) (Qwen3.5-4B; the team stays on 4B), code at `d1dbd56`.

## 1. DEV-01 and DEV-02: the value pass's own drafts, replayed (no model call)

Replaying the MVP 1 value-pass drafts with today's steps, per predicate, against the same steps with the pass off (pooled):

| Predicate | Correct added | False added |
|---|---|---|
| `topic_of` | +11 | +15 |
| `email_of`, `assessment_weight` | +2 each | 0 |
| `project_title` | +1 | **+10** (document headings: "CS-403 Assignment 2: Test Plan") |

The main answer gets titles right, so `d1dbd56` keeps the value pass's other claims and leaves its titles out. Replayed with every title removed (a lower bound: the main answer's one right title goes too):

| Claim F1 | Pass off | Pass on, no titles |
|---|---|---|
| DEV-01 | 0.831 | 0.836 |
| DEV-02 | 0.743 | 0.762 |
| **DEV pooled** | 0.797 (P 0.887, R 0.724) | **0.807** (P 0.805, R 0.810) |

## 2. DEV-03, the persona not tuned on (one model run with the pass on)

| DEV-03 | Claim F1 (P, R) | tp / fp | Failed documents |
|---|---|---|---|
| Pass off ([G10 (b)](../gate4-g10-dev03-model/README.md)) | 0.667 (0.816, 0.563) | 40 / 9 | 1 |
| **Pass on, no titles** | **0.623** (0.745, 0.535) | 38 / 13 | 1 (`ds610-syllabus@3`) |

- **On the new persona the pass does not help.** It added 1 correct topic and 4 false claims. The other change is fewer role claims (works_on 7 → 6, supervised_by 10 → 9), run-to-run variance and the document lost to the tunnel, not the pass.
- **DEV-03's missing topics are not found by asking again** with the same 4B model: "USD 450 a month", "every 15 minutes" and "75% of the tuition fees" stay missed.
- With 71 gold claims, one DEV-03 run moves by about ±0.03, so smaller differences on DEV-03 are not read as gains or losses.
- E03 (0.692) is not read, as in G10 (b): it counts calls that failed through the tunnel.

## Decision

The value pass stays off (MVP 1's setting). `d1dbd56` makes the pass better where it is used, and changes nothing with it off. A gain on the two personas the extraction was tuned on that does not hold on a third is the pattern G10 is about.

Files: [extraction-dev-03.json](extraction-dev-03.json). The host's address and key are not in it.

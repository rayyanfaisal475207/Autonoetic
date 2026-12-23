# G10: claim F1 on a persona MVP 1 never tuned on, and a roles step that holds for new users

2026-12-23. Background: MVP 1 met claim F1 on DEV (0.771, pooled DEV-01 and DEV-02) and missed it on VAL-01 (0.588, recall 0.486), a persona it was never tuned on ([record run](../mvp1-record-extraction/README.md)). VAL-01's misses were never read (it runs once), so the question was whether the gap comes from the persona. DEV-03, a working professional doing a part-time master's, is a development world built for MVP 2 and never used for MVP 1's extraction tuning. It has claim gold, so it can answer that without using VAL.

| Field | Value |
|---|---|
| Model | as the MVP 1 record: Qwen3.5-4B `qwen3.5:4b`, temperature 0, seed 42, `num_ctx` 16384, thinking off, extraction `max_tokens` 2048, prompt v2, all seven steps, injection scan `all`, scorer 2 |
| Code | `main` at `120f260`, then `d47ad4f` (the roles fix) |
| Command | `python -m autonoetic_eval.extraction_eval <world> [--replay <saved report>]` |

## 1. DEV-03 with the MVP 1 configuration (one model run)

| | Claim F1 (P, R) | Date F1 | Commitment F1 | E03 |
|---|---|---|---|---|
| DEV-03, `main` | **0.584** (0.786, 0.465) | 0.884 | 0.727 | 54/61; 3 documents failed through the tunnel (`provider_error`) |

The three failed documents hold 6 of DEV-03's 71 gold claims. Even with all six found, claim F1 would be about 0.65. **The DEV/VAL gap is the persona, not VAL-01 alone:** a new persona scores what VAL-01 scored.

Where the 38 misses are, by predicate (`extraction_breakdown`, no model): `topic_of` 13, `works_on` 11 (**0 of 11 found**), `project_status` 6, `supervised_by` 5, `event_location` 2, `email_of` 1.

## 2. Why `works_on` was 0 of 11

The roles step (`extraction/roles.py`, MVP 1, 2026-12-12) adds the role claims the model misses. It had two limits:

- **A working role needed the project in its line.** "Teaching assistant: Priya Menon" and "Account manager: Jonas Weber" use listed role words, but their lines don't name the course or project, so nothing was added. DS2 rule 2 asks for no such thing ([ds2-coverage.md](../../../docs/evidence/ds2-coverage.md)), and an authority role already takes the document's subject.
- **Only listed role words counted.** "Analyst: Rania Saleh" and "Student: Rania Saleh" gave nothing, though DS2 counts "student" and "the people doing the work". A list of role words can never cover every user's documents.

The fix (`d47ad4f`): a working role takes the document's subject. A person after **any short label** at the start of a clause is in a working role, unless the label is an authority cue (then `supervised_by`) or an excluded one (attendance, authorship, address lines). The layout marks the role, so a role word nobody listed still counts. Prose roles ("Your partner is Lina Saeed", "built by Ahmed Khalil") are left to the model.

## 3. The fix, replayed on the same model drafts (no model call)

| World | Before | After (`d47ad4f`) |
|---|---|---|
| DEV-03 (this run's drafts) | 0.584 (0.786, 0.465) | **0.667** (0.816, 0.563) |
| DEV-01 (MVP 1 record drafts) | 0.807 (0.879, 0.745) | **0.826** (0.884, 0.775) |
| DEV-02 (MVP 1 record drafts) | 0.714 (0.851, 0.615) | **0.737** (0.857, 0.646) |
| **DEV-01 + DEV-02 pooled** | 0.771 (113 / 17 / 50) | **0.792** (118 / 17 / 45) |

- Rescoring the record's saved predictions on the built worlds gives 0.807 and 0.714, the record's own numbers, so the replays compare like with like.
- Precision rises on all three worlds. Date and commitment F1 are unchanged.
- DEV-03 `works_on`: 0 → 7 of 11. Four of DEV-03's remaining misses are in `dissertation-plan`, one of the documents that failed through the tunnel.
- **Not replayed on VAL-01.** Its record drafts exist, but reading VAL's score after a change would spend its one check; VAL runs once, at G9.

## 4. What is still missed on DEV-03 (31)

`topic_of` 13 (what a document or item is about: "a churn model on the course dataset"), `project_status` 6 ("Status: map layer delayed; data feed ready"), `supervised_by` 5, `works_on` 4, `event_location` 2, `email_of` 1. These are about meaning, which is the model's part of the design: next steps in [the plan's G10](../../../../mvp2/GATE4_CLOSEOUT_PLAN.md).

## 4b. Two checks on type and place, and the value pass again (replays, no model call)

The value pass (one more call for the value predicates, [not adopted in MVP 1](../mvp1-extraction-qwen-v2-valuepass-dev3/README.md)) was replayed from its saved drafts with today's steps. Its false positives were grouped, and two groups have a reason that holds for any document:

- **A date is not a status, topic or title** ("Monday 6 April 2026, 09:00" as a `project_status`): a check on the value's type.
- **A to-do's details are the to-do's** ("Seminar Room B" from "Book Seminar Room B for the midterm demo"): a word or place claim whose quote lies inside a commitment's quote is dropped. Dates are kept (M11 makes an email's commitment due dates due-date claims).

A third group, the document's own heading as `project_title`, has no such rule: the gold marks the StudySync proposal's first line as its title, so a heading rule would drop a correct claim.

| Drafts, DEV-01 + DEV-02 pooled | Before | With the checks |
|---|---|---|
| Record (no value pass) | 0.792 (118 / 17 / 45) | **0.797** (118 / 15 / 45), P 0.887 |
| Value pass | 0.772 (134 / 50 / 29) | 0.791 (134 / 42 / 29), P 0.761, R 0.822 |
| DEV-03 (no value pass) | 0.667 | 0.667 |

No correct claim is lost. The value pass's recall (0.822) is the highest measured, but most of its remaining false positives are topics the gold does not mark, a matter of judgment, so it stays off: 0.791 against 0.797 without it.

## 5. Runs not counted

The DEV-01 and DEV-02 model runs of this session lost 8 and 7 documents to the tunnel (`provider_error`, 35 and 28 retries) and are not measurements. Their files are not kept here.

Files: [extraction-dev-03.json](extraction-dev-03.json), [replay-dev-03.json](replay-dev-03.json), [replay-record-dev-01.json](replay-record-dev-01.json), [replay-record-dev-02.json](replay-record-dev-02.json). The host's address and key are not in them.

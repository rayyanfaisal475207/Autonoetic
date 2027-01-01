# M3-26 on DEV: E04 with the same-full-name ask (identity policy v1.2)

2027-01-01. Model-free E04 (`python -m autonoetic_eval.mvp2.e04`) on DEV-01..03 only, before and after M3-26, against one local PostgreSQL and one Chroma. The scoring is the one decided on 2026-12-23: the simulated user accepts an ask about one person (a true positive) and declines an ask about two (never a false merge). VAL and TEST were neither run nor read.

- **Before:** main `d7782fe` (identity policy v1.1). It matches the [M3-22b report](../m3-22b-e04-asks/README.md) exactly on F1 and on merged plus asked pairs.
- **After:** this branch (identity policy v1.2), commit `eeca3b1`. `after/` is a repeat of the after run with the budget-load count added (`asks.budget`). Its E04 numbers equal the first after run exactly. The before budget counts come from the same repeat, run on main's backend; they are not in `before/results.json`.

## What changed

There is one general rule, with no per-name, per-document or per-world rule.

- **The rule.** A full name that is one of a known person's names becomes a question for the user, even when the two share no context. A full name means two words or more, with no initial; titles such as "Dr." are dropped. It applies to every source that has a review band. For example, "Zara Hussain" in a document is asked about beside the Zara Hussain of an email header.
- **Why it was missed before.** v1.1 kept every name-only pair apart without shared context (`NAME_ONLY_NO_CONTEXT`). That covered a full name from a document or a Drive file matched against a header, attendee or Drive owner, which is the most common form of cross-source pair.
- **It is never a merge.** It is a question at most, so REQ-4.8-03 is unchanged: a display name never merges for header sources, and an extracted name never merges without an exact address.
- **Precision guard.** The question is not asked when two people with that full name are already known to be different:
  - both have an address;
  - their pair was kept separate, either because the user answered "different" or because the system kept them apart on evidence (two addresses on one item, or a verified address that differs).

  Then the name points at neither. An open question between them, or "Not sure", does not count as knowing.
- **Where it lives.**
  - Feature `same_full_name` and `is_full_name`: `autonoetic/identity/features.py`.
  - Reason `REVIEW_SAME_FULL_NAME`: `policy.py`.
  - The guard, `known_namesakes`: `resolver.py`.
  - The policy file's `policy_version` is now `identity-policy-v1.2`. Weights and bands are unchanged.
  - Also recorded in ADR 010 and the API changelog.
- **New in the report.** E04 now counts the asks about gold different-person pairs: `review_reach.asked_different`.

## Results

| World | Precision before → after | Recall before → after | E04 F1 before → after | False merges | Merged + asked of true pairs |
|---|---|---|---|---|---|
| DEV-01 | 1.000 → 1.000 | 0.576 → **0.788** | 0.731 → **0.881** | 0 → 0 | 19 → 26 of 33 |
| DEV-02 | 1.000 → 1.000 | 0.750 → **0.889** | 0.857 → **0.941** | 0 → 0 | 27 → 32 of 36 |
| DEV-03 | 1.000 → 1.000 | 0.816 → **0.921** | 0.899 → **0.959** | 0 → 0 | 31 → 35 of 38 |
| **DEV pooled** | 1.000 → 1.000 | 0.720 → **0.869** | 0.837 → **0.930** | 0 → 0 | 77 → 93 of 107 |

Pooled figures use the summed world counts. Every world now meets the target of pairwise F1 ≥ 0.85, and none drops. The false-merge rate stays 0% (target ≤ 2%), and automatic merges are unchanged at 40 of 107.

### By reason, pooled over DEV

| Reason | Gold | Pairs | Merged | Asked before → after |
|---|---|---|---|---|
| cross_source | same | 53 | 31 | 9 → **22** (all 53 now reach the user) |
| personal_address | same | 12 | 0 | 6 → **9** |
| first_name | same | 18 | 4 | 12 → 12 |
| initials | same | 12 | 0 | 10 → 10 |
| nickname | same | 12 | 5 | 0 → 0 |
| name_collision | different | 19 | 0 | 11 → **19** |
| different_person | different | 36 | 0 | 0 → 0 |
| role_mailbox | different | 18 | 0 | 0 → 0 |

### The cost: more asks, some about two people

| World | Questions (feed items) before → after | Open review pairs before → after | Different-person pairs asked before → after |
|---|---|---|---|
| DEV-01 | 8 → 10 | 457 → 532 | 4 → 9 of 27 |
| DEV-02 | 11 → 11 | 586 → 622 | 4 → 6 of 24 |
| DEV-03 | 7 → 12 | 487 → 536 | 3 → 4 of 22 |
| **DEV pooled** | **26 → 33** | **1,530 → 1,690** | **11 → 19 of 73** |

- **Against the daily insight budget (REQ-4.8-05).** Identity questions count toward the Balanced mode's 10 new feed items per rolling 24 hours. On DEV, before → after, 28 → 37 questions reached the feed over the replays (DEV-01 9 → 12, DEV-02 12 → 13, DEV-03 7 → 12). They were spread over 20 → 29 days, at most 4 → 3 in any 24 hours, and none came after a day's first 10. After the change, identity questions use at most 3 of a day's 10. These counts include questions later withdrawn when their pairs joined another question (2 → 4).
- **What the new asks about two people are.** All of them are `name_collision` pairs: two real people with the same full name, such as DEV-01's two "Ali Khan"s, a student and a TA.
- **Why the guard lets them through.** The guard holds a name back only once the two are known to be different. In these replays the two Ali Khans' own pair is still an open question (the M3-22b new-address ask), so nothing says they differ yet.
- **Why not a stricter guard.** One that blocked any name two address-holding people share would also block a person with a second, personal address (DEV-01's Zara Hussain), and DEV-01 would fall below 0.85 again.
- **What the user sees.** The asks are declined in scoring, never merged. To the user they are "Is this Ali Khan the same as Ali Khan <ali.khan.ta@…>?", grouped into one question per cluster.
- **Run-to-run variation.** Open review pairs vary by about ±10 between identical runs: 521 and 532 on DEV-01 on the same code. F1, recall and the asked counts do not vary.

## E21, E19 and the suites

- **E21:** the MVP 2 real run (`python -m autonoetic_eval.mvp2 --server`, scripted models) still has 0 brief misattributions on DEV-01..03, and none of its 305 numbers per world changed.
- **E19:** the MVP 3 model-free run has 841 / 848 / 841 numbers, none changed. E19's useful rate is 1.0 for condition D on each world, with the same values per condition as before.
- **Suites:**
  - backend unit: 1451 passed;
  - contacts, identity (all six files) and isolation integration: 220 passed;
  - eval package: 215 passed;
  - ruff, format and mypy: clean.

## What is left

14 true pairs are neither merged nor asked. Each has a short or informal name on one side:

- **Nicknames, 7** ("Mimi" for Maryam, "Zee", "Lena", "Vik"): no general rule covers them without a per-name table.
- **Personal addresses, 3:** the second address is beside a first name or a name in an email body, with no shared context.
- **First names, 2, and initials, 2:** the short name is beside a full name that appears only in a document, with no shared context.

E04 on VAL is measured once, in the held-out run after this lands.

Files:
- `before/results.json`, `before/report.md`
- `after/results.json`, `after/report.md`

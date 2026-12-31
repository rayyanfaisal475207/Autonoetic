# M3-22b on DEV: E04 with asks per cluster and the new-address ask

2026-12-31. This is the model-free E04 run (`python -m autonoetic_eval.mvp2.e04`) on DEV-01..03 only, against a local PostgreSQL and Chroma, before and after M3-22b. Both runs use the scoring decided on 2026-12-23: an accepted ask counts as a merge, and an ask about two different people is declined, never a false merge. VAL and TEST were not run.

- **Before:** `250ec2d` (main). The numbers match G7 (b) exactly ([gate4-g7-dev-e04-asks](../gate4-g7-dev-e04-asks/README.md)).
- **After:** this branch. The `git_sha` in `after/results.json` reads `250ec2d` because the run was made on the branch's working tree before its commit.

## What changed

All of these are general rules, with no per-name or per-document rules (decision M3-23 item 1, option (a)). REQ-4.8-03 is unchanged: none of the new cases can be merged automatically. Each can only become a question for the user.

1. **Short names reach review.** A first name, or initials with a surname ("Usman", "U. Tariq"), beside a known full name, when the two share context. The rule is `features.short_form` and policy reason `REVIEW_SHORT_NAME`. Before, these scored 0.5 at most (no name-similarity term, since name keys are token-sorted) and fell below the review band. Without shared context they stay separate. Nicknames ("Mimi" for Maryam) are not covered: matching them would need a per-name table.
2. **The new-address ask.** This is the parked `wip/identity-new-address-ask` (d131592), brought onto main. From a Gmail, Calendar, .eml or Drive header, a known person's full name with an address that person does not have yet becomes a question even without context.
3. **One question per cluster.** Open review pairs that join the same entities, directly or through one another, are one question with one insight-feed item, not one item per pair. The item moves to another open pair of the question when its pair is answered, and closes with the question's last pair. `GET /identity-review` gives each pair its `question_id`. The existing limits are kept: 25 candidates per mention, the review bands, the "Not sure" suppression and the insight budget.
4. **The eval reports asks beside E04.** For each world it reports the questions open at the end of the replay (unread feed items), the open review pairs behind them, and questions per gold same-person pair.

## Results

| World | E04 F1 before | E04 F1 after | Precision | False merges | Merged + asked, of true pairs (before → after) |
|---|---|---|---|---|---|
| DEV-01 | 0.465 | **0.731** | 1.000 | 0 | 8 + 2 → 8 + 11 of 33 |
| DEV-02 | 0.667 | **0.857** | 1.000 | 0 | 16 + 2 → 16 + 11 of 36 |
| DEV-03 | 0.754 | **0.899** | 1.000 | 0 | 16 + 7 → 16 + 15 of 38 |
| **DEV pooled** | **0.646** | **0.837** | 1.000 | 0 | 40 + 11 → 40 + 37 of 107 |

Pooled F1 is computed from the summed world counts. Precision is 1.0 everywhere, so F1 follows from recall: 51/107 before and 77/107 after. Against the target of pairwise F1 ≥ 0.85, DEV-02 and DEV-03 meet it, DEV-01 does not, and pooled DEV misses it narrowly (0.837).

### The cost of asking

| World | Questions before (one per open pair) | Questions after | Open review pairs after | Questions per true pair, after |
|---|---|---|---|---|
| DEV-01 | 394 | 8 | 468 | 0.24 |
| DEV-02 | 500 | 11 | 586 | 0.31 |
| DEV-03 | 392 | 7 | 487 | 0.18 |
| **DEV pooled** | **1,286** | **26** | **1,541** | **0.24** |

- **Before:** each open pair had its own feed item, so the "before" questions equal that run's open review pairs.
- **After:** asking more adds 249 open pairs over DEV (1,286 → 1,541). The questions the user is sent fall from 1,286 to 26.
- **Question size:** the questions are large, about 60 pairs each on average. Pairs from model-extracted names chain together through shared name words, so one question can span several people. The 26 questions count notifications, not the pairs a user would work through: those are the 1,541 open pairs.

### By reason, pooled over DEV (gold same-person pairs)

| Reason | Pairs | Merged | Asked before | Asked after |
|---|---|---|---|---|
| cross_source | 53 | 31 | 9 | 9 |
| first_name | 18 | 4 | 0 | 12 |
| initials | 12 | 0 | 2 | 10 |
| nickname | 12 | 5 | 0 | 0 |
| personal_address | 12 | 0 | 0 | 6 |

## What is left

- **30 true pairs** are still neither merged nor asked. In every one of them, at least one side is a name found in text.
  - **Cross-source pairs, 13:** 11 put a header, attendee or Drive-owner address beside a name extracted from a document or a Drive file, and 2 are two names in text. Without shared context, policy keeps these separate.
  - **Nicknames, 7:** no general rule covers them.
  - **Personal-address pairs, 6:** the new address is beside a document name (3), a first name (2) or a name in an email body (1). The new-address rule needs a header on the mention's side.
  - **First names, 2, and initials, 2:** the short name is beside a full name that is itself only in a document.
- **Next decision for the team:** keep the 0.85 target or lower it, now that this DEV number is in.

Files:
- `before/results.json`, `before/report.md`
- `after/results.json`, `after/report.md`

Both runs are model-free; no host was used.

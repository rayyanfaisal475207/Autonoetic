# E04 entity resolution on the identity tables (model-free)

Dataset `datasets-mvp2-v0.1.0-dev.1`, code `eeca3b17d75f622d6bc50f27a3d6971f4176b00c`, identity policy `identity-policy-v1.2`. Each world replayed through the product (documents, calendar, Gmail and Drive on the mock provider; connector headers plus scripted extraction; no model), then DS5a `identity_gold` scored on the identity tables. Targets (mvp2/README.md §8 MVP2 1, §12; provisional): false-merge rate ≤ 2%, pairwise F1 ≥ 0.85.

| World | Pairs | Pairwise P / R / F1 | B-cubed P / R / F1 | False merges | Band accuracy | Name-exact F1 (false merges) | Targets |
|---|---|---|---|---|---|---|---|
| dev-01 | 60 | 1.000 / 0.788 / 0.881 | 1.000 / 0.474 / 0.643 | 0 (0.0%) | 48.3% | 0.600 (33.3%) | met |
| dev-02 | 60 | 1.000 / 0.889 / 0.941 | 1.000 / 0.593 / 0.744 | 0 (0.0%) | 61.7% | 0.667 (25.0%) | met |
| dev-03 | 60 | 1.000 / 0.921 / 0.959 | 1.000 / 0.533 / 0.696 | 0 (0.0%) | 61.7% | 0.708 (18.2%) | met |

Not a target, a diagnostic: of the gold same-person pairs, how many were merged or put to the user in review.

- dev-01: 8 merged + 18 asked of 33 (78.8%); 9 of 27 different-person pairs asked about (declined, never merged); 532 review questions open at the end of the replay
- dev-02: 16 merged + 16 asked of 36 (88.9%); 6 of 24 different-person pairs asked about (declined, never merged); 622 review questions open at the end of the replay
- dev-03: 16 merged + 19 asked of 38 (92.1%); 4 of 22 different-person pairs asked about (declined, never merged); 536 review questions open at the end of the replay

## Asks beside E04

The cost of counting an accepted ask as a merge: the questions open for the user at the end of the replay (insight-feed items) and the review pairs behind them.

| World | Questions | Open review pairs | Same-person pairs | Questions per pair |
|---|---|---|---|---|
| dev-01 | 10 | 532 | 33 | 0.30 |
| dev-02 | 11 | 622 | 36 | 0.31 |
| dev-03 | 12 | 536 | 38 | 0.32 |

Against the insight budget (identity questions count toward it, REQ-4.8-05):

- dev-01: 12 questions over 10 days; at most 3 in any 24 hours against balanced's 10 a day; 0 past a day's budget
- dev-02: 13 questions over 10 days; at most 3 in any 24 hours against balanced's 10 a day; 0 past a day's budget
- dev-03: 12 questions over 9 days; at most 3 in any 24 hours against balanced's 10 a day; 0 past a day's budget

## By DS5a reason

| World | Reason | Gold | Pairs | Merged | Asked | Unscored |
|---|---|---|---|---|---|---|
| dev-01 | cross_source | same, merge | 15 | 7 | 8 | 0 |
| dev-01 | different_person | different, distinct | 12 | 0 | 0 | 0 |
| dev-01 | first_name | same, merge | 6 | 1 | 4 | 0 |
| dev-01 | initials | same, merge | 4 | 0 | 3 | 0 |
| dev-01 | name_collision | different, distinct | 9 | 0 | 9 | 0 |
| dev-01 | nickname | same, merge | 4 | 0 | 0 | 0 |
| dev-01 | personal_address | same, ask_user | 4 | 0 | 3 | 0 |
| dev-01 | role_mailbox | different, distinct | 6 | 0 | 0 | 0 |
| dev-02 | cross_source | same, merge | 18 | 12 | 6 | 0 |
| dev-02 | different_person | different, distinct | 12 | 0 | 0 | 0 |
| dev-02 | first_name | same, merge | 6 | 1 | 4 | 0 |
| dev-02 | initials | same, merge | 4 | 0 | 3 | 0 |
| dev-02 | name_collision | different, distinct | 6 | 0 | 6 | 0 |
| dev-02 | nickname | same, merge | 4 | 3 | 0 | 0 |
| dev-02 | personal_address | same, ask_user | 4 | 0 | 3 | 0 |
| dev-02 | role_mailbox | different, distinct | 6 | 0 | 0 | 0 |
| dev-03 | cross_source | same, merge | 20 | 12 | 8 | 0 |
| dev-03 | different_person | different, distinct | 12 | 0 | 0 | 0 |
| dev-03 | first_name | same, merge | 6 | 2 | 4 | 0 |
| dev-03 | initials | same, merge | 4 | 0 | 4 | 0 |
| dev-03 | name_collision | different, distinct | 4 | 0 | 4 | 0 |
| dev-03 | nickname | same, merge | 4 | 2 | 0 | 0 |
| dev-03 | personal_address | same, ask_user | 4 | 0 | 3 | 0 |
| dev-03 | role_mailbox | different, distinct | 6 | 0 | 0 | 0 |

## Mentions the identity tables don't hold

- dev-01: 43 found, 0 missing 
- dev-02: 45 found, 0 missing 
- dev-03: 42 found, 0 missing 

# Gold-set sizes (mvp2/README.md §5.6)

Written by `python -m autonoetic_worldgen.gold_report` (DVC stage `gold-sizes`) from the built worlds; don't edit it by hand. Each world's `build-google` checks its own share; this report checks the totals.

| World | `mvp2/manifest.json` SHA-256 | Generator |
|---|---|---|
| DEV-01 | `f8e9bf7fa1c4…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| DEV-02 | `9273f53a9a53…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-01 | `c9b9914d2047…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| DEV-03 | `0dbb6139c55f…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-02 | `92871ce63d07…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-03 | `e615670eded5…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-04 | `bd2f76e60356…` | 0.3.0 (MVP 2 renderer 0.1.0) |

## Sizes

| Gold set | Unit | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | VAL-03 | VAL-04 | Total | Target | Met |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity_gold | mention pairs | 60 | 60 | 60 | 60 | 60 | 60 | 60 | 420 | 420 (≥ 60 per world) | yes |
| DS5b relation gold | relations | 50 | 48 | 46 | 65 | 66 | 66 | 63 | 404 | 280 (≥ 40 per world) | yes |
| DS6a meeting gold | scenarios | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 56 | 56 (≥ 8 per world) | yes |
| DS6b conflict set | planted conflicts | 12 | 14 | 10 | 12 | 11 | 11 | 10 | 80 | 56 (≥ 8 per world) | yes |
| DS6c forgetting set | cases | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 84 | 84 (≥ 12 per world) | yes |
| DS6d longitudinal set | cases | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 84 | 84 (≥ 12 per world) | yes |
| DS6e reranking pairs | repeated-query pairs | 10 | 10 | 10 | 10 | 10 | 10 | 10 | 70 | 70 (≥ 10 per world) | yes |
| DS2 extension (email) | claim, commitment and date spans | 64 | 61 | 63 | 133 | 134 | 133 | 132 | 720 | 700 | yes |

## Breakdown

- **DS5a identity_gold**: reasons: cross_source 136, different_person 84, first_name 42, initials 23, name_collision 40, nickname 26, personal_address 28, role_mailbox 41; same person 255, different 165; bands: ask_user 28, distinct 165, merge 227
- **DS5b relation gold**: status: current 342, former 24, possible 38; predicates: commitment 274, member_of 3, supervised_by 78, works_on 49
- **DS6a meeting gold**: complexity: high 14, low 21, medium 21; 168 counterfactual variants (deadline_changed 56, gmail_disconnected 56, namesake_attendee 56); 224 scenario rows with their variants
- **DS6b conflict set**: reason codes: authority 42, disputed 7, recency 17, user_correction 14; expected: choose_and_explain 73, clarify 7
- **DS6c forgetting set**: kinds: current 21, false_premise 21, historical 21, trajectory 21; expected: abstain 5, answer 79
- **DS6d longitudinal set**: learned from: calendar 2, document 28, drive 28, gmail 26; sessions between learning and asking: 2 84
- **DS6e reranking pairs**: 419 graded items, relevance: 0 150, 1 124, 2 145
- **DS2 extension (email)**: kinds: claim 155, commitment 224, date 341, entity 113 (entity spans are gold but not counted); 345 fetched messages; targets 60 per existing world, 130 per new world (DEV-03, VAL-02, VAL-03, VAL-04)

## Double annotation (20% where §5.6 lists it)

The samples are the rows of each world's audit sheets (`datasets/audit/<world>/`). People fill them; `audit-score-google` records agreement.

| Gold set | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | VAL-03 | VAL-04 | Total | Share | Sheet |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity_gold | 15 of 60 | 16 of 60 | 16 of 60 | 15 of 60 | 15 of 60 | 17 of 60 | 17 of 60 | 111 of 420 | 26% | `mvp2-identity.csv`: annotators A and B, then the agreed final column; Cohen's kappa |
| DS5b relation gold | 11 of 50 | 11 of 48 | 10 of 46 | 14 of 65 | 15 of 66 | 14 of 66 | 14 of 63 | 89 of 404 | 22% | `mvp2-relations.csv`: annotators A and B, then the agreed final column; Cohen's kappa |
| DS6a meeting gold (high complexity) | 8 of 32 | 8 of 32 | 8 of 32 | 8 of 32 | 8 of 32 | 8 of 32 | 8 of 32 | 56 of 224 | 25% | `mvp2-meetings.csv`: reviewers A and B for every high-complexity row (base and variants), then the agreed final column; one reviewer for the others |
| DS2 extension (email) | 17 of 84 | 14 of 70 | 17 of 80 | 32 of 158 | 32 of 151 | 30 of 146 | 29 of 144 | 171 of 833 | 21% | `mvp2-ds2-spans.csv` and `mvp2-ds2-messages.csv`: annotators A and B, then the agreed final columns; Cohen's kappa |

## Result

Every §5.6 size is met.

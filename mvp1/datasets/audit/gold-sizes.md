# Gold-set sizes (mvp2/README.md §5.6)

Written by `python -m autonoetic_worldgen.gold_report` (DVC stage `gold-sizes`) from the built worlds; don't edit it by hand. Each world's `build-google` checks its own share; this report checks the totals.

| World | `mvp2/manifest.json` SHA-256 | Generator |
|---|---|---|
| DEV-01 | `2f03ea58dd00…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| DEV-02 | `cc214473cbc4…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-01 | `a0f7a9d413b1…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| DEV-03 | `36ca4be33ebc…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-02 | `305cc1cd1b39…` | 0.3.0 (MVP 2 renderer 0.1.0) |

## Sizes

| Gold set | Unit | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | Total | Target | Met |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity_gold | mention pairs | 60 | 60 | 60 | 60 | 60 | 300 | 300 (≥ 60 per world) | yes |
| DS5b relation gold | relations | 50 | 48 | 46 | 65 | 66 | 275 | 200 (≥ 40 per world) | yes |
| DS6a meeting gold | scenarios | 8 | 8 | 8 | 8 | 8 | 40 | 40 (≥ 8 per world) | yes |
| DS6b conflict set | planted conflicts | 12 | 14 | 10 | 12 | 11 | 59 | 40 (≥ 8 per world) | yes |
| DS6c forgetting set | cases | 12 | 12 | 12 | 12 | 12 | 60 | 60 (≥ 12 per world) | yes |
| DS6d longitudinal set | cases | 12 | 12 | 12 | 12 | 12 | 60 | 60 (≥ 12 per world) | yes |
| DS6e reranking pairs | repeated-query pairs | 10 | 10 | 10 | 10 | 10 | 50 | 50 (≥ 10 per world) | yes |
| DS2 extension (email) | claim, commitment and date spans | 64 | 61 | 63 | 133 | 134 | 455 | 440 | yes |

## Breakdown

- **DS5a identity_gold**: reasons: cross_source 94, different_person 60, first_name 30, initials 20, name_collision 28, nickname 19, personal_address 20, role_mailbox 29; same person 183, different 117; bands: ask_user 20, distinct 117, merge 163
- **DS5b relation gold**: status: current 229, former 18, possible 28; predicates: commitment 184, member_of 3, supervised_by 54, works_on 34
- **DS6a meeting gold**: complexity: high 10, low 15, medium 15; 120 counterfactual variants (deadline_changed 40, gmail_disconnected 40, namesake_attendee 40); 160 scenario rows with their variants
- **DS6b conflict set**: reason codes: authority 32, disputed 5, recency 12, user_correction 10; expected: choose_and_explain 54, clarify 5
- **DS6c forgetting set**: kinds: current 15, false_premise 15, historical 15, trajectory 15; expected: abstain 4, answer 56
- **DS6d longitudinal set**: learned from: calendar 2, document 20, drive 20, gmail 18; sessions between learning and asking: 2 60
- **DS6e reranking pairs**: 327 graded items, relevance: 0 156, 1 71, 2 100
- **DS2 extension (email)**: kinds: claim 91, commitment 146, date 218, entity 88 (entity spans are gold but not counted); 244 fetched messages; targets 60 per existing world, 130 per new world (DEV-03, VAL-02)

## Double annotation (20% where §5.6 lists it)

The samples are the rows of each world's audit sheets (`datasets/audit/<world>/`). People fill them; `audit-score-google` records agreement.

| Gold set | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | Total | Share | Sheet |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity_gold | 15 of 60 | 16 of 60 | 16 of 60 | 15 of 60 | 15 of 60 | 77 of 300 | 26% | `mvp2-identity.csv`: annotators A and B, then the agreed final column; Cohen's kappa |
| DS5b relation gold | 11 of 50 | 11 of 48 | 10 of 46 | 14 of 65 | 15 of 66 | 61 of 275 | 22% | `mvp2-relations.csv`: annotators A and B, then the agreed final column; Cohen's kappa |
| DS6a meeting gold (high complexity) | 8 of 32 | 8 of 32 | 8 of 32 | 8 of 32 | 8 of 32 | 40 of 160 | 25% | `mvp2-meetings.csv`: reviewers A and B for every high-complexity row (base and variants), then the agreed final column; one reviewer for the others |
| DS2 extension (email) | 17 of 84 | 14 of 70 | 17 of 80 | 32 of 158 | 32 of 151 | 112 of 543 | 21% | `mvp2-ds2-spans.csv` and `mvp2-ds2-messages.csv`: annotators A and B, then the agreed final columns; Cohen's kappa |

## Result

Every §5.6 size is met.

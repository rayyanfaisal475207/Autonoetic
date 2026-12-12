# Gold-set sizes (mvp2/README.md §5.6)

Written by `python -m autonoetic_worldgen.gold_report` (DVC stage `gold-sizes`) from the built worlds; don't edit it by hand. Each world's `build-google` checks its own share; this report checks the totals.

| World | `mvp2/manifest.json` SHA-256 | Generator |
|---|---|---|
| DEV-01 | `2d6027eff866…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| DEV-02 | `5069f5988206…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-01 | `871e204ec2ef…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| DEV-03 | `877bb44a139d…` | 0.3.0 (MVP 2 renderer 0.1.0) |
| VAL-02 | `a1cd90872df5…` | 0.3.0 (MVP 2 renderer 0.1.0) |

## Sizes

| Gold set | Unit | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | Total | Target | Met |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity_gold | mention pairs | 60 | 60 | 60 | 60 | 60 | 300 | 300 (≥ 60 per world) | yes |
| DS5b relation gold | relations | 46 | 48 | 40 | 41 | 40 | 215 | 200 (≥ 40 per world) | yes |

## Breakdown

- **DS5a identity_gold**: reasons: cross_source 94, different_person 60, first_name 30, initials 20, name_collision 28, nickname 19, personal_address 20, role_mailbox 29; same person 183, different 117; bands: ask_user 20, distinct 117, merge 163
- **DS5b relation gold**: status: current 169, former 18, possible 28; predicates: commitment 127, member_of 3, supervised_by 51, works_on 34

## Double annotation (20% where §5.6 lists it)

The samples are the rows of each world's audit sheets (`datasets/audit/<world>/`). People fill them; `audit-score-google` records agreement.

| Gold set | DEV-01 | DEV-02 | VAL-01 | DEV-03 | VAL-02 | Total | Share | Sheet |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| DS5a identity_gold | 15 of 60 | 16 of 60 | 16 of 60 | 15 of 60 | 15 of 60 | 77 of 300 | 26% | `mvp2-identity.csv`: annotators A and B, then the agreed final column; Cohen's kappa |
| DS5b relation gold | 10 of 46 | 11 of 48 | 9 of 40 | 9 of 41 | 10 of 40 | 49 of 215 | 23% | `mvp2-relations.csv`: annotators A and B, then the agreed final column; Cohen's kappa |

## Result

Every §5.6 size is met.

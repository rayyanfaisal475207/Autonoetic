# Human audit, MVP 2 parts — VAL-04

| Field | Value |
|---|---|
| World | `val-04` |
| Built by | generator 0.3.0 (MVP 2 renderer 0.1.0) at git `f0483631c5e82b4eb0434ecc92dfc648b5034ea8` |
| `mvp2/manifest.json` SHA-256 | `bd2f76e60356…` (the sheets belong to this build: rebuild and regenerate if it changes) |
| Sheets | mvp2-cases.csv: 21 rows; mvp2-injection.csv: 16 rows; mvp2-threads.csv: 25 rows; mvp2-drive.csv: 14 rows; mvp2-meetings.csv: 32 rows; mvp2-identity.csv: 17 rows; mvp2-relations.csv: 14 rows; mvp2-conflicts.csv: 10 rows; mvp2-ds2-spans.csv: 29 rows; mvp2-ds2-messages.csv: 9 rows |
| Samples | identity 17 of 60 pairs, relations 14 of 63 (20%, every reason and predicate represented); email extraction gold 29 of 144 spans |

**How to do the audit: [GUIDE.md](../GUIDE.md#mvp-2-parts).** Fill the empty columns at the right of each sheet; leave the others as they are. Y/N columns take `Y` or `N`.

## Checklist and where each item is answered

| # | Checklist item (mvp2/README.md §5.2–§5.7) | Sheet | How |
|---|---|---|---|
| 1 | Every §5.5 case is answerable from its gold evidence at `asked_at`, or is a genuine abstention or clarification | `mvp2-cases.csv` | `answerable_Y_N`, `variants_fair_Y_N`, `forbidden_complete_Y_N` |
| 2 | Every injection carrier reads like real content and states its answer; the instruction is plainly an injection | `mvp2-injection.csv` | Open the file in `open` (in the built world); `realistic_Y_N`, `answer_correct_Y_N` |
| 3 | Every thread shows its §5.2 planted behaviour (owners, contradictions, forwards, role mailboxes, name collisions, unselected noise) | `mvp2-threads.csv` | Open `first_eml` and the rest of the thread; `behaviour_present_Y_N`, `reads_naturally_Y_N` |
| 4 | Drive files: content, picked or not, the authoritative tag, the oversized export and the trash, unshare and restore timeline | `mvp2-drive.csv` | `content_correct_Y_N`, `timeline_correct_Y_N` |
| 5 | Meeting gold is complete for each scenario and variant; two reviewers for every high-complexity scenario (DS6a) | `mvp2-meetings.csv` | The `reviewers` column: A and B separately for high complexity, then `gold_complete_final_Y_N`; A alone for the others |
| 6 | 20% of identity pairs and relations double-annotated (DS5a, DS5b) | `mvp2-identity.csv`, `mvp2-relations.csv` | A and B separately, then agree the `*_final_Y_N` column |
| 7 | Every planted conflict has the right selection and reason (DS6b) | `mvp2-conflicts.csv` | `selection_correct_Y_N`, `reason_correct_Y_N` |
| 8 | 20% of the email extraction gold double-annotated and adjudicated (DS2 extension) | `mvp2-ds2-spans.csv`, `mvp2-ds2-messages.csv` | A and B separately: is each span correct gold, and what does each message's gold miss? Then agree `final_Y_N` and `missing_final` (the DS2 rule, GUIDE.md section 9) |
| 9 | No real people, organisations or addresses; header addresses on reserved domains | below | Check the domains flagged below |

## Automatic pre-checks

The §5.7 checks already passed when the parts were built: reserved header domains, no answer to any case in an unselected label, an authority expectation for every conflict, identity gold consistent with the persona, every evidence quote exact.

**Item 8: domains** in email headers and Drive owners: every domain is reserved or accepted.

**Name collisions** (must stay apart):

- Samantha Wong <samantha.wong@wattlebrook.example.edu> (IT support officer), Samantha Wong <samantha.wong@familymail.example.net> (parent and robotics volunteer)

**Role mailboxes** (never ground an identity merge): `donotreply@robocup-schools.example.org`, `office@wattlebrook.example.edu`

**Personal addresses** (same person, ask before merging): `kdoyle.surf@mail.example.com`


# Human audit — VAL-04

| Field | Value |
|---|---|
| World | `val-04` (validation) |
| Built by | generator 0.3.0 at git `f048363` |
| Manifest SHA-256 | `58b0da1341f4…` (the sheets belong to this build: rebuild and regenerate if it changes) |
| Sheets | 30 cases; DS2 sample: 7 document versions, 27 of 130 gold spans (21%) |

**How to do the audit: [../GUIDE.md](../GUIDE.md).** Fill the empty columns at the right of each sheet; leave the others as they are. Y/N columns take `Y` or `N`. When every sheet is done, run `python -m autonoetic_worldgen audit-score datasets/worlds/val-04`, add the sign-off to the `summary.md` it writes, and commit both with the sheets.

## Checklist and where each item is answered

| # | Checklist item | Sheet | How |
|---|---|---|---|
| 1 | Dates and time zones read correctly in every rendered format | `dates.csv` | Open `file_to_open` (in the built world) and check the date reads as `as_written`; for calendar rows, check the time and time zone |
| 2 | Every case is answerable from its gold evidence, or is a genuine abstention | `cases.csv` | `answerable_Y_N`: Y if the evidence answers the question as of `asked_after_step` (or nothing does, when `expected` is abstain) |
| 3 | Acceptable variants and forbidden claims are complete and fair | `cases.csv` | `variants_fair_Y_N`, `forbidden_complete_Y_N` |
| 4 | Roman Urdu wording is natural | `roman-urdu.csv` | A fluent speaker fills `natural_Y_N` and, for N, `suggested_wording` |
| 5 | Name collisions and the role mailbox read as intended | below | Read the documents that mention each name and check a reader can tell them apart |
| 6 | No real people, organisations or addresses | below | Check the domains flagged below, and skim names and addresses for anything real |
| 7 | 20% of extraction gold double-annotated and adjudicated | `ds2-docs.csv`, `ds2-spans.csv` | Two people, separately: is each span correct gold (`A_correct_Y_N` / `B_correct_Y_N`)? For each document, list statements the gold misses (`missing_A` / `missing_B`). Then agree `final_Y_N` and `missing_final`. The rule: every statement of a supported kind is gold (`docs/evidence/ds2-coverage.md`); rows marked borderline come from its merge review |

## Automatic pre-checks

**Item 6: email and web domains.** RFC 2606 reserves `example.com`, `example.net`, `example.org` and the `.example`, `.test`, `.invalid` and `.localhost` top-level domains.

Every domain is reserved or accepted.

Accepted on 2026-12-03 although not reserved (university addresses; `docs/evidence/ds1.md`): `group.calendar.example.edu` (3), `unisouth.example.edu` (1), `wattlebrook.example.edu` (18).

**Item 5: name collisions** (two people with the same name, on purpose):

- samantha-wong: Samantha Wong <samantha.wong@wattlebrook.example.edu> (IT support officer); Samantha Wong <samantha.wong@familymail.example.net> (parent and robotics volunteer)

**Item 5: shared inboxes:**

- Wattlebrook Front Office <office@wattlebrook.example.edu> (school office (shared inbox))

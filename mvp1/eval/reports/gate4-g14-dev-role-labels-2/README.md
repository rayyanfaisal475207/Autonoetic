# G14: E05 on DEV, role claims keep the role label

2026-12-24. A model-free replay of the three DEV worlds on cached extraction (`--parts graph`). It measures `798aa98`: a role claim takes the label written before the person as its qualifier ("Instructor: Dr. X" gives `instructor`).

    python -m autonoetic_eval.mvp2.real_model <dev-01..03> --server <pg> --chroma-url <chroma> --cache-dir <cache> --parts graph --out-dir eval/reports/gate4-g14-dev-role-labels-2

## Why

Of the 58 relations G9 got wrong, the kinds were:

- 27 commitments with no gold relation;
- 19 with an end the graph could not name;
- 11 whose qualifier was missing;
- 2 written backwards.

The 11 were all role claims, for example `cs401 supervised_by dr-imran`, where the gold says `instructor`. DS2's relations keep the role's label, and the roles step dropped it. A guard against a relation from an entity to itself was already in place (`extraction/service.py`, `self_relation`), so that cause listed in the plan was not open.

## Rule

- The label comes from the claim's own quote. It must stand at the start of a line, sentence, clause or table cell and end in a colon right before the person. It is at most six words on one line.
- Two kinds of label are not roles:
  - a label naming a list (`Attendees:`, `Team:`);
  - a label only restating the predicate (`Supervisor:` on `supervised_by`; a subject's main supervisor has no qualifier in DS2).
- A qualifier the model gave is kept.

## Results (DEV, three worlds pooled)

| E05 | G9 (`gate4-g9-dev-final`) | First rule (`gate4-g14-dev-role-labels`) | **This run** | Target |
|---|---|---|---|---|
| Precision | 0.603 (88 of 146) | 0.610 (94 of 154) | **0.627** (96 of 153) | ≥ 0.8, not met |
| Recall | 0.540 | 0.577 | **0.589** | |
| Status accuracy (per world) | 0.50, 0.50, 0.60 | 0.52, 0.52, 0.63 | 0.52, 0.52, 0.65 | |

**Case by case**, the first rule:

- gained 8: instructor ×4, client sponsor, sponsor, project manager, client product owner;
- lost 2: a main supervisor labelled `supervisor`.

Not counting "Supervisor:" as a label won the 2 back. The other new rows in the diff are ends the graph cannot name; their ids change between runs, so they are no real change.

**What is left** (about 57 rows):

- **Commitments without a gold relation (27).** These are the biggest share. The world model keeps every commitment as a relation, while DS5b keeps only those its annotators listed. Some are the user's own small to-dos ("meet an hour early").
- **Unnamed ends (about 19).** The graph cannot name an end; G12's subject and alias work is the lever.
- **Working-role labels without the subject's name.** The gold writes `CloudForge account manager` where the text's label says `Account manager:`. The rule keeps what the text says.

Files: [results.json](results.json). The host's address and key are not in it.

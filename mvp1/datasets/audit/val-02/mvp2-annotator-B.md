# MVP 2 annotation — VAL-02 — Annotator B

You are **annotator B** for VAL-02. Annotator A fills the same rows separately. The agreement (Cohen's kappa) only means something if neither of you sees the other's answers, so:

- Work in **your own copy** of each sheet, kept **outside the repository** (for example `Documents\autonoetic-annotation\val-02\`), named with your letter: `mvp2-identity.B.csv` and so on. Never commit it.
- Fill **only the `B` columns** below. Don't open annotator A's copy, and don't discuss rows, until you have both handed in.

## Before you start

From `D:\Autonoetic\mvp1`, after `git pull`, fetch the exact files these sheets were made from (Google Drive for Desktop must show the team folder synced; section 3 of the [audit guide](../GUIDE.md) explains the editor settings):

```powershell
dvc pull
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen verify-google datasets/worlds/val-02
```

`verify-google` must report every file matching. If it doesn't, stop and tell the team: the sheets belong to the build whose `mvp2/manifest.json` SHA-256 starts `305cc1cd1b39` (`mvp2-README.md`).

## Your rows

| Sheet | Rows | Your columns | How to judge |
|---|---|---|---|
| `mvp2-identity.csv` | 15 | `same_B_Y_N` (and `comment` for an N) | Are the two mentions the same person? Read the messages; initials and nicknames count ([guide](../GUIDE.md#mvp-2-parts)) |
| `mvp2-relations.csv` | 15 | `correct_B_Y_N` (and `comment` for an N) | Is the relation right, with the right status (current, former, possible) and valid time? |
| `mvp2-meetings.csv` | 8 | `gold_complete_B_Y_N` (and `comment` for an N) | Only the rows whose `reviewers` column says `A and B` (the high-complexity scenarios and their variants); leave the others blank: is each brief section complete and correct for that variant at `as_of`, and are the forbidden claims the right ones? |
| `mvp2-ds2-spans.csv` | 32 | `B_correct_Y_N`, `B_note` | Is each span correct gold under the DS2 rule ([guide section 9](../GUIDE.md#9-ds2-double-annotation-ds2-spanscsv-and-ds2-docscsv-item-7))? Read the message's new text in `transcript` |
| `mvp2-ds2-messages.csv` | 16 | `missing_B` | What gold does each message miss? One per line: `"exact text" → kind / predicate → value` |
| `ds2-spans.csv` (MVP 1 part) | 30 | `B_correct_Y_N`, `B_note` | The same DS2 rule, on the documents (VAL-02 was built with all sources, so its MVP 1 extraction gold is double-annotated too) |
| `ds2-docs.csv` (MVP 1 part) | 7 | `missing_B` | What gold does each document miss? Decide the `borderline` rows on the rule |

Y/N columns take `Y` or `N`. Every `N` needs a note saying what is wrong and what it should be. Don't edit, sort or delete rows.

## When you are done

1. Give your copy to the person merging (either of you, after **both** have handed in). They copy the A and B columns into the shared sheets in this folder.
2. Adjudicate together: fill the `*_final_Y_N` columns, `final_Y_N` / `final_note` and `missing_final`, writing why when you disagreed.
3. Score (from `D:\Autonoetic\mvp1`):

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-score-google datasets/worlds/val-02
```

   and, for the MVP 1 sheets:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-score datasets/worlds/val-02
```

   It writes `mvp2-summary.md` with the agreement and kappa per sheet and exits 0 only when every row is filled and adjudicated. Add the sign-off below the generated text ([guide section 10](../GUIDE.md#10-scoring-and-sign-off)).

The single-reviewer sheets (`mvp2-cases`, `mvp2-injection`, `mvp2-threads`, `mvp2-drive`, `mvp2-conflicts`) are the auditor's, not part of this blind annotation.

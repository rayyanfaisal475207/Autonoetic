# G13: claim F1 on DEV, status lines by layout

2026-12-24. A deterministic replay of saved model drafts (no model call) at `fdc461e`. The drafts are:

- DEV-01 and DEV-02 from the [MVP 1 record run](../mvp1-record-extraction/README.md);
- DEV-03 from [G10 (c)](../gate4-g10-dev03-e03/README.md).

The steps after the model are the current ones.

    python -m autonoetic_eval.extraction_eval <world> --replay <saved report> --out <file>

## Why

On DEV-03, the persona MVP 1 was never tuned on, the model found 0 of 6 project statuses. It skipped short status reports altogether, wrote a status as two `works_on` items, and clipped "approved by the programme director" to "approved". These are layout misses, not words of one document.

## Rules (all general, `extraction/status.py` and `extraction/spans.py`)

- **"Status:" lines.** A line labelled "Status:" ("Current/Overall/RAG status:") gives the status of the project the title or first line names. When the model listed no project and the title reads "<Name> Status Report", that name is added as a project, quoted from the text.
- **Project lines in a status report.** A line led by a project's name and a colon gives that project's status:
  - the project is a listed one of that name, or one whose name ends with it;
  - otherwise a short capitalised label becomes a project the model did not list;
  - report headers ("Risks:", "Next steps:") and role labels are not projects.
- **Status by its agent.** A status followed by "by <agent>" runs to the end of that phrase.
- **Qualifiers.** A qualifier that only restates the value, or a status qualifier that only names a period ("week 14"), is dropped. A project's statuses then share one key, and a newer status is seen against the older (E11 recency conflicts).

## Results

| Claim F1 (P, R) | Before (same drafts, earlier steps) | **After** | Target |
|---|---|---|---|
| DEV-01 | 0.826 (0.884, 0.775) | **0.831** (0.894, 0.775) | ≥ 0.75 |
| DEV-02 | 0.737 (0.857, 0.646) | **0.743** (0.875, 0.646) | ≥ 0.75 |
| DEV-03 | 0.705 (0.843, 0.606) | **0.756** (0.857, 0.676) | ≥ 0.75, **met** |

- **DEV-03:** 43 → 48 claims matched, false positives unchanged at 8.
- **DEV-01 and DEV-02:** one false positive fewer each, nothing lost.
- **Pooled DEV-01 and DEV-02:** 0.797 (was 0.791).

These are replays: a live run calls the model again and varies by a few claims (see G10 (b) against (c)). VAL-01 (0.588 at MVP 1) is not re-measured here; it runs once, at G9.

**Still missed on DEV-03:** `topic_of`, 13 of 18. These are amounts, sizes and scope in letters and briefs ("8 working days", "two years of service after graduation"). The model leaves them out, and no layout marks them.

Files: [replay-dev-01.json](replay-dev-01.json), [replay-dev-02.json](replay-dev-02.json), [extraction-dev-03.json](extraction-dev-03.json). The host's address and key are not in them.

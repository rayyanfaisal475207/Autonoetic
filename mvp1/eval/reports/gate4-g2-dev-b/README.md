# G2 (b) on DEV-01 and DEV-02: event facts re-anchored to their project

2026-12-22 21:12–21:40 UTC. The [G1 baseline](../gate4-g1-dev-a/README.md) extraction replayed **from the cache** once more (223 + 232 hits, no misses), so the model's output is the same as in G1 and [G2 (a)](../gate4-g2-dev-a/README.md). Nothing was sent to the model host. **The run stopped before DEV-03**: it had been started as a shell child process, and that process was killed. DEV-01 and DEV-02 are complete. The later all-rules re-run ([G2 (c)](../gate4-g2g5-dev-v2/README.md)) covers all three worlds.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `455f4b3`: G2 (a)'s code plus the owner-type rule (`3279eab`), the G5 brief changes and re-anchoring of event facts (`extraction/anchor.py`) |
| Not in this run | one fact per event date (`13433b7`), course-code anchoring (`b384dea`), the intention filter (`89a6d4e`) |
| Model, settings, data | as in G1 (cached) |

## Result

| World | E11 selection: G2 (a) → now | Commitment F1: G2 (a) → now |
|---|---|---|
| DEV-01 | 0.250 → 0.167 | 0.627 → 0.627 |
| DEV-02 | 0.071 → 0.071 | 0.441 → **0.471** |

- **E11, DEV-01:** re-anchoring puts the four CS-401 midterm conflicts (`x001`–`x004`) on one subject and qualifier (CS-401, "midterm"), but the model chose three predicates for one date: `event_time` from the outline, and `has_deadline` and a date-valued `project_status` from the notices. Each is its own fact, so no group forms. `x011`, settled in G2 (a), is split this way too. The rule that keeps one event's date as one fact (`13433b7`) was built from this.
- **E11, DEV-02:** the facts that stay apart are a project's name variants ("BLP" and "Brightline portal rebuild"; "NWS" and "NWS-14: Data Migration") and dates the model put on a person or a meeting ("Elena Petrova | has_deadline | migration", "Sprint 7 Retrospective | event_time | go-live"). An acronym alias is not built: no rule can tell that "BLP" stands for one project rather than another without the model.
- **Commitments, DEV-02:** the owner-type rule took out the room as an owner, so precision rose. DEV-02's precision (0.41) is still low: 13 of its stored commitments stand for no gold row, and four of them are reports, needs or states ("asked the agency again", "need access"). That is the intention filter (`89a6d4e`).

Files: [results.json](results.json) (DEV-01 and DEV-02). The host's address and key are not in it.

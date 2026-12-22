# G2 (a) and G4 on DEV: the same extraction, new world-state and owner rules

2026-12-22 21:00–21:15 UTC. The [G1 baseline](../gate4-g1-dev-a/README.md) replayed again on DEV-01..03 **from the same extraction cache**: every extraction call was a cache hit (223 + 232 + 250), so the model's output is exactly the baseline's. Only the product's deterministic steps after extraction changed. Nothing was sent to the model host.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `2491b40`: G6 (rating per version), G4 (an owner the words don't name stays a proposal), G2 (self-relations refused; course-code and name-prefix project aliases), and the E11 split-key diagnostic |
| Not in this run | the owner-type rule (`3279eab`), the brief changes (G5), re-anchoring |
| Model, settings, data | as in G1 (cached) |

## Result

| World | E11 selection: G1 → now | Commitment F1: G1 → now | Nobody named, owner given: G1 → now |
|---|---|---|---|
| DEV-01 | 0.167 → **0.250** | 0.597 → **0.627** | 1 → 0 |
| DEV-02 | 0.143 → 0.071 | 0.382 → **0.441** | 3 → 1 |
| DEV-03 | 0.167 → 0.167 | 0.739 → 0.739 | 0 → 0 |
| **DEV** | 0.158 → 0.158 (6 of 38) | 0.590 → **0.617** (70 of 108 gold rows; P 0.588, R 0.648) | 4 → 1 |

- **Commitments:** the unnamed-owner rule removed three of the four silent assignments. DEV-02's remaining one and DEV-01's room-as-owner are the next rule (`3279eab`).
- **E11:** DEV-01's `x011` is now detected and settled. DEV-02's `x010` (the flight time) went from detected to not. No changed rule touches it (its subject is "Edinburgh Airport", not a project); the cause is not yet checked. Where both gold values are stored, they are on different facts: the new `holding_keys` give the subject, predicate and qualifier of each:
  - an event's date or place on a hall, a person or a place: "Hall C-101 | event_time | final exam", "Ali Khan | has_deadline | midterm examination", "Canary Wharf office | event_time | steering meeting";
  - on the event itself: "Midterm examination | event_time";
  - qualifier variants of one event: "midterm", "midterm exam", "midterm examination".

  These are G2's re-anchoring rule, measured next ([G2 (b)](../gate4-g2-dev-b/README.md)).

Files: [results.json](results.json). The host's address and key are not in it.

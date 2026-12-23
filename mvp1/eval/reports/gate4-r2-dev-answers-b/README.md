# Round 2 (b) on DEV: a note for the value just before the current one (trial, not kept)

2026-12-24. The DEV answer parts (cases, forgetting, longitudinal; condition C), as in [round 2](../gate4-r2-dev-all/README.md), with one change on top of `ac9d6b2`. The change was this: a superseded fact version that the current version replaced was noted "superseded: the value just before the current one", instead of "an earlier value, no longer current". It was meant for DEV-02 f004: "What was the status of BLP, before it last changed?" now has two earlier versions (amber, then red) on one fact.

| Measure | Round 2 | **With the note** |
|---|---|---|
| E10 | 0.667 | 0.639 |
| False premise / historical / trajectory | 0.778 / 0.444 / 0.556 | 0.778 / 0.444 / 0.444 |
| E09 | 0.75 | 0.778 |
| Answer match, answered, behaviour | 0.647, 48, 0.917 | 0.647, 48, 0.917 |
| Shown unsupported, forbidden claims | 0.023, 2 | 0.023, 2 |

**f004 is still wrong.** The answer now reads "The BLP status before it last changed was red. The BLP status before it last changed was amber." The other history answers changed only in wording; the one trajectory difference (DEV-02 f007) is a different draft.

**Not kept.** The note did not fix the case it was for, and E10 is one case lower, within run-to-run spread. The change was dropped before it was pushed, so main never had it.

Files: [results.json](results.json). The host's address and key are not in it.

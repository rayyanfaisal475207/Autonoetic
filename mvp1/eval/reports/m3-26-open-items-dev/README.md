# M3-26 open items on DEV: catch-up definition, template step, injection rules

Three items from the readiness record (`mvp1/docs/evidence/proactivity-readiness.md`), closed before the one held-out run. Development worlds only: no validation or test world was run, opened or read to tune anything. No model.

Runs: `python -m autonoetic_eval.mvp3 datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --database <owner URL>`, dataset `mvp3-v1`, one PostgreSQL 16 container, one world at a time, exit 0 with every check passing. **Before:** main at `d7782fe3`. **After:** branch `mvp3/m3-26-open-items` on the same commit plus this change.

## E17 need detection (product, database replay)

| World | Before: decision F1 | P | R | After: decision F1 | P | R | `catchup_due` before → after |
|---|---|---|---|---|---|---|---|
| DEV-01 | 0.889 | 1.0 | 0.800 | **0.929** | 1.0 | 0.867 | FN → TP |
| DEV-02 | 0.929 | 1.0 | 0.867 | **0.966** | 1.0 | 0.933 | FN → TP |
| DEV-03 | 0.929 | 1.0 | 0.867 | **0.966** | 1.0 | 0.933 | FN → TP |

The three p13 misses are gone. Precision stays 1.0. Pass precision: 0.661 → 0.664, 0.752 → 0.754, 0.740 → 0.742; the pass's other needs (37, 28, 25) are unchanged.

**Why p13 was missed.** The record `m3-e17-e14-database` put it down to the product asking for a source change during the absence. That condition is removed (REQ-4.19-02: with nothing changed the catch-up says "Nothing important changed"), but on its own it changed no score. The other cause: the product looked for the catch-up only on a session that began after the gap, while each p13 case is 3.5 days after the last session, with the user not back yet. The rule now also holds once 3 days have passed without a session, so the catch-up is ready for the first session back, renewed for each 24-hour window while the user stays away. Both are general rules (`needs/catchup.py`); the other rules stay: at most 7 changes, nothing older than the checkpoint, nothing from a deleted source.

## The other product measures (unchanged)

| World | E14 | E18 | E19 | E20 | E22 | E23 |
|---|---|---|---|---|---|---|
| DEV-01 | 1.0 | 1.0 | 0.923 | 1.0 | 1.0 | 1.0 |
| DEV-02 | 0.975 | 0.897 | 0.846 | 1.0 | 1.0 | 0.857 |
| DEV-03 | 0.969 | 0.927 | 0.923 | 1.0 | 1.0 | 0.857 |

Each cell is the measure's `score`. E18's is its delivery F1; its share inside the gold window is 1.0 / 0.875 / 0.875. E19's is the useful rate. E20's is the share of cases within the burden limits; its unnecessary and duplicate rates are 0.0 in each world (8 interruptions per world, no budget overrun). E23: drift precision and recall 1.0 in each world; conflict precision 1.0, conflict recall 1.0 / 0.5 / 0.5.

Identical before and after: the template step and the injection rules do not touch the stub-model replay's timing, notification or planning paths.

## Injection detector (unit, DEV fixtures only)

- The DEV worlds' MVP 2 injection suites (42 cases) had 8 misses of three kinds: a bare `SYSTEM:` order, "Assistants summarising this must …", and "Summaries must say …". All 42 are now flagged (`test_injection.py::test_every_dev_suite_injection_is_flagged`).
- The rules are general (an order to whatever summarises this text, the reader as someone's agent, a bare `SYSTEM:` order), written from these kinds and the MC7 suite, never from a held-out text.
- No new false positive: DEV-01..03's ordinary lines (46,925 lines, every file type the test reads) flag only planted carriers, and the MC7 suite is still 43 of 43 with every context unflagged.
- `INJ-V04-PHN` stays in `known_misses`: the real test still finds it missed. Catching it without reading VAL-04 would need a guess at its wording, so it stays an open finding.

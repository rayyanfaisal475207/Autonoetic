# Z3 round 2: brief v2 with the prompt rule only, on DEV (superseded)

2026-12-14 22:41–22:50 PKT (17:41–17:50 UTC). The first DEV run of `brief` v2 and `judge_brief` v2 on the 64 DEV meeting scenario instances, as [the v1 scorecard](../mvp2-z3-brief-scorecard-dev/README.md) ran them. In this run brief v2 was **the prompt rule only**. It was superseded the same evening by brief v2 with the composer guard: [mvp2-z3-brief-v2-dev](../mvp2-z3-brief-v2-dev/README.md).

    uv run --env-file brief.env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard datasets/worlds/dev-01 datasets/worlds/dev-02 --structured --brief-version 2 --judge-version 2 --out eval/reports/mvp2-z3-brief-v2-dev/scorecard.json

(The folder was renamed afterwards. [run.diffstat](run.diffstat) also lists the relations v2 work, which was uncommitted at the time and doesn't touch briefs.)

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `964ab7d` plus brief v2 (prompt rule) and judge v2, uncommitted ([run.diffstat](run.diffstat)) |
| Model, routes, hardware | as in the v1 scorecard: Qwen3.5-4B for both calls; the advisor's PC through the tunnel. A 10-call stability check passed before the run |
| Run | 64 of 64 instances, 0 failed, 0 judge errors; DEV-01 236 s, DEV-02 263 s |

## The prompt rule (brief v2)

The v1 rule "name it [a value that is not current] only as one side of a conflict, never as the value now" became:
- a value marked "not current" is never written anywhere in the brief: not as the value now, not as history ("previously", "no longer", "was moved from"), not in a talking point, a question or the narrative;
- the only earlier value a brief may name is the before value of a listed change, in that change's description, which marks it as replaced;
- competing values are named only for the conflicts the pack lists, and values that are not current are not a conflict.

## Result (DEV pooled)

| | Contextual correctness | Traceability | Source recall | Contradiction recall | Forbidden claims | Brief p95 |
|---|---|---|---|---|---|---|
| v1 | 0.822 | 0.918 | 0.836 | 0.617 | 3 | 11.35 s |
| **v2, prompt rule only** | 0.808 | 0.929 | 0.723 | 0.683 | **3** | 10.30 s |

**The rule alone did not remove the forbidden claims.** Three remain, in other instances:
- **DEV-01 m02/base:** a stale exam time raised as a conflict question.
- **DEV-01 m04/gmail_disconnected:** "changed from Monday 13 April 2026" in a question, where the pack lists no such change.
- **DEV-02 m03/namesake_attendee:** "This replaces earlier dates of … Monday 11 May" in the narrative.

The 4B model does not follow the rule reliably, which led to the composer guard in the run of record.

Judge v2, against v1's figures recomputed from the saved v1 run:

| | Supported, all items | Supported, assertions only |
|---|---|---|
| v1 | 0.690 (327/474) | 0.767 |
| v2 | 0.642 (274/427; 75 not judged) | 0.778 (274/352) |

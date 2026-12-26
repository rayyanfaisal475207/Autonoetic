# M3-22: Neo4j parity and E21 with `supervised_by` (DEV-01..03, 4B, 2026-12-26)

Replay with `AUTONOETIC_GRAPH_ENABLED=true`, parts `answers,briefs,graph,graph_parity`, condition C. Extraction came from the cache; answers, briefs and judging used the live model.

## Graph parity

| World | Items PG / Neo4j | Missing / stale / orphaned | Reads | Differ | Fallbacks | Parity |
|---|---|---|---|---|---|---|
| dev-01 | 456 / 456 | 0 / 0 / 0 | 396 | 0 | 0 | yes |
| dev-02 | 515 / 515 | 0 / 0 / 0 | 446 | 0 | 0 | yes |
| dev-03 | 495 / 495 | 0 / 0 / 0 | 440 | 0 | 0 | yes |

Neo4j holds exactly the canonical graph. Every 1- and 2-hop read matched PostgreSQL, with no fallback.

## Effect of the graph and `supervised_by`

- **E05:** precision and recall are identical with the graph off and on in all three worlds.
- **E09 and E10:** unchanged. One of 36 E10 cases used an obsolete fact (0 before), within live-model noise.
- **Answers:** citation accuracy rose from 0.487 to 0.515; 47 cases were answered (49 before).
- **E21 briefs:** unchanged within noise (traceability 0.337 to 0.334). The same 6 briefs still have no project.

## Why `supervised_by` linked no brief

In DEV-01 the world records "StudySync supervised_by Dr. Ayesha Malik". The rule is correct, but extraction split her into 8 separate person entities. The one attending the FYP meetings is not the one named as supervisor, so the rule has no match. The fix is duplicate-person resolution (E04, queued as M3-22b), not a brief rule.

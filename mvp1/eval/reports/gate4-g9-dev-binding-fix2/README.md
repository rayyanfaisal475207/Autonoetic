# G9 (j) on DEV: what event binding "dates" costs E10, and two fixes

2026-12-23. Four DEV answer runs, all with the same settings and the extraction from the cache: DEV-01..03, the cases, forgetting and longitudinal questions, condition C, Qwen3.5-4B through the tunnel. They differ only as the table shows.

The first run ([judge trace](../gate4-g9-dev-judge-trace/)) was meant to read the sufficiency judge's refusals with `35cc49e`/`6e899f5`. Instead it found E10 at 0.611, down from [G9 (h)](../gate4-g9-dev-correction-target/README.md)'s 0.694. The cause is the event-binding default the team set on 2026-12-23 (`daf70fb`, decision 4). That decision was taken on MVP 1's 60 cases, where "dates" fired only in c022. It did not cover MVP 2's forgetting and longitudinal questions about changed dates, and there it fires often.

| Run | Event binding | E10 | False premise | Historical | Trajectory | E09 | Behaviour | Answer match | Shown unsupported | Forbidden |
|---|---|---|---|---|---|---|---|---|---|---|
| [G9 (h)](../gate4-g9-dev-correction-target/README.md) (`5190351`) | off | 0.694 | 0.667 | 0.556 | 0.556 | 0.75 | 0.900 | 0.627 | 0.051 | 4 |
| [off](../gate4-g9-dev-binding-off/) (`6e899f5`, `AUTONOETIC_ANSWER_EVENT_BINDING=off`) | off | **0.694** | 0.667 | 0.556 | 0.556 | 0.75 | 0.883 | 0.608 | 0.040 | 3 |
| [judge trace](../gate4-g9-dev-judge-trace/) (`6e899f5`) | dates | 0.611 | 0.667 | 0.444 | 0.333 | 0.75 | 0.900 | 0.608 | 0.041 | 3 |
| [fix](../gate4-g9-dev-binding-fix/) (`28aa7f4`) | dates | 0.639 | 0.667 | 0.444 | 0.444 | 0.75 | 0.900 | 0.608 | 0.042 | 3 |
| **this run** (`439f927`) | dates | **0.667** | 0.667 | 0.444 | 0.556 | 0.75 | 0.900 | **0.627** | 0.042 | 3 |

## The two fixes (general rules, no per-document code)

1. **`28aa7f4`: how a question about a change is put is framing.** "How has it changed over time", "before it last changed" and "originally" were kept as words a passage must name. When the subject's words were in the document's title, only those were left, so a correct date was rejected. Fixed DEV-03 f008 and f009.
2. **`439f927`: a name the item never states is left out.** "When is the sprint 8 end for BLP?" over a sprint plan that never says BLP (other documents define it). A capitalised name or acronym from the question that the cited item never states says whose event it is, which retrieval already matched. What the event is ("reminders") must still be stated. Fixed DEV-02 f009.

## What "dates" still does

It fires in 6 answers, down from 10. In 5 of them it removes an extra claim for another event and keeps the answer: for example DEV-01 l010's "extended to 27 March", which is another deadline, while the gold is 18 March. It costs one E10 case, **DEV-02 f006**. There the question names the workspace ("Larkspur Software operations"), and the user's correction fact, which holds the new date, states only "start" for the "new QA engineer". "Operations" is a common word, so a word rule cannot tell this from a related event's date. The existing test for that (a fact about the beta does not answer a question about reminders) has the same shape.

**Against "off":** E10 is one case lower (0.667 against 0.694). Behaviour (0.900 against 0.883) and answer match (0.627 against 0.608) are a case higher. Unsupported shown claims are the same (0.042 against 0.040). Whether to keep "dates" as the default is the team's call, since decision 4 was taken on evidence this run widens. E10's target is not met either way.

**Run-to-run:** with temperature 0 and seed 42, the off run and G9 (h) gave the same E10 but differ by one case on behaviour and answer match. A difference of one case is within what a repeat gives.

Files: `results.json` in each run's folder. The host's address and key are in none of them.

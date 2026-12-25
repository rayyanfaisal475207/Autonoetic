# MVP 1 and MVP 2 close-out before Gate 4 — plan by module

**Date:** 2026-12-23 · **Status:** proposed by Muhammad Rayyan Faisal, for Zarsham Waleed to review · **Builds on:** [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md) (D-18, D-19), the [Z4 results](evidence/z4-real-model-targets.md) and the [MVP 1 readiness record](../mvp1/docs/evidence/grounded-memory-readiness.md)

The goal is to meet the targets that are still open before MVP 3 starts, with each fix measured on the real model through the evaluation tunnel. Z4 sent every missed target back to its code module's owner with the evidence (REMAINING_WORK_PLAN.md §4); this plan turns that evidence into modules **G0–G9**. Scope, targets and metric definitions are unchanged: nothing here lowers a target or edits a gold set to pass.

**Ownership change (to confirm with Zarsham Waleed).** Under D-18 the model runs are Zarsham's. Here Rayyan builds the fixes in his own modules (R3, R4, R7, R8, R9 code) and also runs the DEV measurements of those fixes through the tunnel, so a fix and its number land together. Zarsham keeps the VAL run (once, at the end), Z5, Z6 and the Z7 sign-off.

## Progress (updated as modules land)

| Module | State | DEV result so far |
|---|---|---|
| G0 | done | DEV-01 within Z4's run-to-run spread ([report](../mvp1/eval/reports/gate4-g0-dev-01-smoke/README.md)) |
| G1 | done | E11 0.158 (6 of 38), commitment F1 0.590: Z4 reproduced ([report](../mvp1/eval/reports/gate4-g1-dev-a/README.md)) |
| G2 | built, measured | E11 0.158 → **0.289** (DEV-01 0.167 → 0.583) ([G2 (c)](../mvp1/eval/reports/gate4-g2g5-dev-v2/README.md)); the rest are values on another subject no rule can move safely and second-source values never extracted |
| G3 | measured | prompt v5: E11 0.184, commitment F1 0.595, no clear gain; v2 stays ([report](../mvp1/eval/reports/gate4-g3-dev-v5/README.md)) |
| G4 | built, **met on DEV** | commitment F1 0.590 → **0.753** (≥ 0.7), owner accuracy where named 0.988, silent assignments 0 ([G4 (b)](../mvp1/eval/reports/gate4-g6-dev-nofb/README.md)); VAL at G9 |
| G5 | built, measured | E21 correctness 0.042 → **0.327**, change recall 0.2 → 0.5, brief p95 **10.8 s** (PERF-04 met) ([G5 (b)](../mvp1/eval/reports/gate4-g5-dev-b/README.md), [G8](../mvp1/eval/reports/gate4-g8-dev-a/README.md)); forbidden claims 12 → 1 with the change-text decision ([G5 (c)](../mvp1/eval/reports/gate4-g5-dev-c/README.md)) → **0** with a fact's net change (`36fe7f3`, [G5 (d)](../mvp1/eval/reports/gate4-g5-dev-d/README.md)): met on DEV |
| G6 | built, measured | E15 with feedback 0.217 → 0.376; feedback's effect −33% → **+0.5%** against the product without it; target +10% not met (§1.3). Rating both ways (decision of 2026-12-23) gives no "relevant" rating on DEV: unchanged ([G6 (c)](../mvp1/eval/reports/gate4-g6-dev-both-ways/README.md)) |
| G7 | measured | the missed pairs are name-only on one side, which REQ-4.8-03 forbids auto-merging (§1.3). With an accepted ask counted as a merge (decision of 2026-12-23): E04 0.544 → **0.646** on DEV, precision 1.0, false merges 0; 56 of 107 true pairs neither merged nor asked ([G7 (b)](../mvp1/eval/reports/gate4-g7-dev-e04-asks/README.md)) |
| G8 | built, measured | E08 unsupported on cross-source cases 0.053 → **0.000** (met), shown unsupported on all cases 0.091 → 0.051, E09 0.694 → 0.778; E10 history questions 0.333 → 0.556 with the history pattern (`0f60863`); a user's correction kept in the package (`6bea426`): false-premise correction 0.444 → 0.556; trajectory questions planned as history (`9109350`): trajectory 0.111 → 0.556, E10 0.500 → 0.639 ([G9 (e)](../mvp1/eval/reports/gate4-g9-dev-past3-b/README.md)); a history question with the earlier version found needs no judge (`1532fe3`): historical 0.333 → 0.556, E10 0.667 ([G9 (f)](../mvp1/eval/reports/gate4-g9-dev-history-rule/README.md)); a like rule for present questions changed no answer and is reverted ([G9 (g)](../mvp1/eval/reports/gate4-g9-dev-changed-rule/README.md)); the replay's correction now goes to the stored fact showing the value ([G9 (h)](../mvp1/eval/reports/gate4-g9-dev-correction-target/README.md)), behaviour 0.900; corrections first in the package changed no answer and is reverted ([G9 (i)](../mvp1/eval/reports/gate4-g9-dev-correction-first/README.md)). False-premise 0.667: two judge refusals with no before-and-after pair at question time, one correction not matched to the question's wording |
| G9 | **done**: DEV, VAL-01 and VAL-02 each run once ([VAL-01](../mvp1/eval/reports/gate4-g9-val-01/README.md), [VAL-01 read](../mvp1/eval/reports/gate4-g9-val-01-diagnosis/README.md), [VAL-02](../mvp1/eval/reports/gate4-g9-val-02/README.md)); final table in §5.3 | every part on DEV ([G9](../mvp1/eval/reports/gate4-g9-dev-final/README.md), [G9 (b)](../mvp1/eval/reports/gate4-g9-dev-answers-b/README.md)): met on DEV: commitment F1 0.753, cross-source E08 0.000; kept: PERF-04 10.4 s, PERF-11, E29 0, false merges 0, E13 0; not met: E11 0.263, E21 0.317, E04 0.457, E05 0.603, E06 0.833, E09 0.778, E10, E15; PERF-03 5.3–6.2 s through the tunnel. Event binding "dates" (decision 4) cost E10 0.694 → 0.611 on MVP 2's change questions; two general fixes (`28aa7f4`, `439f927`) bring it to **0.667**, one case under "off", with behaviour 0.900 and answer match 0.627 ([G9 (j)](../mvp1/eval/reports/gate4-g9-dev-binding-fix2/README.md)). Judge prompt v3 (item labels, `4c0ff14`): false premise 0.667 → **0.778**, E10 0.694, behaviour 0.933 ([G9 (k)](../mvp1/eval/reports/gate4-g9-dev-judge-labels/README.md)) |
| G10 | **done**: met on DEV, not on VAL | Round 2 reached DEV-03 **0.756** ([§5.1](#51-where-round-2-left-the-targets-dev-2026-12-24)); VAL-01 0.661 and VAL-02 0.557, recall the loss (§5.3), the first item for MVP 3. Earlier: DEV-03, a persona MVP 1 never tuned on, scores claim F1 0.584, as VAL-01 did (0.588): the gap is the persona. Roles step generalised (`d47ad4f`): DEV-03 0.584 → **0.667**, DEV pooled 0.771 → **0.792** on the same drafts ([G10 (a)](../mvp1/eval/reports/gate4-g10-claims-three-personas/README.md)) |

---

## 1. What is still open

### 1.1 Missed MVP 2 targets (Z4, 2026-12-15)

| Target | DEV | VAL | Threshold | Cause found by Z4 | Module |
|---|---|---|---|---|---|
| E11 conflict selection / detection | 0.158 | 0.190 | ≥ 0.9 / ≥ 0.8 | 11 of 26 conflicts: both values stored, each under a different subject, qualifier or predicate; 14 of 26: the second source's value not extracted | G2, G3 |
| E21 brief correctness / traceability | 0.042 / 0.225 | 0.031 / 0.200 | ≥ 0.8 / ≥ 0.9 | 51 of 70 required facts stored under another subject than the meeting's project; 13 of 24 DEV briefs (all of DEV-02) resolved no project; 4 of 6 forbidden claims are R8's change text | G2, G5 |
| Commitment F1 (owner, action, due) | 0.575 | 0.710 | ≥ 0.7 | 26 stored commitments stand for no gold row; 20 wrong owners; 5 owners named where the text names nobody ("Someone should…", "We'll…", "The team will…") | G4 |
| E15 feedback reranking | −33% | −10% | +10% | a rating applies to every version of a document, so rating the old version demotes the current one (14 of 28 rated pairs) | G6 |
| E04 identity pairwise F1 | 0.457 | 0.449 | ≥ 0.85 (open team decision) | precision 1.0, recall 0.24–0.33: the policy rarely joins mentions without an address; course code and full name unmerged | G7 |
| E05 relation precision | 0.497 | 0.609 | ≥ 0.8 | relations off (D-20); relation claims beyond the gold; self-relations ("Grace Liu supervised_by Grace Liu") | G2, G3 |
| E09 recall across sessions | 0.694 | 0.375 | ≥ 0.85 | facts under other subjects; one side of a change stored | G2, G3 |
| E10 false-premise correction / obsolete use | 0.667 / 0.028 | 0.667 / 0.125 | ≥ 0.8 / ≤ 5% | one side of a change stored | G2, G3, G8 |
| E06 Recall@10 cross-source / E08 unsupported | 0.833 / 0.053 | 1.000 / 0.083 | ≥ 0.85 / ≤ 0.05 | at the threshold, one claim each; injection flags are the largest reason drafts are rejected | G8 |

Met and to be kept: PERF-04 brief p95, PERF-11, E29 = 0, E08 grounded, E04 false merges = 0, E12 = 0, E13 = 0.

### 1.2 MVP 1 deviations (accepted 2026-12-12, to close or re-accept before MVP2 9)

| Deviation | Now | Module |
|---|---|---|
| Claim F1 on VAL-01 | 0.588 against 0.75 (DEV 0.771); recall is the loss. DEV-03, also never tuned on, scores 0.584: the gap is a new persona | G10, G9 |
| VAL-01 forbidden claims c009, c024, c025 ("earlier value about the present") and demonstration step 5 (26/27) | 3; step 5 lost "no longer current" | G8 |
| Unsupported claims in shown answers | DEV 0.053, VAL-01 0.079 against 5% | G8 (shares its cause) |
| DEV-02 c022 ("value from a related context") | fixed on DEV behind `AUTONOETIC_ANSWER_EVENT_BINDING=dates`, off by default | G8 (team decision on the default) |
| PERF-03 first token p95 | 5.3–5.85 s against 3 s; the tunnel alone costs about 1.4 s per answer. **Decided 2026-12-23: re-accepted for MVP 2**, reported as tunnel time against model time, and re-measured in MVP 3 with the backend next to the model (Rayyan; Zarsham's input relayed by Rayyan, no differing view given) | G9 |

### 1.3 Items that need people, not code (tracked here, not built here)

- MVP 1 sign-off: F8 hand-off (double scoring, licence review rows, model revisions), the screen-recorded demonstration, the TEST-01..03 hand-over dates, the §2.2 account rows, the second-machine check, the Calendar 7-day expiry check (rescheduled after the failed 2026-12-20 attempt), sign-off by both and the supervisor, tag `mvp1`.
- Z5: DS4 human audit, DS5/DS6 blind double annotation with κ, the `dvc.lock` refresh, tag `datasets-mvp2-v0.1.0`.
- Z6: Gmail and Drive 7-day expiry and disconnect × 3, `.eml` parity, Drive's 10 MB export limit, the AU1 staging proof, D-13 (staging VM or push recorded as not applicable).
- Reviews: the MVP 2 wireframes by both members; `0029_identity` and merge/unmerge shown to the supervisor (OI-11); the pillow waiver of 2026-12-23.
- Team decisions: E04's F1 target; the c022 event binding default (**decided 2026-12-23: `dates` is the default**, Rayyan; Zarsham's input relayed by Rayyan, no differing view given); commitments v2 on or off (D-20, after G4; **decided 2026-12-23: v1 stays the default** for VAL, as it meets F1 0.753 on DEV with the owner rules; v2 stays selectable and is measured in MVP 3; Rayyan, Zarsham's input relayed by Rayyan, no differing view given); PERF-03 (G9; **decided 2026-12-23: re-accepted with the split**, §1.2); prompt v5 as the extraction default (G3, after its DEV number).
- **E21 forbidden claims and REQ-4.12-07: decided 2026-12-23, the adapter leaves a change's earlier value out of the forbidden check (Rayyan; Zarsham's input relayed by Rayyan, no differing view given; a metric change, for the supervisor's sign-off). REQ-4.12-07 stays as written.** Found 2026-12-23: REQ-4.12-07 asks for changes "as before-and-after pairs", so a change's text names the earlier value ("Midterm time changed: 14 March → 21 March"). The E21 adapter scores every rendered sentence, the change text included, so each correct change counts as a forbidden claim: 4 of Z4 (b)'s 6. The scorer itself already exempts a change's before value (it checks only `after`). One of the two has to give: the adapter leaves the change text out of the forbidden check, or the brief stops writing the earlier value in the change text. This is a metric decision for Zarsham and the supervisor; this plan changes neither.
- **E15 and R9's simulated user: decided 2026-12-23, the simulated user rates each shown item both ways, "relevant" when it still states the current value (Rayyan; Zarsham's input relayed by Rayyan, no differing view given).** Gold and target unchanged. Model-free the lift is the same either way (DEV-01 0.411, DEV-02 0.644, DEV-03 0.302): no item the gold shows first still holds the value. Measured in [G6 (c)](../mvp1/eval/reports/gate4-g6-dev-both-ways/README.md): 63 ratings, none "relevant" (no cited first-answer item still holds the current value), relevance@5 0.3755, the same as demote-only. The protocol change cannot reach +10% on this gold; what remains is the team's: the product's own no-feedback baseline (+0.4%) or re-accepting E15. Found at G6: With a rating kept to the version rated, feedback no longer demotes the current version (−33% → +0.5% against the product without feedback). But the protocol only says "not relevant" to cited items that no longer hold the current value, so feedback can only demote, and the scorer's lift is measured against the gold's baseline (the first ranking carried over, 0.652), which the second answer doesn't reach with or without feedback. Reaching +10% needs a decision on the protocol (what the simulated user rates) or the baseline; this plan changes neither.
- **Past filter 3 as the default: decided 2026-12-23, filter 3 is the default (Rayyan; Zarsham's input relayed by Rayyan, no differing view given).** Proposed at G9 (d): Filter 3 (`fe77876`) also leaves out a sentence that states in the past what another sentence of the same answer states now ("BLP status was amber" beside "BLP status is green"). On DEV, E10 obsolete-value use was 0.000 in both filter-3 runs (G9 (d), (e)), against 0.056 in the two filter-2 runs. Behaviour, answer match, E06, E08 and E09 were unchanged; trajectory accuracy fell by one question, an answer the model gave differently and that neither filter touches. The default is MVP 1's record configuration (`past_filter 2`), so switching it is a team decision, ideally before VAL.
- **E04's target and REQ-4.8-03: decided 2026-12-23, an ask the user accepts counts as a merge (Rayyan; Zarsham's input relayed by Rayyan, no differing view given; a metric change, for the supervisor's sign-off).** The scorer counts a true pair the product asked about as joined, a declined ask never as a false merge; `auto_pairwise_*` keep the earlier measure. REQ-4.8-03 and the 0.85 target stay. Found at G7: In the model-free E04 run every missed true pair has a name-only mention on one side: first names (DEV-01: 1 of 6 joined), initials (0 of 4), nicknames (0 of 4), and cross-source pairs where a header, attendee or Drive owner meets the same full name extracted from a document ("Ali Khan", "Zara Hussain", "Fatima Noor"; 7 of 15 joined). REQ-4.8-03 says a model-extracted name never auto-merges without an exact address, and a display name alone never merges for header sources, so these pairs can at most reach *ask the user*, which E04's pairwise F1 does not count as a merge. Pairwise F1 ≥ 0.85 can't be met without breaking that hard rule. The options for the team: count an *ask* that the user accepts as a merge (a metric change), lower the target to what the rule allows (with precision 1.0 kept), or change REQ-4.8-03 (an SRS change). G7 builds nothing until that is decided. The same decision reaches E21: four DEV-01 FYP briefs ("FYP supervisor meeting", "FYP group stand-up") resolve no project. Their attendees are StudySync's group, but REQ-4.12-04's shared-`works_on` rule needs the calendar attendees and the people the documents name to be one entity, and they are E04's unmerged cross-source pairs. A supervisor meeting (the user and Dr. Ayesha Malik) would also need a `supervised_by` link, which REQ-4.12-04 does not list; adding it is an SRS change, proposed here and not built. **Decided 2026-12-23: deferred to MVP 3** as a proposed change to REQ-4.12-04 (Rayyan; Zarsham's input relayed by Rayyan, no differing view given); the SRS is unchanged.

---

## 2. Rules for every module

- **Synthetic data only** through the tunnel (ADR 004). The tunnel address and key stay in `mvp1/.env`, never in git, reports or PRs.
- **One model job at a time**; check the host (`/api/version`) before each run; don't start a long run while the tunnel is dropping (host README §6).
- **Tune on DEV only.** VAL is run **once**, at the end (G9), after every fix is merged. A missed target is reported, never re-tuned on VAL.
- **Model-free first.** Every fix gets a unit or integration test with scripted models and passes the MVP 1 and MVP 2 suites before it is measured on the real model. No recorded MVP 1 number changes without a new report.
- **A new report folder per run** under `mvp1/eval/reports/`, including stopped runs, with the git commit, the settings and the model call counts.
- **Each fix behind a setting** where it changes model-facing behaviour, so the Z4 numbers stay reproducible; the default changes only after the DEV number improves and no invariant breaks.
- Branches and landing as D-19: module branches `mvp2/rayyan-g<N>-<name>` cut from `mvp2/rayyan-gate4`, merged back with `--no-ff`; one PR to `main` at the end, landed by fast-forward.

---

## 3. Modules

### G0 — Measurement on this laptop through the tunnel
- **Why first:** Z4 ran on the evaluation PC with its own cache. Every later number here needs the same runner on the laptop, with retries that survive the host's tunnel drops (about one request in six on 2026-12-17).
- **Build:**
  - `model_cache.Retrying`: waits 5, 15, 30, 60 and 120 s (at least 2 minutes in all, host README §6); never retry a 401 (wrong key) or a context overflow;
  - cache and report paths on D: (`D:\DevCache\z-cache`), outside git;
  - a smoke run: DEV-01, part `e11,commitments`, compared with Z4 (a) DEV-01 (0.250 / 0.531; Z4's re-run moved by one or two conflicts).
- **Done when:** the smoke run completes with every step accepted and its numbers within Z4's run-to-run spread.
- **Commit:** `fix(eval): retry the model host for two minutes and never on 401`

### G1 — Baseline on the current `main`
- **Build:** Z4 parts (a) commitments and E11, (b) E21 and (d) E15 on DEV-01..03 at today's `main`, cached, so every later module is compared with the same commit and the same extractions.
- **Done when:** the baseline report is recorded; the extraction cache lets G4–G6 replay extraction without new model calls.
- **Commit:** `docs(eval): record the Gate 4 baseline on DEV`

### G2 — Fact identity: one fact per meaning (R3, R4)
- **Cause:** a conflict, a brief slot and a memory answer all need both sources' values on one stored fact. The claim key is (subject entity, predicate, qualifier) as the model gives it, and the model names the subject differently between sources: the event instead of its project, "CS-401" and "CS-401 Machine Learning", a missing role qualifier.
- **Build (deterministic, after extraction, model-free tests first):**
  - **subject aliases:** a course code and its full name, and a project's short and full names, resolve to one entity (identity resolution for non-person entities, using the code pattern and exact containment, never fuzzy matching alone);
  - **event re-anchoring:** a date fact whose subject is an event linked to a project ("Final report submission" `event_time`) also keys under the project with the event as qualifier, so the project's slots and conflicts see it;
  - **role qualifiers:** role predicates (`supervised_by`, `member_of`, `works_on`, role claims) carry the role from the claim's evidence ("UAT lead", "co-supervisor") as the qualifier;
  - **refuse self-relations** (subject equals object).
- **Done when (model-free):** E11 with oracle extraction stays 1.0; new tests for each rule; no MVP 1 suite changes. **Measured on DEV (real model):** E11, E05, E09 and E10 against G1.
- **Sensitive:** identity merge code and any migration. Zarsham reviews; the supervisor sees merge changes before Gate 4 (OI-11).
- **Commits:** `feat(identity): resolve course and project name aliases to one entity`, `feat(world-state): re-anchor event facts to their project`, `feat(extraction): carry the role as the qualifier of role claims`, `fix(world-state): refuse self-relations`

### G3 — Extraction recall of the second source (Z2's prompts)
- **Cause:** 14 of 26 conflicts had only one source's value stored anywhere; claim F1 on VAL-01 loses on recall too.
- **Build:**
  - measure extraction alone on the DS5 email extraction gold (`mvp2/extraction.jsonl`) and DS2: claim recall by source type, cheaper than a full replay;
  - an extraction prompt section for **changed values** ("moved to", "instead of", "now", a later minutes item naming a different person for the same role), behind a new prompt version;
  - `relations/v2` connected to `apply_relation` (D-20's open step), measured on and off.
- **Done when:** claim recall on DEV improves with precision held; the full replay (E11, E21, E05, E09, E10) is re-measured with the better version.
- **Commits:** `feat(extraction): add the changed-value prompt section`, `feat(world-state): connect relation extraction to apply_relation`, `docs(eval): record extraction recall on DEV`

### G4 — Commitments (R7)
- **Cause:** commitments v1 names an owner with confidence 0.75–0.9 where the text names nobody; 26 stored commitments aren't commitments.
- **Build:**
  - **unnamed-owner guard:** an owner the evidence span doesn't name (a person's name, or "I" by the sender) is marked uncertain, whatever the model's confidence. "Someone", "we", "the team", "one of us" never become an owner (REQ-4.12-08);
  - measure commitments v2 (D-20's option) at R7's 0.7 against v1 with the guard;
  - a filter for stated intentions without an action and an owner, from the DS2 commitment rules.
- **Done when:** owners given where nobody is named = 0 on DEV; commitment F1 on DEV ≥ 0.7. The team decides v1 or v2 with these numbers.
- **Commits:** `fix(commitments): keep unnamed owners uncertain`, `docs(eval): record commitment F1 on DEV`

### G5 — Briefs (R8)
- **Cause:** facts never reach the brief's slots: the meeting resolves to no project (all of DEV-02), or the facts sit under another subject. 4 of 6 forbidden claims are R8's change text naming the superseded value as if current.
- **Build:**
  - **meeting → project resolution:** from the event's title, description, attendees' shared project and the linked documents, with the project aliases of G2;
  - **gather** by the project, its aliases, its events (G2's re-anchoring) and its members' commitments;
  - **change text** states the earlier value as earlier ("moved from 14 March to 21 March"), checked against E21's forbidden-claim rule before it is changed.
- **Done when:** briefs that resolve a project on DEV ≥ 22 of 24; E21 correctness and traceability re-measured; forbidden claims 0.
- **Commits:** `fix(briefs): resolve a meeting's project from its event and documents`, `fix(briefs): gather project facts through aliases and events`, `fix(briefs): state a change's earlier value as earlier`

### G6 — Feedback per version (R9)
- **Cause:** `feedback.model.item_key` keys a rating by the source item, every version of a document; E15 grades versions.
- **Build:** a relevance rating applies to the version rated and to earlier versions, not to a later version that holds a changed value; convincing ratings and trust stay per item. The nightly rebuild-and-compare test (TC-4.17-05) is extended.
- **Done when:** E15 on DEV ≥ +10% against no feedback; PERF-11 still met; correctness on the control set unchanged.
- **Commit:** `fix(feedback): keep a rating to the version rated`

### G7 — Identity recall (R3)
- **Cause:** precision 1.0, recall 0.24–0.33.
- **Build:** after G2's non-person aliases, look at which true pairs stay apart on DEV (same name in the same thread, a signature and a header, a first name used inside a group the person belongs to), add rules only where the false-merge rate stays 0 on DEV.
- **Done when:** E04 F1 re-measured with false merges 0; the team decides the target with the number (E04 F1 ≥ 0.85 is an open decision).
- **Commit:** `feat(identity): join mentions that share a thread and a name`

### G8 — Answers about earlier values (MVP 1 deviations, E10, E08)
- **Cause:** an answer about the present states an earlier value (VAL-01 c009, c024, c025), or loses "no longer current" (demonstration step 5); the shown-unsupported rate shares the cause.
- **Build:**
  - a deterministic post-check: a value whose fact version is superseded may appear in an answer only with an earlier-value marker ("was", "originally", "no longer"), otherwise the sentence is dropped or marked;
  - measure `AUTONOETIC_ANSWER_EVENT_BINDING=dates` again on DEV with the other fixes, for the team's default decision.
- **Done when:** forbidden claims 0 on DEV; shown unsupported ≤ 5% on DEV; the demonstration 27/27.
- **Commit:** `fix(answers): mark superseded values in answers about the present`

### G9 — Final measurement and records
- **Build:**
  - every Z4 part on DEV with the merged fixes;
  - **VAL once** (Zarsham), every part, then the MVP 2 readiness record: each target met, or re-accepted with its number;
  - **PERF-03:** measured with the models next to the backend (backend on the model host, or a host that serves requests in parallel) if available; otherwise re-accepted with the split (tunnel versus model);
  - **Qwen3.5-9B** (Z7): dropped. Decision of 2026-12-23: the deviations are fixed with Qwen3.5-4B;
  - the evidence files and the MVP 2 status tracker (§16).
- **Done when:** every target in §1 has a recorded DEV and VAL number and a decision; the MVP 1 deviations are closed or re-accepted in the readiness records.
- **Commits:** `docs(eval): record the Gate 4 close-out on DEV`, `docs(eval): record the Gate 4 close-out on VAL`

### G10 — Hold for new users: claim F1 on unseen personas (MVP 1 deviation)
- **Why:** VAL-01 (0.588) and DEV-03 (0.584) are personas the extraction was never tuned on, and both miss 0.75 by the same amount, while DEV-01 and DEV-02 meet it. Whatever closes the gap must hold for a user nobody has seen, so no change may name a persona, a document or a value.
- **What kind of logic each part is** (checked 2026-12-23; no product code tests a persona's name, document or value):

  | Kind | Examples | Holds for a new user? |
  |---|---|---|
  | The model, with a schema | extraction prompt and its sections, commitments, the answer, the sufficiency judge, briefs | Yes; quality is the 4B model's |
  | Rules on the data model | keep the user's correction in the package; a claim resting only on superseded evidence is unsupported for a present question; one fact per event date; feedback per version; a history question with the earlier version found needs no judge | Yes: they read stored status, provenance and versions, not wording |
  | Closed English word sets | pronouns ("I", "we", "my"), past and present tense ("is"/"was") | Yes, for English (the SRS scope) |
  | Open phrase lists | history-question phrasings, the past filters' "previously / moved from …", role words, "not an intention" verbs, the course-code shape | Partly: only the phrasings listed. **This is the risk G10 works on** |

- **Order of work** (each measured on DEV-01 and DEV-02, and on DEV-03 as the persona not tuned on; VAL once at G9):
  1. **Done:** roles step, from a list of role words to the layout (label before a person) plus DS2's document subject (`d47ad4f`).
  1b. **Done:** two checks on type and place (a date is not a status, topic or title; a to-do's details are the to-do's): DEV pooled 0.792 → **0.797**, value pass 0.772 → 0.791, no correct claim lost; the value pass stays off. A new DEV-03 model run with both gives **0.667** ([G10 (b)](../mvp1/eval/reports/gate4-g10-dev03-model/README.md)); the extraction eval now retries the host for 230 s (`88d228a`): 1 failed document instead of 3.
  2. **Measured, not adopted:** the value pass without its titles (`d1dbd56`) gives DEV pooled 0.807 but DEV-03 0.623 against 0.667 with it off: asking the 4B model again does not find DEV-03's topics ([G10 (c)](../mvp1/eval/reports/gate4-g10-value-pass/README.md)). It stays off.
  2b. **`project_status` and `topic_of` by the model (earlier note):** DEV-03's largest misses (6 and 13). A focused second call for the value predicates raised recall before (0.687 → 0.779) but tripled false positives ([value pass](../mvp1/eval/reports/mvp1-extraction-qwen-v2-valuepass-dev3/README.md)). Next: the same call with the verifier's checks on its claims (located quote, a subject the document names, not inside a commitment), measured for precision first.
  3. **Open phrase lists to the model or the data model, where an existing call can carry it:**
     - **Question time scope:** the planner's history phrasings stay as the fast path, and the sufficiency judge's existing call also returns whether the question is about the present, an earlier value or the history. No added call, no added latency (PERF-03).
     - **Past filters:** the grounding check on superseded evidence is the primary guard and reads only stored status. The phrase filters stay as a second layer; past filter 3 compares the answer's own sentences, not a list.
  4. **Model size: stay on Qwen3.5-4B** (decision of 2026-12-23). Recall comes from the steps, the prompts and passes the 4B model can do precisely, not a bigger model.
  5. **E03 through the tunnel: decided 2026-12-23, provider failures are counted apart** (Rayyan; Zarsham's input relayed by Rayyan, no differing view given; a metric change, for the supervisor's sign-off). E03 is now valid outputs over the calls the model answered, with `provider_failed` reported beside it. Before: E03 counts a call that failed at the provider as invalid output, so a dropping tunnel lowers it (0.825 on DEV-03, 130 of 130 in the MVP 1 record). Proposed: count provider failures apart. Measured in [G10 (c)](../mvp1/eval/reports/gate4-g10-dev03-e03/README.md): E03 **1.0** on DEV-03 (64 of 64, no provider failure); claim F1 0.705 live, no document failed.
  6. **A stable host for model runs:** today's DEV-01 and DEV-02 runs lost 7–8 documents each through the tunnel, so model numbers count only from runs with no failed document; deterministic changes are measured by replaying saved drafts.
- **Done when:** claim F1 ≥ 0.75 on DEV-03 with DEV-01 and DEV-02 not below 0.75, every step's report filed; then VAL-01 and VAL-02 once at G9.
- **Commits:** `fix(extraction): …` per step, `docs(eval): G10 …` per report

---

## 4. Order of work

| Step | Modules | Needs |
|---|---|---|
| 1 | G0, then G1 | the tunnel up and stable |
| 2 | G6 and G4 (independent of extraction, replay G1's cached extraction) | G1 |
| 3 | G2, then G5 (uses G2's aliases and re-anchoring) | G1 |
| 4 | G3 (new extraction prompt: new model calls) | G2 |
| 5 | G7, G8 | G2, G3 |
| 6 | G10 (claim F1 on unseen personas), measured on DEV-03 | G9 on DEV |
| 7 | G9 on VAL once | everything above |

The people items in §1.3 run alongside. MVP2 9 (Z7) follows G9.

## 5. Round 2 (from 2026-12-24): the 12 open targets

Where the 17 stand on DEV (2026-12-23): met are commitment F1, E10 obsolete use, cross-source E08 and c022 (binding "dates"); PERF-03 was re-accepted. The 12 below are open. None is confirmed on VAL.

**Rules for round 2** (on top of §2):
- Every fix is a general rule about how documents, questions or the model behave, never code for one persona's document. It is shown to hold on all three DEV worlds, and on DEV-03 (never tuned on) where it can be.
- No example, word or value from a dataset goes into a prompt.
- A rule shown to change nothing is reverted.
- A one-case difference is within run-to-run spread (G9 (j)), so a fix is kept on a clear gain or on a cause shown case by case.

**Lanes:**
- A, the model host: one job at a time.
- B, Postgres model-free replays: one at a time.
- C, code and unit tests: always free.

An answers run needs A and B. An extraction-only run (`extraction_eval`) needs only A. A model-free E04 or E05 replay needs only B. So an extraction run and a model-free replay can run together.

| Module | Targets | Cause found | General fix to try | Lane |
|---|---|---|---|---|
| G11 Answers | E10 false premise 0.778 (≥ 0.8), E09 0.75 (≥ 0.85), extra-value forbidden claims, E08 shown 0.048 | DEV-02 f012: the answer prefers a document over the user's correction; DEV-03 f011: judge refusal; c106 (DEV-02, DEV-03): a second value of the kind asked for that was not asked for; E09: facts under other subjects | the user's confirmed correction outranks a document on the same fact in the answer prompt and the claim check; a claim stating a value of the asked kind for another qualifier than the question's is dropped (generalises binding to addresses and rooms); E09 from G12 | A+B |
| G12 Subjects and project aliases | E11 0.263 (≥ 0.8/0.9), E21 0.327 / 0.231 (≥ 0.8/0.9), E09, binding's f006 | values stored under another subject than the project's; a project named by a code ("Project code BLP") or the workspace in one source and by its title in another | project aliases learned from the documents that state them ("Project code X", "X (Y)", headings "Y: Plan"), kept as identity aliases with their evidence, and used to re-anchor facts and to match questions; replayed on cached extraction | B, then A+B |
| G13 Claim F1 on new personas | DEV-03 0.705, VAL-01 0.588 (≥ 0.75) | recall: `topic_of` (amounts, sizes, scope) and `project_status` | a recall pass with the verifier's checks on the same 4B model, measured on DEV-03 first | A |
| G14 Relations | E05 0.603 (≥ 0.8) | self-relations; relation claims beyond the gold | refuse a relation whose two ends resolve to one entity; keep a relation only with an evidence span naming both ends | B |
| G15 Identity | E04 0.646 (≥ 0.85) | name-only mentions; personal addresses never asked; 392–500 open questions | the new-address ask (parked, `wip/identity-new-address-ask`, trial 0.695; needs the team, it departs from the main plan's table); one question per name cluster, so asks with context stay few | B |
| G16 Cross-source retrieval | E06 cross-source recall 0.833 (≥ 0.85) | one case each at the threshold | from G12's aliases (the same project named two ways); re-measured, no own change first | A+B |
| — | E15 +10% | no first-answer item still holds the current value (G6 (c)): the protocol cannot reach it on this gold | none in code: the team picks the product's own baseline or re-accepts | team |

**Order:**
1. G11 and G14 together (A+B for G11 runs; G14 code in C, its replay in B between G11 runs).
2. G12, the largest, since E11, E21, E09 and E06 share its cause.
3. G13 on lane A, run alongside G14/G15 replays on B.
4. G15 once the team decides the new-address ask.
5. Then one full DEV run of every part, and G9 on VAL once (§3 G9: Zarsham's, unless the team says otherwise).

**Honest expectation on Qwen3.5-4B:**
- E10 false premise, E09, E06, E08 and claim F1 on DEV are within reach.
- E11 and E21 are far from target (0.26 and 0.33 against 0.8): G12 is the one lever left, and they may stay short.
- E04 needs a team decision.
- E15 cannot be reached in code.
- Whatever is short after round 2 is reported as not met, with its cause, before MVP 3. It is not re-labelled.

### 5.1 Where round 2 left the targets (DEV, 2026-12-24)

All on main at `ac9d6b2`, except the judge's second look (`cede67d`, [round 3](../mvp1/eval/reports/gate4-r3-dev-second-look/README.md)).

Reports:
- [round 2, every part](../mvp1/eval/reports/gate4-r2-dev-all/README.md)
- [G11](../mvp1/eval/reports/gate4-g11-dev-corrections/README.md)
- [G13](../mvp1/eval/reports/gate4-g13-dev03-status/README.md)
- [G14](../mvp1/eval/reports/gate4-g14-dev-role-labels-2/README.md)

| Target | Before round 2 | After round 2 | State |
|---|---|---|---|
| Claim F1, DEV-03 (the persona never tuned on) | 0.705 | **0.756** (replay of saved drafts) | **met on DEV**; VAL-01 (0.588) is re-measured only at G9 |
| E21 forbidden claims | 12 (G9) | **0** | **met on DEV** |
| E11 conflict selection | 0.263 | **0.421** (16 of 38) | not met (≥ 0.9) |
| E05 relation precision | 0.603 | **0.627** | not met (≥ 0.8) |
| E21 correctness / traceability | 0.317 / 0.212 | 0.344 / 0.210 | not met (≥ 0.8 / 0.9) |
| E10 | 0.694 | 0.667; **0.694** with the judge's second look (`cede67d`, false premise 0.889) | not met (≥ 0.8); obsolete use 0 throughout |
| E09 | 0.75 | 0.75; **0.806** with the second look | not met (≥ 0.85) |
| E06 cross-source recall | 0.833 | 0.833 | not met (≥ 0.85) |
| E06 recall@10, all cases | 0.806 | 0.806; **0.906** if header-only gold is left out | team decision (how E06 scores email-header gold) |
| E08 shown unsupported | 0.048 | **0.023** | improved |
| Answer forbidden claims | 4 | **2** | improved; 0 not reached |
| E04 | 0.646 | 0.646 | team decision (new-address ask; asks per cluster) |
| E15 | +0.4% | — | team decision (G6 (c): unreachable on this gold) |
| Commitment F1 | 0.753 | 0.753 | met (kept) |

**What was tried and not kept:**
- **A note for "the value just before the current one"**, for DEV-02 f004. It did not fix f004 ([round 2 (b)](../mvp1/eval/reports/gate4-r2-dev-answers-b/README.md)).
- **G12's stated project aliases ("Project code BLP").** Only DEV-02 states a code. None of the E11 misses traced turns on it, since they split on other subjects. The answers already resolve "BLP".

**What stays open, and why:**
- **E11 and E21.** A value is stored under a subject the document's own text gives, such as a meeting whose notes name no project, or a second source's value is never extracted. Joining such a value to a project the document never names means guessing between the user's projects.
- **The three answerable questions still refused after the second look.** Each was traced on a kept database at the time it is asked:
  - **DEV-01 l011, policy-bound.** "24 teams" is stated only in an email the injection detector flags. The main plan and ADRs 011 and 013 say a flagged excerpt is never an answer's only support, so the refusal is correct under that rule. Answering would need a team decision to change the rule.
  - **DEV-01 c115, a defensible refusal.** "Midterm Demo Checklist … presents for 15 minutes" is accepted alone (3 of 3). It is refused next to a document that names the FYP, because the checklist never says it is the FYP demo.
  - **DEV-03 l008, a ranking miss.** The question names its subject at length, so the consent form stating "Study contact" ranks below ten documents about the dissertation. A keyword list on the words outside the matched entity names was tried and not kept: on the finished databases it lost one gold quote on DEV-01 and changed nothing on DEV-03.
- **E06 and email-header gold.** Six contact questions (c105 and c106 in each DEV world) have only email headers as gold. The scorer treats a header as something answers never retrieve, so they score 0 even when the answer is right, for example "ali.khan.ta@example.edu" from a fact learned from that header. Leaving header-only gold out gives 0.906 over 48 cases, against 0.806 over 54. Crediting a fact learned from the header would also lift it. Either changes how E06 is measured, so it is the team's call.
- **E06, the genuine misses.** In DEV-01, c104 and c109 miss a document's second chunk: it is headed "Scope" and never names the project its question names. Indexing each chunk with its document's title and first heading was tried on a kept DEV-01 database. Gold-quote recall fell from 40 of 48 to 38 of 48, as titles put generic words on every chunk of a document, so it was not kept.
- **E21 and meetings with no project.** 6 of 24 DEV meetings resolve to no project, and their briefs only ask "Which project is this meeting about?":
  - DEV-01's four "FYP …" meetings;
  - DEV-02's CloudForge renewal call and team stand-up.

  The plan's rule (main plan, brief step 2) links a meeting's project through a `works_on` relationship that two attendees share. DEV-01's three students attend every FYP meeting, but no `works_on` links them to StudySync. The 4B model writes these relations backwards ("web client works_on Zara Hussain"), and their membership as "StudySync member_of Hira Siddiqui".

  A type-level step turning such claims round, person first, was tried. On the model-free DEV parts it raised E05 precision from 0.627 to 0.636 and changed nothing else. It was not kept, for two reasons:
  - it lowers DEV-01 claim F1 from 0.831 to 0.791, because DS2's `member_of` gold marks the person's name as the claim's span, which matches the model's direction;
  - it would help briefs only if `member_of` also counted for the brief's project, which changes the plan's rule.

  Both are team decisions.
- **E21 traceability and the adapter's citations.** The brief cites its project state as one list of fact versions. The E21 adapter makes each of those facts an item carrying the whole list, and an item is traced only if every citation is among the scenario's sources. So none of the 121 such items in round 2 is traced; of the 85 items with their own citations, 40 are.

  With each item citing only its own fact version, a DEV brief run gives traceability 0.332 instead of 0.210. Every other E21 part is unchanged: correctness 0.344, source precision 0.361, source recall 0.712, forbidden claims 0. This changes how E21 is measured, so it is the team's decision, and the adapter was left as it is. Most of what remains is citations of sources the scenario does not list.
- **E10 and E09.** These move by one or two cases between runs of the same code (G9 (j)). What is left is the 4B model's drafting on history questions: two earlier versions of one fact, or a dated claim judged not entailed.
- **E05.** Most of what is left is commitments the world model keeps as relations, where DS5b lists fewer.

**VAL.** VAL-01 was run once on 2026-12-25 at `3b4895c`, by Claude (decision D1); only its scores were read ([G9 on VAL-01](../mvp1/eval/reports/gate4-g9-val-01/README.md)).
- Met on VAL-01: E06 0.926, and 1.000 cross-source; cross-source E08 0; commitment F1 0.793; brief forbidden claims 0.
- Not met: claim F1 0.661 (from 0.588); E10 0.333, with obsolete use 0.167; E09 0.500; E21 0.188 / 0.177; E11 0.400; E05 0.605; shown unsupported 0.080; answer forbidden claims 2.

E10 and E09 were far under DEV (0.694 and 0.806). Rayyan approved reading VAL-01's answers, which spent it as a held-out world ([G9 (b)](../mvp1/eval/reports/gate4-g9-val-01-diagnosis/README.md)). Of its 15 wrong answers:
- 2 were claims with the value dropped, because the question's own names held numbers ("CS-201"). Fixed for every user (`51e9dc3`): VAL-01 E10 0.333 → 0.417, E09 0.500 → 0.583, DEV unchanged.
- 4 answered from a neighbouring fact, though the judge named the right item.
- 2 left a false premise uncorrected.
- 3 were refusals.
- 3 were right answers the exact-match scorer rejects.

Two more trials changed no score and were reverted.

VAL-02 was then run once, untouched, on `740502e` ([G9 (c)](../mvp1/eval/reports/gate4-g9-val-02/README.md)):
- Met: commitment F1 0.866; E06 0.889, and 1.000 cross-source; cross-source E08 0; shown unsupported 0.043; brief forbidden claims 0; E13 0.
- Not met: claim F1 0.557 (recall 0.443); E11 0.091; E21 0.042 / 0.256; E10 0.583 (false premise 0.667, obsolete use 0.083); E09 0.417; E05 0.750; answer forbidden claims 1.

### 5.3 The 17 targets at the close of Gate 4 (2026-12-25)

The 12 MVP 2 targets of §1.1 and the 5 MVP 1 deviations of §1.2. Each VAL world was run once, VAL-01 at `3b4895c` and VAL-02 at `740502e`.

| # | Target | Threshold | DEV | VAL-01 | VAL-02 | State |
|---|---|---|---|---|---|---|
| 1 | Commitment F1 | ≥ 0.7 | 0.753 | 0.793 | 0.866 | **met** |
| 2 | E08 unsupported, cross-source | ≤ 0.05 | 0 | 0 | 0 | **met** |
| 3 | DEV-02 c022, a value from a related context | fixed | fixed (`dates`, decision 4) | — | — | **met** |
| 4 | PERF-03 first-token p95 | 3 s | 5.3–6.2 s through the tunnel | — | — | **re-accepted** (2026-12-23), re-measured in MVP 3 |
| 5 | E06 recall@10, cross-source | ≥ 0.85 | 0.833 | 1.000 | 1.000 | met on both VAL worlds; DEV one case under |
| 6 | Shown unsupported claims | ≤ 0.05 | 0.023 | 0.080 | 0.043 | met on DEV and VAL-02 |
| 7 | E10 false-premise correction | ≥ 0.8 | 0.889 | 0.333 | 0.667 | met on DEV only |
| 8 | E10 obsolete use | ≤ 5% | 0 | 0.167 | 0.083 | met on DEV only |
| 9 | Claim F1 on a new persona | ≥ 0.75 | DEV-03 0.756 | 0.661 | 0.557 | met on DEV-03 only; recall is the loss |
| 10 | Answer forbidden claims (MVP 1 c009, c024, c025) | 0 | 2 | 2 | 1 | not met |
| 11 | E09 recall across sessions | ≥ 0.85 | **0.861** ([round 9](../mvp1/eval/reports/gate4-r9-gold-and-scoring/README.md); 0.778–0.806 under the old matching) | 0.583 | 0.500 | **met on DEV**, by one case; not on VAL |
| 12 | E05 relation precision | ≥ 0.8 | 0.696 / 0.696 / 0.778 ([round 9](../mvp1/eval/reports/gate4-r9-gold-and-scoring/README.md)) | 0.632 | **0.821** | met on VAL-02 only |
| 13 | E11 conflicts | ≥ 0.9 | 0.421 | 0.400 | 0.091 | not met |
| 14 | E21 brief correctness | ≥ 0.8 | 0.406 ([round 9](../mvp1/eval/reports/gate4-r9-gold-and-scoring/README.md)) | 0.188 | 0.042 | not met |
| 15 | E21 traceability | ≥ 0.9 | 0.337 | 0.177 | 0.256 | not met |
| 16 | E04 identity F1 | ≥ 0.85 | 0.646 | — | — | not met, policy-bound (D7, REQ-4.8-03) |
| 17 | E15 feedback reranking | +10% | +0.4% | — | — | not met (D8), the gold revisited in MVP 3 |

Also met everywhere, though not among the 17:
- E06 recall@10 over all cases (D2): DEV 0.870, VAL-01 0.926, VAL-02 0.889.
- Brief forbidden claims: 0 on DEV, VAL-01 and VAL-02.
- E13: 0 answers from another user's data.

**Traceability and explainability.** Every shown answer claim cites its evidence, and grounding checks it before it is shown. Every brief item cites its own fact version (D3).

What E21 traceability still misses is citations of sources a scenario does not list. Most of these sit under briefs that resolved the wrong project, or none.

**For new users' documents.** What held on both unseen personas:
- commitments;
- retrieval;
- grounding;
- no forbidden brief claims.

What did not hold starts with claim extraction recall on a new persona: 0.443 on VAL-02 and 0.569 on VAL-01, against DEV-03 0.756 after round 2. E11, E21, E09 and E10 all need both sides of a fact extracted under one subject, so they fall with it.

This is the 4B model's recall on documents it has not seen. The plan keeps that model, so it is the first item for MVP 3, measured on the locked test worlds.

### 5.2 Decisions waiting (2026-12-25)

What is left of the open targets turned on these. Each was measured on DEV and is described in §5.1. All eight were decided by Rayyan on 2026-12-25:

- **D1:** Claude runs VAL-01 once, on main, after D2–D8 land. This replaces §3 G9's "by Zarsham"; Zarsham is told.
- **D2:** a retrieved fact whose evidence is the gold email's header counts as finding that gold.
- **D3:** each project-state fact item cites only its own fact version.
- **D4:** a `member_of` that two attendees share links a meeting to its project, as `works_on` does (0.85).
- **D5:** relations are built person-first by entity type in the graph only; claims stay as extracted, so claim F1 and DS2's gold are unchanged.
- **D6:** the flagged-excerpt rule stays; DEV-01 l011 is a correct, policy-bound refusal.
- **D7:** E04 is left for the team, reported as not met and policy-bound (REQ-4.8-03).
- **D8:** E15 keeps its target and is reported as not met (+0.4%), the gold to be revisited in MVP 3.

| # | Decision | What it changes | Measured on DEV |
|---|---|---|---|
| D1 | Who runs VAL-01, and when | The one VAL run (§3 G9) | — |
| D2 | E06: credit a fact learned from an email header for header-only gold, or leave such gold out | How E06 is scored | 0.806 → 0.906 with that gold left out (48 cases) |
| D3 | E21: each project-state fact cites its own fact version in the adapter | How E21 traceability is scored | 0.210 → 0.332; other parts unchanged |
| D4 | Briefs: a `member_of` the attendees share also links a meeting to its project, beside `works_on` | The plan's brief step 2 | Not run alone; DEV-01's 4 FYP meetings depend on it, together with D5 |
| D5 | Claim F1: score a `member_of` claim with the person as subject, which lets relations be turned round by type | DS2's `member_of` span convention | Turning round alone: E05 precision 0.627 → 0.636, DEV-01 claim F1 0.831 → 0.791 |
| D6 | A flagged email's facts may answer once the injected text is removed | The rule in the main plan and ADRs 011 and 013 | DEV-01 l011 |
| D7 | E04: asks per cluster, and the new-address rule on `wip/identity-new-address-ask` | REQ-4.8-03 | E04 0.646 |
| D8 | E15: kept, re-defined or dropped | E15's target | G6 (c): unreachable on this gold |



## 6. Round 4: what the 4B model can still gain, then the 9B test (from 2026-12-25)

Rayyan asked, on 2026-12-25, for two things: improve on the 4B model whatever isn't bound by the model, then test everything on Qwen3.5-9B. The 9B model is being pulled onto the model host, an RTX 2070 with 8 GB of VRAM. This replaces "stay on the 4B model" for this test only. Which model MVP 3 uses is decided after it.

**Rules for this round:**
1. **4B fixes first, then freeze, then 9B.** The 9B run uses the same code as the 4B baseline it is compared with, so a change in score is the model's, not the code's.
2. **DEV is the comparison.** Both VAL worlds are spent. A VAL-02 run on 9B is reported only as a second look, labelled as such. The held-out check is MVP 3's locked test worlds.
3. **Speed beside quality.** On 8 GB of VRAM the 9B model is slower. PERF-03 (first token) and PERF-04 (brief p95) are reported with every score. The context is kept small enough that the whole model stays on the GPU.

| Step | Work | State |
|---|---|---|
| 4.1 | E05: no relationship from a person-to-person `works_on`; an uncertain commitment owner is no owner ([round 7](../mvp1/eval/reports/gate4-r7-dev-e05/README.md)) | **done**: DEV precision 0.574/0.551/0.737 → 0.630/0.630/0.778 |
| 4.2 | Answer forbidden claims (DEV-01 c112, DEV-03 c112): the answer takes the wrong side of a conflict | open; cause is E11's conflict resolution |
| 4.3 | E05 qualifier matched by its words; E10/E09 answers matched by value, not exact text | **done** in [round 9](../mvp1/eval/reports/gate4-r9-gold-and-scoring/README.md), under the user's instruction of 2026-12-25 to fix whatever gives false results: values matched as values in E09, E10, E11 and E21, E05 on the triple; both scorings reported |
| 4.4 | Freeze; check the 9B model loads fully on the GPU and answers | **done**: frozen at `338e071`; 9B at `num_ctx` 16384 is 88% on the GPU, about 40 tokens/s (8192 fits fully but cuts the longest extraction prompts) |
| 4.5 | DEV, all three worlds, all parts and claim F1, on 9B with a fresh cache, against the frozen 4B numbers | **done** ([round 8](../mvp1/eval/reports/gate4-r8-9b-vs-4b/README.md)): 9B is below 4B on every target that changed, also mixed (9B extraction, 4B answers) and tuned |
| 4.6 | Report which model meets which of the 17 targets, at what speed | **done**: **stay on 4B**. 4B first-token p95 5.5–6.1 s, brief p95 9.6 s with the tunnel quiet; 9B 8.8–11.7 s and 29.8 s |
| 4.7 | Answer changes from the 9B test, measured on DEV | **done**: the abstain retry is on by default (it acts only when a model abstains against the judge, which 4B never does); answer prompt v4, judge prompt v6 and the keyword rank by rarity stay selectable, as none raised a 4B target |
| 4.8 | Gold defect: the ledger states a calendar event only at its final time, so a longitudinal question asked before the event moved has the later value as gold (DEV-02 l002) | **done** ([round 9](../mvp1/eval/reports/gate4-r9-gold-and-scoring/README.md), `504ec67`): a calendar statement holds only while the event shows it, and a spec check wants every value an event shows; only DEV-02 changes. Whether TEST-01..03 need a custodian rebuild is M3-23's |

**Round 9 result ([round 9](../mvp1/eval/reports/gate4-r9-gold-and-scoring/README.md)).** One gold defect (4.8) and four scoring defects gave false results: answers, brief items and selections compared word for word, E05 relations by their free-text qualifier, and the real-model run mapping every fact of a multi-fact line to one world fact. Each fix is general. 4B on DEV after them: E09 **0.861** (met), E10 0.833 with false premise 0.889, E21 correctness 0.406, E05 precision 0.696/0.696/0.778, E11 0.421 unchanged. Rescored without rerunning, VAL-02 E05 precision is **0.821** (met). With the same scoring 4B still beats 9B on every target. What is left (E11, E21, E05 on DEV, forbidden claims, claim F1 on VAL, E04, E15) carries into MVP 3 as M3-21 to M3-23. **Gate 4 closes here.**

**Round 8 result.** The model stays Qwen3.5-4B. Claim F1, 9B live against 4B replayed: 0.689 / 0.465 / 0.602 against 0.831 / 0.743 / 0.756. Commitment F1 0.672 against 0.753, E11 0.368 against 0.421, E09 0.556 against 0.778. The open targets are bound by 4B's extraction recall and its judge's variance (E09 moves 0.778–0.806 between identical runs).

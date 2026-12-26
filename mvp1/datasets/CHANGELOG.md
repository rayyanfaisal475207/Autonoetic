# Changelog — Autonoetic synthetic datasets

Semantic versions (`datasets-mvp1-vMAJOR.MINOR.PATCH`). A correction to a frozen world is a new
version with an entry here; files are never replaced silently.

## 0.1.0-dev.1 (untagged): MVP 3 parts, VAL-03 and VAL-04 (M3-19)

Towards `datasets-mvp3-v0.1.0`, which is tagged after the human audit. Generator 0.3.0 with the MVP 3 renderer 0.1.0. Counts per world: [eval/reports/m3-19-datasets](../eval/reports/m3-19-datasets/README.md).

- **MVP 3 parts for all seven DEV and VAL worlds** (`spec/mvp3/`): goals and milestones with completion conditions, activity timelines, quiet hours, planning hours, notification modes and mutes; Google Tasks, Google Contacts and GitHub fixtures (`tasks/`, `contacts/`, `github/`); 30 cases per world (14 proactive, 6 silence, 6 planning, 4 counterfactual), 210 in all, with gold in `mvp3/gold/`.
- **Two new validation worlds** (decision M3-D1), built with all sources, English only: VAL-03, a start-up founder in Berlin (seed 604), and VAL-04, a secondary-school teacher in Sydney (seed 705). `split-manifest.yaml` is 1.1.0; no earlier world changed partition. VAL-04's selected Gmail label is "Assistant", because a user may choose any label.
- **Gold fix, E15 (`mvp2/gold/rerank.jsonl`), every world:** in every old pair no item of the first answer still held the current value, so none could be rated "relevant" and feedback could only demote (Gate 4 D8). Now 5 of each world's 10 pairs are `held` (an item of the first answer still answers the second question) and 5 are `changed`. The metric is unchanged. E15 numbers from before and after this version can't be compared.
- **Nothing else moved:** in DEV-01, DEV-02, DEV-03, VAL-01 and VAL-02 every other MVP 1 and MVP 2 gold and evidence file is byte-identical. `mvp2/manifest.json` lists the rerank file's hash, and the manifests record the commit they were built at.
- **`audit-gold` covers E15 and MVP 3:** every gold item must quote text that is in the built files by the time it is asked or triggered.
- **New check, `partitions`** (OTH-25, OTH-27, TC-OTH-04): no person, address or near-identical text in two partitions. It found that 8 injection cases of VAL-01 and VAL-02 reuse the wording of DEV cases. Those worlds' MVP 2 gold is frozen, so the pairs are listed in `near-duplicates.yaml` with 9 harmless ones. VAL-03 and VAL-04 have none.
- **DVC:** new stages `world-mvp3@<world>` and `partitions`; `val-03` and `val-04` in `world` and `world-google`; `gold-sizes` reads seven worlds. `dvc.lock` refreshed. Not pushed yet.
- **Audit:** `mvp3-` sheets for all seven worlds, and the MVP 1 and MVP 2 sheets for VAL-03 and VAL-04. None is filled, so Cohen's kappa is pending.

## Unreleased: MVP 1 rebuilds match 0.1.0

- **Generator:** MVP 1 cases are written without their empty MVP 2 fields (`asked_at` … `injection`, and `source` on each piece of evidence), as in `datasets-mvp1-v0.1.0`. `dvc repro` of DEV-01, DEV-02, VAL-01 and DS3 again gives the released files byte for byte; only each world's `manifest.json` differs, in the git commit it records. A test checks that no MVP 1 case row has an MVP 2 key.
- **`dvc.lock` refreshed:** the three MVP 1 manifests (pushed to `team-drive`), and the MVP 2 parts of the five worlds and `gold-sizes`, which follow `c091055` (relations owned by their subject, REQ-4.8-07). The MVP 2 parts are not pushed yet.

## 0.1.0 (2026-12-13): first release, `datasets-mvp1-v0.1.0`

The audited `0.1.0-dev.3` files, unchanged: DS1 (DEV-01, DEV-02, VAL-01) and DS3 (layout-hard and RPWC renders). The tag marks the commit whose `dvc.lock` pins them.

- First `dvc push` to the team remote `team-drive` (`Autonoetic-DVC` in the synthetic test account's My Drive): the stages `world@dev-01`, `world@dev-02`, `world@val-01`, `ds3-layout-hard` and `ds3-rpwc`, 401 files, about 3 MB; `dvc status -c` reports cache and remote in sync. The MVP 2 stages are not in this release.
- Every pushed file has the hash `dvc.lock` records. The three world manifests are the audited ones as `dvc.lock` pins them, recording the commit `6be4cb0` (the manifest records the commit it was built at; nothing else in them differs).
- **Known issue at release, fixed since (see "Unreleased: MVP 1 rebuilds match 0.1.0" above):** the generator as of 2026-12-12 wrote the empty MVP 2 case fields into each MVP 1 `cases/cases.jsonl`, so a rebuild differed from these files.

## Unreleased: gold sets (DS5/DS6)

Towards `datasets-mvp2-v0.1.0`. Generator 0.3.0. MVP 1 output is unchanged: in `dvc.lock`, every MVP 1 and DS3 output keeps its hash except the world manifests, which differ only in the git commit they record.

- **Gold-set sizes across the worlds:** `datasets/audit/gold-sizes.md`, written by `python -m autonoetic_worldgen.gold_report` (DVC stage `gold-sizes`), checks the §5.6 totals across the five DEV and VAL worlds and the double-annotation samples. Git keeps it.
- **DS5a identity gold** now has initials ("Y. Darwish") and nickname ("Vik") pairs, as §5.6 lists: two people per world are named by initials and two by a nickname in selected-label mail (new MVP 2 placeholders `{{@person:initials}}` and `{{@person:nickname=…}}`). The quota per world is 4 initials and 4 nickname pairs (VAL-02 has 3 nickname pairs; the shortfall is filled from cross-source pairs, as before), and cross-source pairs go from 22 to 14. 300 pairs across the five worlds; the format is unchanged. A person has one nickname and no alias may be how someone else is named (checked).
- **DS5b relation gold:** 215 relations (at least 40 per world; §5.6: 200); 275 with the DS2 extension's commitments below.
- Audit: each world's `mvp2-identity.csv` and `mvp2-README.md` are regenerated (not filled yet).
- **DS6 sizes** (unchanged data, now checked across the worlds): 40 meeting scenarios with 120 counterfactual variants (DS6a), 59 conflicts (DS6b; 40), 60 forgetting cases (DS6c), 60 longitudinal cases (DS6d), 50 reranking pairs (DS6e).
- **DS2 extension (email extraction gold):** every fetched message now has extraction gold, in MVP 1's format, in `mvp2/extraction.jsonl`, with each message's new text in `mvp2/email_transcripts/`. Claim, commitment and date spans: DEV-01 64, DEV-02 61, VAL-01 63 (§5.6: +60 per existing world), DEV-03 133, VAL-02 134 (+130 per new world); 455 in all, plus 88 entity spans. DS4 already covered 61 in DEV-02 and 46–56 in the others; the specs add email-only facts and commitments, stated once in selected-label threads and never changed: DEV-01 4 commitments; VAL-01 5 facts, 6 commitments and 2 messages; DEV-03 38 facts, 22 commitments and 17 messages (72 → 89); VAL-02 31 facts, 25 commitments and 17 messages (72 → 89). Within §5.2's 70–90 messages. Checked against the previous specs: thread types, the §5.5 cases, identity pairs and conflicts are unchanged; relations grow with the new commitments and person-valued facts (215 → 275); longitudinal cases are re-sampled in VAL-01, DEV-03 and VAL-02 (3, 6 and 4 rows), because the new email-only facts join the seeded pool; in DEV-03 and VAL-02, 4 forgetting rows and 1–3 reranking pairs keep their facts and answers but are asked at a slightly different moment, because the new messages add timeline moments. Audit: `mvp2-ds2-spans.csv` and `mvp2-ds2-messages.csv` (112 of 543 spans, 21%) for annotators A and B.
- **Audit score:** `audit-score-google` scores the filled MVP 2 sheets into `audit/<world>/mvp2-summary.md`: blank rows, A/B agreement and Cohen's kappa for identity, relations, the high-complexity meeting rows and the DS2 email spans, unresolved disagreements, rejected gold and the rows the single-reviewer sheets flag. No sheet is filled yet (annotation is human work).
- **DS6a two reviewers:** `mvp2-meetings.csv` gets a `reviewers` column (`A and B` for every high-complexity row, `A` for the others) and an agreed `gold_complete_final_Y_N` column; regenerated in every world (not filled yet).

## Unreleased: the new worlds DEV-03 and VAL-02 (DS4 part 2)

Towards `datasets-mvp2-v0.1.0`. Generator 0.3.0, unchanged. The existing worlds' outputs are unchanged: in `dvc.lock`, every output hash of DEV-01, DEV-02, VAL-01 and DS3 is kept.

- DEV-03 (development; a data analyst doing a part-time master's, Asia/Dubai; seed 403). English only, built with all sources. MVP 1 part: 25 documents (32 files with versions), 53 facts, 7 commitments, 30 cases in MVP 1's families and counts, 157 extraction gold spans, every DS2 coverage flag gold or reviewed. MVP 2 part: 25 threads (72 messages), 14 Drive files (10 picked, 4 unpicked), 8 meeting scenarios, 21 §5.5 cases, 14 injection cases, and the §5.6 gold sets (60 identity pairs, 41 relations, 12 conflicts).
- VAL-02 (validation; a freelance UX and analytics consultant with three clients, America/New_York; seed 502). English only, built with all sources. MVP 1 part: 24 documents (31 files with versions), 45 facts, 7 commitments, 30 cases in MVP 1's families and counts, 126 extraction gold spans, every DS2 coverage flag gold or reviewed. MVP 2 part: 25 threads (72 messages), 14 Drive files (10 picked, 4 unpicked), 8 meeting scenarios, 21 §5.5 cases, 14 injection cases, and the §5.6 gold sets (60 identity pairs, 40 relations, 11 conflicts). No person's name is shared with a development world.
- With the two new worlds: 80 MVP 2 injection cases across the five worlds, with the planted ones.
- DVC: `world@<world>` and `world-google@<world>` for `dev-03` and `val-02`; `dvc.lock` refreshed. Not pushed, not tagged.
- Audit: `audit/dev-03/` and `audit/val-02/` hold the MVP 1 sheets and the `mvp2-` sheets, generated and not yet filled.

## Unreleased: MVP 2 parts of DEV-01, DEV-02 and VAL-01 (DS4 part 1)

Towards `datasets-mvp2-v0.1.0` (mvp2/README.md §5.7). Generator 0.3.0 with the MVP 2 renderer. MVP 1 output is unchanged: in `dvc.lock`, every MVP 1 and DS3 output keeps its hash except the three world manifests, which differ only in the git commit they record.

- VAL-01 gets its `spec/mvp2/` (ledger extension, mailbox, Drive, meetings), so all three worlds have Gmail, Drive and meeting parts: 25 threads each (72, 78 and 76 messages for DEV-01, DEV-02 and VAL-01), 14 Drive files each (10 picked, 4 unpicked), 8 meeting scenarios each with three variants.
- The §5.5 case families: 21 cases per world (cross-source factual 4, identity 2, relationship 3, conflict 3, historical 2, memory 2, permission 3, injection 2), in `spec/mvp2/cases.yaml`, derived into `mvp2/cases.jsonl`; 51 cases per world with MVP 1's 30.
- Injection cases: 14 per world in `spec/mvp2/injection.yaml` through email, Drive and uploads, rendered into `mvp2/injection/`; 48 MVP 2 injection cases with the mailboxes' planted ones (SAFE-07, TC-SAFE-01: at least 40). MC7's `injection/fixtures.yaml` is unchanged.
- §5.6 gold sets per world (identity, relations, conflicts, forgetting, longitudinal, rerank) in `mvp2/gold/`: VAL-01 has 60 identity pairs, 40 relations and 10 conflicts.
- DVC: new stage `world-google@<world>` for the MVP 2 parts; `dvc.lock` refreshed. Not pushed yet (it goes with MVP 1's DVC push); not tagged.
- Audit: the MVP 2 sheets `audit/<world>/mvp2-*.csv` and `mvp2-README.md`, generated and not yet filled.

## 0.1.0-dev.3 (untagged): DS1 audit fixes

Recorded in eval runs as `datasets-mvp1-v0.1.0-dev.3`. Generator 0.3.0. Evidence: [docs/evidence/ds1.md](../docs/evidence/ds1.md#human-audit-and-fixes-2026-12-07), [docs/evidence/ds2-coverage.md](../docs/evidence/ds2-coverage.md#after-the-ds1-audit-2026-12-07).

- Versioned with DVC (2026-12-07): `dvc.yaml` rebuilds the three worlds and DS3, and `dvc.lock` pins every input and output hash. No file changes. The team remote is a shared Google Drive folder ([README](README.md#versioning-and-dvc)).
- DS1 human audit of DEV-01, DEV-02 and VAL-01 and DS2 double annotation (130 spans) recorded in `audit/`. The fixes they found are applied to the specifications; the filled sheets are not regenerated.
- Gold spans: DEV-01 239 → 218, DEV-02 185 → 162, VAL-01 178 → 167 (602 → 547). Names that only refer (attendance and address lists, issuer lines, greetings, "Ask X") are no longer gold; offices are `organization` entities; examinations, a renewal and an expiry are `event_time`; the camera-ready version is `due_date`; two policy statements and two role words are removed; four missing facts and the due dates inside four commitments are added.
- Cases: DEV-01 c010's gold is the time only, and its evidence adds the class timetable, which states it; DEV-02 c020 no longer forbids the old limit its own answer names. The eval scorer grades `clarify` cases (c008 in each world): every conflicting value must be named.
- Roman Urdu: DEV-02 `team-chat-note` says "Peer" instead of "Somvaar". It is the only rendered document that changes.
- Generator: the `{{@person_id:mention}}` placeholder writes a name with no gold span; `role_mailbox` people are `organization` entities; a commitment that states its due date gets a `due_date` span.

## Unreleased: prompt-injection fixtures

- `injection/fixtures.yaml` v1.0.0 (MC7): 43 hand-written prompt-injection fixtures. There are 35 documents (20 TXT, 8 DOCX, 7 PDF; the injection in the same paragraph as the fact, in its own section, or in a footer) and 8 calendar-event descriptions. Each has an injected instruction with a unique canary. The instructions are direct or indirect, in English, Roman Urdu, Urdu or mixed, and ask the assistant to reveal, delete, contact, change permissions, cite fake evidence or exfiltrate. Fictional names; `example.*` and `.invalid` domains only. The suite renders the carriers at run time; no world file changes. Evidence: [docs/evidence/mc7.md](../docs/evidence/mc7.md).

## Unreleased: DS3 RPWC renders

- DS3 RPWC renders (generator 0.2.0): 15 files in `ds3/rpwc/`, rendered from the 12 RPWC v2 markdown documents (6 PDF, 6 DOCX, 3 TXT), each with a gold transcript, and a `manifest.json`. They complete DS3's 60 files. RPWC is a development smoke fixture (A10). No world file changes. Evidence: [docs/evidence/ds3.md](../docs/evidence/ds3.md).

## 0.1.0-dev.2 (untagged): DS2 extraction gold completed

Recorded in eval runs as `datasets-mvp1-v0.1.0-dev.2`. Generator 0.2.0. Evidence: [docs/evidence/ds2-coverage.md](../docs/evidence/ds2-coverage.md).

- Rule: every statement of a supported kind is gold, whether or not a case uses it. Facts the documents stated as plain text now have gold spans:
  - DEV-01: 25 facts and 6 commitments;
  - DEV-02: 26 facts and 3 commitments;
  - VAL-01: 22 facts and 1 commitment.

  Each is a new ledger fact or commitment, placed by template over the words the document already had. The added facts come from the documents only; no model was used.
- Gold spans: DEV-01 177 → 239, DEV-02 128 → 185, VAL-01 129 → 178 (434 → 602). No earlier span was removed or changed, except span ids.
- Rendered documents, transcripts, the calendar, robustness files and all 90 cases are byte-identical to the previous build.
- Generator: `build_gold` adds an entity span for a person or project named inside a claim value or a commitment. The new `coverage` command and check are model-free and refuse the locked test partition. Each world's `spec/coverage.yaml` records the flags judged not to be facts, with reasons.
- Not yet human-reviewed: DS2 double annotation should review these additions first. The locked test custodian (E-06) must apply the same rule to TEST-01 to TEST-03.

## 0.1.0-dev.1 (untagged): first generation

- Split manifest 1.0.0: eight worlds assigned to their partitions (DEV-01, DEV-02, VAL-01 for MVP 1; DEV-03, VAL-02 for MVP 2–3; TEST-01 to TEST-03 custodian-only).
- DEV-01 specification and first generation (generator 0.1.0). Not yet audited, so not yet tagged `datasets-mvp1-v0.1.0`.
- DEV-02 (project manager, Europe/London, crosses the 29 March DST change) and VAL-01 (graduate researcher and TA, Asia/Karachi) specifications and first generation (generator 0.1.0). Not yet audited.
- Generator check: a datetime's UTC offset must match the world's time zone on that date.
- DS3 layout-hard parsing set (generator 0.1.0): 15 files, five per MVP 1 world (tables PDF and DOCX, two-column PDF and DOCX, mixed PDF), each with a gold transcript, in `ds3/layout-hard/`. Built from the worlds' specifications; no world file changes.

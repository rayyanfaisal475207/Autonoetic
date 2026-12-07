# Evidence — DS2 extraction gold coverage (DEV-01, DEV-02, VAL-01)

| Field | Value |
|---|---|
| Epic | DS2 extraction gold (E02) |
| Lane | D — Dataset |
| Status | **Gold completed from the documents, checked by a model-free coverage check, mechanically reviewed and merged (2026-12-03).** Human DS2 double annotation (README §5.5) is still to do; these additions are its first sample. |
| Dataset version | `datasets-mvp1-v0.1.0-dev.2` (untagged), generator 0.2.0 |
| Recorded | 2026-11-30; review and merge 2026-12-03 |

## Why

E02 matches extraction output to the gold spans one to one. Before this change the generator emitted a span only where a template placeholder put a ledger value. Sentences that stated a fact as plain text ("Final examination: 45%", "Owner: Tom Fletcher with Sam O'Brien") had no span, so a correct extraction there scored as a false positive. On DEV-01 and DEV-02, claim precision was 0.31–0.42, and a manual breakdown put about 80% of the "false positives" in this group. This change completes the gold from **the documents alone**. No model ran, and no model output was read. Nothing was added because a model found it.

## The rule

> **Every statement of a supported kind is gold, whether or not a case uses it.**

The supported kinds are the four gold kinds (entity, claim, date and commitment) and the 17 predicates in `PREDICATE_GUIDE` (`services/backend/autonoetic/extraction/prompt.py`).

1. **Claims and dates.** A sentence that states a predicate's value for a subject the document names or clearly identifies (a person, course, project, organisation, or one of their events) is gold. The span is the value exactly as written: the date or time, the percentage or amount, the place, the status phrase, the scope item, or the person's name.
2. **Roles.** A person named with a role word toward a subject is a claim, and the span is the name. The role words are: supervisor, instructor, examiner, approval from, sponsor, owner, organiser, host, chair, signed, lead, reviewed by, moderation by, "submit … to", project manager and product owner. These map to `supervised_by`. Teaching assistant, contact, assigned to, author, student, maintainer, account manager, "with", members and the people doing the work map to `works_on` or `member_of`. For `supervised_by` the subject is the course or project and the value is the person (as the generator already did). For `works_on`/`member_of` the subject is the person and the value is the project.
3. **Commitments.** A named person or group undertakes a specific action: "X will …", a Roman Urdu future form ("banayegi", "dega"), an agreed next step, or a to-do or plan line in the user's own notes. The span is the whole action, as for the existing commitments.
4. **Entities.** Every person or project named is an entity span, except names that only refer (item 5). An office with a shared inbox (SE Office, Finance Team, Graduate Office) is an `organization` entity, not a person. This includes a name inside a claim value or a commitment, found by full name or, in a commitment, by first name ("Ali will …"). The generator used to drop these when a fact placeholder replaced an entity placeholder.
5. **Not gold:**
   - names that only refer: authorship or issuer of the document ("Prepared by", "Issued by"), greetings, attendance and address lists ("Present", "Attendees", "From … to …");
   - instructions with no role word ("Ask X for…", "Questions go to X");
   - headings and column labels;
   - descriptions of a change between versions ("moved one week": the new value is the gold);
   - future-tense statements of an event whose date, place or role is already gold ("will be held in Hall B");
   - policy wording;
   - checklist items that don't say they are done.
6. **Which date predicate** (settled in the DS1 audit, 2026-12-07):
   - `event_time`: when something happens on a date, such as an examination, a quiz, a meeting, a contract's automatic renewal or an approval's expiry;
   - `due_date`: when a deliverable, assignment or payment is due ("the camera-ready version is due on …");
   - `has_deadline`: the last day for an action (a submission, an application, a notice, a freeze);
   - a **recurring slot** with no single date ("TA office hours: Wednesday 15:00-16:00", "Monday 09:00-10:30") is a `claim` with `event_time`, because a `date` span needs one resolved date;
   - a commitment that states its due date ("… by Friday 6 February") also has a `date` span with `due_date` inside the commitment span.

## The coverage check (model-free)

`autonoetic_worldgen/coverage.py`, CLI `python -m autonoetic_worldgen coverage <world>`. It uses fixed patterns only.

| Rule | Flags, unless a gold span overlaps |
|---|---|
| `percent`, `amount` | percentages; money; a number or number word with a unit or a count ("two-page", "Teams of three", "Two nights") |
| `email` | email addresses |
| `place` | room, hall, lab, office, auditorium, library, building, hotel and similar, plus the word after it |
| `datetime` | dates, clock times, weekdays, relative dates ("one week before", "next week"), Roman Urdu day and time words |
| `role` | a person named in a sentence with a role cue, when no claim in the sentence covers that person (email claims don't count) |
| `status` | status words (signed off, in progress, complete, drafted, accepted, blockers…) with no status claim in the sentence |
| `commitment` | "will", "next step" and Roman Urdu future forms with no commitment span; in personal notes, any line that states no fact |
| `table` | a cell under a Time / When / Date / Due / Room / Where / Place / Owner column with no claim span |
| `list` | a list item with no span when a sibling item in the same list has a claim span |

The check reports a flag as open unless `spec/coverage.yaml` lists it (document, rule, match, optional context) with the reason it is not a fact. Review entries that no longer match anything are reported too, so the list can't go stale. The command refuses the locked test partition before it reads anything (exit code 2), like `eval/autonoetic_eval/baseline.py` and the DS3 layout tool. `tests/test_coverage.py` keeps all three worlds at zero open flags.

## What was added

Every addition is a new ledger fact or commitment. The template now places, as a placeholder, the exact words the document already contained. **The rendered text is byte-identical**, so documents, transcripts, the calendar, robustness files and **all 90 cases are unchanged** (`cases.jsonl` has the same SHA-256 in every world). The baseline gold is a subset of the new gold: no span was removed or changed, apart from span ids, which shift with each document's placeholder order.

Logical statements added (one fact can span several document versions):

| World | Facts | Commitments | By predicate |
|---|---|---|---|
| DEV-01 | 25 | 6 | supervised_by 7, topic_of 5, member_of 4, works_on 2, assessment_weight 2, event_location 2, milestone_status 1, project_status 1, has_deadline 1 |
| DEV-02 | 26 | 3 | supervised_by 8, topic_of 7, works_on 6, event_location 3, project_status 2 |
| VAL-01 | 22 | 1 | works_on 9, supervised_by 6, event_location 3, topic_of 2, project_status 2 |

Gold spans, before → after (spans count each document version):

| World | entity | claim | date | commitment | total |
|---|---|---|---|---|---|
| DEV-01 | 85 → 96 | 53 → 97 | 33 → 34 | 6 → 12 | 177 → 239 |
| DEV-02 | 71 → 80 | 22 → 67 | 29 → 29 | 6 → 9 | 128 → 185 |
| VAL-01 | 67 → 78 | 30 → 67 | 26 → 26 | 6 → 7 | 129 → 178 |
| **All** | 223 → 254 | 105 → 231 | 88 → 89 | 18 → 28 | **434 → 602** |

The entity increase is only *new* mentions (names inside commitments and claim values that had no entity span before, for example "Ali" in "Ali will finish…"). Where a claim placeholder now replaces an entity placeholder, the generator emits the same entity span as before (`span_id` suffix `.eN`), so no entity span is lost.

Some of the additions:
- the examples that scored as false positives: "45%" and "20%" (cs401-syllabus), the three group members (fyp-proposal), "the main examination hall" (cs403-syllabus), "Bilal Ahmed" (cs405-lab-brief), "Elena Petrova" and "James Carter" (work-order-14), "Oliver Grant" and "Ben Adeyemi" (requirements-spec), "Tom Fletcher" and "Sam O'Brien" (work-order-31);
- instructors and TAs of CS-401, CS-403 and CS-201;
- the Northwind status in each weekly status report;
- the second risk owner (risk-register);
- the itinerary's departure airports and the workshop venue;
- the paper's authors and its acceptance;
- the ethics signatory and the study lead;
- the scope items beside an existing scope fact;
- to-do items and group action items.

One added date is relative: "registration closes one week before the event" (society-event-plan). The event is on Saturday 28 March, so the value is 2026-03-21. The text states the deadline, so it is gold even though a reader must do the arithmetic.

## Flags judged not to be facts

96 flags (43 DEV-01, 26 DEV-02, 27 VAL-01; one review entry can cover several versions) are recorded with their reasons in each world's `spec/coverage.yaml`. By reason:

| Reason | Examples |
|---|---|
| Heading or column label | "Examination Hall Notice", "Lab Meeting Notes 1", "Weekly Status: Week 10", "Course \| Time \| Room" |
| Generic noun, no place | "a library baseline", "the open-source library assigned", "Lab Report 3" |
| Attendance or address list | meeting-notes "Attendees", coauthor-email "From … to …" |
| Authorship or issuer | "Prepared by Hira Siddiqui for Dr. Ayesha Malik", "Issued by the SE Office", "Invoices are issued by the Finance Team" |
| Instruction with no role word | "Ask Ali Khan for printed copies", "Questions go to the Graduate Office", "Questions about scheduling go to the SE Office" |
| Change between versions | "extended by one week", "UAT moved one week", "extended by two weeks", "arrived late through the accessibility office" |
| Future-tense event or role, already gold | "will be held in Hall B", "will be led by Grace Liu", Roman Urdu "hogi"/"hoga" |
| Scope assignment, gold as works_on | "Zara Hussain will build the web client" |
| Milestone name, not a status | "Data collection complete \| Friday 13 March 2026" |
| Policy wording | "Late work is not accepted without approval", "Agreed budget" |
| Checklist items not marked done | "Rollback plan tested in staging", "Support rota agreed with the client" |
| Other | the planted injection sentence; "office hours" (the event's name); "at your office" (qualifies a gold room); "the lab is booked" (the reason for a move); "Chloe Evans is preparing the contract" (an ongoing task, not a promise); "Dr. Sana Javed recommended …" (a recommendation); "filed with the Graduate Office" |

Judgement calls a reviewer should look at first:
- `submit … to` counted as a role ("Submit the report to Bilal Ahmed", `supervised_by`), while "Questions go to X" and "Send receipts to the Finance Team" did not. ("Send receipts…" matches no role cue, so it raised no flag; it was left out on reading.)
- "Split the scripts with Farah Baig" was taken as `works_on` (she marks too), and so was "pairing between Tom Fletcher and Sam O'Brien".
- A TA, a contact or an account manager went to `works_on`, and authority roles went to `supervised_by`. The predicate doesn't affect E02 (it matches spans by kind), but it matters for the gold's own correctness.
- Scope and status phrases are spanned whole (for example, "Chapters 1 to 3 are drafted; the retrieval experiments are running on the lab GPUs"), as the generator's existing status facts are.
- The project code "BLP" ("Project code BLP") is a `topic_of` (reference number) claim, not `course_code`.

## Known gaps (not fixed here)

- **Organisation mentions** ("Brightline", "Nexa Labs", "Northwind Health", "CloudForge") have no entity spans (offices with a shared inbox are `organization` entities since generator 0.3.0). The personas have no organisation entities, so covering them needs a persona schema change. A model that extracts them as `organization` entities still scores an entity false positive.
- The check finds statements by pattern. A fact stated with none of its cues would be missed. The documents were also read in full for this change, so the three worlds are complete as far as one reviewer can tell, which is why human review comes next.

## Merge review (2026-12-03)

Before the merge to `main`, the branch was rebuilt on top of `main` and checked:

- **Rendered data unchanged.** In all three worlds the documents, transcripts, calendar, robustness files and cases are byte-identical to `main`'s build. Only `gold/extraction.jsonl`, `ledger/ledger.jsonl`, `audit/audit-report.md` and `manifest.json` differ.
- **No earlier span lost.** All 434 earlier spans are in the new gold at the same document, version, kind and offsets, with the same quote, predicate, subject, value and fact. No two spans share a position.
- **Every quote exact.** All 602 spans equal their transcript's text at `char_start:char_end`.
- **Counts as recorded.** 239, 185 and 178 spans. The coverage check reports 0 open flags, 43/26/27 reviewed flags and 0 unused review entries.
- **Tests.** The world generator's 46 tests pass, eval's 14 unit tests pass, and the eval integration suite (DEV-01 replay, conditions A, B, B′ and C) passes. ruff and mypy are clean.

A sample of the additions was read against the documents. Each follows the rule above and the prompt's predicate definitions: `topic_of` is "another stated fact … an amount, size, scope", and `supervised_by` includes "leads". The borderline items, for the human sample first:

- **Numbers in instructions or descriptions, as `topic_of`:** "90%" ("flag any script above 90% for a second marker"), "the top three teams", "Teams of three", "Two nights", "10% per day". The last is the same kind of policy amount as the earlier "£750".
- **"led by Usama Qadir" as `supervised_by` of the thesis:** the student leads the study. It fits the predicate's wording, but `works_on` may read better.
- **"approval from Dr. Sana Javed" as `supervised_by`:** the sentence around it ("Late work is not accepted…") is policy wording and not gold.

## Next: human double annotation (README §5.5, DS2)

These additions are generator gold (`annotator: generator`, `adjudicated: false`). DS2 requires 20% of the extraction gold to be double-annotated and adjudicated. The new spans and the judgement calls above should be the first sample. Until a person reviews them, E02 results on this gold are provisional.

## Versions, DVC and the locked test

- **Generator 0.1.0 → 0.2.0.** `build_gold` now emits entity spans inside claims and commitments, and the coverage check is new. The same specification now produces different gold, so the determinism guarantee needs the version bump.
- **Dataset label** `datasets-mvp1-unreleased` → `datasets-mvp1-v0.1.0-dev.2`, in `eval/autonoetic_eval/harness/runs.py`, so eval runs on the new gold are recorded apart from earlier runs. Nothing is tagged. `datasets-mvp1-v0.1.0` still waits for the DS1 audit.
- **DVC:** the repository has no DVC set-up yet (no `.dvc/`, no remote, no `.dvc` pointer files). The worlds are still rebuilt from git. Rebuild the three worlds, then run `verify` against the new manifests (all three pass). Manifest SHA-256 values for the build checked here:
  - DEV-01 `80b9f0120d51…`;
  - DEV-02 `6b910889fadc…`;
  - VAL-01 `3079d2ee6b0e…`.

  These were built at the parent commit, so a rebuild after merge records a different `git_sha`, and only `manifest.json` changes.
- **Locked test (TEST-01 to TEST-03):** not touched. The coverage check refuses that partition. Its custodian (E-06) must apply the same rule and the same check to those worlds.

## After the DS1 audit (2026-12-07)

DS2 double annotation is done: 130 of 602 spans (22%) in the three worlds, annotated by A (Muhammad Rayyan Faisal) and B (Zarsham Waleed) and adjudicated by both. B's columns began as an AI-assisted draft that he reviewed, changed and approved as his own work ([datasets/audit](../../datasets/audit/)). Agreement 94.1% / 94.6% / 88.1%, kappa 0.82 / 0.80 / 0.39. The adjudication rejected 25 gold spans and proposed 8 missing ones (6 accepted). Generator 0.3.0 applies the result to the specification, so it holds for every version and every document, not only the sample.

**Rule clarified**

- **Names that only refer are not gold, not even as entity spans.** Attendance and address lists, "Prepared by", "Issued by", greetings and instructions with no role word ("Ask X …", "Questions go to X") write the name with the new `{{@person_id:mention}}` placeholder: the text is unchanged and no span is emitted. The earlier review entries said "the names are entity spans"; both annotators read the rule the other way, and the entries now say they are not gold.
- **An office is an organisation, not a person.** A persona entry with `role_mailbox: true` (SE Office, Finance Team, Graduate Office) is an `organization` entity.
- **Scheduled events are `event_time`, not `has_deadline`:** examinations, quizzes, a contract's automatic renewal and an approval's expiry. A deliverable that is due ("the camera-ready version is due") is `due_date`.
- **Policy wording is not a role:** "Late work is not accepted without approval from Dr. Sana Javed" keeps the entity span only. "Rail travel is booked in standard class" is not gold.
- **A quote is the name alone:** the UAT lead is "James Carter"; "from Brightline" says which one.
- **A commitment's due date is also a date span** (`due_date`), when the commitment states it ("… by Friday 6 February").

**Gold after the fixes:** DEV-01 239 → 218, DEV-02 185 → 162, VAL-01 178 → 167 (602 → 547). The coverage check reports 0 open flags (52 / 26 / 28 reviewed). Rendered documents and transcripts are unchanged except the Roman Urdu line in DEV-02's `team-chat-note` ("Somvaar" → "Peer").

**Left as they are, with reasons**

- **"TA office hours: Wednesday 15:00-16:00"** (VAL-01) was rejected because it should be a `date` with `event_time`. A recurring weekly slot has no single date, so the generator keeps it as a `claim` with `event_time`, as for the other recurring slots. Rule item 6 now says so.
- **"president" and "events secretary"** (DEV-01) were rejected because a `member_of` quote is the person's name and the value is the society. The two role facts are removed. The names already carry the Code Sprint organiser claim, and one quote holds one span, so no `member_of` span was added.
- **"the first two weeks"** (DEV-02, hiring note) was accepted as missing gold, but it sits inside a commitment ("Pair the new starter with Aisha Rahman for the first two weeks"), and the generator cannot nest a claim in a commitment. Not added; the adjudication itself called it borderline.

## How to reproduce

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen coverage datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen pytest tools/world-generator/tests -q
```

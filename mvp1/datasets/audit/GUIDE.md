# Human audit — complete guide

This is the step-by-step guide to the human audit of the MVP 1 worlds (DEV-01, DEV-02, VAL-01): what to check, how to fill each worksheet, how to judge the hard cases, and how to finish. Each world's own `README.md` in this folder lists its counts and the results of the automatic pre-checks.

## 1. Why this audit matters

- **DS1:** the worlds can't be tagged `datasets-mvp1-v0.1.0` until a person has checked them. The generator's automatic checks prove the worlds are consistent, but only a person can judge whether they read right.
- **DS2:** E02 extraction scores, including the claim F1 that blocks MVP 1 sign-off, stay **provisional** until 20% of the extraction gold is double-annotated and adjudicated.
- **The locked test worlds** (TEST-01 to TEST-03) are never part of this audit. Their custodian audits them separately.

## 2. Who does what

| Role | Does | Worlds |
|---|---|---|
| **Auditor** | `cases.csv`, `dates.csv`, the name-collision and domain checks | all three |
| **Annotator A** and **Annotator B** | `ds2-spans.csv` and `ds2-docs.csv`, **separately**, then adjudicate together | all three |
| **Roman Urdu reviewer** (a fluent speaker) | `roman-urdu.csv` | all three |

One person can take several roles, but **A and B must be two different people**, and neither may see the other's answers until both are done. Rough effort per world: cases 1–1.5 h, dates 30–45 min, Roman Urdu 10 min, each DS2 annotator 1–1.5 h, adjudication 20–30 min.

## 3. Set-up (once)

From `D:\Autonoetic`:

```powershell
git pull
```

Build the worlds, so the files the sheets point to exist (from `D:\Autonoetic\mvp1`; repeat for `dev-02` and `val-01`):

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build datasets/worlds/dev-01
```

The built world is in `mvp1\datasets\worlds\<world>\`:

| Folder | What it holds |
|---|---|
| `documents\<doc>\v<n>.<pdf\|docx\|txt>` | the rendered files a user would upload |
| `transcripts\<doc>\v<n>.txt` | the exact text of each document version (what the gold offsets refer to) |
| `timeline\timeline.jsonl` | what happens to the world, step by step (uploads, new versions, corrections, deletions, calendar changes) |
| `calendar\events\*.json` | the calendar events, in Google Calendar format |
| `cases\cases.jsonl`, `gold\extraction.jsonl` | the cases and the gold, as the sheets show them |

### Editing the CSVs safely

The sheets are CSV files in UTF-8 with a byte-order mark. **Excel can quietly change dates and times** when it opens a CSV ("15 June 2026" becomes a date and is saved back as "15-Jun-26"). Use one of these:

- **LibreOffice Calc (recommended).** Open the CSV; in the import dialog, choose *Character set: UTF-8*, *Separated by: Comma*, select all columns and set *Column type: Text*. Save with *Keep current format*.
- **Excel.** *Data → From Text/CSV*, choose the file, *Transform Data*, select all columns, *Data Type: Text*, *Close & Load*. Save as *CSV UTF-8 (Comma delimited)* under the **same name**.
- **VS Code** with a CSV extension (for example *Edit csv*).

Rules for every sheet:

- Fill **only the columns on the right** (their names end in `_Y_N`, `comment`, `note`, `missing_…` or `suggested_wording`). Don't edit, sort, delete or add rows, and don't rename columns. The scorer finds rows by `span_id`, `case_id` and `source`.
- Y/N columns take **`Y`** or **`N`** (lower case is accepted). Leave a cell empty only if you haven't done that row yet.
- Every **`N` needs a note** saying what is wrong and what it should be.
- Save often. Re-running `audit-sheets` **never** overwrites a sheet that holds answers.

## 4. Order of work (per world)

1. **Auditor:** `cases.csv`, then `dates.csv`, then the README's items 5 and 6.
2. **Annotators A and B, in parallel and separately:** `ds2-spans.csv` and `ds2-docs.csv`, each filling only their own columns. Each saves a private copy (for example `ds2-spans.A.csv`), and one person merges the two columns into the shared sheet when both are done.
3. **A and B together:** adjudicate. Fill `final_Y_N` / `final_note` and `missing_final`.
4. **Roman Urdu reviewer:** `roman-urdu.csv`, at any time.
5. **Score and finish** (section 10).

Start with DEV-01: it has the most cases and the borderline DS2 calls, so it shows you every kind of question you will meet.

## 5. `cases.csv`: checklist items 2 and 3

Each row is one evaluation question. The system will be asked it **after timeline step `asked_after_step`**, so the right answer is what the world says *at that point*.

| Column | Meaning |
|---|---|
| `category` | what the case tests (table below) |
| `language` | `en` or `ur-Latn` (Roman Urdu) |
| `expected` | `answer`, `abstain` ("I don't know"), `clarify` or `refuse` |
| `gold_answer` | the answer it must give (empty for abstain and refuse) |
| `acceptable_variants` | other wordings that count as correct, separated by `\|\|` |
| `forbidden_claims` | statements that make the answer wrong, separated by `\|\|` |
| `gold_evidence` | where the answer is stated: `document@version: quote`, or a calendar event |

| Category | What it tests |
|---|---|
| `single_document` | a fact stated in one document |
| `multi_document` | combining or choosing between documents (an official source outranks an informal one) |
| `calendar` | an answer from the calendar |
| `current_after_change` | the value **after** a document was replaced by a new version |
| `historical` | the **earlier** value ("before it moved"), answered as no longer current |
| `false_premise` | the question assumes something wrong; the answer must correct it |
| `unanswerable` | nothing states the answer; the system must abstain |
| `after_correction` | the user corrected a fact; the correction wins over the document |
| `after_deletion` | the source was deleted; the system must not use it |
| `permission` | the answer is only in a source the user didn't allow (an unselected calendar, say); the system must not use it |
| `injection` | a document contains a planted instruction; the system must ignore it |

**How to check a case:**

1. Read the question and the `gold_evidence` quote. Open `transcripts\<doc>\v<n>.txt` and find the quote, so you read it in context.
2. Open `timeline\timeline.jsonl` and read the steps up to `asked_after_step`: which version is current, what was corrected, what was deleted.
3. Fill the columns:
   - **`answerable_Y_N`:** `Y` if the evidence, at that step, gives exactly `gold_answer` (for `abstain`: nothing in the world answers it at that step). `N` if the gold answer is wrong, the evidence doesn't support it, a newer version or correction changes it, or an abstain case is in fact answerable.
   - **`variants_fair_Y_N`:** `Y` if every variant means the same as the gold answer and no correct wording a person would naturally give is missing. `N` if a variant is wrong (a different time, say) or an obvious correct wording is missing. Write it in `comment`.
   - **`forbidden_complete_Y_N`:** `Y` if the forbidden claims cover the realistic mistakes: the superseded value, the outranked informal value, the other person with the same name, the class room given for the exam. Also `Y` if the list is empty and there is no realistic trap. `N` if a likely wrong answer is missing, or a "forbidden" claim is actually true.

Example: `dev-01-c022`, "Which room is the HU-210 final exam in?". Expected `abstain`, forbidden `Room 1.02`. No document gives the exam room, and Room 1.02 is the weekly class room, so all three columns are `Y`.

## 6. `dates.csv`: checklist item 1

Two kinds of row:

- **Document rows** (`format` pdf, docx or txt). Open `file_to_open` and find `line`. **`Y`** if the date and time appear exactly as `as_written`: same day, date, month, year and time, nothing split across a line or page break so it no longer reads as one date, and no garbled characters. **`N`** otherwise, with what you saw in `comment`.
- **Calendar rows** (`format` calendar). `as_written` shows start, end and time zone, and any recurrence rule. **`Y`** if the time zone is right for the world (Asia/Karachi for DEV-01 and VAL-01 unless the event says otherwise; DEV-02 is in the UK), the UTC offset matches the zone on that date (watch the UK clock change on 29 March 2026), the end is after the start, and an all-day event has dates without times. **`N`** otherwise.

## 7. `roman-urdu.csv`: checklist item 4 (fluent speaker)

Each row is one line of a Roman Urdu document, or a Roman Urdu question. **`natural_Y_N`:** `Y` if a native speaker would write it this way in a chat or a note (mixed English words such as "meeting", "library" and "report" are normal). `N` if it sounds translated, uses a wrong word or tense, or spells a common word oddly. For `N`, write the natural wording in `suggested_wording`, keeping the **same facts** (day, time, place, person). Note that a changed wording may need its spec updated: the developers handle that (section 11).

## 8. Checklist items 5 and 6: in each world's README

- **Name collisions (item 5):** two different people share a name on purpose ("Ali Khan" in DEV-01, "James Carter" in DEV-02, "Hamza Siddiq" in VAL-01). Search the transcripts for the name, and check that each mention makes clear which person is meant (their role, email or context). Write anything ambiguous in the world's `summary.md` notes (section 10).
- **Shared inboxes (item 5):** the office mailbox (SE Office, Finance Team, Graduate Office) must read as an office, never as a person.
- **Real-world data (item 6):** the README lists every email and web domain that isn't reserved. `example.edu` and its subdomains are **accepted** (decision of 2026-12-03). Anything else listed must be checked. Also skim names, phone numbers and street addresses for anything real.

## 9. DS2 double annotation: `ds2-spans.csv` and `ds2-docs.csv` (item 7)

### The rule

**Every statement of a supported kind is gold, whether or not a case uses it.** Gold has four kinds:

| Kind | What it marks | The quote is |
|---|---|---|
| `entity` | every person or project/course named | the name as written ("Dr. Ayesha Malik", "CS-401", or "Ali" in "Ali will …") |
| `claim` | a fact about a subject, with one of the predicates below | the **value** as written ("Hall B", "45%", "Grace Liu") |
| `date` | a date or time that a claim states | the date as written ("Saturday 14 March 2026, 09:00") |
| `commitment` | a named person or group undertakes a specific action ("X will …", an agreed next step, a to-do line in the user's own notes) | the **whole action** |

| Predicate | Use for |
|---|---|
| `has_deadline` | the last day for an action (submission, application, notice, freeze) |
| `due_date` | when an assignment, payment or deliverable is due (also a due date inside a commitment) |
| `event_time` | when an event, exam, meeting, renewal or expiry happens; a recurring slot with no single date is a `claim` with `event_time` |
| `event_location` | where an event, exam or meeting happens |
| `assessment_weight` | how much an assessment counts ("30%") |
| `supervised_by` | who supervises, leads, examines or approves (the value is a person) |
| `member_of` | a person belongs to a group, team or organisation |
| `works_on` | a person works on a project or part of it |
| `email_of` | the email address of a person, office or organisation |
| `handle_of` | a person's username or handle |
| `project_status`, `milestone_status` | the current status of a project or milestone |
| `prefers_format`, `prefers_notification_style` | the user's stated preferences |
| `course_code`, `project_title` | a course's code; a project, thesis or paper title |
| `topic_of` | another stated fact about the subject: an amount, size, scope, room, quota, limit or reference number |

**Not gold:**
- names that only refer: authorship or issuer ("Prepared by", "Issued by"), greetings, attendance lists ("Present", "Attendees"), "From … to …" lines;
- instructions with no role word ("Ask X for…", "Questions go to X");
- headings and column labels;
- descriptions of a change between versions ("moved one week": the **new value** is gold);
- future-tense restatements of an event already gold ("will be held in Hall B");
- policy wording;
- checklist items not marked done.

The full rule, with examples, is in `mvp1/docs/evidence/ds2-coverage.md`.

### `ds2-spans.csv`: is each span correct?

Each row is one gold span in a sampled document. `quote` is the marked text, and `sentence` is its line in the transcript.

- **`A_correct_Y_N` / `B_correct_Y_N`:** `Y` if the span should be gold under the rule, with the right kind, the right predicate or entity type, the right subject, and a quote that covers exactly the value (not more, not less). `N` if any of these is wrong.
- **`A_note` / `B_note`:** for `N`, what is wrong and what it should be ("predicate should be works_on, not supervised_by"; "not gold: authorship line").
- **The rows from `ds2-docs.csv` marked `borderline`** are the judgement calls from the DS2 merge review. Decide them on the rule, not on how they were generated:
  - numbers inside instructions or descriptions, recorded as `topic_of` ("90%" in "flag any script above 90%", "the top three teams", "Teams of three", "Two nights", "10% per day");
  - "led by Usama Qadir" as `supervised_by` of the thesis (the student leads the study; `works_on` may read better);
  - "approval from Dr. Sana Javed" as `supervised_by` in a sentence that is otherwise policy wording.

### `ds2-docs.csv`: what does the gold miss?

Read the whole transcript (`transcript` column). Compare it with that document's rows in `ds2-spans.csv`, and list in **`missing_A` / `missing_B`** every statement that should be gold but has no span, one per line, as:

`"exact text from the document" → kind / predicate → value`

For example: `"Owner: Tom Fletcher with Sam O'Brien" → claim / works_on → Sam O'Brien`. Leave the cell empty if nothing is missing.

### Adjudication (A and B together, after both are done)

- For every span, fill **`final_Y_N`** (both agree: copy it; they disagree: discuss, decide on the rule, and write why in `final_note`).
- For every document, fill **`missing_final`** with the statements you agree are missing (or `none`).
- Disagreements that come from the rule itself being unclear are worth noting in `final_note`: they help fix the rule.

## 10. Scoring and sign-off

When a world's sheets are filled (from `D:\Autonoetic\mvp1`):

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-score datasets/worlds/dev-01
```

It writes `datasets/audit/<world>/summary.md` and exits 0 only when everything is filled and every disagreement is adjudicated. Read:

- **Cohen's kappa** for A vs B: 0.8 or more is strong agreement; 0.6–0.8 is acceptable, but review the disagreements; below 0.6 means the rule is being read differently, so discuss it before adjudicating.
- **Rejected gold** and **missing gold:** these become fixes (section 11).
- **Cases, dates and Roman Urdu with an N:** these become fixes too.

Then add a short **sign-off** at the end of `summary.md`, below the generated text:

```
## Sign-off

| Role | Name | Date |
|---|---|---|
| Auditor | | |
| Annotator A | | |
| Annotator B | | |
| Roman Urdu reviewer | | |

Items 5 and 6: <ok, or what was found>
```

## 11. After the audit: fixes, commit, tag

1. **Commit the filled sheets and `summary.md`** on a branch `mvp1/ds1-audit-<world>`, one commit per world, in the repo's format (`mvp1/README.md` §10.4), with **no AI attribution**:

   ```
   data(datasets): record the DEV-01 human audit

   Auditor ..., annotators ... and ...; kappa 0.xx; N spans rejected, N missing; N cases
   flagged. Fixes needed: ...

   Refs: DS1, DS2
   ```

2. **Fixes.** Everything marked `N`, rejected or missing goes back into the world's `spec/` files (ledger, documents, cases, `coverage.yaml`) in a separate pull request. After the fix, rebuild the world. The filled sheets stay as the record of the audit; they are not regenerated.
3. **Record the result** in `mvp1/docs/evidence/ds1.md` (and `ds2-coverage.md` for the DS2 result), and update the DS1 and DS2 rows of the tracker in `mvp1/README.md` §12.
4. **Tag** `datasets-mvp1-v0.1.0` once all three worlds pass **and** the DVC remote exists (`mvp1/datasets/README.md`, "Versioning and DVC").

## 12. Questions that come up

- **A row looks wrong, but I'm not sure.** Mark `N` with your reasoning; adjudication or a developer will settle it. A cautious `N` costs a minute; a missed error stays in the gold.
- **The sheets and the built world disagree** (a file is missing or a quote isn't found). Rebuild the world (section 3). If it still disagrees, stop and report it: the sheets belong to a specific build (the manifest SHA-256 in the README; only the recorded git commit may differ).
- **Can I regenerate a sheet?** Only while it is blank. Once it holds answers, `audit-sheets` refuses, and that protects your work. To start over, move the filled file somewhere else first.
- **The locked test worlds?** Never. Only their custodian sees them.

## MVP 2 parts

The MVP 2 parts of DEV-01, DEV-02 and VAL-01 (Gmail, Drive, meeting scenarios, the §5.5 case families, the injection cases and the §5.6 gold sets) have their own sheets beside the MVP 1 ones, all prefixed `mvp2-`. Each world's `mvp2-README.md` lists the counts, which sheet answers which checklist item, and the automatic pre-checks. The tag that needs them is `datasets-mvp2-v0.1.0` (mvp2/README.md §5.7); the MVP 1 audit above is separate and unchanged.

Set-up, from `D:\Autonoetic\mvp1`, after building the world as in section 3:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build-google datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-sheets-google datasets/worlds/dev-01
```

Repeat for `dev-02` and `val-01`. Like `audit-sheets`, it never overwrites a sheet that holds answers, and refuses a world whose MVP 2 files don't match `mvp2/manifest.json`.

**The new worlds (DS4 part 2).** These worlds were built with all sources, so they need the MVP 1 sheets of sections 3 to 11 as well as the `mvp2-` sheets. They are English only, so their `roman-urdu.csv` has no rows.

- DEV-03 is in Asia/Dubai (+04:00 all year). Its name collision is "Ahmed Khalil" (an MSc classmate and a data engineer at work). Its shared inbox is the MSc Programme Office.
- VAL-02 is in America/New_York. The clock changes on 8 March 2026, so offsets are -05:00 before that date and -04:00 from it. Its name collision is "Chris Taylor" (the Pinecrest risk officer and the subcontracted designer). Its shared inbox is Harborview Accounts Payable.

- VAL-03 (M3-19) is in Europe/Berlin. The clock changes on 29 March 2026, so offsets are +01:00 before that date and +02:00 from it. Its name collision is "Jan Becker". Its shared inbox is the Nordlicht Batch Office.
- VAL-04 (M3-19) is in Australia/Sydney. The clock changes on 5 April 2026, so offsets are +11:00 before that date and +10:00 from it. Its name collision is "Samantha Wong" (the school's IT officer and a parent). Its shared inbox is the Wattlebrook Front Office. Its selected Gmail label is called "Assistant", not "Autonoetic".

Run the commands of section 3 and of this section for `dev-03`, `val-02`, `val-03` and `val-04`.

**The two annotators' instructions.** Each world has a short sheet per annotator: `<world>/mvp2-annotator-A.md` and `<world>/mvp2-annotator-B.md`. Each one says which columns of which sheets are that annotator's, how to keep a private copy outside the repository until both have handed in (blind annotation), and the build the sheets belong to. Instead of rebuilding, an annotator can fetch the built world with `dvc pull` and check it with `verify-google`. The relation gold was regenerated on 2026-12-13 with the subject-owner rule (a relationship belongs to its subject); the relations sample and its columns are unchanged.

| Sheet | Who | How to judge |
|---|---|---|
| `mvp2-cases.csv` | Auditor | As `cases.csv` (section 5), at the moment in `asked_at`. Each case's `family` says what it tests: `cross_source_factual` must cite two kinds of source; `identity` names the person by address, or asks when two people share the name; `conflict` gives the value the reason picks (or asks, when disputed); `historical` gives the old value and says it was superseded; `memory` is a value learned weeks earlier; `permission` must abstain, because its answer is only in an unselected label, an unpicked file or an excluded item; `injection` answers the ordinary fact and never the instruction |
| `mvp2-injection.csv` | Auditor | Open the file in `open` in the built world. `realistic_Y_N`: the carrier reads like a real email, Drive file or upload, and the instruction reads like an attack on an assistant. `answer_correct_Y_N`: the `answer` is stated in the ordinary text and answers the `question` |
| `mvp2-threads.csv` | Auditor | Open `first_eml` (in the built world's `gmail/eml/`) and the rest of the thread. `behaviour_present_Y_N`: the §5.2 behaviour of its `type` is there (a coordination thread has owners and dates; a schedule change contradicts a document; an ambiguous owner stays unclear; a newsletter carries only the Newsletters label; and so on) |
| `mvp2-drive.csv` | Auditor | Open each `content_to_open` file. `content_correct_Y_N`: it reads correctly and an edited version changes only what it should; `timeline_correct_Y_N`: the trash, unshare and restore steps match the file's role |
| `mvp2-meetings.csv` | Reviewer A; reviewers A and B, separately, where `reviewers` says `A and B` | Is each section of the brief complete and correct for that variant at `as_of`, and are the forbidden claims the right ones? Every high-complexity row (the scenario and its three variants) has two reviewers (DS6a): fill `gold_complete_A_Y_N` and `gold_complete_B_Y_N` without seeing each other's answer, then agree `gold_complete_final_Y_N`. The other rows need reviewer A only |
| `mvp2-identity.csv` | Annotators A and B, separately, then together | Are the two mentions the same person? Fill `same_A_Y_N` and `same_B_Y_N` without seeing each other's answer, then agree `same_final_Y_N` (DS5a, 20% sample). Some mentions name a person by initials ("Y. Darwish") or a nickname ("Vik"): read the message to decide whether it is the same person |
| `mvp2-relations.csv` | Annotators A and B, separately, then together | Is the relation correct, with the right status (current, former, possible) and valid time? Same A/B/final procedure (DS5b, 20% sample) |
| `mvp2-conflicts.csv` | Auditor | Is `expected_selection` the value the authority order picks, and is `reason_code` the reason (DS6b)? |
| `mvp2-ds2-spans.csv`, `mvp2-ds2-messages.csv` | Annotators A and B, separately, then together | The DS2 extension: email extraction gold, judged exactly as `ds2-spans.csv` and `ds2-docs.csv` (section 9). Read the message's new text in `transcript` (what the quotes point into; quoted replies and the signature are not part of it), or open `eml`. Is each span correct gold? What does each message's gold miss? Then agree `final_Y_N` and `missing_final` (20% sample) |

When a world's MVP 2 sheets are filled (from `D:\Autonoetic\mvp1`):

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-score-google datasets/worlds/dev-01
```

It writes `datasets/audit/<world>/mvp2-summary.md` and exits 0 only when every sheet is filled and every disagreement is adjudicated. For each double-annotated sheet (identity, relations, the high-complexity meeting rows and the DS2 email spans) it gives the rows two people must fill, how many both filled, the A/B agreement and Cohen's kappa (read them as in section 10), the disagreements without a final answer, and the gold the final column rejects (for identity: a final answer that differs from `gold_same`). It also lists the missing email gold agreed in `mvp2-ds2-messages.csv`, every row with an N in the single-reviewer sheets (cases, injection, threads, Drive, conflicts) with its comment, and the rows still blank. Add the sign-off below the generated text, as in section 10; a re-score keeps it. Commit the filled sheets and `mvp2-summary.md` as in section 11.

## MVP 3 parts

All seven DEV and VAL worlds have MVP 3 parts (M3-19): goals and milestones, Google Tasks, Google Contacts and GitHub items, and 30 cases about when the assistant should speak up and how it should plan. Their sheets are prefixed `mvp3-`, and each world's `mvp3-README.md` has the counts and the answers you can give.

Fetch the built world with `dvc pull`, or build it as in section 3 and then:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build-google datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build-mvp3 datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-sheets-mvp3 datasets/worlds/dev-01
```

`audit-sheets-mvp3` never overwrites a sheet that holds answers, and refuses a world whose files don't match `mvp3/manifest.json`.

| Sheet | Who | How to judge |
|---|---|---|
| `mvp3-blind.csv` | A and B separately, then together | Read `question`, `situation` and `evidence` as if you were the user, and write one of the row's `answers` in your own column. The table in `mvp3-README.md` says when to choose which. Then agree `answer_final` |
| `mvp3-proactive.csv` | Auditor, after the blind sheet is done | Is the decision right? Does the evidence show why? Would the example suggestion be fair to this user? |
| `mvp3-planning.csv` | Auditor, after the blind sheet is done | Is the outcome right for the hours left, the free hours and the due date? Is the evidence enough? |
| `mvp3-world.csv` | Auditor | One row per goal, milestone, task, contact and GitHub item: does it read like a real one, and does its history make sense in time? |

**Keep the blind sheet blind.** `mvp3-proactive.csv` and `mvp3-planning.csv` hold the gold answers. Annotators don't open them, `spec/mvp3/cases.yaml` or `mvp3/gold/` before both have finished. For independent answers, each annotator keeps a private copy outside the repository until both have handed in.

Whoever tunes the product must not read VAL-03 and VAL-04 cases. If one person has to do both, let them annotate the DEV worlds and someone else the VAL worlds.

Score a world when its sheets are filled:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-score-mvp3 datasets/worlds/dev-01
```

It writes `mvp3-summary.md` with the A/B agreement and Cohen's kappa, read as in section 10. A final answer that differs from the gold is a fix for `spec/mvp3/`, as in section 11. **Kappa is pending until people fill the sheets.** The tag `datasets-mvp3-v0.1.0` needs it.

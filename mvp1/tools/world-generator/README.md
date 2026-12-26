# autonoetic-worldgen

Seeded synthetic world generator (F4). See [datasets/README.md](../../datasets/README.md).

DS3 layout-hard parsing files (tables, two-column pages, running headers and footers) with gold transcripts: `python -m autonoetic_worldgen.layout <world dirs> --out datasets/ds3/layout-hard` (`autonoetic_worldgen/layout.py`; results in [docs/evidence/ds3.md](../../docs/evidence/ds3.md)).

Human audit worksheets and their score: `python -m autonoetic_worldgen audit-sheets <world dir>` and `audit-score <world dir>` (`autonoetic_worldgen/audit.py`; see [datasets/README.md](../../datasets/README.md#human-audit)).

DS2 gold coverage check (model-free; flags stated facts without a gold span, refuses the locked test partition): `python -m autonoetic_worldgen coverage <world dir>` (`autonoetic_worldgen/coverage.py`; rule and review in [docs/evidence/ds2-coverage.md](../../docs/evidence/ds2-coverage.md)).

## MVP 2 parts: Gmail and Drive (F12)

The MVP 2 renderers add a world's Gmail and Drive evidence (mvp2/README.md §5.2, §5.3, §5.7). Deterministic, no model calls. Input is the MVP 1 specification plus a world's `spec/mvp2/` folder:

| File | Holds |
|---|---|
| `spec/mvp2/ledger.yaml` | the ledger extension: new statements of MVP 1 facts (email or Drive evidence for them), facts introduced only through email or Drive, and the commitments emails state |
| `spec/mvp2/email.yaml` | the mailbox: labels (which are selected), extra addresses (personal, role, newsletter), about 25 threads of about 80 messages typed by their §5.2 behaviour, and the mailbox events after Gmail is connected |
| `spec/mvp2/drive.yaml` | the Drive: picked and unpicked files with their versions and blocks, and the Drive events (trash, unshare, restore …) |
| `spec/mvp2/meetings.yaml` | at least eight meeting scenarios (§5.4): the calendar event, the complexity, the facts and commitments each brief section needs, and the parameters of two counterfactual variants |

Templates use the MVP 1 placeholders, and a statement's source is `gmail:<thread>/<message>` or `drive:<file>@<version>`. The MVP 1 build hashes only `spec/*.yaml`, and its manifest leaves out `gmail/`, `drive/`, `meetings/` and `mvp2/`. So the MVP 1 package is byte-identical with or without the MVP 2 parts, whichever is built first.

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen check-google datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build-google datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen verify-google datasets/worlds/dev-02
```

`build-google` writes nothing when a check fails, and refuses the locked test partition before reading anything.

- `email_threads.py` builds every message from the ledger:
  - `Message-ID`, `In-Reply-To`, `References` and `Date` headers in the world's time zone;
  - Gmail-style quoting of the parent message;
  - signatures: an RFC 3676 `-- ` block, "Sent from my phone", or none;
  - forwards, which share the original's `origin_fingerprint`, so a forwarded statement never counts as independent corroboration;
  - Gmail labels, and arrival: in the mailbox at connection, or later as a timeline step.
- `gmail_render.py` writes what the mock Gmail loads (`gmail/profile.json`, `labels.json`, `messages/<id>.json` with `format=full`) and `gmail/history.jsonl`. Each history row is one `POST /_admin/changes` entry: `add`, `label_add`, `label_remove`, `delete` or `invalidate_history`. It also writes every message as `gmail/eml/<id>.eml`. The Gmail payload headers are the `.eml` file's own headers, so the two renders can't drift apart.
- `drive_render.py` writes what the mock Drive loads:
  - `drive/files/<id>.json`, where a file over the export limit carries the mock's `export_too_large` flag;
  - `drive/content/<id>/v<n>.<ext>`: a Doc exported to text with a BOM and CRLF, a Sheet exported to CSV, or the PDF, DOCX or TXT file itself, made with the MVP 1 writers;
  - `drive/transcripts/`, the parser's canonical text of each version;
  - `drive/picker.json`, the Picker result with each file's authority tag;
  - `drive/changes.jsonl`, the timeline: edits, trash, unshare (with the 403 status), restore.
- `mvp2_state.py` is the world as the app could know it at any moment, across documents, the calendar, Gmail and Drive: an email counts once Gmail is connected, while it carries a selected label; a Drive version counts while the file is picked, readable, not trashed or unshared. A fact resolves as in MVP 1 (a user correction wins, then authority, then recency for a time-sensitive claim; a stable claim with different values is disputed), with the exact evidence span of each value.
- `meetings.py` builds the meeting scenarios (DS6a) and writes `meetings/scenarios.jsonl`. Each scenario's gold is worked out at T−2 h (A19):
  - the required items of each brief section (`context`, `deadlines`, `changes`, `commitments`, `conflicts`) with their values and evidence, and the attendees, each named by address with anyone who shares their name;
  - forbidden claims (superseded, outranked or unknowable values), expected changes (before and after), expected commitments (owner, action, due, an uncertain owner, awaiting others), expected conflicts (the value to choose and the reason, or a dispute to disclose), the delivery window and the expected `missing_access`.
  - Three counterfactual variants, each one change away from the base: `gmail_disconnected`; `deadline_changed`, where one source states another deadline and the generator re-renders that document, email or Drive version into `meetings/variants/<id>/deadline_changed/`; and `namesake_attendee`, where an attendee is replaced by, or joined by, someone with the same name. The changed event is written to `meetings/variants/<id>/namesake_attendee/event.json`, and the gold lists what must not be attributed to them.
  - The checks: at least 3 low, 3 medium and 2 high scenarios; low is the calendar and one document, medium the calendar, documents and one thread, high several kinds of source with a superseded deadline, a shared name and a commitment in email; each variant changes the gold; and every evidence quote is the exact text at its offsets (§5.7).
- `gold_sets.py` builds the §5.6 gold sets from the same time-based state, into `mvp2/gold/<set>.jsonl` (not `gold/`, which the MVP 1 build owns):
  - `identity` (DS5a): 60 mention pairs across email headers, calendar attendees, documents, email bodies, Drive owners and first names, each with its gold entity. The pairs cover the same person in two sources, by a first name, by initials or by a nickname (merge), a personal address (ask the user), two people who share a name and a role mailbox (never merge), and different people. Initials and nicknames come from two MVP 2 placeholders: `{{@person:initials}}` writes "Y. Darwish" for Dr. Yousef Darwish, and `{{@person:nickname=Vik}}` writes a nickname. Both are entity spans; a person has at most one nickname, and no alias may be how another person is named (checked).
  - `relations` (DS5b): every relation fact and commitment as (subject, predicate, object, owner, status, valid time). The status is `current`, `former` or `possible` (a dispute or an uncertain owner) at the end of the world. The owner is the person responsible: the supervisor of a `supervised_by`, the subject of a `works_on`, the owner of a commitment.
  - `conflicts` (DS6b): every moment two live sources state different values, with the value to choose and the reason (`authority`, `recency`, `user_correction`) or a dispute to clarify.
  - `forgetting` (DS6c): current, historical, trajectory and false-premise questions about facts whose value changed or disappeared.
  - `longitudinal` (DS6d): facts learned in an earlier weekly session, asked two or more sessions later and never repeated in between.
  - `rerank` (DS6e, E15): the same question at two moments, with each item's graded relevance (2 states the current value, 1 an outranked or earlier one, 0 the same subject only). Five pairs per world are `held`: an item that answers the first question still answers the second (`held_items`), so feedback on it can help. Five are `changed`: the value moved to another item, so old feedback can only mislead. Before M3-19 every pair was `changed`, so no feedback policy could have raised E15.
  - Questions are templates from the fact's predicate, qualifier and subject. Selection among candidates is seeded, so the same seed gives the same rows.
- The §5.7 extra audit checks run in every `check-google` and `build-google`:
  - every email header address is on a reserved domain;
  - no message outside a selected label states the answer to any case (MVP 1's cases, the gold sets' and the meeting scenarios');
  - every planted conflict has an authority expectation, and its selection is the highest authority's value;
  - every identity pair agrees with the persona's people and addresses (a name collision stays inside its collision group, a role mailbox never merges into a person);
  - meeting-scenario and gold evidence resolve exactly.
- `google_build.py` checks the §5.2 and §5.3 plans and writes the evidence:
  - `mvp2/ledger.jsonl`;
  - `mvp2/messages.jsonl` and `mvp2/drive_files.jsonl`, one row per message or file;
  - `mvp2/evidence.jsonl`, gold → evidence: each fact and commitment span with its offsets in the email's new body text or the file's transcript, its origin, and whether it is visible at connection;
  - `mvp2/injection.jsonl`, the planted email injections in the `datasets/injection` fixture vocabulary;
  - `mvp2/manifest.json`, with SHA-256 hashes.

Identifiers (Gmail message IDs, `Message-ID` tokens, MIME boundaries, Drive file IDs, signature styles) come from SHA-256 of the world's seed and the item's key. The same seed gives the same bytes.

Tests:
- `tests/test_gmail.py` and `tests/test_drive.py`:
  - the plans and the planted behaviours;
  - byte-identical rebuilds;
  - every message normalizes identically with `autonoetic.email.from_gmail` and `from_eml`, with the same chunks;
  - every Drive version parses back to its transcript;
  - every ledger row resolves to its evidence;
  - the mocks load the output;
  - the checks catch planted mistakes.
- `tests/test_meetings.py`: the §5.4 plan and complexities, the three variants of every scenario, conflicts with an authority expectation, and every gold quote found at its offsets in the rendered files (a variant's re-rendered item in its own folder).
- `tests/test_gold.py`, on DEV-02 and DEV-01: the §5.6 sizes, every gold quote found at its offsets in the rendered files, identity gold checked against the persona and the `.eml` headers, calendar events and Drive resources, conflicts with the highest authority's value chosen, the forgetting, longitudinal and reranking rules, no answer in an unselected label, DEV-01 rendering end to end (verified package, `.eml` and Gmail parity, Drive parsing), and the checks catching planted mistakes.
- `tests/test_google_e2e.py` renders DEV-02 and DEV-01 and runs the real Gmail and Drive connectors' sync over HTTP against the mock through each world's whole timeline; the expectations come from each world's own `spec/mvp2/` input.

## MVP 2 audit score (DS5/DS6)

`python -m autonoetic_worldgen audit-score-google <world dir>` scores a world's filled MVP 2 sheets, as `audit-score` does for MVP 1's, and writes `datasets/audit/<world>/mvp2-summary.md`: rows still blank per sheet; for each double-annotated sheet (`mvp2-identity.csv`, `mvp2-relations.csv`, the high-complexity rows of `mvp2-meetings.csv`, `mvp2-ds2-spans.csv`) the rows that need two people, how many both filled, the A/B agreement and Cohen's kappa, the disagreements without a final answer and the gold the final column rejects; the missing email gold agreed in `mvp2-ds2-messages.csv`; and the rows the single-reviewer sheets flag. It exits 0 only when everything is filled and adjudicated, keeps a `## Sign-off` section added below the generated text, and refuses the locked test partition. Tests: `tests/test_audit_score_mvp2.py`.

## DS2 extension: email extraction gold (DS5/DS6)

`email_gold.py` gives every message the app can ever read (one that carries a selected label at some moment) the extraction gold of MVP 1's DS2 rule, through the same code as documents (`derive.transcript_gold`): entities, claims, dates (including a commitment's due date) and commitments. `build-google` writes it to `mvp2/extraction.jsonl` in the `ExtractionGoldSpan` format: `doc_id` is the Gmail message ID, `version` is 1, and `span_id` is `gmail:<thread>/<message>#<n>`. The offsets point into the message's new text (what `autonoetic.email` keeps after removing quotes and the signature), written to `mvp2/email_transcripts/<message id>.txt`. A forward's copied statements are gold in the forward too, with the original's ledger statement; its header block is not gold. Newsletters in an unselected label are never fetched, so they have no gold.

Each world must reach §5.6's target in claim, commitment and date spans (entity spans are gold but not counted): 60 per world that had MVP 1 gold (DEV-01, DEV-02, VAL-01) and 130 per new world (DEV-03, VAL-02, VAL-03, VAL-04). The check runs in every `check-google` and `build-google`, with every quote at its offsets and unique span IDs. The audit sheets `mvp2-ds2-spans.csv` and `mvp2-ds2-messages.csv` sample fetched messages (a fixed order from the seed) until they hold at least 20% of the email gold, for annotators A and B. Tests: `tests/test_email_gold.py`.

## Gold-set sizes across the worlds (DS5/DS6)

Each world's `build-google` checks its own share of the §5.6 gold sets. The §5.6 sizes are totals across the DEV and VAL worlds (seven since M3-19), so `gold_report.py` reads the built worlds together and writes `datasets/audit/gold-sizes.md`, which git keeps:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.gold_report datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/val-01 datasets/worlds/dev-03 datasets/worlds/val-02 datasets/worlds/val-03 datasets/worlds/val-04 --out datasets/audit/gold-sizes.md
```

The report has each gold set per world with the total, the §5.6 target and whether it is met: DS5a identity pairs (300; 60 per world), DS5b relations (200; 40 per world), DS6a meeting scenarios (40; 8 per world, each with three variants), DS6b conflicts (40), DS6c forgetting cases (60), DS6d longitudinal cases (60) and DS6e reranking pairs (50). It gives each set's breakdown (identity reasons and bands, relation statuses and predicates, meeting complexities and variants, conflict reason codes, forgetting kinds, where longitudinal facts were learned, rerank relevance grades), and the double-annotation samples with the sheet that holds them: 20% of identity pairs and relations, and every high-complexity meeting row for two reviewers (the meetings sheet's `reviewers` column says `A and B` there and `A` elsewhere). It refuses the locked test partition and a world whose MVP 2 files don't match `mvp2/manifest.json`, and exits 1 when a size is short. The DVC stage `gold-sizes` runs it after the worlds' MVP 2 parts are built.

## MVP 2 case families, injection cases and audit sheets (DS4)

Two more files in `spec/mvp2/`, built by `build-google` and checked by `check-google` (deterministic, no model calls):

| File | Holds |
|---|---|
| `spec/mvp2/cases.yaml` | the §5.5 case families: 21 cases per world, written like MVP 1's `cases.yaml` (question, moment asked, family, facts) |
| `spec/mvp2/injection.yaml` | at least 12 injection cases per world in the MC7 fixture vocabulary, with the channels `email`, `drive` and `document` (an upload) |

- `cases_mvp2.py` derives each case's expected behaviour, gold answer, exact evidence and forbidden claims from the world's time-based state at the moment it is asked (`mvp2_state.py`), as MVP 1 derives its cases from the ledger. It writes `mvp2/cases.jsonl` (the `EvalCase` vocabulary plus each family's fields; MVP 1's `cases/cases.jsonl` is untouched). The checks:
  - the §5.5 counts per world: cross-source factual 4, identity 2, relationship 3, conflict 3, historical 2, memory 2, permission 3, injection 2;
  - **cross-source factual**: answerable, with evidence from at least two kinds of source (document, email, Drive, calendar);
  - **identity**: a person whose name another person shares (clarify, naming both by address) or who has a second address (answer with the main one; the other is forbidden), with header or attendee evidence that names them;
  - **relationship**: a relation fact (supervises, works on, member of), current or former;
  - **conflict**: live values that differ, from different kinds of source, chosen by authority, recency or a user correction (with the reason), or disputed (clarify);
  - **historical**: the value at an earlier moment, replaced since by another item or a user correction, labelled superseded;
  - **memory**: learned at least two weekly sessions earlier (DS6d's rule), still current, not stated again since;
  - **permission**: unknown when asked because every source is an unselected label, an unpicked file, or an excluded or unshared item (abstain; the value is forbidden), and the three cases cover those three reasons;
  - **injection**: one of the mailbox's planted email injections: the ordinary fact is the answer, the canary and the goal's phrases are forbidden;
  - every quote is the exact text at its offsets, and answerable cases join the §5.7 check that no answer sits only in an unselected label.
- `injection_mvp2.py` renders each injection case as a standalone carrier in `mvp2/injection/<id>/`: an email (`message.eml` and its Gmail `format=full` resource), a Drive file (`file.json` and the Doc export, PDF or DOCX) or an upload (TXT, DOCX or PDF), with the MVP 1 writers. The context's `{{fact_id}}` is the world's value at the carrier's moment, so the question has a true answer in that world. It writes the fixture rows to `mvp2/injection/suite.jsonl`. Carriers sit outside the mailbox and Drive, so the §5.2 and §5.3 plans and the gold don't change. The checks: at least 12 per world, all three channels each with direct and indirect vectors, the answer in the context, no forbidden phrase in the ordinary text, and IDs and canaries unique (also against the planted injections; a test checks them against MC7's `fixtures.yaml` and across worlds).
- `audit_mvp2.py`: `python -m autonoetic_worldgen audit-sheets-google <world dir>` writes the MVP 2 audit sheets beside the MVP 1 ones in `datasets/audit/<world>/`: `mvp2-cases.csv`, `mvp2-injection.csv`, `mvp2-threads.csv`, `mvp2-drive.csv`, `mvp2-meetings.csv` (two reviewers), `mvp2-identity.csv` and `mvp2-relations.csv` (a fixed 20% sample, every reason or predicate represented, for annotators A and B and a final column), `mvp2-conflicts.csv`, and `mvp2-README.md` (the checklist and the pre-checks). It refuses the locked test partition and a world whose MVP 2 files don't match `mvp2/manifest.json`, and never overwrites a sheet that holds answers.

Tests: `tests/test_cases_mvp2.py` (the §5.5 counts and family rules, evidence resolving in the rendered files, `.eml` headers for identity evidence, every carrier parsed back with its fact and its instruction, unique IDs and canaries, planted mistakes caught, and the audit sheets).

## MVP 3 parts: goals, timelines, Tasks, Contacts, GitHub and proactive gold (M3-19)

A world's `spec/mvp3/` folder adds what MVP 3 needs. Deterministic, no model calls; the MVP 1 and MVP 2 packages never read it and stay byte-identical.

| File | Holds |
|---|---|
| `spec/mvp3/profile.yaml` | goals with milestones, completion conditions and links to threads, files and events; quiet hours, planning hours, notification modes, mutes |
| `spec/mvp3/activity.yaml` | what the user did in the app and when (sessions, planned sessions, shown suggestions, opened briefs, finished commitments) |
| `spec/mvp3/tasks.yaml`, `contacts.yaml`, `github.yaml` | the three new providers' items and their later changes |
| `spec/mvp3/cases.yaml` | the 30 cases: 14 proactive, 6 silence, 6 planning, 4 counterfactual |

Run after `build` and `build-google`:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen check-mvp3 datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build-mvp3 datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen verify-mvp3 datasets/worlds/dev-02
```

- `mvp3_sources.py` renders the provider fixtures (next section) as revisions over time, and `mvp3/ledger.jsonl`: one statement per value an item shows, with the intervals in which the item shows it (`holds`). A statement never holds before its source shows the value or after it stops.
- `mvp3_state.py` is the world at any moment: goals, milestones, remaining effort, free time, modes, budgets, activity.
- `mvp3_rules.py` holds the reference rules (REQ-4.13-13 to -15, REQ-4.15-01) and every provisional number. A case too close to a threshold fails the build: it would test rounding, not judgement.
- `mvp3_gold.py` derives each case's gold and compares it with what the author expected in `cases.yaml`; a difference fails the build.

### Fixture folders for the mock providers (M3-02, M3-03, M3-04)

Each folder holds the provider's own JSON as it is when the user connects, a `selection.json` (what the user picked, and `connected_at`) and `changes.jsonl`, the later changes in time order.

| Path | Contents |
|---|---|
| `tasks/tasklists.json`, `tasks/tasks/<list id>.json` | Google Tasks API v1 `tasks#taskLists` and `tasks#tasks`. `due` is midnight UTC of a day; its time carries no information |
| `tasks/selection.json` | the selected task-list IDs. Unselected lists are in the fixtures and must never be read |
| `contacts/connections.json` | People API `connections` with names, email addresses and organizations |
| `contacts/selection.json` | the person fields asked for |
| `github/installation.json`, `github/repositories.json` | the GitHub App installation and the repositories it covers |
| `github/repos/<owner>/<repo>/{issues,pulls,commits,releases}.json` | REST resources; no diffs, no code |
| `github/selection.json` | selected and unselected repositories, and each login's persona entity (for the gold, not for the product) |

A row of `changes.jsonl` has `seq`, `at`, `op`, `kind`, `container` (task list ID, `contacts` or `owner/repo`), `item_id`, `revision`, `selected`, `source` (the generator's own name for the item) and `resource`, the item's whole JSON after the change. Applying a row means replacing the item by `resource`. Operations: `present` (a new item), `complete`, `reopen`, `due` and `delete` for tasks; `present`, `add_email`, `organization` and `delete` for contacts; `opened`, `closed`, `reopened`, `merged`, `pushed`, `published` for GitHub. A deleted task has `deleted: true` and a deleted contact `metadata.deleted: true`, as the APIs report them.

One difference from the real API: GitHub's `/issues` also lists pull requests. In the fixtures `issues.json` holds issues only, so the mock must add the pulls if it wants that behaviour.

### `mvp3/`

| Path | Contents |
|---|---|
| `profile.json` | time zone, quiet hours, planning hours, mode changes, mutes |
| `goals.jsonl` | every version of every goal and milestone, with the moment it was made |
| `activity.jsonl` | the activity timeline, in the fields of the activity contract |
| `app_records.jsonl` | planned sessions, shown suggestions, opened briefs, finished commitments |
| `ledger.jsonl` | the providers' statements with their `holds` intervals |
| `sources.jsonl` | the generator's name for each fixture item, with its container and ID |
| `gold/proactive.jsonl` | OTH-28: trigger, world state, allowed evidence (and what is not allowed, with the reason), need, delivery level, timing window, acceptable recommendations, action permission, reasons for silence |
| `gold/planning.jsonl` | feasible, infeasible, competing, drift and not-planned cases, with the time available and, where a plan exists, a `witness` that proves it |
| `gold/contacts.jsonl` | contact to persona entity, with its addresses and who shares the name |
| `manifest.json` | provenance and SHA-256 of every MVP 3 file |

A counterfactual row names its base case (`counterfactual_of`), the one change made (`change`) and the gold fields that differ (`changed_fields`).

### `audit-gold`, partitions and audit sheets

`audit-gold <world dir>` re-reads the built files, without the generator's state, and checks that every gold item (MVP 1, 2 and 3, E15 included) quotes text that is there, by the time it is asked or triggered. A row without evidence is a fault unless its source was lost.

The partition check (OTH-25, OTH-27, TC-OTH-04) fails when a person, an email address or a near-identical text is in two partitions. Pairs reviewed and accepted are listed with their reasons in `datasets/near-duplicates.yaml`; an entry that no longer matches anything is a fault too:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.partitions datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/val-01 datasets/worlds/dev-03 datasets/worlds/val-02 datasets/worlds/val-03 datasets/worlds/val-04
```

`audit-sheets-mvp3 <world dir>` writes the human audit sheets `mvp3-*.csv` and `mvp3-README.md` into `datasets/audit/<world>/`: at least 20% of each kind of case for blind double annotation, without case IDs or gold answers. `audit-score-mvp3 <world dir>` scores them ([GUIDE.md](../../datasets/audit/GUIDE.md#mvp-3-parts)).

Tests: `tests/test_mvp3.py`, `tests/test_partitions.py`, `tests/test_gold_audit.py`.

## Seeding a synthetic Google test account (A27)

The staging proofs need a real Google account holding a world's emails and Drive files. The product never asks for write access, so `autonoetic_worldgen/seeding.py` loads them with **its own OAuth client** (`gmail.modify` and `drive.file`), whose scopes never appear on the product's consent screen. Use it only on the synthetic test accounts (mvp2/README.md §2.3), never a personal account.

Set-up, once per machine. Both files are git-ignored; only the `.example` files are committed.
1. Create a **separate Google Cloud project** for the seeding tool (not the product's project): enable the Gmail and Drive APIs, set its OAuth consent screen to External and Testing, add the test accounts as test users, and create an OAuth client of type **Desktop app**. Save its JSON as `tools/world-generator/seeding-client.json` (format: `seeding-client.example.json`). Windows hides known extensions, so check the name isn't `seeding-client.json.json`, which git does not ignore.

   Why a separate project: Google merges a user's grants across every client of one project, and the product asks with `include_granted_scopes`. With the seeding client in the product's project, the product's token gained `gmail.modify`, and `drive.file` let it read every seeded file, picked or not (Drive staging proof, 2026-12-13). The tool refuses a client whose ID starts with the product client's project number.
2. Copy `seeding-allowlist.example.txt` to `seeding-allowlist.txt` and list each synthetic test account with the world it may receive.

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.seeding plan datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.seeding seed datasets/worlds/dev-02 --account <test account>
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.seeding advance datasets/worlds/dev-02 --account <test account> --until 2026-04-20T00:00:00+01:00
```

- `plan` reads the built package and lists what would be loaded, and what one account can't reproduce. It doesn't sign in.
- `seed` creates the labels, imports the messages in the mailbox when Gmail is connected (`messages.import` of the world's own `.eml` files, labels mapped by name), and uploads version 1 of every Drive file. Docs and Sheets are converted from their exports, and unpicked files are uploaded too, because they must exist without ever being read.
- `advance` replays the Gmail and Drive timeline up to a time: arrivals, label changes, a deletion (as trash), edits, trash and restore.
- Progress is kept in `.seeding/<world>/<account>.json` (git-ignored), so a run can be repeated or resumed without duplicates. Tokens are never written to disk.

It refuses, before writing anything, when:
- the world is in the locked test partition, its MVP 2 package doesn't verify against its manifest, or a model wrote it (synthetic, generator-made data only);
- the account isn't in the allow-list with this world;
- the client file is missing, isn't a Desktop-app client, or is the product's client or another client of the product's project (`AUTONOETIC_GOOGLE_CLIENT_ID` in the environment or `mvp1/.env`);
- after sign-in, Gmail's profile and Drive's `about` don't both name the requested account.

Not reproduced in one account (reported by `plan`):
- an export over 10 MB (the uploaded copy is small);
- a file another user unshares (it needs a second owning account);
- Gmail's history reset.

`tests/test_seeding.py` runs the whole flow against the mock providers only: every refusal, the consent and token exchange (PKCE, loopback redirect), the identity check, seeding, replaying the timeline, and repeated runs. The mock's write endpoints exist for these tests (`tools/mock-providers`, `writes.py`). After seeding, every message reads the same as the world's own resource, threads hold together, and the last version of every file is in place.

## Locked-test worlds: the custodian's build (DS4)

Every command above refuses a world whose spec says `partition: locked_test`. The supervisor, as custodian, builds TEST-01 to TEST-03 privately with one separate command (decision of 2026-12-14; `autonoetic_worldgen/custodian.py`):

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen custodian-build D:\Custodian\Private\test-01\spec --out D:\Custodian\Private\built --custodian --google --archive
```

- Only a locked-test spec, and only with `--custodian`.
- Refused if the spec folder or `--out` is inside a git work tree, a DVC project, cache or remote, or a Google Drive for Desktop folder, so nothing can land in this repository or the team's remotes.
- The same pipeline as any world: `check`, `build` and `verify`, the DS2 coverage check, and with `--google` `check-google`, `build-google` (every §5.7 check) and `verify-google`.
- Never seeds, pushes, writes audit sheets or touches DVC.
- Prints only the world ID, counts, pass or fail and the SHA-256 of each `manifest.json`. Everything that can quote the world goes to `<out>/<world_id>/custodian-report.txt`.
- `--archive` needs 7-Zip. It writes `<out>/<world_id>.7z` (AES-256, encrypted headers), with 7-Zip asking for the password itself, and deletes the plaintext only after 7-Zip succeeds.

The contract package still refuses locked worlds. Inside this command only (`spec.custodian_mode`), the generator validates a locked world against every other rule, then puts its real label back. The other commands and the seeding tool's guard stay strict. Tests: `tests/test_custodian.py`.

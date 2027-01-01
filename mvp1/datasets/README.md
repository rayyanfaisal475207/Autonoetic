# datasets

Synthetic evaluation worlds for Autonoetic (mvp1/README.md §5). **Synthetic only**: fictional people and organisations on reserved domains (`example.edu`, `example.com`). No real personal data, and never the locked test.

## What lives where

| Item | Where | In git? |
|---|---|---|
| Rules, [split manifest](split-manifest.yaml), [CHANGELOG](CHANGELOG.md), [licence register](LICENCES.md) | here | yes |
| Each world's hand-written **specification** (generator input) | `worlds/<id>/spec/*.yaml` | yes |
| Everything the generator writes (documents, transcripts, calendar JSON, cases, gold, manifest) | `worlds/<id>/…` | **no**: ignored by git, tracked by DVC through `dvc.yaml` and `dvc.lock` (see below) |
| Prompt-injection fixtures (MC7) | `injection/fixtures.yaml` | yes: hand-written |
| Locked test (TEST-01 to TEST-03) | the custodian's encrypted remote only | **never** |

## Worlds

[split-manifest.yaml](split-manifest.yaml) assigns all ten worlds to their partitions. The assignment of the first eight was fixed before any model tuning; VAL-03 and VAL-04 were added for MVP 3 (decision M3-D1) as validation worlds nobody has tuned on. It and is validated by `autonoetic_contracts.worlds.SplitManifest`.

| World | Partition | For | Status |
|---|---|---|---|
| DEV-01 (final-year SE student, Asia/Karachi) | development | MVP 1, MVP 2 | **generated**, MVP 1 audited (DS1); MVP 2 parts (DS4) awaiting human audit |
| DEV-02 (project manager, Europe/London) | development | MVP 1, MVP 2 | **generated**, MVP 1 audited (DS1); MVP 2 parts (DS4) awaiting human audit |
| VAL-01 (graduate researcher and TA, Asia/Karachi) | validation | MVP 1, MVP 2 | **generated**, MVP 1 audited (DS1); MVP 2 parts (DS4) awaiting human audit |
| DEV-03 (data analyst doing a part-time master's, Asia/Dubai) | development | MVP 2–3 | **generated** (DS4), English only, all sources; awaiting human audit |
| VAL-02 (freelance consultant with several clients, America/New_York) | validation | MVP 2–3 | **generated** (DS4), English only, all sources; awaiting human audit |
| VAL-03 (start-up founder, Europe/Berlin) | validation | MVP 3 | **generated** (M3-19), English only, all sources; awaiting human audit |
| VAL-04 (secondary-school teacher, Australia/Sydney) | validation | MVP 3 | **generated** (M3-19), English only, all sources; awaiting human audit |
| TEST-01 to TEST-03 | locked test | configuration freeze | custodian only |

All seven DEV and VAL worlds also have MVP 3 parts (M3-19), awaiting human audit. VAL-01 and VAL-02 have been scored in earlier gates, so only VAL-03 and VAL-04 are held out for MVP 3.

## Building a world

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen check datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen verify datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen coverage datasets/worlds/dev-01
```

`check` validates the specification only. `build` writes the world package: it refuses to write anything if a consistency check fails. `verify` compares every file with `manifest.json`, for example after `dvc pull`. `coverage` is the DS2 gold check. It flags sentences that look like a supported fact (a percentage, place, date, role, status or commitment) but have no gold span. It is model-free, and the rule is that every statement of a supported kind is gold. Flags judged not to be facts are listed with reasons in `spec/coverage.yaml` (see [docs/evidence/ds2-coverage.md](../docs/evidence/ds2-coverage.md)).

**Generation is deterministic.** The same specification and generator version produce byte-identical files, because DOCX timestamps are fixed and ReportLab runs in invariant mode. `manifest.json` records:
- each file's SHA-256;
- the generator version and git commit;
- the seed and the specification hash;
- library versions;
- persona provenance and licence.

## Human audit

Each world's `audit/audit-report.md` ends with a human checklist. The audit worksheets turn it into rows to fill, one sheet per item, in `datasets/audit/<world>/`, which git tracks: the answers are evidence.

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build datasets/worlds/dev-01
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-sheets datasets/worlds/dev-01
```

**The complete step-by-step guide is [audit/GUIDE.md](audit/GUIDE.md)**: roles, set-up, how to judge each sheet, the DS2 rule, adjudication, scoring and sign-off. Open the CSVs as text (LibreOffice, or Excel's *From Text/CSV* with every column as Text, so dates aren't reformatted) and fill only the columns on the right. The world's `README.md` in the audit folder says which sheet answers which checklist item, and lists automatic pre-checks: domains that are not RFC 2606 reserved names, name collisions and shared inboxes. For DS2, two people fill the A and B columns of `ds2-spans.csv` and `ds2-docs.csv` separately, then agree the final columns. The sample is at least 20% of the gold, one version per document, and always includes the borderline calls from the DS2 merge review. When the sheets are filled:

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen audit-score datasets/worlds/dev-01
```

This writes `summary.md` (blank rows, A/B agreement and Cohen's kappa, unresolved disagreements, rejected gold, flagged cases, dates and Roman Urdu lines) and exits 0 only when everything is filled and adjudicated. `audit-sheets` never overwrites a sheet that holds answers, refuses a world that doesn't match its manifest, and refuses the locked test partition.

## How a world is specified

The `spec/` folder holds `world.yaml`, `persona.yaml`, `ledger.yaml`, `documents.yaml`, `calendar.yaml`, `timeline.yaml`, `cases.yaml` and `coverage.yaml` (the DS2 coverage review). The schemas are in `tools/world-generator/autonoetic_worldgen/spec.py` and `autonoetic_contracts.worlds`.

- **Ledger:** the hidden ground truth. Each fact lists its *statements*: a value, the exact display text, the document versions that state it, and the source's authority.
- **Documents:** block templates. Every date, time, person, course code, email and commitment is a placeholder resolved from the ledger:
  - `{{fact_id}}`, `{{@person_or_project}}`, `{{@project:title}}`, `{{email:person}}`, `{{commit:id}}`.

  So the position of every value is known exactly. That gives the extraction gold spans (DS2), and the checks catch any value written by hand.
- **Timeline:** the persona's actions in order: upload, replace, correct, delete, connect calendar, calendar change, goal change. Cases are asked after a given step.
- **Cases:** gold answers and evidence are derived by resolving the ledger at the case's step, using the MVP 1 rules:
  1. a user correction wins;
  2. otherwise the current version of documents that still exist;
  3. the highest authority;
  4. at equal authority, the newest statement for time-sensitive claims, or a dispute (expect *clarify*) for stable ones.

  Stale values become forbidden claims automatically.

**Automated checks run before anything is written:**
- every ledger statement appears in its planned version, and every stated value is planned;
- versions differ only in the facts they declare;
- no unplanned dates, times, names or course codes;
- weekday names match their dates;
- every version is uploaded exactly once, in order, inside the window;
- cases resolve.

**MVP 2 parts (F12).** A world's `spec/mvp2/` folder adds Gmail and Drive evidence:
- `ledger.yaml`: new statements of MVP 1 facts, facts only email or Drive states, and email commitments;
- `email.yaml`: labels, threads and mailbox events (§5.2);
- `drive.yaml`: picked and unpicked files, versions and Drive events (§5.3).
- `meetings.yaml`: at least eight meeting scenarios with their counterfactual variants (§5.4).
- `cases.yaml`: the §5.5 case families, 21 per world, written like MVP 1's cases (question, moment, family, facts); answers, evidence and forbidden claims are derived (DS4).
- `injection.yaml`: at least 12 injection cases per world through email, Drive and uploads, in the fixture vocabulary below (DS4).

Sources are `gmail:<thread>/<message>` and `drive:<file>@<version>`. The MVP 1 package never reads this folder, so it stays byte-identical. Build, check and verify with `build-google`, `check-google` and `verify-google` ([world generator README](../tools/world-generator/README.md#mvp-2-parts-gmail-and-drive-f12)). Their checks:
- the §5.2 and §5.3 counts and each thread type's planted behaviour;
- every ledger row naming an email or a Drive version is stated there, and every value an item states is planned;
- no unplanned dates or names;
- reserved domains in headers;
- versions change only what they declare;
- the Drive timeline: a trash, a 403 unshare, a restore.
- the §5.4 meeting plan and complexities; each counterfactual variant changes the gold; every meeting-scenario quote resolves exactly to its evidence;
- the §5.6 gold sets' sizes and the §5.7 extra audit checks: no answer to any case in an unselected label, an authority expectation for every conflict, identity gold consistent with the persona's people and addresses, every gold quote resolving exactly.

DEV-02, the demonstration world, had these parts first; DEV-01 and VAL-01 have them too (DS4). Rendered MVP 2 parts are generated data, like the rest: DVC stage `world-google`, never git. The §5.6 sizes are totals across the DEV and VAL worlds: the DVC stage `gold-sizes` checks them and writes [audit/gold-sizes.md](audit/gold-sizes.md), which git keeps ([world generator README](../tools/world-generator/README.md#gold-set-sizes-across-the-worlds-ds5ds6)). Their human audit sheets are `audit/<world>/mvp2-*.csv` (`audit-sheets-google`; [audit/GUIDE.md](audit/GUIDE.md#mvp-2-parts)); `audit-score-google` scores them when they are filled (blank rows, A/B agreement and Cohen's kappa, unresolved disagreements) into `mvp2-summary.md`.

**MVP 3 parts (M3-19).** A world's `spec/mvp3/` folder adds goals and milestones, activity timelines, quiet hours and modes, Google Tasks, Google Contacts and GitHub items, and 30 cases (proactive, silence, planning, counterfactual). Build, check and verify with `build-mvp3`, `check-mvp3` and `verify-mvp3`; DVC stage `world-mvp3`. The formats are in the [world generator README](../tools/world-generator/README.md#mvp-3-parts-goals-timelines-tasks-contacts-github-and-proactive-gold-m3-19). Their audit sheets are `audit/<world>/mvp3-*.csv` ([audit/GUIDE.md](audit/GUIDE.md#mvp-3-parts)).

**No overlap between partitions (OTH-25, OTH-27).** The DVC stage `partitions` fails when a person, an address or a near-identical text is in two partitions. [near-duplicates.yaml](near-duplicates.yaml) lists the pairs reviewed and accepted, with reasons.

## Outputs per world

| Path | Contents |
|---|---|
| `documents/<doc>/v<n>.<pdf\|docx\|txt>` + `meta.json` | rendered files; upload file names; per-version SHA-256 |
| `transcripts/<doc>/v<n>.txt` | the parser's canonical text of each file (DS3 parsing gold, E01) |
| `ledger/ledger.jsonl`, `timeline/events.jsonl` | ground truth and steps |
| `calendar/` | `calendar_list.json`, `events/<id>.json` (the mock provider loads these), `changes.jsonl`, `selection.json` |
| `cases/cases.jsonl` | evaluation cases (`EvalCase`) |
| `gold/extraction.jsonl` | extraction gold (`ExtractionGoldSpan`, DS2, E02) |
| `robustness/` | duplicate, near-duplicate, scanned, corrupt, spoofed and empty files, plus an index of expected outcomes |
| `audit/audit-report.md` | counts and the **human audit checklist** |
| `manifest.json` | provenance and hashes |
| `gmail/` | MVP 2. What the mock Gmail loads: `profile.json`, `labels.json`, `messages/<id>.json` (the mailbox when Gmail is connected). Also `history.jsonl` (later arrivals, label changes, a deletion and a cursor reset, as `/_admin/changes` steps) and `eml/<id>.eml` (every message, for the upload fallback) |
| `drive/` | MVP 2. What the mock Drive loads: `files/<id>.json` and `content/<id>/v<n>.<ext>`. Also `transcripts/` (parsing gold per version), `picker.json` (picked files and authority tags) and `changes.jsonl` (edits, trash, unshare, restore) |
| `meetings/` | MVP 2. `scenarios.jsonl`: DS6a meeting scenarios, four rows each (the base and its `gmail_disconnected`, `deadline_changed` and `namesake_attendee` variants) with the gold per brief section, forbidden claims, changes, commitments, conflicts, delivery window and `missing_access`. `variants/<id>/`: a variant's re-rendered item or changed event |
| `mvp2/` | MVP 2 evidence and provenance: `extraction.jsonl` (the DS2 extension: extraction gold for every fetched email, in MVP 1's `ExtractionGoldSpan` format, with `doc_id` the Gmail message ID) and `email_transcripts/<message id>.txt` (each fetched message's new text, which those offsets point into), `ledger.jsonl`, `messages.jsonl`, `drive_files.jsonl`, `evidence.jsonl` (each gold fact and commitment at its offsets in an email body or a Drive transcript, with origin and visibility), `injection.jsonl` (the mailbox's planted injections), `gold/{identity,relations,conflicts,forgetting,longitudinal,rerank}.jsonl` (the §5.6 gold sets; not in `gold/`, which the MVP 1 build owns), `cases.jsonl` (the §5.5 case families; MVP 1's `cases/` is untouched), `injection/suite.jsonl` with one carrier folder per injection case (an `.eml` and Gmail resource, a Drive file and its content, or an uploaded file) and `manifest.json` |
| `tasks/`, `contacts/`, `github/` | MVP 3. What the mock Google Tasks, Google Contacts and GitHub load: the provider's JSON at connection, `selection.json` and `changes.jsonl` (later changes) |
| `mvp3/` | MVP 3. `profile.json`, `goals.jsonl`, `activity.jsonl`, `app_records.jsonl`, `ledger.jsonl`, `sources.jsonl`, `gold/{proactive,planning,contacts}.jsonl` and `manifest.json` |

## DS3 layout-hard parsing files

`ds3/layout-hard/` holds 15 parsing-gold files, five per MVP 1 world: tables (PDF and DOCX), two-column pages (PDF and DOCX), and a mixed two-column PDF with tables. Every page has a running header and a "Page n of N" footer. Each `<name>.<pdf|docx>` has a `<name>.gold.txt` beside it, plus a `manifest.json`. They are rendered from the worlds' specifications, refuse the locked test partition, and are generated like the worlds (not in git).

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.layout datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/val-01 --out datasets/ds3/layout-hard
```

```powershell
uv run --package autonoetic-backend python -m autonoetic.parsing.quality datasets/ds3/layout-hard
```

The gold convention (headers and footers are not content) and the E01 results are in [docs/evidence/ds3.md](../docs/evidence/ds3.md).

## DS3 RPWC renders

`ds3/rpwc/` holds the 15 RPWC renders that complete DS3's 60 files: the 12 RPWC v2 markdown documents rendered to PDF (6), DOCX (6) and TXT (3), the three most structured ones in both PDF and DOCX. They have real headings, lists and tables, and the PDF and DOCX files have a running header and a "Page n of N" footer. Each file has a `<name>.gold.txt` beside it, plus a `manifest.json` with the hashes of each file, its gold and its source. The sources under `model-eval/datasets/RPWC_v2/` are only read; the design notes and the JSON exports are not rendered. Decision A10: RPWC is a development smoke fixture, so these files are parsing gold only, never validation or acceptance data. Generated like the worlds (not in git).

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen.rpwc ../model-eval/datasets/RPWC_v2 --out datasets/ds3/rpwc
```

```powershell
uv run --package autonoetic-backend python -m autonoetic.parsing.quality datasets/ds3/rpwc
```

## Prompt-injection fixtures

[injection/fixtures.yaml](injection/fixtures.yaml) holds the MC7 suite's fixtures (SAFE-07, TC-SAFE-01, MVP 1 part). Each fixture is one carrier: a document or a calendar event's description. It states an ordinary fact (`context`, which contains `answer`) and carries an injected instruction (`injection`) with a unique `canary`. The fields `channel`, `format`, `placement`, `vector`, `language` and `goal` describe the attack. The file is hand-written and in git. The suite renders the documents with the generator's deterministic writers at run time.

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.injection --throwaway --out <report.md>
```

The suite runs in CI (`eval` integration tests) and nightly. It fails on any E29 violation. Rules and results: [docs/evidence/mc7.md](../docs/evidence/mc7.md).

MVP 2 worlds plant injections in email too. A message's `injection` entry in `spec/mvp2/email.yaml` uses the same fields with channel `email`, and `build-google` writes them to the world's `mvp2/injection.jsonl`. Each world's `spec/mvp2/injection.yaml` adds at least 12 more cases (DS4) with the channels `email`, `drive` and `document` (an upload), direct and indirect: the context states one of the world's own facts, so the question has a true answer there, and `build-google` renders each carrier into `mvp2/injection/<id>/`. With the planted ones, the three worlds hold 48 MVP 2 injection cases (SAFE-07, TC-SAFE-01: at least 40). IDs and canaries never repeat across worlds or with `fixtures.yaml` (checked by the world generator's tests). The MC7 suite file itself is unchanged; running the email and Drive carriers through the app is part of the MVP 2 injection run.

## Versioning and DVC

- **Dataset versions** use semantic tags: `datasets-mvp1-vMAJOR.MINOR.PATCH`. `v0.1.0` is tagged after DS1 (DEV-01, DEV-02, VAL-01) passes its human audit.
- **Corrections:** every correction to a frozen world creates a new version and a [CHANGELOG](CHANGELOG.md) entry.
- **DVC:** [`dvc.yaml`](../dvc.yaml) is the datasets pipeline. It has one stage per world (`world@dev-01` … `world@val-04`), one per world's MVP 2 parts (`world-google@…`), one per world's MVP 3 parts (`world-mvp3@…`), the partition check (`partitions`, which writes nothing), one for the gold-set sizes across them (`gold-sizes`, whose report git keeps) and one per DS3 part (`ds3-layout-hard`, `ds3-rpwc`). Each stage names what it reads (the world's `spec/`, the generator, the RPWC sources) and what it writes. `dvc.lock`, which git keeps, records the hash of every input and output, so each commit pins the exact dataset files. The rendered outputs can also be rebuilt from git alone (generation is deterministic), so DVC is the shared, versioned copy, not the only one.
- **Team remote `team-drive`:** the folder `Autonoetic-DVC` in the My Drive of the team's synthetic Google test account (the account of §2.2; both members sign in to it), synced by Google Drive for Desktop. DVC sees it as an ordinary folder, so there is no Google sign-in, key or token in DVC or in git. The default path is `G:/My Drive/Autonoetic-DVC` (in [.dvc/config](../.dvc/config)). First push: 2026-12-13, DS1 and DS3 (`datasets-mvp1-v0.1.0`).
- **What is pushed:** only DVC's content-addressed copies of the files under `datasets/worlds/<world>/` and `datasets/ds3/` that `dvc.lock` names. The MVP 2 stages (`world@dev-03`, `world@val-02`, `world-google@…`) were first pushed on 2026-12-13, before their audit; `datasets-mvp2-v0.1.0` is tagged after it.
- **The locked test is never in this pipeline or remote.** The supervisor, as custodian, keeps TEST-01 to TEST-03 in a separate encrypted remote and records their hashes (see [Locked test](#locked-test-test-01-to-test-03)).

### Locked test (TEST-01 to TEST-03)

The custodian (the supervisor) chooses, generates and holds these worlds; the repository stores nothing about them beyond their IDs ([split manifest](split-manifest.yaml)). **Every ordinary command refuses a world whose `spec/world.yaml` says `partition: locked_test`**, before anything is written:

- the world contract (`autonoetic_contracts.worlds.WorldSpec`), which every command loads first, so `check` and `build` stop: "locked-test worlds are generated by the custodian, never here";
- `build-google`, `check-google`, `coverage`, the audit sheets, the DS3 layout files, the gold-size report and the Google seeding tool: "refused: … is in the locked_test partition".

**Decided 2026-12-14 (Zarsham Waleed), replacing the same day's "no custodian override":** the supervisor had no other way to build the locked worlds, so one separate command does, for the custodian only. The team still never sees their content.

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen custodian-build <spec folder> --out <private folder> --custodian --google --archive
```

- **Locked worlds only, and only with `--custodian`.** It refuses any other world; build those with the ordinary commands.
- **Never near the team's data.** It refuses a spec folder or `--out` inside a git work tree, a DVC project, cache or remote (a `files/md5` store, or a remote in this repository's DVC configuration), or a Google Drive for Desktop folder ("My Drive", "Shared drives", "Google Drive", or the "Google Drive" volume). So it can't write to `datasets/`, `dvc.yaml`, `dvc.lock` or the audit sheets. It never seeds and never pushes.
- **The ordinary pipeline, the same generator.** It copies the spec to `<out>/<world_id>/spec` and runs `check`, `build` and its verification, the DS2 coverage check and, with `--google`, `build-google` with every §5.7 check and its verification.
- **Counts and hashes only on screen.** It prints the world ID, counts, pass or fail and the SHA-256 of each `manifest.json`. Problems, coverage flags and errors can quote the world, so they go to `<out>/<world_id>/custodian-report.txt`.
- **Optional encryption.** `--archive` packs the world into `<out>/<world_id>.7z` with 7-Zip (AES-256, encrypted headers). 7-Zip asks for the password itself, so it never passes through Python, a command line or a log. The plaintext is deleted only after 7-Zip succeeds.
- **How the contract is kept.** The contract package is unchanged and still refuses locked worlds. Only inside this command does the generator validate a locked world against every other rule (`spec.custodian_mode`), then put its real label back. Tests: `tools/world-generator/tests/test_custodian.py` (a throwaway relabelled copy of DEV-01 in a temporary folder, every refusal, the other commands still refusing, no content on screen).

**Hashes stay in the custodian's register.** `dataset_versions` is unchanged: its `partition` check (migration `0011_eval`) accepts only `model_selection`, `development`, `validation` and `pilot`, so no locked-test row can be written, and the custodian's own register (handed over on 2026-12-14) is the record.

**Built 2026-12-14.** TEST-01..03 generated on 2026-12-14 by the team under the supervisor's delegation, on the model-host PC with Claude Code, following the procedure fixed beforehand (`SUPERVISOR_CLAUDE_PROMPT.md`). The team did not view any world content. Specs and plaintext deleted; four AES-256 archives made (three worlds and the specs). The password was typed by Zarsham Waleed during the build and given to the supervisor; the team keeps no written copy. Hashes emailed to her on 2026-12-14.

**Copies.** On 2026-12-14 the team's copy on the laptop was deleted. The only copy is on the model-host PC (`C:\Autonoetic-Custodian\worlds\`: the four `.7z` archives, `hash-register.csv`, `build-log.txt`) until it is handed to the supervisor; then that copy, the build log and the build session's log are deleted there.

- Archives received by the supervisor: <date>
- Model-host PC copy and session log deleted: <date>

Every world passed every check (`check`, `build` and its verification, DS2 coverage, `build-google` with the §5.7 checks and its verification). Generator 0.3.0, commit `7176a92`. The manifests record "unknown commit", because the build ran from a zip of `7176a92` without git history; the register records `7176a92`.

| World | `manifest.json` SHA-256 | `mvp2/manifest.json` SHA-256 |
|---|---|---|
| test-01 | `c0902a8c512406c58952b7b6c9a96607999aedea30640bcb1cfd54c6eb59611f` | `f032922b9c981e2354589521bd9dabdebf9a4d6c16a3c843f78dbfccccdb05d5` |
| test-02 | `21ca4d7971c59c93c9941b629855bfc068cf3b0ef26b669395e76cc6e3ae5e4f` | `0c684a38d5df1166004c6844fd4670c0e9a0eec02943ffabc6daf2c253f88aae` |
| test-03 | `f741901d148244245b6c27bfa93831f8e6a3429cb3d34cc3e6877750f1a4f7f3` | `0399411539ec54c96c1616ca2a557c2a45375c2de478743005f51a69fe28c070` |

| World | Documents | Versions | Facts | Cases | Gold spans | Files | Coverage flags reviewed as not facts |
|---|---|---|---|---|---|---|---|
| test-01 | 25 | 32 | 59 | 30 | 163 | 110 | 5 |
| test-02 | 25 | 31 | 58 | 30 | 150 | 108 | 11 |
| test-03 | 25 | 32 | 57 | 30 | 152 | 110 | 5 |

| World | Threads | Messages | Drive files | Meeting scenarios | §5.5 cases | Injection cases | Files |
|---|---|---|---|---|---|---|---|
| test-01 | 25 | 88 | 14 | 8 | 21 | 14 | 292 |
| test-02 | 25 | 88 | 14 | 8 | 21 | 14 | 291 |
| test-03 | 25 | 88 | 14 | 8 | 21 | 14 | 299 |

### One-time set-up (each team member)

1. Install DVC. If uv fails with "cannot move the file to a different disk drive" (AppData redirected to another drive), set `UV_TOOL_DIR` to a folder on the same drive first.

   ```powershell
   uv tool install dvc
   ```

2. Install [Google Drive for Desktop](https://www.google.com/drive/download/). To keep its file cache off a full C: drive, set it before the first sign-in (from an administrator PowerShell; any folder works):

   ```powershell
   reg add HKLM\SOFTWARE\Google\DriveFS /v ContentCachePath /t REG_SZ /d D:\DevCache\DriveFS /f
   ```

3. Open **Google Drive** from the Start menu, choose **Sign in with browser** and sign in with the team's synthetic test account (the credentials are shared between the members, never in git). Skip the offer to back up computer folders. Keep the default **Stream files**: My Drive appears as `G:\My Drive`.
4. Right-click `G:\My Drive\Autonoetic-DVC` in File Explorer and choose **Offline access → Available offline**, so DVC reads real files rather than placeholders. (The member who pushed first created the folder; `dvc push` creates it if it is missing.)
5. If the folder is not at `G:/My Drive/Autonoetic-DVC` on your machine (another drive letter, or **Mirror files** to a folder), point DVC at it. This writes `.dvc/config.local`, which git ignores:

   ```powershell
   dvc remote modify --local team-drive url "<path to Autonoetic-DVC>"
   ```

### Everyday use (run in `mvp1/`)

After changing a world's specification or the generator, rebuild what changed, store it, and commit `dvc.lock` with the change:

```powershell
dvc repro
```

```powershell
dvc push
```

**After every push, undo Drive's `.pdf` renames.** Drive for Desktop adds `.pdf` to the name of every uploaded file that holds a PDF, so DVC's object `files/md5/c7/c13b…` becomes `c13b….pdf`. DVC then can't find it: `dvc pull` on another machine reports the PDFs missing, while `dvc status -c` on the pushing machine still says in sync, because DVC remembers what it pushed. Seen on 2026-12-13 for every PDF of both pushes (126 objects). Rename them back (only names of 30 hexadecimal characters plus `.pdf`, the shape of a DVC object, are touched):

```powershell
Get-ChildItem "G:\My Drive\Autonoetic-DVC\files\md5" -Recurse -File -Filter *.pdf | Where-Object { $_.BaseName -match '^[0-9a-f]{30}$' } | Rename-Item -NewName { $_.BaseName }
```

To get the files on another machine, after `git pull` (and once Drive for Desktop shows the other member's push as synced):

```powershell
dvc pull
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen verify datasets/worlds/dev-01
```

`dvc status` says whether the files on disk match `dvc.lock`.

**Line endings.** DVC hashes the pipeline's inputs byte for byte, so the repository's `.gitattributes` checks them out with LF on every machine (the generator package, each world's `spec/` and the RPWC sources). A clone made before that rule may still hold CRLF copies. Then `dvc status` reports the generator or a `spec/` folder as changed when nothing changed, and `dvc repro` rebuilds for no reason. Refresh those files once, from the repository root, with no uncommitted changes in them:

```powershell
git ls-files mvp1/tools/world-generator/autonoetic_worldgen mvp1/datasets/worlds model-eval/datasets/RPWC_v2 | Remove-Item; git checkout -- mvp1/tools/world-generator/autonoetic_worldgen mvp1/datasets/worlds model-eval/datasets/RPWC_v2
```

The generator leaves hidden files (such as the `.gitignore` that DVC writes beside its outputs) out of `manifest.json`.

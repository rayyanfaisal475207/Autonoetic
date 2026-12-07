# Changelog — Autonoetic synthetic datasets

Semantic versions (`datasets-mvp1-vMAJOR.MINOR.PATCH`). A correction to a frozen world is a new
version with an entry here; files are never replaced silently.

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

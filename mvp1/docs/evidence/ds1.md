# Evidence — DS1 MVP 1 worlds (DEV-01, DEV-02, VAL-01)

| Field | Value |
|---|---|
| Epic | DS1 Produce MVP 1 worlds · DS2 / DS3 generated gold (partly) |
| Lane | D — Dataset |
| Status | **All three worlds generated and checked.** Waiting on: the human audits, the DVC remote, and 20% double annotation for DS2. DS3 is complete at 60 files: the layout-hard files and the 15 RPWC renders are built ([ds3.md](ds3.md)). Not tagged `datasets-mvp1-v0.1.0` yet. |
| Recorded | 2026-11-25 |
| Final commit verified | `a09404b` |

F2–F4 and DEV-01's own details are in [datasets-f2-f4-dev01.md](datasets-f2-f4-dev01.md).

## What was delivered

| Commit | Module |
|---|---|
| `d7c1d72` | DEV-01 specification (earlier). |
| `c1ecf61` | Generator check: a datetime's UTC offset must match the world's time zone on that date, which catches DST mistakes. |
| `5e436ad` | **DEV-02** specification. |
| `be1282d` | **VAL-01** specification. Split manifest now marks DEV-02 and VAL-01 `generated`; the dataset README and CHANGELOG are updated. |
| `83b2a98` | World tests run on all three worlds (`tests/test_worlds.py`). |
| `a09404b` | Official-vs-informal conflicts added to DEV-02 and VAL-01. |

## The three worlds

| | DEV-01 | DEV-02 | VAL-01 |
|---|---|---|---|
| Persona | Final-year SE student Hira Siddiqui | Project manager Hannah Whitfield, Larkspur Software | MS researcher and CS-201 TA Usama Qadir |
| Time zone | Asia/Karachi | Europe/London (DST on 29 March) | Asia/Karachi |
| Partition | development | development | validation |
| Name collision / role mailbox | two "Ali Khan" / SE Office | two "James Carter" (developer vs client IT manager) / Finance Team | two "Hamza Siddiq" (lab member vs student) / Graduate Office |
| Documents / files | 24 / 33 | 25 / 32 | 24 / 31 |
| Files by format (PDF, DOCX, TXT) | 15, 13, 5 | 16, 12, 4 | 11, 15, 5 |
| Documents with a v2 / a v3 | 7 / 2 | 5 / 2 | 5 / 2 |
| Fact removed by a new version | proposal v2 drops the mobile client | requirements v2 drops the SMS scope | paper outline v2 drops the human evaluation |
| Ledger facts / commitments / steps | 40 / 6 / 44 | 28 / 6 / 43 | 32 / 6 / 42 |
| Equal-authority dispute → clarify | FYP co-supervisor | Brightline UAT lead | external examiner |
| Authoritative vs informal | midterm (syllabus beats hearsay) | go-live (project plan beats a retro rumour of 11 May) | workshop date (acceptance notice beats a second-hand 1 May) |
| Corrections / deletions | 2 / 2 | 2 / 2 | 2 / 2 (the camera-ready deadline survives its deletion) |
| Calendar changes | move, cancel, recurring instance moved, cancelled; Family unselected | the same four; series crosses DST; Personal unselected | the same four; Family unselected |
| Roman Urdu | group-chat note; 3 cases | team-chat note; 3 cases | lab-chat note; 3 cases |
| Cases | 30, exact §5.5 family counts | 30, exact | 30, exact |
| Extraction gold spans (DS2) | 177 | 128 | 129 |
| Files in the package | 110 | 109 | 106 |
| Spec SHA-256 (first 12) | `09fe546a46bd` | `4dbd72a3b9b6` | `dfe895345618` |

Across the three worlds: **73 documents, 96 files, 90 cases, 434 extraction spans** (DS2 target is about 400).

VAL-01 shares no person names with the two development worlds, so validation results aren't helped by anything tuned on DEV names. Its case c029 asks about DEV-02's Brightline go-live and must abstain, which is a cross-user leak probe.

## Verification

| Check | Result |
|---|---|
| Consistency checks | All three worlds pass. The new offset check passed DEV-02 (both sides of DST) on its first run. Planted mistakes are caught (tested), including a +04:00 Karachi time and a +00:00 London time after DST. |
| E01 with the backend's own parser | **Mean and minimum char-F1 1.0000** on all 96 files. Target 0.98. |
| Gold spans | Every span quotes its transcript exactly and is found in the parsed text, in every world |
| Mock Google provider | Loads each world's 3 calendars and every fixture event; all 12 changes apply as written; exactly one calendar per world is unselected |
| Robustness | In every world: spoofed PDF rejected, scanned PDF has a page without text, corrupt PDF fails, empty TXT has no text, duplicate equals an original, and the one injection document is listed |
| Reproducibility | Builds are byte-identical, including from CRLF specifications. **All 325 files match** between the worktree and the `D:\Autonoetic` checkout at `8f4ad86`. The manifest's own hash also records the generator's git commit, so it changes with every commit; the spec hash does not. |
| Derived-case spot checks (VAL-01) | Thesis submission after plan v3 is 3 July with 19 June forbidden; the historical data-collection case returns 13 March; the reading-group room is the library seminar room with "Room 4.12" forbidden; the corrected dataset size forbids 12,000; the guest talk abstains after its flyer is deleted |
| Generator tests | **32 passed** (were 16); ruff and mypy clean |
| GitHub CI | `mvp1-ci` all 6 jobs green on `83b2a98` (run 45636820418), generator tests included; `commit-policy` green; rerun on the later commits |

## Differences from the plan

- **DS2 per-world counts.** DEV-02 (128) and VAL-01 (129) are just under the "about 130 per world" guide; the total of 434 is above the 400 target. DEV-01's larger count comes from more people and courses.
- **Authoritative-vs-informal conflicts added after review.** In the first drafts of DEV-02 and VAL-01, the informal copy (stand-up notes, reading-group notes) repeated the official date, so nothing conflicted. Each world now has an informal source with a different, outranked value. Its multi-document case forbids that value.
- Everything in the F2–F4 evidence still applies: template drafting (no LLM yet), hand-written CC0 personas, generator-annotated DS2, no layout-hard DS3 files, no DVC remote.

## Still open

- **Human audits** of all three worlds: the checklist in each `audit/audit-report.md`, including a fluent speaker reading the Roman Urdu. Worksheets are ready in `datasets/audit/<world>/` (2026-12-03; how-to in [datasets/README.md](../../datasets/README.md#human-audit)). Their automatic pre-check flags `example.edu`, `student.example.edu`, `grad.example.edu` and `group.calendar.example.edu`: these are not RFC 2606 reserved names. **Decided 2026-12-03 (rayyanfaisal475207): keep them**, because university addresses should read as real ones in the student worlds; the pre-check lists them as accepted, and only other unreserved domains still need the audit's attention.
- **DS2:** 20% double annotation and adjudication.
- **DS3:** complete at 60 files. The 15 layout-hard files (real tables, two-column pages, running headers and footers) and the 15 RPWC renders (M2, 2026-12-03) are built and scored: E01 mean and min 1.0000 for both after the parser fixes of 2026-12-03 ([ds3.md](ds3.md)).
- **DVC:** remote, `dvc add`, `dvc push`, then tag `datasets-mvp1-v0.1.0`.

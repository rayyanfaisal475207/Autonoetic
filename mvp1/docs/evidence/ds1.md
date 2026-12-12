# Evidence — DS1 MVP 1 worlds (DEV-01, DEV-02, VAL-01)

| Field | Value |
|---|---|
| Epic | DS1 Produce MVP 1 worlds · DS2 / DS3 generated gold (partly) |
| Lane | D — Dataset |
| Status | **All three worlds generated, checked and human-audited** (2026-12-07); the audit's fixes are applied (generator 0.3.0). Pushed to the DVC team remote (2026-12-13). DS3 is complete at 60 files: the layout-hard files and the 15 RPWC renders are built ([ds3.md](ds3.md)). Tagged `datasets-mvp1-v0.1.0` (2026-12-13; [CHANGELOG](../../datasets/CHANGELOG.md)). |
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

## Human audit and fixes (2026-12-07)

The audits of DEV-01, DEV-02 and VAL-01 are recorded in [datasets/audit](../../datasets/audit/): auditor and Roman Urdu reviewer Muhammad Rayyan Faisal; DS2 annotators Muhammad Rayyan Faisal (A) and Zarsham Waleed (B). Each world's `summary.md` holds the scores and the sign-off.

| Item | DEV-01 | DEV-02 | VAL-01 |
|---|---|---|---|
| Dates (item 1), rows with an N | 0 of 42 | 0 of 37 | 0 of 32 |
| Cases (items 2 and 3), with an N | 2 of 30 | 2 of 30 | 1 of 30 |
| Roman Urdu (item 4), rows with an N | 0 of 7 | 1 of 6 | 0 of 6 |
| DS2 agreement / kappa | 94.1% / 0.82 | 94.6% / 0.80 | 88.1% / 0.39 |
| DS2 gold rejected / missing accepted | 11 / 3 | 7 / 1 | 7 / 2 |

Fixes, in a separate change as the audit guide asks (the filled sheets stay as the record):

- **c008 in all three worlds** (two sources disagree; the answer should ask): the eval scorer now grades `clarify` cases. The answer is correct only if it names every conflicting value, the quotes of the case's gold evidence, so picking one person fails.
- **DEV-02 c020** (false premise "the limit is £500"): the gold answer says "it was £500", and the generated forbidden claim "£500" failed it. A stale value that the written answer names is no longer added as a forbidden claim.
- **DEV-01 c010** asks for the lecture time only: the gold is now "Mondays 09:00-10:30" (the room was required before), with three wordings of the time as variants. Its gold evidence adds the class timetable, which states the same slot, so citing it is correct.
- **Roman Urdu, DEV-02 `team-chat-note`:** "Somvaar" → "Peer", as the reviewer wrote.
- **DS2 gold:** see [ds2-coverage.md](ds2-coverage.md#after-the-ds1-audit-2026-12-07). 602 → 547 spans.

Item 6 (no real data): the pre-check flags `example.edu`, `student.example.edu`, `grad.example.edu` and `group.calendar.example.edu`, which are not RFC 2606 reserved names. **Decided 2026-12-03 (rayyanfaisal475207): keep them**, because university addresses should read as real ones in the student worlds; the pre-check lists them as accepted. The auditor found no other unreserved domain and no real people, organisations or addresses.

## Still open

- **DS3:** complete at 60 files. The 15 layout-hard files (real tables, two-column pages, running headers and footers) and the 15 RPWC renders (M2, 2026-12-03) are built and scored: E01 mean and min 1.0000 for both after the parser fixes of 2026-12-03 ([ds3.md](ds3.md)).
- **DVC:** set up 2026-12-07: `dvc.yaml` rebuilds the three worlds and DS3, `dvc.lock` pins them, and the team remote is a shared Google Drive folder ([datasets/README.md](../../datasets/README.md#versioning-and-dvc)). First `dvc push` 2026-12-13 (DS1 and DS3, 401 files), tagged `datasets-mvp1-v0.1.0`.

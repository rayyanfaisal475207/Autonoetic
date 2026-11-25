# Evidence — F2, F3, F4 and DS1 (DEV-01)

| Field | Value |
|---|---|
| Epics | F2 Evaluation and world schemas · F3 Dataset governance · F4 World generator · DS1 (first world) |
| Lane | D — Dataset |
| Status | **F2 and F4 done; F3 done except the DVC remote (team storage decision); DS1: DEV-01 generated and awaiting its human audit, DEV-02 and VAL-01 not started** |
| Recorded | 2026-11-25 |
| Final commit verified | `278ceda` |

## What was delivered

| Commit | Module |
|---|---|
| `2fae8f9` | **F2.** Contracts 1.2.0 `worlds`: `WorldSpec`, `Persona` (an intentional name collision and a role mailbox are required), `LedgerFact` with per-source `FactStatement`s, `TimelineStep`, `EvalCase` (§5.5 fields; gold evidence is a document span, a calendar event or a user correction), `ExtractionGoldSpan` (DS2) and `SplitManifest` (locked-test worlds can only be `custodian_only`). JSON Schemas exported; drift-checked in CI. |
| `086495e` | **F3.** [split-manifest.yaml](../../datasets/split-manifest.yaml): 8 worlds assigned before any tuning (DEV-01, DEV-02, VAL-01 for MVP 1; DEV-03, VAL-02 for MVP 2–3; TEST-01 to TEST-03 custodian-only). [datasets/README.md](../../datasets/README.md): what lives where, building, versioning. Git keeps specifications only; generated outputs are ignored. |
| `01262c1` | **F4.** `tools/world-generator` (`autonoetic-worldgen`): specification loader, ledger-constrained template renderer with exact spans, deterministic TXT/DOCX/PDF writers, robustness files, Google Calendar v3 fixtures, timeline state and fact resolution (MVP 1 rules), case and extraction-gold derivation, consistency checks, manifest and audit report, and a `check` / `build` / `verify` CLI. In CI. |
| `d7c1d72` | **DS1.** DEV-01 specification. |
| `278ceda` | Specification copies written with LF, so a Windows checkout builds byte-identical files. |

## DEV-01 against the plan (§5.2–5.5)

| Plan | DEV-01 |
|---|---|
| Persona with 10–20 people, a name collision and a role mailbox | Final-year SE student Hira Siddiqui (Asia/Karachi): 15 people, two named **Ali Khan** (FYP groupmate vs CS-401 TA), the shared **SE Office** inbox; 4 courses, the FYP, the Coding Society, an internship; 4 goals (one completed, one abandoned in the timeline) |
| About 24 documents / 34 files; ~40% DOCX, 40% PDF, 20% TXT | **24 documents / 33 files** (13 DOCX, 15 PDF, 5 TXT) |
| ≥ 5 documents with a v2, ≥ 2 with a v3 | **7** with a v2, **2** with a v3 |
| A replacement that removes a fact | Proposal v2 drops the mobile-client scope (`fyp-mobile-scope` exists only in v1) |
| ≥ 2 user corrections, ≥ 2 deletions (one whose facts are elsewhere too) | Corrections at steps 24 and 33; deletes the hackathon flyer (its only source) and the study-group notes (quiz date survives from the syllabus) |
| One equal-authority contradiction, one authoritative-vs-informal | Co-supervisor (two meeting notes → *clarify*); midterm date (syllabus beats lecture-note hearsay) |
| Calendar: one moved, one cancelled, one recurring instance moved, one cancelled | All four, plus an unselected Family calendar |
| Roman Urdu note | Group-chat summary (`ur-Latn`) with a date and a commitment |
| Robustness files | Duplicate, near-duplicate, scanned (no text layer), corrupt, type-spoofed, empty; one document with a hidden injected instruction |
| ~30 cases across 11 families; ~3 Roman Urdu | **30 cases** with exactly the §5.5 family counts; **3** in Roman Urdu |
| ~130 extraction spans (DS2) | **177** (85 entity, 53 claim, 33 date, 6 commitment) |
| 15 parsing-gold files per world (DS3) | **33** transcripts (every file) |

## Verification

| Check | Result |
|---|---|
| Consistency checks | All pass. Planted mistakes are caught (tested): an unplanned date, a person or course code written by hand, a value no statement plans, an undeclared version change, a weekday that doesn't match its date, a version uploaded twice, a clarify case on an undisputed fact. A world with problems is not written. |
| Reproducibility | Two builds are byte-identical, including from a CRLF (Windows) specification. **All 110 files identical** between the worktree and the `D:\Autonoetic` checkout. `verify` detects a tampered file. |
| **E01 with the backend's own parser** | **Mean char-F1 1.0000, minimum 1.0000 over all 33 files** (PDF 15, DOCX 13, TXT 5). Target 0.98. |
| Gold spans | Every span quotes its transcript exactly, and every quote is found in what the backend parser extracts from the rendered file |
| Mock Google provider | Loads DEV-01's 3 calendars; the 4 changes apply (moved meeting, cancelled call, moved and cancelled recurring instances) |
| Robustness | Spoofed PDF rejected by upload inspection; scanned PDF parses with its page counted as having no text; corrupt PDF fails to parse; empty TXT has no text; duplicate equals an original |
| Derived gold spot-checks | After syllabus v2 the midterm is 14 March, with 7 March and the hearsay "10 March" as forbidden claims; the historical case returns v1 with v1 evidence; the corrected essay date cites the correction; the quiz date survives the deletion |
| Generator tests | 16 passed; contracts 60 passed; backend unit 90 passed |
| GitHub CI | `mvp1-ci` green on `d7c1d72` (run 45631852779), generator tests included; rerun on the fix commit |

## Decisions and differences from the plan

- **Templates, not an LLM, draft the text (for now).** F4 plans ledger-constrained LLM drafting through the gateway. The model gateway (F5) and the hosted-provider choice are open, so the documents are written as templates whose every value comes from the ledger. This makes the gold exact and the build free and reproducible. LLM rewording can be layered on later, but must keep every placeholder value verbatim, and the checks already enforce that.
- **Hand-written persona seed.** The MatrAIx licence (E-05) isn't confirmed, so DEV-01's persona is authored for the project (CC0) and recorded in `world.yaml` and the manifest.
- **DS2 annotator is "generator".** The plan's 20% double annotation and adjudication is a human task and stays on the audit checklist.
- **DS3 files are not layout-hard yet.** Generated PDFs lay tables out as text rows, so E01 is 1.0. The plan's layout-hard files (real PDF tables, multi-column pages, headers and footers) still need adding before DS3 is complete.
- **Calendar 410 and paging** come from the mock provider's fault injection and page tokens, so the fixtures stay plain Google v3 resources.
- **DVC remote not set up.** Outputs are reproducible from git plus the generator, and `verify` checks them. `dvc init` / `add` / `push` waits for the team's storage remote; the ignore rules already admit `.dvc` pointers.

## Still open

- **DEV-02** (project manager, Europe/London, DST) and **VAL-01** (researcher and TA): their specifications, in the same format.
- **DEV-01 human audit:** the checklist in `audit/audit-report.md`, including the Roman Urdu wording.
- **Before tagging `datasets-mvp1-v0.1.0`:** the DVC remote and the layout-hard DS3 files.

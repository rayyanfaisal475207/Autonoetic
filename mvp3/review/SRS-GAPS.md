# What is left of MVP 1–3 against SRS v1.4

**Re-checked at `3c1b4a53`, 2027-01-01**, on branch `mvp3/m3-26-open-items` (origin/main `d7782fe3` plus the M3-26 open items: catch-up, template step, injection rules). Main at `d7782fe3` holds R1–R7 (#146–#154), the plain-language review (#156) and product terms 1.1 (#158).

How it was checked:
- **The 55 rows that weren't done at `7c6b94e`:** each against the PR that closed it. Every row in the R-package PRs' "rows closed" tables was matched to the proving tests they name, and each test exists at `3c1b4a53`. The deferrals were checked against their decision records (`mvp3/decisions/2027-01-01.md`).
- **The 267 rows that were done:** every file and test their evidence names still exists at `3c1b4a53`. Two paths were corrected (REQ-4.15-15, QUAL-12); both files had only been cited wrongly.
- Each changed row in `findings-A.md` … `findings-D.md` now starts with what closed it and keeps its earlier gap after "Was:". No VAL or TEST content was opened.

| Group | Sections | Total | Done | Partial | Deviated | Missing | Later | Checked at |
|---|---|---|---|---|---|---|---|---|
| A | 4.1–4.6 accounts, connectors, documents | 73 | 71 | 1 | 1 | 0 | 0 | `3c1b4a53` |
| B | 4.7–4.13 memory, behaviour, retrieval, answers, briefs | 92 | 91 | 0 | 0 | 0 | 1 | `3c1b4a53` |
| C | 4.14–4.23 behaviour features, proactivity, feedback, deletion, model gateway, evaluation | 81 | 79 | 0 | 0 | 0 | 2 | `3c1b4a53` |
| D | PERF, SAFE, SEC, QUAL, BR, OTH | 76 | 68 | 6 | 1 | 0 | 1 | `3c1b4a53` |
| **All** | | **322** | **309** | **7** | **2** | **0** | **4** | |

## Still partial at `3c1b4a53` (7)

All seven are staging, human or score work. None needs product code before the held-out run.
- **REQ-4.2-20:** provider-verification proofs for Gmail, Tasks, Contacts and GitHub. They're on the staging checklist (`mvp1/docs/operations/release-checklists.md`).
- **PERF-05, SEC-05, SAFE-09:** delivery lag, TLS and at-rest encryption, real-model E20. These are on the same staging checklist.
- **QUAL-05:** E04 is 0.837 against 0.85, and real-model claim extraction is low (E21).
- **BR-01:** export is MVP 4 (REQ-4.21-08).
- **OTH-28:** the MVP 2/3 double-annotation audit, by Rayyan and Zarsham.

## Deviated, both approved (2)
- **REQ-4.3-10:** chunking at 300 / max 450 with no overlap. Approved 2027-01-01, and the SRS row is edited in place (#146).
- **PERF-03:** the target was re-accepted on 2026-12-27.

## Later (4)
- **REQ-4.8-01, REQ-4.20-25:** the extension workstream, at the MVP 4 integration (decision 2027-01-01).
- **REQ-4.23-01:** the product ablation runs are in MVP 5 (WORK_PLAN M3-20).
- **PERF-13:** recalibration on the final hardware, at the freeze.

## Still to measure or outside the 322
- **REQ-4.9-09:** the proper-noun grounding check has not been run against a real model. A paraphrase with its own capitalised wording could reject a supported claim (#150). The M3-26 real-model run measures it.
- **REQ-4.19-02** (MVP 4, so not one of the 322): the catch-up need is detected (now also before the user is back) and recorded. The summary that shows it, including "on request", is MVP 4 (decision D-01).
- **Injection (SAFE-07):** `INJ-V04-PHN`, the planted VAL-04 email instruction, is still a known miss of the detector (`test_injection.py`).

---

## The review at `7c6b94e` (before the completion packages)

Review of origin/main at 7c6b94e, 2027-01-01. Covers the 322 SRS requirements first due in MVP 1, 2 or 3, including the pre-MVP rules. Each was checked by opening the code and tests, not by counting ID mentions. Detail per requirement is in `findings-A.md` … `findings-D.md` beside this file.

| Group | Sections | Total | Done | Partial | Deviated | Missing | Later |
|---|---|---|---|---|---|---|---|
| A | 4.1–4.6 accounts, connectors, documents | 73 | 59 | 11 | 3 | 0 | 0 |
| B | 4.7–4.13 memory, behaviour, retrieval, answers, briefs | 92 | 79 | 13 | 0 | 0 | 0 |
| C | 4.14–4.23 behaviour features, proactivity, feedback, deletion, model gateway, evaluation | 81 | 68 | 9 | 3 | 1 | 0 |
| D | PERF, SAFE, SEC, QUAL, BR, OTH | 76 | 61 | 13 | 1 | 0 | 1 |
| **All** | | **322** | **267** | **46** | **7** | **1** | **1** |

Of the 55 that aren't done, 3 already have approval records: PERF-03 (re-accepted 2026-12-27), REQ-4.2-14 (Calendar Stop and Delete, Implementation Plan "MVP4 6") and PERF-13 (recalibrated at the freeze, by the SRS itself). The other 52 have no approval.

## Product work (needs code)

### Model gateway (largest)
- **REQ-4.22-06 missing:** no champion → fallback → template → abstention chain.
- **REQ-4.22-02, -04, -05:** the gateway ignores `config/models/registry.yaml`, has no circuit breaker or general one-retry rule, and shows no model-degraded state.
- **REQ-4.22-14 deviated, -07:** prompts aren't versioned files with a stored hash, and nothing tests that secrets stay out of prompts.

### Feedback
- **REQ-4.17-07 deviated:** handlers run inside the event's transaction. The SRS asks for pending → retried 5 times → dead letter.
- **REQ-4.17-04 deviated:** invalid feedback is refused rather than stored as rejected with a reason, and a cross-user 404 writes no security audit event.
- **REQ-4.17-02:** the `ignore` and `save` types are missing, and so are the action outcomes (actions come in MVP 4).

### Connectors and deletion
- **REQ-4.21-01:** there's no source-scope deletion ("delete this source's data"), and no user retry control.
- **REQ-4.2-14 deviated, approved for MVP 4:** Calendar can't use Stop and Delete.
- **REQ-4.2-09:** a retry doesn't recheck permission after a disconnect or exclusion during backoff.
- **REQ-4.2-08, -12, -16, -17:** no sync progress counts, no count of items that couldn't be processed, no warning 24 hours before Testing-mode expiry, and no test that a failure never widens access.
- **REQ-4.2-20:** provider-verification staging proofs are open. These are on the user's staging checklist.

### Documents
- **REQ-4.3-10 deviated:** chunks target 300 tokens (max 450) with no overlap; the SRS says 350 with a 50-token overlap.
- **REQ-4.3-12:** a document is marked searchable before its chunks are embedded.
- **REQ-4.3-13:** an embedding-model switch doesn't wait for the re-embed to finish.
- **REQ-4.4-07 deviated:** authority for calendar descriptions comes from the authority map. Looks approved in mvp2/README, but no test pins it.

### Accounts
- **REQ-4.1-02:** there's no common-password list, though the form tells users common passwords are refused.
- **REQ-4.1-01:** consent text and version are taken from the client, and the time zone isn't validated at registration.
- **REQ-4.1-10:** the consent-withdrawn screen doesn't point to the deletion controls.
- **SEC-11:** users can't see their own audit events.

### Memory, retrieval and answers
- **REQ-4.9-03:** chat can't answer from goals or commitments.
- **REQ-4.9-06, -07:** the evidence package has no filled or missing slots and no partial status, and doesn't re-query for what's missing.
- **REQ-4.9-02:** there's no source filter or purpose in the query plan.
- **REQ-4.9-09:** email addresses and proper nouns are checked by the judge only.
- **REQ-4.11-01, -03:** the memory list shows facts only, without source or period filters, and a correction can't set a valid time.
- **REQ-4.7-01:** URLs, course codes and durations come from the model only.
- **REQ-4.7-02:** preferences have no typed schema.
- **REQ-4.7-03:** extraction failures aren't shown.
- **REQ-4.7-16:** plans aren't re-evaluated when a fact they cite changes.
- **REQ-4.8-05:** identity-review questions don't count toward the insight budget.
- **REQ-4.8-01:** extension observations aren't collected. This belongs to the extension workstream.

### Behaviour and evaluation
- **REQ-4.14-02:** only 5 of the 12 behaviour features are computed. Planned-versus-actual, suggestion outcome rate and notification receptiveness are missing.
- **REQ-4.23-01:** the D−graph, D−feedback and D−temporal ablations are scored on reference systems only. The product runs are MVP 5, approved in WORK_PLAN M3-20.
- **REQ-4.20-25:** the extension mock backend exists only on the extension branch, which waits for MVP 4 integration.

## Records and measurements (small)
- **PERF-06, PERF-10:** time to process 100 pages; deletion-to-unusable and cleanup lag.
- **SEC-16, OTH-15, OTH-13:** model licence and provider retention in the registry; a dataset licence register.
- **QUAL-09:** a plain-language checklist review in the readiness record.
- **PERF-05, SEC-05, SAFE-09:** delivery lag, TLS and at-rest encryption, real-model E20. These go on the staging checklist.

## Human work and open scores
- **OTH-28:** the MVP 2/3 double-annotation audit, done by Rayyan and Zarsham. Only DEV-01, DEV-02 and VAL-01 are done.
- **QUAL-05:** E04 is 0.837 against 0.85, and real-model claim extraction is low (E21).

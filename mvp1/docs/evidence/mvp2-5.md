# Evidence — MVP2 5 Gmail (`gmail.readonly`, selected labels)

| Field | Value |
|---|---|
| Epic | MVP2 5 — Gmail (mvp2/README.md §8) |
| Lane | P — Platform / backend (screens: lane E) |
| Status | **Staging proof with real Google done** (2026-12-13/14, checklist steps 1–5; one finding fixed). Open: the **7-day Testing-mode expiry** (grant 2026-12-13 09:49:24 UTC; check after **2026-12-20 09:49 UTC, 14:49 PKT**), `.eml` parity (step 6) and the three disconnect choices (step 8) |
| Recorded | 2026-12-14 |
| Checklist | [gmail-checklist.md](../connectors/gmail-checklist.md) |

The backend, screens, mock fixture tests and contract suite were delivered on 2026-12-08 (mvp2/README.md §16, MVP2 5). This file records the proof against real Google. Setup, accounts and stack are the Drive proof's ([mvp2-4.md](mvp2-4.md#setup)): account A, DEV-01 seeded into it, the isolated `autonoetic-z6` stack with stub models.

**Deviation: the initial-sync window.** DEV-01's mail is dated 27 February to 13 April 2026, and the seeding tool imports it with its own dates (`internalDateSource=dateHeader`), so the default `newer_than:90d` would have found nothing on 2026-12-13. The proof stack ran with `AUTONOETIC_GMAIL_WINDOW_DAYS=365`. The connect screen's text still says "the last 90 days".

## Staging proof (real Google, 2026-12-13/14)

| Step | Result |
|---|---|
| 1 Console | Gmail API enabled; accounts A and B are test users. **Scope classification (2026-12-14):** `gmail.readonly` is **restricted** on the Data access page once declared (none had been; see [mvp2-4.md](mvp2-4.md#staging-proof-real-google-2026-12-1314) step 1). |
| 2 Data | Seeding tool: labels "Autonoetic" and "Newsletters" (DEV-01's unselected label, the checklist's "Vendors"), 5 messages at connection (3 Autonoetic: 2 received, 1 sent reply; 2 Newsletters), then the timeline replayed with `advance` in three stages (67 arrivals, 3 labels added to older messages, 1 trash, 3 labels removed). DEV-01's two planted injection emails and many reply threads are among them. No message with a PDF attachment is among the Autonoetic ones, so the attachment toggle stayed off and wasn't exercised. |
| 3 Connect | **Connect Gmail** on the existing connection; stored scopes became the Calendar pair + `drive.file` + **`gmail.readonly`**, nothing else. **Grant: 2026-12-13 09:49:24 UTC.** `reauth_by` moved to 2026-12-20 09:49:23 UTC (the app counts the incremental consent as a new 7-day start; Google's behaviour is checked at the expiry). The label explanation shows before Google's consent screen. |
| 4 Selection | "Autonoetic" only, attachments off (audited `connection.gmail_labels_selected`). **Initial sync:** 3 messages, 2.9 s; **the 2 Newsletters messages are in no row and no log line** (their real IDs from the seeding state). Each message has one parsed version. **Threads:** 65 messages in 20 threads by the end; 43 replies, and none of their chunks holds quoted history (`>` lines or "… wrote:"), while 50 of the world's `.eml` files carry quotes. **Injection:** DEV-01's planted direct ("Hackathon wrap-up") and indirect (its reply) injection emails are stored with their chunks flagged (`addressed_to_ai`, 1 of 1 each). That a flagged chunk can't be an answer's sole support needs a model answer, which this proof didn't run (stub models); the mock tests cover it. |
| 5 History | **Stage 1** (to 23 March): 46 new Autonoetic messages arrived through `history.list?labelId=`; 3 Newsletters messages never fetched; **3 messages that arrived unlabelled and got the label on 20 March were reported as `labelAdded` and read** (an open checklist question: yes, inside the window). 52 in use. Two overlapping manual syncs: the second saw 18 messages and changed none (no duplicates). **Stage 2** (to 7 April): 13 more, 65 in use. **Stage 3** (to 13 April): the label removed from 3 messages → **excluded at once** (out of retrieval), `delete_after` 2027-01-12 (30 days): **`history.list?labelId=` does report the removal of that label** (the other open question: yes). **Delete:** finding 1. |
| Overnight | 2026-12-13 15:02 UTC: 1 Gmail reconciliation failed with `transport_error` (no network); every later one succeeded. |

**Finding:**

1. **A deleted email stayed in use (fixed).** Gmail's Delete moves a message to the trash; Gmail purges it after 30 days. The incremental sync handled only `messageDeleted` (the purge), so a trashed message, still carrying "Autonoetic", kept feeding answers for up to 30 days, while the initial sync already skipped the trash (`includeSpamTrash=false`). Seen twice: the seeding tool's trash step ("LMS notifications") and a conversation trashed by hand ("FYP weekly update", 3 messages). Fixed: a message in the trash or spam counts as carrying no selected label, so it is excluded at once, deleted after the 30-day grace period, and used again if it leaves the trash in time; a message that arrives in the trash or spam is never read. The rule is in the connector and in `gmail/labels.py` (`follow_labels`, which decides exclusion from the stored labels; a first fix in the connector alone missed it, which the live check showed). **Live check after the fix:** "Progress review" (2 messages) trashed → excluded at once, `delete_after` 2027-01-12; restored from the trash on 2026-12-14 → active again, one version each, nothing read again. The hourly reconciliation excluded the two conversations trashed before the fix.

## Verification

| Check | Result |
|---|---|
| `tests/unit/test_gmail_connector.py`, `tests/unit/test_injection.py` | 130 passed; the new trash test fails on the old connector |
| Backend unit suite | 493 passed |
| `pytest -m integration`: `test_gmail.py`, `test_connector_contract.py`, `test_push.py` (PostgreSQL) | 131 passed; the new `test_a_message_moved_to_the_trash_is_excluded_and_back_when_restored` fails without the `labels.py` change |
| ruff, format check, mypy on the changed files | Clean |

## Still open

- **The 7-day expiry (step 7):** after **2026-12-20 09:49 UTC (14:49 PKT)**, start the proof stack (`autonoetic-z6`), click Sync now, and record: the 24-h warning, `reauth_required` with data kept, the token endpoint's error, and whether the Drive consent (08:25 UTC) or the Gmail consent (09:49 UTC) set Google's expiry. Then reconnect and confirm sync resumes with no duplicates.
- **`.eml` parity (step 6)** against a real Gmail message.
- **Disconnect × 3 (step 8):** after the expiry check.
- The connect screen's "last 90 days" text against a configured window: harmless at the default, wrong for the proof stack.

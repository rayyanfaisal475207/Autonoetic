# 011 — Gmail through `gmail.readonly`, restricted to the labels the user selects

| Field | Value |
|---|---|
| Status | Proposed (implemented in MVP2 5 and proven against real Google on 2026-12-13/14; to be accepted by both members) |
| Date | 2026-12-14 |
| Deciders | zarshamwaleed, rayyanfaisal475207 |
| Workstream | Platform |
| Related | Decision D-10 (`mvp2/README.md` §2.2); SRS REQ-4.5-07, REQ-4.5-08, REQ-4.5-11, SAFE-07; [Gmail checklist](../connectors/gmail-checklist.md); [Gmail staging proof](../evidence/mvp2-5.md); ADR 002 (token encryption); ADR 013 (`.eml` fallback); [Testing-mode reauthorization runbook](../runbooks/gmail-testing-mode-reauth.md) |

## Context

- **No scope returns less.** Gmail has no per-label scope, and `gmail.readonly` is the narrowest one that returns message bodies. `gmail.metadata` gives no bodies and no search query; `gmail.modify` and the full scope can change mail.
- **`gmail.readonly` is restricted.** The console's Data access page lists it under "Your restricted scopes" (2026-12-14). A published app with a restricted scope needs restricted-scope verification and an annual security assessment (CASA). Apps in Testing mode are exempt, but they allow at most 100 test users, and Google expires a test user's refresh token **7 days** after consent.
- **A mailbox holds far more than the user wants Autonoetic to read**, so the app itself must enforce the limit. Email is also the most hostile input it reads (`mvp2/README.md` §11).

## Decision

1. **Scope:** `gmail.readonly` only, added to the existing Google connection by incremental consent (`include_granted_scopes=true`). The callback refuses a grant without it.
2. **Route:** OAuth consent screen **External, in Testing**, with registered **synthetic** test accounts only (`AUTONOETIC_GOOGLE_OAUTH_MODE=testing`, `AUTONOETIC_ALLOW_REAL_DATA=false`).
   - Reconnecting once a week is expected operation ([runbook](../runbooks/gmail-testing-mode-reauth.md)): the screen warns 24 hours before `reauth_by`.
   - Verification and CASA come only if the app is ever published (MVP 5). An Internal Workspace app stays the alternative if the university allows one.
3. **The connector enforces the label restriction** (`connectors/gmail/connector.py`):
   - **Selection:** the user selects labels, with a dedicated "Autonoetic" label recommended. INBOX, SENT, STARRED and IMPORTANT are selectable; spam, trash, drafts and the unread marker never are.
   - **Initial sync:** one `messages.list` per selected label, with `newer_than:<window>d` (default 90, `AUTONOETIC_GMAIL_WINDOW_DAYS`) and `includeSpamTrash=false`, capped at 2,000 messages.
   - **Later syncs:** one `history.list` per selected label.
   - **Defence in depth:** a message read in full without a selected label is dropped, never stored.
4. **Leaving the selection excludes a message at once.**
   - A removed label, a deselected label, or a message moved to the **trash or spam**: the message leaves retrieval at once and is deleted after 30 days, unless it comes back in time (`gmail/labels.py`). A message that arrives already in the trash or spam is never read.
   - Gmail purging a message (`messageDeleted`) is a provider deletion.
5. **Minimization:**
   - **Kept:** the message ID, thread ID, date, the kept headers, text bodies and attachment metadata.
   - **Dropped:** `snippet`, `raw`, Bcc and routing headers.
   - **Attachments** are off by default. With the toggle on, only PDF, DOCX and TXT up to 10 MB are read.
6. **Email is untrusted model input:**
   - every email chunk carries `provenance = email` and is wrapped as untrusted (migration `0027_untrusted_chunks`);
   - the injection detector flags chunks, and a flagged chunk is never an answer's only support.
7. **Cadence and limits:**
   - polling every 15 minutes, plus a reconciliation every hour;
   - push through Pub/Sub only where D-13 provides a public endpoint (MVP2 11);
   - a token bucket per account (`gmail_quota_per_minute`), and at most one full resync per account per day after a history 404.
8. **Disconnecting** offers three choices: Stop Collection, Stop and Exclude, and Stop and Delete.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| `gmail.metadata` | No bodies, so no facts or commitments from email; it also refuses the `q` search the window needs. |
| `gmail.modify` or full mail access | Write access the product never needs. The seeding tool holds `gmail.modify` with its **own** Cloud project and client, so it never reaches the product's token (ADR 012). |
| Reading the whole mailbox and filtering later | Collects what the user didn't choose; the label is the user's consent boundary. |
| Publishing with verification and CASA now | Cost and lead time outside MVP 2; Testing mode with synthetic accounts is enough for the FYP and is exempt. |
| IMAP with an app password | Bypasses OAuth consent and revocation, and works on the whole mailbox. |
| Upload-only email (no Gmail) | Kept as the fallback (ADR 013), not the main route: no history, no label changes, no deletion signal. |

## Consequences

- **Weekly reauthorization of every test account** while in Testing mode. The real 7-day expiry is checked after 2026-12-20 09:49 UTC ([proof](../evidence/mvp2-5.md)).
- **The label is the consent boundary, so the code must hold it:**
  - the integration and contract suites assert that a message with only an unselected label is never requested (the mock's request log);
  - the real-Google proof found no such message in the database or the logs.
- **The real-Google proof found that a "deleted" email stayed in use for up to 30 days.** Gmail's Delete is the trash, and only the purge was handled. Now fixed and tested.
- The proof also confirmed that `history.list?labelId=` reports both the removal of that label and its addition to an older message.
- **The connect screen's text says "the last 90 days"**, which is wrong whenever the window is configured differently. The proof stack ran with 365 days, because the synthetic world's mail is dated March 2026.
- **The window is fixed when Gmail is first connected.** Older mail is never read unless a label is added to it later.

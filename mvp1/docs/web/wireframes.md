# MVP 1 wireframes

| Field | Value |
|---|---|
| Epic | MVP1 0 — UX design and web scaffold (mvp1/README.md §7, adjustment A7) |
| Status | **Draft for team review.** Lane E reviews; record the decision at the end of this file |
| Recorded | 2026-11-25 |
| Covers | Onboarding, consent and sources · Upload and processing status · Calendar connection · Chat with citations and abstention · Evidence inspector · Memory list and detail · Suggestion card · Settings and privacy · Evaluation view · Connections: Google Drive and Gmail (MVP2 4 and 5, draft for MVP2 0) |

Low-fidelity on purpose: layout, content, states and the API each screen uses. Visual design follows the shadcn/ui defaults until a design pass.

## Rules for every screen

These come from the implementation plan (C01) and the spec principles:

1. **Evidence before assertion.**
   - Every answer, memory value and suggestion shows where it came from. A citation chip opens the evidence inspector.
   - Text that isn't grounded is never styled like a fact.
2. **Visible states.**
   - Every panel has loading, empty, error (with *Retry*) and offline states.
   - No spinner runs longer than 10 s without a status message ("Still parsing: large PDFs can take a minute").
3. **Permissions are displayed, never decided, in the browser.**
   - The UI shows what the API says is eligible.
   - Blocked sources are disclosed ("Not used: Family calendar isn't selected") rather than hidden.
4. **Idempotency.** Every POST/PUT/PATCH/DELETE sends an `Idempotency-Key`. Double clicks never create two uploads or two deletions.
5. **Synthetic-first.** A banner shows the data class ("Synthetic account") outside production.
6. **Accessibility:**
   - WCAG 2.2 AA: keyboard reachable, visible focus, 4.5:1 contrast;
   - labels on every input, live regions for streaming answers and status changes;
   - axe checks in CI.
7. **Language.**
   - English UI.
   - Roman Urdu questions are accepted anywhere text is typed, and answers come back in the question's language.
   - The UI copy itself stays English in MVP 1.

Legend: `[Button]`, `( ) radio`, `[x] checkbox`, `▸ link`, `⟦chip⟧`, `…` loading.

---

## 1. Onboarding, consent and sources (MVP1 1)

### 1a. Register (`/register`)

```
┌──────────────────────────────────────────────────────────────┐
│ Autonoetic                                   ▸ Sign in       │
├──────────────────────────────────────────────────────────────┤
│ Create your account                                          │
│ Display name   [______________________]                      │
│ Email          [______________________]                      │
│ Password       [______________________]  ≥ 12 chars, checked │
│ Time zone      [Asia/Karachi        ▾]  (detected)           │
│                                                              │
│ ┌ Product terms v1.0 ───────────────────────────────────────┐│
│ │ (scrollable full text, exactly what is stored as consent) ││
│ └───────────────────────────────────────────────────────────┘│
│ [x] I accept the product terms (required)                    │
│ Data class: Synthetic test account (real data is blocked     │
│ on this environment)                                         │
│                                        [Create account]      │
└──────────────────────────────────────────────────────────────┘
```

- **API:** `POST /auth/register`, then `POST /auth/login`.
- **Errors:**
  - 422 `validation_failed` (weak password) is shown next to the field;
  - 409 `conflict` reads "An account with this email exists" with ▸ Sign in.
- The consent text sent is exactly the text shown (its hash is stored).

### 1b. Sign in (`/sign-in`)

The form has email, password and [Sign in]. A 401 shows one message for every cause ("Email or password is wrong"), matching the API.

### 1c. Sources (`/sources`)

```
┌ Sources ─────────────────────────────────────────────────────┐
│ Uploaded documents        connected   ✓ chat ✓ proactive ... │
│   12 documents · eligible for chat, planning   [Permissions] │
│ Google Calendar · FYP group  up to date · 2 min ago          │
│   eligible for chat ✓   proactive ✓          [Permissions]   │
│ Google Calendar · Family     not selected     ▸ Choose        │
└──────────────────────────────────────────────────────────────┘
Permissions drawer:  purpose   allowed   effective (from API)
                     chat        [x]        ✓
                     proactive   [x]        ✗ consent withdrawn
```

- **API:**
  - `GET /sources`;
  - `POST /sources/{id}/permissions/{purpose}/allow` and `…/deny`;
  - `POST /consents/{id}/withdraw`;
  - `POST /consents`.
- The **effective** column comes from the API's `eligible` map. The UI never computes eligibility.
- **Product consent withdrawn:** every data page shows a full-width notice, "You withdrew the product terms. Your data isn't used. [Review terms]", and only account pages work.

## 2. Upload and processing status (MVP1 2–3, 5)

```
┌ Documents ────────────────────────────────── [Upload file] ──┐
│ Drop PDF, DOCX or TXT here (max 50 MB)                       │
├──────────────────────────────────────────────────────────────┤
│ CS-401 syllabus.pdf   v2   parsed ✓   14 pages   [⋯]         │
│ Group notes.docx      v1   parsing…   ▓▓▓▓▓░░░ 60%           │
│ scan.pdf              v1   no text — OCR arrives in MVP 4    │
│ broken.docx           v1   failed: couldn't read the file    │
└──────────────────────────────────────────────────────────────┘
[⋯] menu: Replace with new version · Version history · Delete
```

- **API:**
  - `POST /documents` (multipart), then the SSE stream `GET /documents/{id}/events` for the progress bar (`GET /documents/{id}/status` for a one-off check);
  - `GET /documents` and `GET /documents/{id}` (versions);
  - `POST /documents/{id}/versions`;
  - `DELETE /documents/{id}`.
- **Duplicate:** 409 `duplicate_upload` reads "Already uploaded as CS-401 syllabus.pdf" with ▸ Open.
- **Previously deleted:** 409 `previously_deleted` reads "You deleted this file before. Upload it again?" with [Upload again], which retries with `confirm_reupload=true`.
- **Delete:** a confirmation dialog shows the name and says it can't be undone: "It's removed from search at once and from every store within a minute."
  - Afterwards: "Deleting…" until `GET /deletions/{id}` reports `completed`, then "Deleted and verified" with a ▸ Details link (per-store result).
  - `partially_failed` reads "Still removing from one store; retrying" and is never shown as done.

## 3. Calendar connection (MVP1 7)

```
┌ Connections ─────────────────────────────────────────────────┐
│ Google Calendar   student@example.edu   connected            │
│ Reconnect by 2 Dec (Testing mode: Google expires access      │
│ after 7 days)                          [Sync now] [Disconnect]│
│ Calendars                                                    │
│ [x] student@example.edu (primary)   up to date · 3 min ago   │
│ [x] FYP group                        up to date · 3 min ago  │
│ [ ] Family                           not collected           │
│                                              [Save choice]   │
└──────────────────────────────────────────────────────────────┘
States: reauth_required → amber banner "Google access expired. [Reconnect]";
        error permission_lost → "We can't read FYP group any more (removed or unshared)."
Disconnect dialog: ( ) Stop collection — keep what's synced (default)
                   ( ) Stop and exclude — keep, but never use it
                   (Stop and delete arrives with the full privacy screen)
```

- **API:**
  - `GET /connections`;
  - `POST /connections/google/start` (browser goes to Google);
  - `GET /connections/google/callback` (the API redirects back here when `connections_return_url` is set);
  - `PUT /connections/{id}/calendars`;
  - `POST /connections/{id}/sync`;
  - `POST /connections/{id}/disconnect`;
  - `POST /connections/{id}/reauthorize`.
- Selecting a calendar shows the consent sentence stored with it, "Autonoetic may read the events of this calendar…", above [Save choice].

## 4. Chat with citations and abstention (MVP1 6)

```
┌ Chat ─────────────────────────────────────────────────────────┐
│ You: When is the CS-401 midterm?                               │
│                                                                │
│ Autonoetic: The midterm is on 14 March 2026 at 10:00 ⟦1⟧.      │
│   It moved from 7 March in the revised syllabus ⟦2⟧.           │
│   Sources used: Documents · Calendar   Not used: Family (not   │
│   selected)                                                    │
│   Was this useful? [👍] [👎]   Citations relevant? per chip     │
│                                                                │
│ You: What did the supervisor say about the poster?             │
│ Autonoetic: I couldn't find that in your documents or          │
│   calendar. Missing: meeting notes from the last supervisor    │
│   meeting. [Upload notes]                                      │
├────────────────────────────────────────────────────────────────┤
│ [Ask about your documents and calendar…            ] [Send]    │
└────────────────────────────────────────────────────────────────┘
```

- **API:** `POST /chat/messages` with SSE events:
  - `answer.delta`;
  - `answer.citation{claim_index, evidence_id}`;
  - `answer.abstained{reason_code, missing_slots}`;
  - `answer.disclosure`.
- **Abstention** is a first-class answer style: neutral colour, names what's missing, offers the action that would fix it, and never shows chips.
- **Disclosures** (missing access, stale, conflicting) sit under the answer and are never collapsed by default.
- Streaming text sits in an `aria-live="polite"` region; chips are buttons with an accessible name such as "Citation 1: CS-401 syllabus v2, page 3".

## 5. Evidence inspector (drawer, from any chip)

```
┌ Evidence ⟦1⟧ ────────────────────────────── [×] ┐
│ CS-401 syllabus.pdf · version 2 (current)       │
│ Page 3 · uploaded 12 Jan                        │
│ "…the midterm examination will be held on       │
│  ██14 March 2026 at 10:00██ in Hall B…"         │
│ ▸ Open version history   ▸ Why this source?     │
│ Superseded value: 7 March (version 1) ▸ show    │
│ Is this citation relevant? [Yes] [No]           │
└─────────────────────────────────────────────────┘
```

- **API:** `GET /evidence/{id}`, fetched on open and never bulk-cached (C01 privacy boundary); `GET /answers/{id}/explanation`.
- The highlighted span is exactly `char_start..char_end` of the chunk.
- An item that was deleted or became ineligible after the answer shows "This evidence is no longer available", never the old text.

## 6. Memory list and detail (MVP1 8)

```
┌ Memory ─────────────── [Search facts…] [Type ▾] [Source ▾] ───┐
│ CS-401 midterm date    14 Mar 2026   explicit · document   ✓  │
│ Supervisor             Dr. Ayesha Malik  inferred · calendar ?│
│ Weekly FYP stand-up    Tue 18:00      explicit · calendar      │
└───────────────────────────────────────────────────────────────┘
Detail:
┌ CS-401 midterm date ────────────────────────────────────────┐
│ Value: 14 March 2026, 10:00   Valid from: 12 Jan (v2)       │
│ How we know: explicit in document ⟦1⟧                        │
│ History: 7 Mar 2026 (v1, superseded 12 Jan) → 14 Mar 2026    │
│ [Correct this]  [Delete this fact]                           │
└──────────────────────────────────────────────────────────────┘
Correct: new value + optional note → "user_confirmed" version; history keeps the old one.
```

- **Inferred vs explicit** is always shown, as text and not only colour. Inferred values carry "?" and the reason ("seen as organizer of 6 meetings").
- **Delete this fact:** a confirmation dialog explaining it won't be re-learned from the same evidence (claim-key tombstone).
- **API (MVP1 4–5, 8):** `GET /memory/facts`, `GET /memory/facts/{id}`, `POST /memory/facts/{id}/corrections`, `DELETE /memory/facts/{id}`.

## 7. Suggestion card (MVP1 10)

```
┌ Suggestion ──────────────────────────────────────────────┐
│ Prepare for "FYP supervisor meeting" (tomorrow 14:00)    │
│ You were asked to bring the revised project charter ⟦1⟧. │
│ Why now: meeting in 22 h, charter not uploaded since.    │
│ [Open charter checklist] [Not now] [Don't suggest this]  │
│ Was this convincing? [Yes] [No]                          │
└──────────────────────────────────────────────────────────┘
```

- At most one card per session. Every card has a "Why now" line and at least one citation; typed feedback goes to `feedback_events`.
- "Don't suggest this" asks for the reason type: not relevant, wrong time, wrong facts, or too many.

## 7a. Insight feed and snoozes (MC5)

```
┌ Autonoetic ─────────────────────────────── 🔔² Ayesha ──┐
├ Insights ─────────────────────────────────────────────── ┤
│ Feed · 2 unread                      [Mark all as read]  │
│ FYP Proposal submission is due Thursday 17:00   [New]    │
│ Your sources state the deadline as Thursday, 17:00.      │
│ Deadline · 7 Jan 11:00   [Mark as read] [Snooze…]        │
│   Snooze what? ( ) Only insights citing "FYP proposal"   │
│                (•) Insights about this                   │
│                ( ) All deadline insights                 │
│   For [1 day ▾] [Snooze]                                 │
│ Withdrawn insight                          [Withdrawn]   │
│ A source it cited was deleted.                           │
├ Snoozed ──────────────────────────────────────────────── ┤
│ Insights about "FYP Proposal…" until 14 Jan [End snooze] │
└──────────────────────────────────────────────────────────┘
```

- The bell in the header is a link to the feed. Its name says the unread count ("Insights, 2 unread"); the count comes from the `notifications.badge` Server-Sent Events stream, so it changes without a reload.
- A withdrawn item keeps no text from the deleted source and offers no controls.
- A snooze holds back one cited item, the topic or the whole kind. When it ends, the need is checked by every gate again before anything is shown.

## 8. Settings and privacy (MVP1 1, 5, 7)

Sections:
- **Profile:** name, time zone, language preferences.
- **Sessions:** this device, others, [Sign out other sessions].
- **Consents:** history, withdraw.
- **Connections:** see §3.
- **Deletions:** list with verified status.
- **Export:** MVP 4.

- **API:** `GET/PATCH /profile`, `GET /sessions`, `POST /sessions/{id}/revoke`, `POST /sessions/revoke-others`, `GET /consents`, `GET /deletions`.

## 9. Evaluation view (MVP1 11, role-gated)

```
┌ Evaluation · config v2026.11.25-1 (frozen) ──────────────────┐
│ Run: DEV-01 · 2026-12-03   [Run again]  [Download report]    │
│ Unsupported-claim rate  3.1 %  (target ≤ 5 %)   ✓            │
│ Abstention accuracy     0.84   (≥ 0.80)         ✓            │
│ Citation accuracy       0.91                                  │
│ E12 deletion residue    0                       ✓            │
│ Cases ▾ filter: failed only                                  │
│  Q-017 temporal  ✗  expected 14 Mar, got 7 Mar  ▸ trace       │
└──────────────────────────────────────────────────────────────┘
```

- Visible only to the internal evaluator role, and synthetic data only. Demo-data mode shows a persistent "Demo data" banner.

## 10. Connections: Google Drive (MVP2 4) and Gmail (MVP2 5)

*Added with the MVP2 4 and MVP2 5 screens as a draft for the MVP2 0 review: MVP2 0 owns the Connections design.*

```
┌ Connections ─────────────────────────────────────────────────┐
│ Google Drive · student@example.edu   Allowed                 │
│ Autonoetic reads only the files you pick, never the rest of  │
│ your Drive, and never changes them. Checked every 15 min.    │
│ Tag for the files you pick                                   │
│ (•) Normal — used like your other documents                  │
│ ( ) Authoritative — the reference when your sources disagree │
│ For each file you pick, this consent (v1.0) is recorded: …   │
│ [Select files from Google Drive] [Sync now] [Disconnect Drive]│
│ Picked files                                                 │
│ Project plan  Google Doc ⟦Authoritative⟧ ⟦Up to date⟧ [Stop…]│
│   2 versions · synced 3 min ago · next check in 12 min       │
│ Thesis data   Google Sheet ⟦Too large⟧                [Stop…]│
│   Google exports at most 10 MB of a Doc or Sheet. Split it…  │
│ Old notes     Google Doc ⟦Can't open this file⟧              │
│   It was deleted, unshared, or your access was removed…      │
└──────────────────────────────────────────────────────────────┘
States: no Google connection → "Connect Google on the Calendar screen";
        drive.file not granted → [Allow Drive access] (Google's consent, then back here);
        reauth_required → amber "Google access expired [Reconnect]";
        per file: Reading · Up to date · Delayed · In Drive's trash · Gone from Drive ·
        Too large / Can't read this file (with the reason) · Can't open this file
        (permission_lost) · Not collected · Excluded · Deleting · Deleted from Autonoetic.
Disconnect dialog (all files, or one file with [Stop…]):
        (•) Stop collection — keep what was read and keep using it (default)
        ( ) Stop and exclude — keep it, but never use it
        ( ) Stop and delete — delete every copy, checked in every store; Drive untouched
        [Cancel] [Stop collection | Stop and exclude | Stop and delete]
```

- **API:**
  - `GET /connections` (`drive_granted`, `drive_files` with status, reason, sync and `deleted_at_provider`);
  - `POST /connections/google_drive/start`;
  - `GET /connections/drive/picker` (Picker credentials or the mock stub URL, and the consent text);
  - `POST /connections/drive/picker {account_id, file_ids, authority_tag}`;
  - `POST /connections/{id}/sync`;
  - `POST /connections/google_drive/disconnect {account_id, choice, source_ids?}`.
- The Picker is Google's (an iframe on `docs.google.com`, with its own short-lived `drive.file` token from Google sign-in), or the mock Picker stub in a popup in development and CI. Only the picked file IDs are sent to the API.
- Google's consent screen returns to the Calendar page (`connections_return_url`), which sends the user on to Connections when the flow started there.

### Gmail (MVP2 5)

```
┌ Gmail · student@example.edu   ⟦Up to date⟧ ─────────────────┐
│ Autonoetic reads only the messages that carry a label you    │
│ choose, never the rest of your mailbox, and never sends,     │
│ changes or deletes email.                                    │
│ ⚠ Google access ends Thursday 10 December, 09:00             │
│   Testing mode ends access 7 days after you connect.         │
│   [Reconnect now]                                            │
│ Labels Autonoetic may read                                   │
│ [x] Autonoetic ⟦Recommended⟧                                  │
│ [ ] Newsletters                                              │
│ [ ] Inbox (every message in it)                              │
│ [ ] Also read attachments — PDF, DOCX, TXT up to 10 MB (off) │
│ When you save, this consent (v1.0) is recorded: …            │
│ [Save labels] [Sync now] [Disconnect Gmail]                  │
│ Sync status                                                  │
│ ⟦Up to date⟧ 12 messages in use · 2 excluded · synced 3 min  │
│ 2 messages are excluded: their label was removed. Not used   │
│ now; deleted after 30 days unless labelled again.            │
└──────────────────────────────────────────────────────────────┘
Before Gmail is connected: "How Gmail works here: labels" (the consent text, then: create
        an "Autonoetic" label in Gmail, connect, choose labels; nothing is read before) and
        [Connect Gmail]. No "Autonoetic" label listed → [Refresh labels].
States: Testing mode, from 24 h before reauth_by → amber "Google access ends …" [Reconnect now];
        reauth_required → amber "Google access expired" [Reconnect] (labels and data kept);
        reconnected without Gmail → "Gmail access not renewed" [Allow Gmail again];
        sync: First sync pending · Syncing · Up to date · Delayed (history ran out: re-read at
        most once a day / account limit reached / Gmail slow) · Gmail refused access ·
        Not collecting · Excluded · Deleting · Deleted from Autonoetic;
        cap reached → "Only the newest 2,000 messages from the last 90 days were read".
Deselecting a label → "Messages without a chosen label stop being used as soon as you save,
        and are deleted after 30 days unless you choose their label again."
Disconnect dialog: the same three choices as Drive, default Stop collection.
```

- **API:**
  - `GET /connections` (`gmail`: granted, consent, labels, counts, sync; `reauth_by`, `reauth_warn_from`);
  - `POST /connections/gmail/start` (also refreshes the label list);
  - `PUT /connections/gmail/labels {account_id, label_ids, attachments_enabled}`;
  - `POST /connections/{id}/sync`;
  - `POST /connections/{id}/reauthorize` (asks again for every scope the account held);
  - `POST /connections/gmail/disconnect {account_id, choice}`.

## App shell

```
┌ Autonoetic  [Synthetic account] ─────────── 🔔 Ayesha ▾ ┐
│ ▸ Chat  ▸ Documents  ▸ Memory  ▸ Suggestions  ▸ Insights │
│ ▸ Calendar  ▸ Connections  ▸ Sources  ▸ Settings         │
│ (offline banner here)                                    │
└──────────────────────────────────────────────────────────┘
```

On narrow screens the navigation collapses into a menu button. The skip link "Skip to content" is the first focusable element.

## Review

| Reviewer | Date | Decision | Notes |
|---|---|---|---|
| rayyanfaisal475207 | 2026-12-03 | **Accepted** (Gate 1, E-03) | Reviewed against the built screens (MVP1 1, 2, 7, 8, 10, 11) |
| ______ (lane I) | | | Chat, abstention and evidence states |

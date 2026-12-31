# Wireframes (MVP 1, MVP 2 and MVP 3)

| Field | Value |
|---|---|
| Epic | MVP1 0 — UX design and web scaffold (mvp1/README.md §7, adjustment A7) |
| Status | **Draft for team review.** Lane E reviews; record the decision at the end of this file. **MVP 3 (M3-16, §18–§27): draft for review**, both members |
| Recorded | 2026-11-25 |
| Covers | **MVP 1 (accepted):** onboarding, consent and sources · upload and processing status · Calendar connection · chat with citations and abstention · evidence inspector · memory list and detail · suggestion card · settings and privacy · evaluation view. **MVP 2 (MVP2 0, draft for review, 2026-12-13):** §10 Connections (Drive and Gmail) · §11 People and identity review · §12 Conflicts (ConflictCard) · §13 Commitments · §14 Brief and Prepare me · §15 Why / Why-not panel with graph paths · §16 Google Sign-In · §17 Undo a rating and explanation trust (MVP2 10, as built 2026-12-15). **MVP 3 (M3-16, draft for review, 2026-12-26), built on the [MVP 2 redesign](redesign-plan.md):** §18 How to read, shell and components · §19 Goals and milestones · §20 Plan proposal (refines SDS Figure 24) · §21 Checkpoints and check-ins · §22 Observations · §23 Insight feed, bands and Why now · §24 Onboarding interview · §25 Daily briefing · §26 Notification and digest settings · §27 Open points |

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
7. **Language.** English only, for the UI and for questions and answers (SDS review decisions, December 2026: Roman Urdu and E32 were removed from scope).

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
                   ( ) Stop and delete — remove every synced event from every store
Each calendar row: "First sync complete · 12 items stored"; "2 items couldn't be processed
        [Retry] [Discard]" when some failed.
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

**MVP2 0 review (2026-12-13, rayyanfaisal475207).** Checked against SRS Table 12 (the Connections screen), REQ-4.5-01 to -13 and REQ-4.3-17. Kept as built, with these changes for the MVP2 8 brief work:
- Every `missing_access` entry in a brief (§14) links here, to the source it names: "Not connected" opens the connect flow, "Not selected" opens the label or file selection, "Excluded" opens the item's [Stop…] dialog. The link carries no content, only the source and reason.
- Each source block gets one line on what it feeds: "Used in: answers, briefs". A source not allowed for planning says "Not used in briefs" (REQ-4.12-03).
- The authority tag text ("the reference when your sources disagree") matches §12's reason code `AUTHORITATIVE_TAG`; the ConflictCard names the tag when it decides a conflict.
- The Gmail label list keeps "Autonoetic ⟦Recommended⟧" first, and Inbox keeps "(every message in it)" so a broad choice is never silent.
- Push status, when D-13 is approved, is shown only as "Updates: instant | every 15 min", never as a separate control.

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

## 11. People and identity review (MVP2 1, as built)

*Drawn from the built screens (`apps/web/src/components/people/`) so the review can change them.*

### 11a. People (`/people`)

```
┌ People ───────────────────────── [Name or email address    ] ┐
│ ⟦2 possible duplicates⟧ ▸ Review possible duplicates          │
│ Ayesha (You)                ayesha@student.example.edu        │
│ Dr. Ayesha Malik            a.malik@uni.example.edu           │
│ Ali Khan  ⟦Possible duplicate⟧   ali.khan@vendor.example.com  │
│ Ali Khan                    No email address known            │
└───────────────────────────────────────────────────────────────┘
Empty: "No people yet. They appear as your sources name them."
No match: "Nobody matches that."
```

### 11b. Person (`/people/{entityId}`)

```
┌ ▸ Back to People ─────────────────────────────────────────────┐
│ Dr. Ayesha Malik                                              │
│ Known as                                                      │
│   Dr. Ayesha Malik · name · Calendar organizer   ⟦Confirmed⟧  │
│   a.malik@uni.example.edu · email · Gmail header ⟦Confirmed⟧  │
│   fyp-office@uni.example.edu ⟦Shared mailbox⟧ (never merges)  │
│ What your sources state                                       │
│   Supervises: FYP StudySync (current) ⟦1⟧                     │
│   Co-supervisor: ⟦Sources disagree⟧ Dr. Kamran / Dr. Nadia ⟦2⟧│
│     ▸ Open in Conflicts                                       │
│ Seen in   Calendar (6 events) · Documents (3) · Gmail (4)     │
│ Merge history                                                 │
│   12 Dec · "A. Malik" merged in (same address) [Unmerge]      │
│ [Delete this person]                                          │
└───────────────────────────────────────────────────────────────┘
```

- **No free-form summary** (REQ-4.12-14): only cited names, addresses, relationships and where the person was seen. Relationships show current, former or possible, and the owner is the subject ("Ali's supervisor" is shown on Ali's page).
- **Unmerge** restores the aliases and facts and re-projects them, then shows "Unmerged. Both people are back as they were."
- **Delete this person** (REQ-4.8-12) opens a dialog listing what is deleted (aliases, relationships, facts about them, graph nodes) and that their addresses won't be learned again. Deletion is verified, and its status appears under Settings → Deletions.
- **API:** `GET /entities`, `GET /entities/{id}`, `POST /entities/{id}/unmerge`, `DELETE /entities/{id}`.

### 11c. Identity review (`/people/review`)

```
┌ Review possible duplicates ───────────────────────────────────┐
│ Are these the same person?                                     │
│ ┌ Ali Khan ─────────────────┐  ┌ Ali Khan ──────────────────┐ │
│ │ ali.khan@vendor.example.com│  │ No email address known     │ │
│ │ Gmail · 3 threads          │  │ Meeting notes · 1 document │ │
│ │ Known before               │  │ Seen more recently         │ │
│ └────────────────────────────┘  └────────────────────────────┘ │
│ Why we ask: same name; different sources; no shared address    │
│ [Same person] [Different people] [Not sure]                    │
└───────────────────────────────────────────────────────────────┘
```

- **Not sure** keeps them separate and doesn't ask again for 30 days (REQ-4.8-05). Each review item counts toward the insight budget and appears in the insight feed.
- After answering: "Merged. You can unmerge them from the person's page." or "Kept as two people. You won't be asked about them again."
- **API:** `GET /identity-review`, `POST /identity-review/{id} {decision: same | different | not_sure}`.

## 12. Conflicts (`/conflicts`, MVP2 2 and MVP2 7)

```
┌ Conflicts · 2 open ───────────────────────────────────────────┐
│ ┌ ConflictCard ─────────────────────────────────────────────┐ │
│ │ Project budget                              ⟦Open⟧         │ │
│ │ Current: PKR 1.2 M  · Signed SOW v2 · authoritative issuer │ │
│ │   ⟦1⟧ 3 Dec                                                 │ │
│ │ Other:   PKR 1.5 M  · Review meeting notes · direct        │ │
│ │   participant ⟦2⟧ 9 Dec                                     │ │
│ │ Why this one is current: higher authority                  │ │
│ │   (HIGHER_AUTHORITY: signed document over meeting notes)   │ │
│ │ [Keep current] [Choose PKR 1.5 M] [Both are wrong…]        │ │
│ └────────────────────────────────────────────────────────────┘ │
│ ┌ ConflictCard ─────────────────────────────────────────────┐ │
│ │ FYP co-supervisor                         ⟦Disputed⟧       │ │
│ │ Dr. Kamran Aslam · meeting notes 1 ⟦3⟧                      │ │
│ │ Dr. Nadia Rauf · meeting notes 2 ⟦4⟧                        │ │
│ │ Why no current value: equal authority, stable claim        │ │
│ │ [Choose Dr. Kamran] [Choose Dr. Nadia] [Both are wrong…]   │ │
│ └────────────────────────────────────────────────────────────┘ │
│ ▸ Resolved (5)                                                  │
└───────────────────────────────────────────────────────────────┘
```

- Every version shows its value, source, authority, time and citation. The current selection always shows its **reason code** in words (REQ-4.7-09).
- A choice becomes a `user_correction` (REQ-4.7-17): the card moves to Resolved with history kept, and shows "[Undo]" for 10 minutes. An undo restores the previous version, and briefs that used it are marked outdated.
- "Both are wrong…" asks for the right value and evidence or a note, and creates a user-confirmed version.
- Forwarded copies are grouped under one source ("3 copies of one email"), because they aren't independent.
- **API:** `GET /conflicts`, `GET /conflicts/{id}`, `POST /conflicts/{id}/resolve {choice, value?, note?}`, `POST /corrections/{id}/undo`.

## 13. Commitments (`/commitments`, MVP2 7)

```
┌ Commitments ───────────── [Mine ▾] [Open ▾] ──────────────────┐
│ Send the vendor quote          Sara Ahmed · due Thu 17 Dec     │
│   "Sara will send the vendor quote by Thursday" ⟦1⟧            │
│   Owner: Sara Ahmed (from the email)   ⟦Awaiting others⟧       │
│ Share the revised charter      ⟦Owner unclear⟧ · due 14 Dec    │
│   "I'll get the charter over before the review" ⟦2⟧            │
│   Who owns this? ( ) Me ( ) Ali Khan ( ) Someone else          │
│   [Confirm owner]  [Not mine]                                  │
│ Book the demo room              You · no date                  │
│   [Add a due date] [Mark done]                                 │
└───────────────────────────────────────────────────────────────┘
```

- An uncertain owner is **never assigned silently** (REQ-4.12-08): it shows ⟦Owner unclear⟧ until the user confirms. No reminder or suggestion is made for it.
- "Not mine" and "Awaiting others" record the user's view only. **Autonoetic never contacts the third party** and sends no reminders in MVP 2.
- **API:** `GET /commitments`, `POST /commitments/{id}/confirm {owner_entity_id?, due?}`, `POST /commitments/{id}/not-mine`, `PATCH /commitments/{id} {status}`.

## 14. Brief and "Prepare me" (`/briefs/{id}`, MVP2 8)

"Prepare me" appears on a Calendar event (Calendar screen and event detail) and on a project page. A brief generated in the background appears in the insight feed at T−2 h.

```
┌ Brief · Project review · Tue 15 Dec 14:00 ───── ⟦Generated⟧ ──┐
│ Purpose: quarterly review of the StudySync pilot ⟦1⟧           │
│ Participants                                                   │
│   Ali Khan — vendor lead on the pilot (current) ⟦2⟧            │
│   Sara Ahmed — project coordinator ⟦3⟧                         │
│ Project state: pilot in testing; go-live 12 Dec ⟦4⟧            │
│ Changes since 1 Dec                                            │
│   Go-live moved 10 Dec → 12 Dec ⟦4 v1⟧ → ⟦4 v2⟧                │
│ Commitments                                                    │
│   Sara Ahmed: send the vendor quote, due Thu ⟦5⟧               │
│   ⟦Owner unclear⟧ share the revised charter ⟦6⟧                │
│ Deadlines   Go-live 12 Dec ⟦4⟧                                 │
│ Documents to review   Project plan v2 — the milestone changed ⟦4⟧│
│ Questions                                                      │
│   Which budget is current: PKR 1.2 M (SOW) or 1.5 M (notes)? ⟦7⟧│
│ Not used in this brief                                         │
│   Gmail label "Vendors" — not selected: vendor emails not      │
│   considered ▸ Select labels                                   │
├────────────────────────────────────────────────────────────────┤
│ Was each section useful? Purpose [1–5] Participants [1–5] …    │
│ Citations relevant? (per chip)  Convincing? [Yes] [No]         │
│ [Something missing?]                       [Regenerate]        │
└────────────────────────────────────────────────────────────────┘
Outdated: amber banner "A newer version of the project plan arrived. This brief is
          outdated." [Regenerate]   (REQ-4.12-02)
Minimal:  "Not enough to prepare a full brief: no project state or documents found."
          plus the explicit gaps and what would fill them   (REQ-4.12-10)
Template: "Built from your records without the model" when generation failed (REQ-4.12-12)
```

- Every item has at least one citation chip (REQ-4.12-11). The only uncited item is a question whose reason is missing evidence, such as "Which project is this meeting about?".
- Participants show only a cited role and relationship, **never a free-form person summary** (REQ-4.12-14).
- "Not used in this brief" (`missing_access`) is always visible, never collapsed, and links to Connections (§10).
- With Calendar and uploads only, the brief is complete and lists Drive and Gmail as not connected (REQ-4.12-15).
- **API:** `GET /briefs`, `POST /briefs {event_id | project_id}` (Prepare me), `GET /briefs/{id}`, `POST /briefs/{id}/feedback`. The body is `MeetingBrief v1` (contracts 1.5.0).

## 15. Why / Why-not panel with graph paths (chat, MVP2 6)

Opened from "Why this answer?" under a chat answer.

```
┌ Why this answer ─────────────────────────────────── [×] ┐
│ Evidence used                                           │
│   ⟦1⟧ Project plan v2 (Drive) · current · authoritative │
│   ⟦2⟧ Email from Sara Ahmed · ⚠ flagged: contains       │
│        instructions; not used as the only support       │
│ How the pieces connect                                  │
│   You ─works on→ StudySync ─has deadline→ Go-live 12 Dec│
│     ⟦1⟧              ⟦1⟧                                │
│   Ali Khan ─member of→ Vendor team ⟦3⟧                  │
│ Retrievers: structured · keyword · semantic · graph     │
│   (graph unavailable: answered from PostgreSQL paths)   │
│ ▸ Why not 10 Dec?                                       │
│   10 Dec is the earlier version (plan v1), replaced by  │
│   v2 on 8 Dec ⟦1 v1⟧. Recorded reason: newer version of │
│   the same document.                                    │
└─────────────────────────────────────────────────────────┘
```

- Each edge of a graph path carries its own citation (REQ-4.10-06). Paths follow current edges only, unless the question is historical.
- Why-not shows only a **recorded** runner-up or earlier version and its recorded reason. It is **never produced by the model** and makes zero model calls (REQ-4.10-05). With no recorded runner-up there is no Why-not link.
- Injection-flagged evidence is shown with a warning and is never the sole support (REQ-4.10-07).
- When the graph store is down, the panel says so (`graph_unavailable`) and the answer still shows its PostgreSQL paths.
- **API:** `GET /answers/{id}/explanation`, `GET /why-not/{kind}/{id}`.

## 16. Google Sign-In (MVP2 AU1)

```
Sign in (/sign-in)                       Settings → Linked sign-in
┌─────────────────────────────────┐      ┌───────────────────────────────────┐
│ Email    [__________________]   │      │ Google: student@example.edu       │
│ Password [__________________]   │      │ Linked 13 Dec · used to sign in   │
│ [Sign in]                       │      │ Signing in with Google gives      │
│ ──────────── or ────────────    │      │ Autonoetic no access to your      │
│ [G  Continue with Google]       │      │ Drive, Gmail or Calendar.         │
└─────────────────────────────────┘      │ [Unlink Google]                   │
                                         └───────────────────────────────────┘
```

- Signing in grants **no connector scope**. Drive, Gmail and Calendar are connected separately on Connections (REQ-4.1-15).
- Linking Google to an existing account asks for the password again first.
- **API:** `POST /auth/google` (PKCE; ID token checked for issuer, audience, expiry, nonce and verified email), `GET /auth/identities`, `DELETE /auth/identities/{id}`.

## 17. Undo a rating and explanation trust (MVP2 10, as built)

*Added with the MVP2 10 screens (2026-12-15).*

### 17a. Undo next to a rating

```
Was this useful? [Yes] [No]          →  Thanks for the feedback. [Undo]
Is this citation relevant? [Yes] [No] →  Thanks, noted: not relevant. [Undo]
Was this convincing? [Yes] [No]       →  Thanks, noted: convincing. [Undo]
                                      →  Undone. Your earlier rating of this citation counts again: relevant.
                                      →  Undone. You haven't rated this suggestion.
```

- Shown next to the answer's "Was this useful?", the evidence drawer's "Is this citation relevant?" and the suggestion card's "Was this convincing?", for as long as the API's `undo_until` allows (10 minutes). The button's name says what it undoes ("Undo your rating of this citation").
- An undo restores the rating it replaced, or none, and says which in a status line; the question is asked again. A refusal (after 10 minutes, or a rating already replaced) shows the API's reason as an alert.
- Brief feedback (§14) has its own route and no undo.
- **API:** `POST /feedback` (its response's `undo_until`), `POST /feedback/{feedback_id}/undo`.

### 17b. Explanation trust (`/settings#trust`)

```
┌ Explanation trust ─────────────────────────────────────────────┐
│ How convincing you found Autonoetic's explanations, from your  │
│ Yes, Partly and No answers. Trust = (convincing + ½ partly + 1) │
│ ÷ (ratings + 2), so it starts at 50%. A measurement only.       │
│ Answers                                                         │
│ No ratings yet, so trust is at its starting point of 50%.       │
│ Suggestions                                                     │
│ Trust 58% from 4 ratings: 2 convincing, 1 partly convincing,    │
│ 1 not convincing.                                               │
│ The week of 7 Dec 2026: up to 70% from 33% in the week of …     │
│ Week of     Trust  Convincing  Partly  Not convincing           │
│ 30 Nov 2026  33%       0          0          1                  │
│ 7 Dec 2026   70%       2          1          0                  │
└────────────────────────────────────────────────────────────────┘
```

- Read-only, the signed-in user's own aggregates (REQ-4.17-09). Every number is said in words; no colour carries meaning. The weekly table has a caption and row headers.
- While the product terms are withdrawn the section says it is not shown (the endpoint is a data endpoint).
- **API:** `GET /feedback/trust`.

## 18. MVP 3 screens: how to read them (M3-16)

*Draft for review (2026-12-26). Both members review §18–§27 before M3-17 builds the screens.*

- **Scope:** SRS 3.1 Table 12 and SDS 8.1 Table 12 ("Goals, Plans, Insights, Observations", MVP 3), the SDS Figure 24 wireframe, and the screens M3-16 adds in [`mvp3/WORK_PLAN.md`](../../../mvp3/WORK_PLAN.md) §3: checkpoints, onboarding, daily briefing and digest settings.
- **Design:** every screen is built on the MVP 2 redesign, "Evidence, in time" ([redesign-plan.md](redesign-plan.md)), as it stands in `apps/web`. Each table's **Built from** column names the component or token an element reuses. **New component** marks the rest (§18c). Component paths are under `apps/web/src/components/`.
- **Tracing:** each section ends with a table from screen elements to requirement IDs. IDs from WORK_PLAN §2.1 are the SRS's MVP 3 requirements. IDs marked † are SRS requirements outside that list: mostly MVP 1 or MVP 2 ones that MVP 3 extends (WORK_PLAN §2.2). An element carried over unchanged, such as the feed's snoozes, traces only to a † ID. All IDs are as SRS v1.4 numbers them.
- **Proposed, not in SRS** marks an element, text or behaviour that goes beyond the SRS and SDS. The team approves it before it is built. The main plan (`Autonoetic_Updated_Implementation_Plan.md`) is named where the idea comes from it.
- **(P)** marks a provisional SRS value. Screens read it from the API and never hard-code it.
- **Example data** is synthetic (ADR 004): the user Ayesha, a thesis goal and an HCI project. Dates and numbers are made up.
- The [rules for every screen](#rules-for-every-screen) apply (SRS 3.1, QUAL-09†): loading, empty, error with *Retry* and offline states, plain language, confirmation before destructive actions and WCAG 2.2 AA. Only the states special to a screen are listed here.
- **Routes** (`/goals`, `/plans`, `/observations`) follow WORK_PLAN M3-17. Other new routes are marked proposed. Where an API route isn't in SDS 8.3, it is marked proposed.

Extra legend for §18–§26:

| Mark | Meaning |
|---|---|
| `⟦1⟧` | `CitationChip` in `--evidence` teal; opens the `EvidenceDrawer` |
| `⟦Word⟧` | `StateBadge`, `Badge`, `SourceBadge` or due chip; the table says which |
| `⏱` | The **Why now** or **Why** line: `Clock` icon on `--state-possible-soft`, as on the Suggestions hero card |
| `●` `○` `◌` `◎` | `TimeRail` nodes: filled `--primary` (next), hollow (done or later), dashed amber (proposed), red ring (overdue) |

### 18a. Shell (as built)

The MVP 3 entries join the existing sidebar groups. Nothing else in the shell changes.

```
┌────────────────┬──────────────────────────────────────────────────────┐
│ ◉ Autonoetic   │ Goals / Finish thesis chapter 3  [⌘K Search…] 🔔² (A) │
│  Home          ├──────────────────────────────────────────────────────┤
│  Ask           │                                                      │
│   Chat         │  Serif page title                          [Actions] │
│  Know          │  One-line description                                │
│   Memory       │                                                      │
│   People       │  Content                                             │
│   Observations │                                                      │
│  Review        │                                                      │
│   Conflicts  … │                                                      │
│   Insights     │                                                      │
│  Prepare       │                                                      │
│   Briefs       │                                                      │
│   Goals        │                                                      │
│   Plans        │                                                      │
│  Sources  …    │                                                      │
│  Settings      │                                                      │
│ ⟦Synthetic⟧    │                                                      │
└────────────────┴──────────────────────────────────────────────────────┘
```

| Element | Requirement | Built from |
|---|---|---|
| Goals, Plans, Insights and Observations in the app shell | REQ-4.13-01, -05; REQ-4.14-07; REQ-4.16-01† (SRS 3.1) | `shell/sidebar.tsx`; new entries in `lib/sections.ts` (`group`) and `shell/nav-icons.ts` (`Target`, `CalendarRange`, `Activity`) |
| Which group each entry sits in | **Proposed, not in SRS** | Groups *Know* and *Prepare* |
| Jump to the new pages | **Proposed, not in SRS** | `shell/command-palette.tsx` (lists sections already) |
| Breadcrumb, bell with unread count, account menu | REQ-4.16-01† | `shell/breadcrumb.tsx`, `app-shell.tsx`, `shell/account-menu.tsx` |

### 18b. Used by every screen below

| Pattern | Built from |
|---|---|
| Page title, description, actions | `ui/page-header.tsx` (serif `text-h1`) |
| Citations and evidence on **every proactive item**: plan sessions, check-ins, insights, briefing lines, observations | `memory-ui/citation-chip.tsx` + `chat/evidence-drawer.tsx`. The chips look like the brief's `⟦n⟧` chips |
| New kinds of evidence: an activity event, and something the user typed (a goal, a milestone) | **New:** two `EvidenceTarget` kinds. The drawer today takes `chunk`, `fact_version` and `calendar_event` |
| Why now | The `why_now` line of `suggestions/suggestion-card.tsx` |
| Source names | `memory-ui/source.tsx` (`SourceBadge`, `SourceIcon`); **new kinds** Tasks and GitHub |
| Loading, empty, error | `ui/skeleton.tsx`, `panel-state.tsx` (`Pending`, `PanelError`), `ui/states.tsx` (`EmptyState`, `ErrorState`, `OfflineState`), `ui/illustration.tsx` (existing kinds) |
| Forms and confirmations | `ui/input.tsx`, `textarea.tsx`, `select.tsx`, `label.tsx`, `dialog.tsx`, `alert-dialog.tsx`; native radios and checkboxes as in `settings/profile-form.tsx` |
| Type and colour | Existing tokens of `app/globals.css` only, in light and dark. The serif is for page titles and quoted source text; Autonoetic's own sentences stay in the sans |

### 18c. New components

Drawn in the redesign's style, from its tokens. Everything else is reused.

| New component | Drawn like | Used in |
|---|---|---|
| `DueChip` (shared) | The due chip of `commitments/commitments-view.tsx` (`dueTone`), moved out so goals can use it | §19 |
| `TimeRail` `badge` slot (a new variant) | `memory-ui/time-rail.tsx`, which today only takes memory states | §19, §21 |
| `CheckpointCard` | `Card`, native radios, `Button` | §21, §23 |
| `DocumentSection` (shared) | The `Section` inside `briefs/brief-view.tsx`, moved out | §20, §25 |
| `SessionRow` | A row of the brief with a *Why* line, chips and buttons | §20 |
| `GoalConflictCard` | The frame of `ConflictCard` in `conflicts/conflicts-view.tsx` | §20 |
| `SuggestionWhyPanel` | The side sheet of `chat/explanation-panel.tsx` | §23 |
| Onboarding interview page | `Card` with a step count, like identity review's "2 of 5" | §24 |

## 19. Goals and milestones (`/goals`)

### 19a. Goals list

```
┌ Goals                                    [Plan my week] [New goal]  ┐
│ Things you are working towards. A goal starts only after you        │
│ confirm it and how you'll know it's done.                           │
│ Active (3)   Waiting for you (1)   Paused and closed (3)            │
│                                                                     │
│ ┌ Finish thesis chapter 3   ⟦Active⟧                 ⟦due 15 Mar⟧┐  │
│ │ 2 of 4 milestones · 9 h needed · 14 h free · 5 h spare         │  │
│ ├ HCI prototype   ⟦Active⟧                           ⟦due 28 Mar⟧┤  │
│ │ 1 of 3 milestones · 7 h needed · 5 h free before 9 Mar         │  │
│ │ ⟦2 h short⟧                                                    │  │
│ ├ Prepare for the CS-401 final   ⟦Active⟧            ⟦due 30 Mar⟧┤  │
│ │ ⟦1 milestone overdue⟧ [Check in]                               │  │
│ └────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
Waiting for you:
┌ Present the poster   ⟦Draft⟧                             due 28 Mar  ┐
│ Suggested from ⟦Document⟧ "Poster guidelines.pdf" ⟦1⟧                │
│ [Review and confirm] [Not a goal of mine]                            │
└──────────────────────────────────────────────────────────────────────┘
Empty: "No goals yet. Add one, or answer a few questions and review the drafts."
       [New goal] [Answer a few questions]
New goal (dialog):
┌ New goal ───────────────────────────────────────────────── ┐
│ Goal       [Finish thesis chapter 3              ]         │
│ Due date   [15 Mar 2027]  [ ] No due date                  │
│ Done when  [Chapter 3 is submitted to my supervisor]       │
│                                   [Cancel] [Save as draft] │
└────────────────────────────────────────────────────────────┘
Confirm (alert dialog): "Start this goal? Done when: Chapter 3 is submitted to my
   supervisor."  [Not yet] [Confirm goal and completion condition]
```

| Element | Requirement | Built from |
|---|---|---|
| This screen, title and actions | REQ-4.13-01 | `PageHeader` |
| Active, waiting and closed views | REQ-4.13-01 | `ui/tabs.tsx` (`underline`) |
| Goal rows | REQ-4.13-01 | `Card` with divided rows, as Suggestions history |
| Create and edit a goal | REQ-4.13-01 | `Dialog`, `Input`, `Textarea` |
| Status badge: draft, active, paused, completed, changed, abandoned | REQ-4.13-01 | `ui/badge.tsx` tones `warning`, `primary`, `neutral`, `good`, `earlier`, `excluded`, as commitments use them |
| Due date and overdue chips | REQ-4.13-13 | **New component** `DueChip`: `--state-possible` within two days, `--state-conflict` when past |
| Draft until the goal and its completion condition are confirmed | REQ-4.13-02; BR-02 | `AlertDialog` |
| Suggested from a source, with citation | REQ-4.13-02; BR-02; SRS 4.13.2 sequence 1 | `SourceBadge`, `CitationChip` |
| "Not a goal of mine" | **Proposed, not in SRS** | `Button` `ghost` |
| Time needed, free time, spare or short hours | REQ-4.13-07 | `Badge` `bad` for "short" |
| Overdue item with [Check in] | REQ-4.13-13 | `DueChip`, `Button` |
| [Plan my week] | REQ-4.13-05 | `Button` `primary` |
| [Answer a few questions] (§24) | REQ-4.13-04 | `EmptyState` action |

- There is **no delete button for a goal**: the SRS gives create, view and edit, and closing a goal is a status (abandoned). See §27.

### 19b. Goal detail (`/goals/{goalId}`)

Laid out like fact detail: the time rail on the left, a narrow column of cards on the right.

```
┌ ◂ Goals ──────────────────────────────────────────────────────────────── ┐
│ Finish thesis chapter 3   ⟦Active⟧                [Edit] [Status ▾]      │
│ Done when: Chapter 3 is submitted to my supervisor · ⟦due 15 Mar⟧        │
│ ┌ Milestones ────────── [Suggest milestones] ─┐  ┌ Time ───────────────┐ │
│ │ ○ Outline agreed  ⟦Done⟧   27 Feb · you     │  │ Needed        9 h   │ │
│ │ │                                           │  │ Free         14 h   │ │
│ │ ● Revise section 3.2   ⟦due 4 Mar⟧ · 3 h    │  │ Spare         5 h   │ │
│ │ │ Done when: supervisor comments answered   │  └─────────────────────┘ │
│ │ │ Checkpoint 1 Mar · Partly · 90 min ⟦1⟧    │  ┌ This goal ──────────┐ │
│ │ ○ Literature table     ⟦due 8 Mar⟧ · 2 h    │  │ [Plan my week]      │ │
│ │ │ after "Revise section 3.2"                │  │ [Pause]             │ │
│ │ ◌ Results section  ⟦Proposed⟧ 12 Mar · 4 h  │  └─────────────────────┘ │
│ │   Done when: all three results written ⟦2⟧  │                          │
│ │   [Confirm] [Edit] [Remove]                 │                          │
│ │ ⚠ Left out: "Appendix": its date is after   │                          │
│ │   the goal's due date.                      │                          │
│ └─────────────────────────────────────────────┘                          │
│ ┌ History ────────────────────────────────────┐                          │
│ │ ○ 27 Feb 18:02  Milestone 1 done · by you   │                          │
│ │ ○ 20 Feb 09:10  Due date ⟦12 Mar → 15 Mar⟧  │                          │
│ │ ○ 10 Feb 21:40  Goal confirmed · by you     │                          │
│ └─────────────────────────────────────────────┘                          │
└──────────────────────────────────────────────────────────────────────────┘
[Status ▾]: Pause · Resume · Mark completed · Mark changed · Abandon
Confirm (abandon): "Abandon this goal? It stops being planned and you get no more
                    deadline reminders for it. Its history is kept."
```

| Element | Requirement | Built from |
|---|---|---|
| Two columns, back link | REQ-4.13-01 | The layout of `memory/fact-detail.tsx`; `PageHeader` eyebrow |
| Goal, due date, completion condition, [Edit] | REQ-4.13-01, -02 | `PageHeader`, `DueChip`, `Dialog` |
| Status menu; only the user (or verified provider state) changes it | REQ-4.13-01, -02; BR-02 | `ui/dropdown-menu.tsx`, `AlertDialog` |
| Needed, free and spare hours | REQ-4.13-07 | `ui/stat-tile.tsx` (`good` when spare, `bad` when short) |
| Milestones in order: title, due date, estimate, completion condition, dependencies | REQ-4.13-03 | `TimeRail` with the **new** `badge` slot |
| Proposed rows stay proposed until confirmed | REQ-4.13-03 | Dashed node; `StateBadge` `possible` with "Proposed" |
| [Suggest milestones] | REQ-4.13-03 | `Button`; `PipelineSteps` while it runs |
| "Left out: …" with a reason per rejected milestone | REQ-4.13-03. The wording is **proposed, not in SRS** (M3-05 returns the reason) | `Alert` `warning` |
| Confirm, edit, remove a proposed milestone | REQ-4.13-02, -03 | `Button` |
| "Done" says who marked it; "Completed in Google Tasks" when verified | REQ-4.13-02, -12 | `Badge` `good`; `SourceBadge` (**new** Tasks kind) |
| Checkpoints under their milestone | REQ-4.13-12 | The rail item's children |
| History, newest first; a changed date shows old and new | REQ-4.13-01 | `TimeRail`; `memory-ui/change-diff.tsx` |
| Abandon text; no reminders for a changed or abandoned goal | REQ-4.15-11 | `AlertDialog` `destructive` |

- **API:** `GET/POST /goals`, `GET/PUT /goals/{id}`, `GET/POST /goals/{id}/milestones`, `PUT /milestones/{id}` (SDS 8.3 lists `/goals` and `/milestones`; the exact paths come with M3-05).

## 20. Plan proposal (`/plans`): refines SDS Figure 24

A plan is **a document, like the brief**: the same 760 px column, one card of sections, and a "Not used" block under it. It keeps Figure 24's sessions to accept, runner-up, "Not schedulable" box and calendar note, and adds: why the plan was made, each session's reasons and evidence, "defer other" (REQ-4.13-10), cross-goal conflicts (REQ-4.13-15), several goals in one week, and the after-decision, outdated and empty states. The milestone count and progress bar of Figure 24 move to the goal screens (§19).

```
┌ Plan · 1–7 March   ⟦Proposed⟧                            [Plan my week] ── ┐
│ Made Sunday 18:00 · weekly plan. Nothing is scheduled until you accept it. │
│ ┌──────────────────────────────────────────────────────────────────────┐   │
│ │ ◎ Time before your deadlines                                         │   │
│ │   Thesis chapter 3   9 h needed · 14 h free before 15 Mar  5 h spare │   │
│ │   HCI prototype      7 h needed ·  5 h free before 9 Mar  ⟦2 h short⟧│   │
│ │ ──────────────────────────────────────────────────────────────────── │   │
│ │ ◎ Proposed sessions                                                  │   │
│ │   MONDAY 1 MARCH                                                     │   │
│ │   20:00–21:30  Revise section 3.2 · Thesis chapter 3                 │   │
│ │   ⏱ Why: thesis is due first; you are free; you usually work then    │   │
│ │     ⟦1⟧ ⟦2⟧                              [Accept] [Edit] [Reject]    │   │
│ │   TUESDAY 2 MARCH                                                    │   │
│ │   20:00–21:30  Literature table · Thesis chapter 3                   │   │
│ │   ⏱ Why: needed before "Results section" ⟦3⟧                         │   │
│ │                                          [Accept] [Edit] [Reject]    │   │
│ │   WEDNESDAY 3 · THURSDAY 4 …             [Accept all 4] [Reject all] │   │
│ │ ──────────────────────────────────────────────────────────────────── │   │
│ │ ⚠ Can't fit                                                          │   │
│ │   "User test" (HCI prototype) needs 2 h more than you have free      │   │
│ │   before its date, 9 March. ⟦4⟧                                      │   │
│ │   [Move the due date] [Reduce the scope] [Put another goal later]    │   │
│ │ ──────────────────────────────────────────────────────────────────── │   │
│ │ ◎ Goals competing for time                                           │   │
│ │ ┌ Thesis chapter 3 and HCI prototype                               ┐ │   │
│ │ │ Together they need 16 h before 15 March; you have 14 h free. ⟦5⟧ │ │   │
│ │ │ Suggested: finish the thesis first, it is due sooner.            │ │   │
│ │ │ [Move a due date] [Reduce the scope] [Keep both as they are]     │ │   │
│ │ └──────────────────────────────────────────────────────────────────┘ │   │
│ │ ──────────────────────────────────────────────────────────────────── │   │
│ │ ◎ Other plan: afternoon sessions only                                │   │
│ │   ▸ Why not this one?  It uses your usual work time less and         │   │
│ │     leaves 1 h less spare.                          [Use this plan]  │   │
│ └──────────────────────────────────────────────────────────────────────┘   │
│ ┌ ⟦Not used⟧ in this plan ─────────────────────────────────────────────┐   │
│ │ Family calendar: not selected. Manage connections · sources          │   │
│ └──────────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────────┘
Accepted session: ⟦Accepted⟧   [Add to calendar…]   [Undo accept]
[Add to calendar…]: "Draft event: Revise section 3.2, Mon 1 Mar 20:00–21:30.
   Nothing is written to your Google Calendar yet."
[Edit] (dialog): Day [Mon 1 Mar] Start [20:00] End [21:30]
        ⚠ "This overlaps a calendar event." / "This is in your quiet hours."
        [Cancel] [Save and accept]
States: no plan   "No plan yet. [Plan my week]"
        working    Reading your goals → Checking free time → Placing sessions
        outdated   amber banner "Your thesis due date changed: 18 Mar → 15 Mar. This plan
                   is out of date." [Plan my week]
        no goals   "Add and confirm a goal first." [Go to Goals]
        no calendar "No calendar is connected, so free time only leaves out your quiet hours."
```

| Element | Requirement | Built from |
|---|---|---|
| Plans screen; [Plan my week] | REQ-4.13-05 | `PageHeader`; the column of `briefs/brief-view.tsx`; `Button` |
| "Made Sunday 18:00 · weekly plan" (or a deadline change, new free time, a stalled goal…) | REQ-4.13-05 | The brief's "Prepared …" line |
| Plan status: proposed, decided, out of date | REQ-4.13-17 | `Badge` (`primary`, `good`, `warning`), as the brief's status pill |
| One card of sections | REQ-4.13-17 | `Card`; **new component** `DocumentSection` |
| Time needed, free time, spare or short hours per goal | REQ-4.13-07 | `ui/table.tsx`; `Badge` `bad` |
| Only current goals and deadlines; outdated banner with old and new date | REQ-4.13-06, -12 | `Alert` `warning`, `ChangeDiff` |
| Sessions grouped by day | REQ-4.13-08 | The day headings of `insights/insights-view.tsx` (`dayLabel`) |
| Session time, milestone, goal | REQ-4.13-08 | **New component** `SessionRow` |
| "Why" in plain words from reason codes, with evidence | REQ-4.13-09 | Why line, `CitationChip`, `EvidenceDrawer` |
| Usual work time comes from an active observation, linked to §22 | REQ-4.13-08; REQ-4.14-05 | `CitationChip` |
| Accept, edit, reject each session; nothing is scheduled before | REQ-4.13-11, -17; BR-02 | `Button` `primary`, `outline`, `ghost`; `Badge` `good` or `excluded` once decided |
| Edit warnings for busy and quiet time | REQ-4.13-08 (the planner never does it). Warning on the user's own edit is **proposed, not in SRS** | `Dialog`, `Alert` |
| [Accept all] / [Reject all], [Undo accept] | **Proposed, not in SRS** | `Button` |
| [Add to calendar…], a separate step that writes nothing in MVP 3 | REQ-4.13-11, -16; WORK_PLAN §6 D-03 (the draft text is **proposed**) | `AlertDialog` |
| "Can't fit" with the shortfall and extend, reduce scope, defer other | REQ-4.13-10 | `Alert` `warning`, `Button` |
| Each option opens the goal, so the user makes the change | BR-02. The flow is **proposed, not in SRS** | Link to §19b |
| Goals competing for time, with a suggested resolution | REQ-4.13-15 | **New component** `GoalConflictCard` |
| The other plan (runner-up) | REQ-4.13-08 | `DocumentSection` |
| "Why not this one?" from recorded differences only, no model text | REQ-4.13-08; REQ-4.10-05† | The "▸ Why not …?" disclosure of `chat/explanation-panel.tsx` |
| [Use this plan] (switch to the runner-up) | **Proposed, not in SRS** | `Button` `outline` |
| Planning steps while it runs | REQ-4.13-05 | `memory-ui/pipeline-steps.tsx` with its own `steps`, as document processing uses it |
| The plan never completes or creates anything in Google | REQ-4.13-16 | No control for either |
| "Not used in this plan" | **Proposed, not in SRS** | The brief's "Not used in this brief" block (`--state-excluded`) |
| "No calendar is connected…" | **Proposed, not in SRS** | The same block |

- **API:** `GET /plans`, `POST /plans` ("Plan my week"; **proposed**), `POST /plans/{id}/sessions/{sid}/accept|reject` (SDS 8.3). Edit uses `PUT /plans/{id}/sessions/{sid}` (**proposed**).
- An assumption line such as "The estimate for Results section is your own" comes from the main plan's `PlanProposal v1` (`assumptions`). It is **proposed, not in SRS**, and isn't drawn.

## 21. Checkpoints and check-ins

A checkpoint is a short question. It sits on the time rail under its milestone (§19b), and also appears on Home and in the insight feed (§23). Home and feed placement is **proposed, not in SRS**.

### 21a. After a session, or when a milestone falls due

```
┌ How did it go? ──────────────────────────────────── ┐
│ Revise section 3.2 · Mon 1 Mar 20:00–21:30          │
│ ⏱ Why now: the session ended at 21:30. ⟦1⟧          │
│ ( ) Done   ( ) Partly   ( ) Not done   ( ) Skip     │
│ How long did it take? (optional) [     ] minutes    │
│                                              [Save] │
└─────────────────────────────────────────────────────┘
┌ Milestone due today ─────────────────────────────── ┐
│ Literature table · Thesis chapter 3                 │
│ ⏱ Why now: it is due today, 8 March. ⟦3⟧            │
│ Done when: the table covers all 12 papers           │
│ ( ) Done   ( ) Partly   ( ) Not done   ( ) Skip     │
│                                              [Save] │
└─────────────────────────────────────────────────────┘
Linked Google Task: ⟦Tasks⟧ "Completed in Google Tasks on 8 Mar (checked with Google)"
   — no question.
Saved: "Saved. Your plan is being updated." Done on a session does not close the
   milestone: "Is the milestone finished too?" [Yes, finished] [Not yet]
```

### 21b. Overdue item and drift check-in

```
┌ ⟦Overdue⟧ Literature table ───────────────── ┐
│ It was due 8 March and isn't marked done.    │
│ ⏱ Why now: its date has passed. ⟦3⟧          │
│ [Mark done] [Set a new date] [Leave it open] │
└──────────────────────────────────────────────┘
┌ Check in: HCI prototype ────────────────────────── ┐
│ No linked activity for 10 days, and 2 milestones   │
│ are open. Do you still want this goal?             │
│ ⏱ Why now: last activity was 19 Feb. ⟦6⟧           │
│ [Keep going — plan it again] [Change it] [Archive] │
└────────────────────────────────────────────────────┘
```

| Element | Requirement | Built from |
|---|---|---|
| Checkpoint at the end of a session: Done, Partly, Not done, Skip | REQ-4.13-12 | **New component** `CheckpointCard` |
| Checkpoint on a milestone's due date | REQ-4.13-12 | `CheckpointCard`; `TimeRail` item on the goal page |
| Why now on each checkpoint and check-in, with its evidence | REQ-4.10-04†; REQ-4.13-09. Showing it on checkpoints is **proposed, not in SRS** | Why line, `CitationChip`, `EvidenceDrawer` |
| "Completed in Google Tasks" without asking | REQ-4.13-02, -12 | `SourceBadge` (**new** Tasks kind), `Badge` `good` |
| Saving refreshes the plan | REQ-4.13-12 | `role="status"` line, as feedback uses it |
| "Is the milestone finished too?": only the user closes it | REQ-4.13-02; BR-02 | `Button` |
| "How long did it take?" | REQ-4.14-02 (planned against actual). Asking is **proposed, not in SRS** | `Input` |
| Overdue shown as overdue, never as done; check-in | REQ-4.13-13 | `DueChip` (`--state-conflict`), red-ring node on the rail |
| [Set a new date], [Leave it open] | **Proposed, not in SRS** (labels) | `Button` |
| Drift check-in with its reason: 10 days without activity (P), a missed date, or 3 snoozed or dismissed plan suggestions in 14 days (P) | REQ-4.13-14 | `Card`, Why line |
| Re-commit ("Keep going"), adjust ("Change it"), archive | REQ-4.13-14 | `Button` |
| Neutral wording, no judgement about effort or habits | REQ-4.14-08; SAFE-05; REQ-4.6-06 | — |

- "Archive" has no status of its own in REQ-4.13-01. **Proposed, not in SRS:** it sets the goal to *abandoned*, with a history entry "archived at a check-in". See §27.
- **API:** `GET /checkpoints`, `POST /checkpoints/{id}` (SDS 8.3 lists `/checkpoints`; the paths come with M3-05).

## 22. Observations (`/observations`)

```
┌ Observations ──────────────────────────────────────────────────── ┐
│ Patterns Autonoetic noticed in your connected sources. You can    │
│ correct, stop or delete any of them.                              │
│ ▸ What is never collected or guessed                              │
│ In use (1)   Not used now (3)   Deleted rules (1)                 │
│ ┌ Recent work activity is concentrated on weekdays between      ┐ │
│ │ 20:00 and 23:00.                                    ⟦Active⟧  │ │
│ │ Used for: planning your sessions and timing suggestions       │ │
│ │ 14 activities in 3 of the last 4 weeks ⟦1⟧ ⟦2⟧                │ │
│ │ ⟦Document⟧ ⟦Tasks⟧        ▮▮▯ How sure: medium (61%)          │ │
│ │ ▸ How sure is this?                                           │ │
│ │ [That's not right] [Stop using] [Delete]                      │ │
│ └───────────────────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────────────────┘
How sure is this?  (expanded)
  Confidence 0.61 — used when 0.50 or more
  Enough examples      0.94   14 activities
  Same pattern weekly  0.75   3 of 4 weeks
  How recent           0.87   last seen 3 days ago
  Window: 2 Feb – 1 Mar · document edits and completed tasks only
[That's not right]:
  "What is right?" [I work mornings now                 ]
  "Your answer replaces this pattern. It won't come back on its own for 30 days."
  [Cancel] [Save my preference]
  Then: ⟦Your correction⟧ "You prefer mornings. Told on 3 Mar." [Change] [Remove preference]
[Stop using]: "Stop using this? It stays here but isn't used for planning or timing."
[Delete]:     "Delete this pattern? It is removed and Autonoetic won't work it out again
               unless you allow it under Deleted rules." [Cancel] [Delete]
Deleted rules: "Weekly Saturday sessions" [Allow again]
Empty: "No patterns yet. They need several weeks of activity from your connected sources."
Source deleted: "One source was deleted. This pattern was recalculated: now Not enough yet."
```

State names, all with the one `StateBadge`:

| State (REQ-4.14-05) | Shown as | `StateBadge` state | Used? |
|---|---|---|---|
| candidate | Not enough yet | `possible` | No |
| active | Active | `current` | Yes |
| weakening | Getting weaker | `possible` | No |
| stale (45 days (P)) | Getting old | `earlier` | No |
| expired (90 days (P)) | Expired | `earlier` | No |
| user_corrected (SRS 4.14.2) | Corrected by you | `current` | Your preference is used |
| suppressed | Stopped | `excluded` | No |

| Element | Requirement | Built from |
|---|---|---|
| Observations screen | REQ-4.14-07 | `PageHeader`; `EmptyState` (`memory` illustration) |
| In use, not used now, deleted rules | REQ-4.14-05, -07 | `Tabs` (`underline`) |
| Neutral, time-bounded sentence from a template, in the sans | REQ-4.14-06, -08; SAFE-05 | `Card` |
| "Used for planning and timing" | REQ-4.14-05 (SRS 4.14.1) | Meta text |
| State badge | REQ-4.14-05 | `memory-ui/state-badge.tsx` |
| Support count and distinct weeks | REQ-4.14-03, -07 | Meta text |
| Overall confidence | REQ-4.14-04, -07 | `memory-ui/trust-meter.tsx` with the label "How sure" |
| Its three parts | REQ-4.14-04, -07 | `Table` in a disclosure |
| Plain names of the parts ("Enough examples", …) | **Proposed, not in SRS** | — |
| Window and source types | REQ-4.14-01, -02 | `SourceBadge` (**new** Tasks and GitHub kinds) |
| Citations open the evidence | REQ-4.14-01 (evidence ID per event) | `CitationChip`, `EvidenceDrawer` (**new** activity-event kind) |
| [That's not right]: the preference takes precedence; no passive return for 30 days (P) | REQ-4.14-07 | `Textarea`; `SourceBadge` kind `correction`, as conflicts use it |
| [Stop using] (suppress) | REQ-4.14-07. Staying listed, and turning back on, is **proposed, not in SRS** | `AlertDialog`, `StateBadge` `excluded` |
| [Delete]: a suppression rule the user can lift ([Allow again]) | REQ-4.14-07 | `AlertDialog` `destructive` |
| "What is never collected or guessed": keystrokes, screen, microphone, camera, other apps, private pages; health, mood, religion, politics, sexuality, ethnicity; other people | REQ-4.14-08, -09, -10; SAFE-05 | Disclosure |
| Recalculated after a source is deleted | REQ-4.14-11 | `Alert` |

- Observations are about the user or their own goals and projects only (REQ-4.14-09). There is no free-text summary of the user.
- **API:** `GET /observations`, `POST /observations/{id}/correct|suppress`, `DELETE /observations/{id}` (SDS 8.3 lists `delete`). Listing and lifting deletion rules is **proposed**.

## 23. Insight feed: bands and "Why now" (`/insights`, extends §7a)

The built feed stays: days, unread dots, "Mark all as read", the snooze menu and the Snoozed list (§7a). MVP 3 adds to each item the delivery band, its citations, "Why now", "Why you see this" and the suggestion card's controls, and puts check-ins in the same days.

```
┌ Insights ──────────────────────────────────────────────────────────── ┐
│ Every suggestion you were shown, newest first.                        │
│ Feed  ⟦2 unread⟧                                 [Mark all as read]   │
│ TODAY                                                                 │
│ ┌ • ⟦High priority⟧ Thesis chapter 3: 5 h spare left          ⟦New⟧ ┐ │
│ │   9 h of work and 14 h free before 15 March. ⟦1⟧ ⟦2⟧              │ │
│ │   ⏱ Why now: your supervisor moved the date 3 days earlier.       │ │
│ │   Deadline · 1 Mar 18:02                                          │ │
│ │   [Plan it] [Not now] [Snooze…] [Don't suggest this]              │ │
│ │   ▸ Why you see this          Was this convincing? [Yes] [No]     │ │
│ ├ • ⟦Insight⟧ Is the vendor quote still coming on Thursday?  ⟦New⟧  ┤ │
│ │   Only one older note says so. ⟦3⟧                                │ │
│ │   ⏱ Why now: Thursday is two days away.                           │ │
│ │   [Mark as read] [Snooze…]   ▸ Why you see this                   │ │
│ ├ ○ ⟦Notification⟧ How did "Revise section 3.2" go?        ⟦Read⟧   ┤ │
│ │   ⏱ Why now: the session ended at 21:30. ⟦4⟧                      │ │
│ │   ( ) Done  ( ) Partly  ( ) Not done  ( ) Skip           [Save]   │ │
│ └───────────────────────────────────────────────────────────────────┘ │
│ YESTERDAY                                                             │
│ ┌ ○ ⟦Insight⟧ ⟦Held: quiet hours⟧ Meeting prep for Thursday ⟦Read⟧ ─┐ │
│ │   Would have arrived at 23:10; shown in your feed instead. ⟦5⟧    │ │
│ └───────────────────────────────────────────────────────────────────┘ │
│ Older than 14 days are archived. ▸ Show archived                      │
│ Snoozed                                                               │
│   Insights about "FYP proposal" until 14 Mar           [End snooze]   │
└───────────────────────────────────────────────────────────────────────┘
Why you see this (side sheet):
  Deadline at risk · valid until 15 Mar
  Sources: ⟦Calendar⟧ ⟦1⟧ · ⟦Email⟧ from your supervisor ⟦2⟧ (stated) ·
           your usual work time (observed)
  Ranked as High priority because:
    Evidence      strong (authoritative date change)
    Relevance     your active goal
    Urgency       due in 12 days with little spare time
  Timing: sent now because you're not busy and it isn't quiet hours.
  ▸ Why not something else?  "Ask for a check-in" ranked lower: less urgent, no
    clear next step.
```

Bands (REQ-4.15-08, (P)):

| Score P | Badge | `Badge` tone | What it means |
|---|---|---|---|
| below 0.50 | none | — | Nothing is shown; state is updated silently |
| 0.50–0.64 | Insight | `neutral` | An in-app insight; counts toward the daily insight limit |
| 0.65–0.79 | Notification | `primary` | A normal notification; counts toward the daily interruption limit |
| 0.80 or more | High priority | `warning` | A high-priority notification; same limit |
| critical | Critical | `bad` | Needs urgency ≥ 0.85, impact ≥ 0.75, every gate and your opt-in (§26); only then may it arrive in quiet hours |

MVP 3 has no push channel (REQ-4.16-10† is MVP 4), so all of these arrive in the feed (see §27).

| Element | Requirement | Built from |
|---|---|---|
| Feed by day, unread dots, unread count, mark read; items held in quiet hours land here | REQ-4.16-01†, -11†; REQ-4.16-03 | `insights/insights-view.tsx` (`InsightsView`, `InsightItem`), unread row on `--primary-soft` |
| Band badge | REQ-4.15-08 (the badge words are **proposed, not in SRS**) | `Badge` |
| Words instead of score numbers | **Proposed, not in SRS** (the Why panel uses the stored components) | — |
| Citations on every item | REQ-4.10-04†; REQ-4.15-01 | `CitationChip`, `EvidenceDrawer` (new on feed items) |
| "Why now" | REQ-4.10-04†; REQ-4.15-09 | Why line |
| "Why you see this": need type, reasons, evidence, validity, stored components with information-type labels, timing | REQ-4.10-04†; REQ-4.15-01, -05, -09 | **New component** `SuggestionWhyPanel`; `SourceBadge` |
| "Why not something else?" from the recorded runner-up | REQ-4.15-05; REQ-4.10-05† | The disclosure of `chat/explanation-panel.tsx` |
| Action button ([Plan it], [Open brief], draft event or task) | REQ-4.15-05. Drafts only until MVP 4 (D-03) | The action button of `SuggestionView` |
| Question-phrased insight when evidence is weak | REQ-4.15-10†, -03 | `InsightItem` |
| [Not now], [Don't suggest this] (with the §7 reasons), convincing with Undo | REQ-4.15-15†; REQ-4.17-03 | `suggestions/suggestion-card.tsx`, `feedback/undo-rating.tsx` |
| Convincing **Partly** as a third answer | REQ-4.17-02† (the built card has Yes and No only) | `Button` |
| [Snooze…] and the Snoozed list | REQ-4.16-05† | `SnoozeMenu`, `Snoozes` |
| Checkpoints and check-ins in the feed | REQ-4.13-12, -14; placement **proposed, not in SRS** | `CheckpointCard` |
| Changed, abandoned or past-deadline goals appear only as check-ins | REQ-4.15-11 | — |
| "Held: quiet hours" | REQ-4.16-03 (the badge is **proposed, not in SRS**) | `Badge` `excluded` |
| Archive after 14 days | REQ-4.16-07; [Show archived] is **proposed, not in SRS** | `Button` `link` |
| Cancelled items never appear; a withdrawn item keeps no text | REQ-4.16-06; REQ-4.15-16† | The built "Withdrawn" item |

- The Suggestions page keeps its one hero card. It gains the same band badge and "Why you see this".
- A scheduled item that fails its re-check is not shown (REQ-4.15-07†, REQ-4.16-06).
- Delivery receipts (queued … unknown, REQ-4.16-07) are kept by the service and not shown here.
- **API:** `GET /notifications`, `POST /notifications/{id}/read`, `/snoozes`, the SSE badge (SDS 5.1.14); `POST /feedback`; `GET /why-not/{kind}/{id}`.

## 24. Onboarding interview (`/onboarding`, route proposed)

Offered once after the first sign-in and from the empty Goals screen. On Home it is one more step of the "Get started" checklist. Every question can be skipped, and so can the whole interview.

```
┌ A few questions about your goals ─────────────── Question 1 of 7  ┐
│ What are you working towards in the next few months?              │
│ [Finish thesis chapter 3                              ]           │
│ [Skip all]                                  [Skip] [Next]         │
└───────────────────────────────────────────────────────────────────┘
Questions (wording proposed, not in SRS):
  1 What are you working towards?                       text     → draft goal
  2 When is it due?                                     date or "no date"
  3 How will you know it's done?                        text     → completion condition
  4 Anything else you're working towards?               text     → second draft goal
  5 When do you prefer to work?        [ ] mornings [ ] afternoons [ ] evenings → preference
  6 When should Autonoetic stay quiet?                  from–until → quiet hours
  7 How often may it interrupt you?    ( ) Off ( ) Minimal (•) Balanced ( ) High → mode
Review:
┌ Here is what you told us ──────────────────────────────────────── ┐
│ ⟦Draft⟧ Finish thesis chapter 3 · due 15 Mar                      │
│   Done when: submitted to my supervisor        [Edit] [Remove]    │
│ Work time: evenings · Quiet hours: 23:00–07:00 · Balanced  [Edit] │
│ Goals stay drafts until you confirm each one.                     │
│                              [Save] [Save and review goals]       │
└───────────────────────────────────────────────────────────────────┘
Skipped all: "No problem. You can do this later from Goals."
```

| Element | Requirement | Built from |
|---|---|---|
| Typed questions, 5 to 10, skippable | REQ-4.13-04 | **New component**: interview page with a step count; `Input`, native radios and checkboxes |
| Answers seed goals and preferences | REQ-4.13-04 | — |
| Goals stay drafts until confirmed | REQ-4.13-02; BR-02 | `Badge` `warning` "Draft" |
| Quiet hours and mode questions | REQ-4.16-02, -03 | The fields of `settings/profile-form.tsx` |
| A "Get started" step on Home, and the offer after first sign-in | **Proposed, not in SRS** | The `Onboarding` checklist in `overview.tsx` |
| The seven questions, their order and the review page | **Proposed, not in SRS** | `Card` |
| Using the stated work time in planning | **Proposed, not in SRS** (the planner prefers active observations, REQ-4.13-08) | — |

- **API:** `GET/POST /onboarding` (SDS 8.3).

## 25. Daily briefing (route `/briefs/today`, proposed)

A **demonstration** workflow (SRS 4.19.1, BR-11†), drawn as a document like the brief. It is made at the set time (§26, default 08:00) or on demand. A card on Home ("Today") links to it.

```
┌ ◂ Home ─────────────────────────────────────────────────────────────── ┐
│ Today · Tuesday 2 March   ⟦Demonstration⟧                    [Refresh] │
│ Prepared 08:00. Every item links to the source it came from.           │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │ ◎ Focus                                                            │ │
│ │   The literature table: it blocks the results section. ⟦1⟧         │ │
│ │ ◎ Top 3 priorities                                                 │ │
│ │   1 Literature table ⟦due 8 Mar⟧ ⟦2⟧                               │ │
│ │   2 Reply to the supervisor's comments ⟦3⟧                         │ │
│ │   3 HCI paper sketches ⟦due 12 Mar⟧ ⟦4⟧                            │ │
│ │ ◎ Schedule      10:00 FYP stand-up ⟦5⟧, 20:00 Literature table ⟦6⟧ │ │
│ │ ◎ Deadlines     HCI report, Fri 5 Mar ⟦4⟧                          │ │
│ │ ◎ Commitments   You: send the outline to Ali, due today ⟦7⟧        │ │
│ │                 ⟦Awaiting others⟧ Sara's vendor quote ⟦8⟧          │ │
│ │ ◎ Conflicts     ⟦Sources disagree⟧ poster date: 9 or 11 Mar ⟦9⟧    │ │
│ │                 ▸ Resolve                                          │ │
│ └────────────────────────────────────────────────────────────────────┘ │
│ Was this useful? [Yes] [No]                                            │
└────────────────────────────────────────────────────────────────────────┘
Home card:   ┌ Today's briefing ─────────────── Open ┐
             │ Focus: the literature table. ⟦1⟧      │
             └───────────────────────────────────────┘
No calendar: "No calendar is connected, so this briefing lists your goals only."
             ▸ Connect Google Calendar
Nothing:     "Nothing is planned or due today."
Mode Off:    no briefing is made; on this page: "Briefings are off with suggestions.
             Change the mode in Settings."
```

| Element | Requirement | Built from |
|---|---|---|
| Made at the configured time (default 08:00) or on demand ([Refresh]) | REQ-4.19-01 | `PageHeader`; the brief's "Prepared …" line; `PipelineSteps` while it runs |
| Schedule, at most three priorities, deadlines, commitments, conflicts, focus | REQ-4.19-01 | `Card` of `DocumentSection`s (**new component**) |
| A citation on every item | REQ-4.19-01 | `CitationChip`, `EvidenceDrawer` |
| Goals only, with a disclosure, without a calendar | REQ-4.19-01 | The brief's "Not used" block |
| Mode Off respected | REQ-4.19-01 | `EmptyState` |
| "Awaiting others"; no contact with anyone; no reminder for an unconfirmed owner | REQ-4.19-05; SAFE-06† | `Badge`, `StateBadge` `possible` "Owner unclear", as commitments |
| Commitments from tracked state (task done, reply sent, your mark) | REQ-4.19-04 | Commitment rows of the brief |
| Conflicts link to their card | REQ-4.19-01 | `StateBadge` `conflict`; link to `/conflicts` |
| "Demonstration" badge | REQ-4.19-01 (SRS 4.19.1); BR-11† | `Badge` `primary` `pill` |
| Home card | **Proposed, not in SRS** (placement) | The `HomeCard` of `overview.tsx` |
| "Was this useful?" | REQ-4.17-02† on REQ-4.19-01's briefing. Asking it here is **proposed, not in SRS** | The feedback block of the brief |
| "Nothing is planned or due today", Mode Off text | **Proposed, not in SRS** | `EmptyState` |
| Snooze until tomorrow, turn off the briefing | **Proposed, not in SRS** (main plan, *Daily briefing*) — not drawn | — |

- In quiet hours the briefing goes to the feed instead of notifying (REQ-4.16-03).
- **API:** `GET /briefing/today`, `POST /briefing` (**proposed**; SDS 8.3 lists no briefing route).

## 26. Notification and digest settings (`/settings`)

Settings keeps its built layout: the section list on the left and one card per section. The mode, quiet hours and critical opt-in stay in the **Profile** card, under "Suggestions and reminders", with new mode hints and a briefing time. **Email digest** is a new card.

```
┌ Settings ──────────────────────────────────────────────────────────── ┐
│ Profile          ┌ Profile ─────────────────────────────────────────┐ │
│ Email digest     │ … name, time zone, answer format …               │ │
│ Sign-in methods  │ Suggestions and reminders                        │ │
│ Sessions         │ ( ) Off — no suggestions, reminders or briefings │ │
│ Consents         │ ( ) Minimal — in the app only, up to 5 insights  │ │
│ Explanation trust│     a day                                        │ │
│ Appearance       │ (•) Balanced — up to 3 notifications and 10      │ │
│ Data and deletion│     insights a day                               │ │
│                  │ ( ) High — up to 5 notifications and 15          │ │
│                  │     insights a day                               │ │
│                  │ Quiet hours [x] From [23:00] until [07:00]       │ │
│                  │   During these hours, items wait or go to your   │ │
│                  │   feed.                                          │ │
│                  │ [ ] Allow critical alerts during quiet hours     │ │
│                  │ Daily briefing time [08:00]                      │ │
│                  │                                   [Save profile] │ │
│                  └──────────────────────────────────────────────────┘ │
│                  ┌ Email digest ────────────────────────────────────┐ │
│                  │ [ ] Send me an email digest                      │ │
│                  │ Related items are grouped into one email.        │ │
│                  │ Sent only to you, at ayesha@student.example.edu. │ │
│                  │ Autonoetic never emails anyone else.             │ │
│                  │                                           [Save] │ │
│                  └──────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────────────────────┘
Not set up: "Email isn't set up on this server." (the switch is disabled)
Digest email (layout proposed; plain email, not an app component):
  To: ayesha@student.example.edu   Subject: Your Autonoetic digest — 2 Mar
  Thesis chapter 3 (2 items)
    · 5 h spare before 15 March
    · Literature table due 8 March
  Open Autonoetic to see the sources. Change this in Settings.
```

| Element | Requirement | Built from |
|---|---|---|
| Mode: Off, Minimal, Balanced (default), High, with their daily limits (P) | REQ-4.16-02; SAFE-09 | `settings/profile-form.tsx` (new hint texts) |
| Quiet hours in the user's time zone; items converted or rescheduled | REQ-4.16-03 | `ProfileForm` (as built) |
| Critical opt-in, off by default | REQ-4.16-03; REQ-4.15-08 | `ProfileForm` (as built) |
| Daily briefing time, default 08:00 | REQ-4.19-01 | `Input type="time"` in `ProfileForm` |
| Email digest card and its entry in the section list | REQ-4.16-09 | The `Section` card and `SECTIONS` list of `settings/settings-view.tsx`; `Mail` icon |
| Switch off until turned on | REQ-4.16-09 | Native checkbox |
| Grouped related items | REQ-4.16-09 | — |
| Only the account holder's own address, read-only | REQ-4.16-09; SAFE-06† | Text, as the read-only email field |
| "Email isn't set up on this server" (no operator SMTP relay) | REQ-4.16-09 (relay). The message is **proposed, not in SRS** | `Alert` `warning` |
| Email content: no item from an ineligible or deleted source; no quoted source text | REQ-4.16-09; REQ-4.15-12†. Leaving out source text is **proposed, not in SRS** | — |
| Email layout and subject | **Proposed, not in SRS** | — |
| "Off … or briefings" | REQ-4.19-01 (mode Off respected) | Hint text |

- The Profile fields save with `PATCH /profile` (§8); the digest switch and briefing time are new profile fields (**proposed** names, M3-14 and M3-18).

## 27. Open points for review

| # | Point | What the draft does |
|---|---|---|
| 1 | "Archive" (REQ-4.13-14) isn't one of the goal statuses (REQ-4.13-01) | Sets *abandoned*, marked "archived at a check-in" (§21) |
| 2 | "Suppress" and "delete" of an observation aren't told apart (REQ-4.14-07) | Suppress keeps it listed and unused; delete removes it and blocks it (§22) |
| 3 | A user's own session edit into busy or quiet time isn't covered (REQ-4.13-08 binds the planner) | Warns and allows it (§20) |
| 4 | When the digest is sent isn't given (REQ-4.16-09) | Not set here; M3-14 decides, with the team's approval |
| 5 | Goals have no delete (REQ-4.13-01); goals seeded from sources or the interview are user data | No delete button; account and data deletion stay as they are (§19) |
| 6 | Whether the stated work time from onboarding steers the planner | Proposed yes, until an observation is active (§24) |
| 7 | With the feed as the only MVP 3 channel, the SRS doesn't say how a notification looks or behaves differently from an insight (REQ-4.15-08) | Only the badge differs (§23) |
| 8 | Not drawn, because M3-16's list leaves them out: Connections additions for Tasks lists, Contacts and GitHub repositories (REQ-4.6-01, -04, -05), and linking a commitment to a goal (REQ-4.19-04) | M3-02 to M3-04 and M3-18 follow §10 and §13, or ask for a wireframe first |
| 9 | The shared pieces in §18c move code out of built screens (`Section`, `dueTone`, day headings) and add to `TimeRail` and the `EvidenceTarget` kinds | M3-17 does it without changing how those screens look |

## App shell

```
┌ Autonoetic  [Synthetic account] ─────────── 🔔 Ayesha ▾ ┐
│ ▸ Chat  ▸ Documents  ▸ Memory  ▸ Suggestions  ▸ Insights │
│ ▸ People  ▸ Conflicts  ▸ Commitments  ▸ Briefs   (MVP 2)  │
│ ▸ Calendar  ▸ Connections  ▸ Sources  ▸ Settings         │
│ (offline banner here)                                    │
└──────────────────────────────────────────────────────────┘
```

The top bar above is the MVP 1 and 2 layout. The built shell is the sidebar of [redesign-plan.md](redesign-plan.md) §6; MVP 3's entries in it are in §18a.

On narrow screens the navigation collapses into a menu button. The skip link "Skip to content" is the first focusable element.

## Review

| Reviewer | Date | Decision | Notes |
|---|---|---|---|
| rayyanfaisal475207 | 2026-12-03 | **Accepted** (Gate 1, E-03) | Reviewed against the built screens (MVP1 1, 2, 7, 8, 10, 11) |
| ______ (lane I) | | | Chat, abstention and evidence states |
| rayyanfaisal475207 | 2026-12-13 | Drafted (MVP2 0) | §10 reviewed with changes; §11–§16 drafted. Accept after Zarsham's review |
| zarshamwaleed | | | MVP2 0 review of §10–§16 (README §8: "both members have reviewed them") |
| rayyanfaisal475207 | | | M3-16 review of §18–§27 |
| zarshamwaleed | | | M3-16 review of §18–§27 |


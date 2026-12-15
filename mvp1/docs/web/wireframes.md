# Wireframes (MVP 1 and MVP 2)

| Field | Value |
|---|---|
| Epic | MVP1 0 — UX design and web scaffold (mvp1/README.md §7, adjustment A7) |
| Status | **Draft for team review.** Lane E reviews; record the decision at the end of this file |
| Recorded | 2026-11-25 |
| Covers | **MVP 1 (accepted):** onboarding, consent and sources · upload and processing status · Calendar connection · chat with citations and abstention · evidence inspector · memory list and detail · suggestion card · settings and privacy · evaluation view. **MVP 2 (MVP2 0, draft for review, 2026-12-13):** §10 Connections (Drive and Gmail) · §11 People and identity review · §12 Conflicts (ConflictCard) · §13 Commitments · §14 Brief and Prepare me · §15 Why / Why-not panel with graph paths · §16 Google Sign-In · §17 Undo a rating and explanation trust (MVP2 10, as built 2026-12-15) |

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

## App shell

```
┌ Autonoetic  [Synthetic account] ─────────── 🔔 Ayesha ▾ ┐
│ ▸ Chat  ▸ Documents  ▸ Memory  ▸ Suggestions  ▸ Insights │
│ ▸ People  ▸ Conflicts  ▸ Commitments  ▸ Briefs   (MVP 2)  │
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
| rayyanfaisal475207 | 2026-12-13 | Drafted (MVP2 0) | §10 reviewed with changes; §11–§16 drafted. Accept after Zarsham's review |
| zarshamwaleed | | | MVP2 0 review of §10–§16 (README §8: "both members have reviewed them") |

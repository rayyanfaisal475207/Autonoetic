# M3-26 plain-language review (QUAL-09)

Every user-facing string in MVP 1–3 was checked against the eight rules in [`mvp1/docs/operations/release-checklists.md` §1](../../mvp1/docs/operations/release-checklists.md). This is the findings step. No product string has been changed yet. The fixes are made on `mvp3/m3-26-plain-language` after R4 (#151) lands. The pass/fix result for each screen then goes into the readiness record in `mvp1/docs/evidence/`.

The rules, as numbered below:

1. It says what happens, in the user's terms.
2. It names the data it is about.
3. Scope and consent texts say what is not done as well as what is.
4. Error texts say what the user can do next.
5. Deletion texts say what is removed, what stays and whether it can be undone.
6. No internal names.
7. Short, active sentences, mostly under 20 words.
8. It matches the product's behaviour.

## Scope and method

- **What was checked:**
  - web UI text: pages, components, `lib/*` label and message maps, error and empty states, dialogs;
  - API `ProblemError` details (the web shows them through `describeError`);
  - backend texts that reach the user: answers, suggestions and "why now", briefs, the daily briefing, goals and check-ins, plans, the email digest, memory items, identity questions, connector expiry, behaviour corrections;
  - the prompt-produced templates in `config/proactive/suggestions-v1.yaml`, `config/notifications/notifications-v1.yaml`, `config/behaviour/observation-templates-v1.yaml` and `config/briefing/briefing-v1.yaml`.
- **Left out:** model prompt instructions (the model reads them, not the user), regexes, CSS, route names, config-loader errors (only an operator sees those), test fixtures, and webhook, Pub/Sub, CSRF and Idempotency-Key details (only integrations see those).
- **How:** a script extracted every string literal and JSX text, and then each screen was read by hand. Where a string makes a claim about behaviour (rule 8), the claim was checked in the code. Verified claims:
  - Gmail's 30-day grace period;
  - the 50 MB and 100-file upload limits;
  - the Drive 10 MB export limit;
  - the 7-day Testing-mode expiry;
  - "not now" returns after 3 h (`NOT_NOW`);
  - snoozes default to 24 h;
  - the audit record kept after a chat deletion;
  - fact, person and source deletion keeping tombstones and deletion records that hold IDs and hashes only.
- **Counts:** a count is of distinct extracted strings. A template with an inserted value counts once per literal piece, so the numbers are approximate. A string that breaks more than one rule counts once.
- **R4:** the counts were first taken before R4 (#151), at 2,007 checked and 162 failing. They were re-taken on main at cc499a6d, after R4 reworked the account and terms screens. The R4 additions are in the section "Found on R4's code".

## Counts by screen

| Screen or error group | Checked | Failing | Result |
|---|---:|---:|---|
| Overview, shell and navigation | 141 | 4 | fix |
| Sign-in, register and onboarding | 59 | 0 | pass (re-checked on R4) |
| Consent and product terms | 26 | 2 (+1 flagged, not edited) | fix; flag |
| Settings and deletions | 89 | 2 | fix |
| Sources | 20 | 1 | fix |
| Connections (Calendar, Drive, Gmail, Contacts, Tasks, GitHub) | 412 | 31 | fix |
| Documents | 53 | 6 | fix |
| Memory | 111 | 1 | fix |
| People | 73 | 1 | fix |
| Conflicts | 23 | 2 | fix |
| Commitments | 38 | 0 | pass |
| Chat, answers and explanations | 125 | 2 | fix |
| Suggestions, insights, notifications and digest | 231 | 0 | pass |
| Goals | 175 | 1 | fix |
| Plans | 69 | 0 | pass |
| Briefs and daily briefing | 116 | 1 | fix |
| Observations | 79 | 4 | fix |
| Evaluation (internal screen, labelled "Internal") | 31 | 0 | pass: internal by design |
| API error details and web error wording | 150 | 109 | fix (systemic) |
| **Total** | **2,021** | **167** | |

Most failures are in one place. Backend error details are lowercase fragments such as "no such fact" or "version_id is required". They have no next step and sometimes carry a code or field name. The web shows them to the user unchanged (`apps/web/src/lib/api.ts::describeError`, the default branch). The screens' own text is mostly in good shape.

## A. API error details (systemic)

**The cause:** `describeError` maps a handful of codes to its own wording: unauthenticated, consent_required, rate_limited, service_unavailable, anything 5xx, and network errors. For every other 4xx, it shows `problem.detail` as the backend wrote it.

**The proposed fix:**
- Rewrite each user-reachable detail as a full sentence: capital letter, full stop, a next step, and no field names, codes or IDs.
- Keep every error **code** as it is. Clients branch on codes, so only the wording changes.
- Leave integration-only details as they are (listed at the end of this section).
- Update the backend tests that assert detail text.

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `api/errors.py:93` | invalid fields: {fields} (for example "body.title") | 4, 6 | Some of what you entered isn't valid. Check it and try again. *(Keep the field list in the problem's `errors` member for integrations.)* |
| `routes_google_auth.py:519` | invalid fields: password | 4, 6 | Enter your password. |
| `routes_briefs.py:237` | no_allowed_sources: no source may be used for meeting preparation; allow one in Sources | 6 | No source may be used for meeting preparation. Allow one in Sources, then try again. |
| `routes_commitments.py:204` | owner_required: say who owns this commitment | 6 | Say who owns this commitment, then save again. |
| `routes_commitments.py:208` | not one of your people | 1, 4 | That person isn't in your People. Choose someone from the list. |
| `routes_commitments.py:210` | not one of your {exc}s | 1, 4 | That {kind} isn't one of yours. Choose another. |
| `routes_commitments.py:212` | the due date could not be read | 4, 7 | Autonoetic couldn't read that due date. Enter a date, for example 8 Jan 2027. |
| `routes_goals.py:273`, `:275`; `routes_onboarding.py:128`; `routes_plans.py:129` | {exc.code}: {exc.message} | 6 | Show `{exc.message}` alone, written as a sentence. |
| `goals/milestones.py:452` (through the above) | a milestone that is {state} cannot become {state} | 4 | A {state} milestone can't be marked {state}. Reload the goal to see its current state. |
| `routes_connections.py:844` | Google refused: {exc.code} | 4, 6 | Google didn't accept the request. Try connecting again. |
| `routes_github.py:460` | GitHub refused: {exc.code} | 4, 6 | GitHub didn't accept the request. Install the app again. |
| `routes_github.py:462`, `:466` | GitHub refused the code | 4, 6 | GitHub didn't accept the sign-in link. Install the app again. |
| `routes_connections.py:958`, `:968`, `:978` | listing calendars / Gmail labels / task lists failed: {exc.code} | 4, 6 | Autonoetic couldn't get your calendars (labels, task lists) from Google. Try again in a few minutes. |
| `routes_github.py:407` | listing repositories failed: {exc.code} | 4, 6 | Autonoetic couldn't get your repositories from GitHub. Try again in a few minutes. |
| `routes_connections.py:937` | authorization not granted: {error} | 4, 6 | Google didn't grant access. Connect again and allow access when Google asks. |
| `routes_connections.py:939` | missing code or state | 1, 4, 6 | The link back from Google was incomplete. Try connecting again. |
| `routes_github.py:377` | missing installation, code or state | 1, 4, 6 | The link back from GitHub was incomplete. Install the app again. |
| `routes_github.py:375` | the installation was not completed | 4, 7 | The GitHub installation didn't finish. Install the app again. |
| `routes_connections.py:846`; `routes_google_auth.py:221`, `:258`, `:320`; `routes_github.py:402` | Google is unreachable / GitHub is unreachable | 4 | Autonoetic can't reach Google (GitHub) right now. Try again in a few minutes. |
| `routes_google_auth.py:315`, `:318` | Google sign-in failed | 4 | Google sign-in didn't work. Try again. |
| `routes_connections.py:1119` | unknown calendar for this account | 1, 4 | That calendar isn't in this Google account. Reload the page and choose again. |
| `routes_drive.py:379` | unknown Drive file for this account | 1, 4 | That file isn't collected from this Google account. Reload the page and pick it again. |
| `routes_connections.py:1297` | range must be positive and at most 92 days | 1, 4 | Choose a range of 1 to 92 days. |
| `routes_contacts.py:356`; `routes_github.py:670` | unreadable cursor | 1, 4, 6 | This list changed while you were viewing it. Reload the page. |
| `routes_digest.py:72` | email isn't set up here | 1, 4 | Email isn't set up on this server, so the digest can't be turned on. |
| `routes_digest.py:74` | the account's address isn't verified | 4 | Your email address isn't verified. Link a Google account that uses it, in Sign-in methods. |
| `routes_documents.py:140` | authority_tag must be 'authoritative' or 'normal' | 6 | Choose whether the document is authoritative or normal. |
| `routes_drive.py:138` | say which Google account to use (account_id) | 6 | Choose which Google account to use. |
| `routes_github.py:503` | repository_ids is required | 6 | Choose at least one repository. |
| `routes_github.py:515` | a repository the installation can't read | 4, 7 | The app can't read one of these repositories. Add it to the installation on GitHub, then try again. |
| `routes_gmail.py:187` | label {label_id} can't be selected | 4, 6 | One of these labels can't be collected. Reload the page and choose again. |
| `routes_tasks.py:202` | task list {list_id} can't be selected | 4, 6 | One of these task lists can't be collected. Reload the page and choose again. |
| `routes_identity.py:465` | merge_entity_id is required | 6 | Choose the person to merge. |
| `routes_identity.py:511` | only another person can be deleted | 1 | You can't delete yourself from People. |
| `routes_memory.py:289`, `:356` | times need a time zone offset | 1, 4 | Enter the time with its time zone. |
| `routes_memory.py:358` | valid_until must be after valid_from | 6 | The end date must be after the start date. |
| `routes_plans.py:314` | this plan has no runner-up | 1 | There is no other plan to compare with this one. |
| `routes_briefing.py:175` | the daily briefing is not available for this account | 4 | The daily briefing isn't available for this account yet. *(The wording depends on why the `LookupError` happens. Confirm that in the fix.)* |
| `routes_connections.py:168`; `routes_github.py:117`; `routes_google_auth.py:77` | … is not configured here | 1 | Google Calendar (GitHub, Google Sign-In) isn't set up on this server yet. *(The same wording the web already uses.)* |
| `routes_notifications.py:314` | unknown need type | 6 | That kind of item can't be snoozed. |
| 34 "no such …" details: brief ×2, event, project (`routes_briefs.py`); conversation ×2, message, answer (`routes_chat.py`); commitment ×3; conflict ×4; goal and `no such {what}` (`routes_goals.py`); fact ×7, correction, confirmation (`routes_memory.py`); notification, item, snooze; observation; plan; feedback ×3 | no such {thing} | 4 | This {thing} no longer exists. Reload the page. *(Pick the {thing} word per route. `routes_goals.py:267` names milestone, check-in and so on.)* |
| 14 "… is required" details: `routes_chat.py:279`, `:631`; `routes_commitments.py:296`; `routes_conflicts.py:97`, `:99`, `:101`; `routes_goals.py:280`, `:554`, `:588`, `:748`, `:818`; `routes_identity.py:582`; `routes_memory.py:388`; `routes_observations.py:282` | title / content / status / choice / value / version_id / {name} / option / report / decision is required | 4, 6 | Enter a title. / Choose an option. / Choose the value that is right. *(One sentence per field, with no field names.)* |
| `routes_goals.py:484`, `:698`; `routes_profile.py:150` | no fields to update | 1 | Nothing changed, so there is nothing to save. |

**Web wording in `apps/web/src/lib/api.ts`:**

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `lib/api.ts:146` | This service is unavailable right now. | 4 | This service is unavailable right now. Try again in a few minutes. |
| `lib/api.ts:149` | The request couldn't be completed. | 4 | That didn't work. Try again. |

**Pass:**
- the "… changed; reload it" details (they already give the next step);
- "email or password is incorrect";
- "this file is being deleted; upload it again in a moment" and the other "still being deleted" details;
- the feedback undo details;
- "the source is not being collected; reconnect it first";
- "allow … access before …".

These only need sentence case, which is part of the same change.

**Left as they are (integration-only):** the Idempotency-Key details, CSRF, webhooks and Pub/Sub, "send the document as form field 'file' / 'files'", and "conditions are for evaluation only".

## B. Screens

### Overview and shell

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/overview.tsx:64` | API unreachable (error title, with Retry) | 6 | Can't reach Autonoetic |
| `components/overview.tsx:67` | API {status} · version {version} · {environment} | 6 | Autonoetic is running · version {version} |

`components/section-placeholder.tsx` contains "Coming with {epic}", "Designed in the MVP 1 wireframes…" and "The API for this screen is already available / still being built." These break rule 6, but no page renders the component, so they aren't counted. Either remove the component or leave it. The `epic` and `wireframe` fields in `lib/sections.ts` are read only by this component.

### Consent and product terms

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `lib/purposes.ts:8` | Confirmed actions (arrives in MVP 4) | 6 | Confirmed actions (not available yet: Autonoetic takes no actions for you) *(This is a purpose label, not versioned consent text. Confirm that before changing it.)* |
| `lib/terms.ts:11` (after R4: `config/accounts/product-terms.json`), **flag only** | "… deletions are verified across every store." (the second sentence has 24 words) | 6, 7 | **Not edited here.** The product terms are versioned (REQ-4.1-01). If the terms are revised, a later version could read: "You can withdraw these terms, change source permissions, disconnect sources or delete documents at any time. Autonoetic checks that every deletion is complete." *Fixed later in product terms 1.1 (section G).* |

The withdraw texts in `consents-panel.tsx:39` and `:41` and the accept-terms screen pass rules 1, 3, 5 and 7. The consent "(vN)" texts on the Drive, Gmail, Tasks and Calendar cards were read and are unchanged.

### Settings and deletions

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/settings/settings-view.tsx:66` | Delete a file and every version; the verification shows there. | 1, 7 | Delete a file and all its versions on Documents, which shows when the deletion is verified. |
| `components/settings/settings-view.tsx:133` | Delete where the data lives. Each deletion is checked in every store before it is shown as done. | 6, 7 | Delete data on the screen where it lives. Autonoetic checks every place it keeps data before it marks a deletion done. |

### Sources

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/sources/sources-view.tsx:146–148` (the "Delete all data from {name}?" dialog) | Collection stops and nothing from this source is used again, from now on. Every item is then removed from every store and the removal is verified. This can't be undone; you can collect the source again later and start afresh. | 5, 6, 7 | Autonoetic stops collecting and never uses anything from this source again. It removes every item and checks that none is left. You can't undo this, but you can collect the source again later and start afresh. Its audit log keeps only IDs and hashes of what was deleted, no content. |

### Connections

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `lib/calendar.ts:23`, `lib/contacts.ts:65`, `lib/drive.ts:89`, `lib/github.ts:69`, `lib/gmail.ts:82`, `lib/tasks.ts:70` (6) | Sync failed (no detail) | 4 | Sync failed, with the detail "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." *(Before wording it, check that the `error` state is retried.)* |
| `lib/calendar.ts:27`, `lib/contacts.ts:67`, `lib/github.ts:71`, `lib/gmail.ts:84`, `lib/tasks.ts:72`, `lib/purposes.ts:52` (6) | `text: sync.state` (shows the raw state name when the state is unknown) | 6 | Status unknown |
| `components/connections/contacts-card.tsx:156`, `gmail-card.tsx:172`, `tasks-card.tsx:154`, `lib/gmail.ts:51` (4) | Google was reconnected without Contacts (Gmail, Tasks)… | 1, 7 | You reconnected Google without allowing Contacts (Gmail, Tasks)… |
| `lib/contacts.ts:30`, `lib/drive.ts:61`, `lib/github.ts:33`, `lib/gmail.ts:36`, `lib/tasks.ts:30` (5) | Removing every … Autonoetic read, checking each store. | 6 | Removing every … Autonoetic read, and checking that none is left. |
| The "Stop and delete" help: `contacts-card.tsx:44`, `drive-card.tsx:55`, `github-card.tsx:53`, `gmail-card.tsx:52`, `tasks-card.tsx:50`, `calendar/connection-card.tsx:231` (6) | Stop and delete every … Autonoetic read, checked in every store. Your … isn't touched. | 5, 6 | Stop and delete every … Autonoetic read, and check that none is left. Your … isn't touched. Its audit log keeps only IDs and hashes of what was deleted, no content. *(The dialog already says it can't be undone.)* |
| `components/connections/gmail-card.tsx:134–135` | Autonoetic reads only the messages that carry a label you choose, never the rest of your mailbox, and never sends, changes or deletes email. (24 words) | 7 | Autonoetic reads only messages with a label you choose, never the rest of your mailbox. It never sends, changes or deletes email. |
| `components/connections/gmail-card.tsx:238–239` | Messages without a chosen label stop being used as soon as you save, and are deleted after 30 days unless you choose their label again. (25 words) | 7 | Autonoetic stops using messages without a chosen label as soon as you save. It deletes them after 30 days unless you choose their label again. |
| `components/calendar/connection-card.tsx:104` | Reconnect by {date}: in Testing mode Google expires access after 7 days. | 6 | Reconnect by {date}. While Autonoetic is in testing, Google ends its access every 7 days. |
| `connectors/expiry.py:96` (notification) | {provider} ends this connection on {date}, while the app is in Testing mode. Reconnect before then and syncing carries on. | 6 | {provider} ends this connection on {date} while Autonoetic is in testing. Reconnect before then to keep syncing. |

### Documents

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/documents/document-row.tsx:197–200` (delete dialog) | Every version is deleted and this can't be undone. It stops being used at once and is removed from every store within a minute; you'll see when that is verified. Uploading the same file later asks you first. | 5, 6, 7, 8 | Autonoetic deletes every version, and you can't undo this. It stops using the file at once, then removes it and shows you when that is verified. Its audit log keeps only IDs and hashes, no content, so uploading the same file later asks you first. *("Within a minute" comes from `wireframes.md:115`. No code enforces it, so it is dropped.)* |
| `components/documents/documents-view.tsx:34` | … deleting removes every version from every store. | 6 | … deleting removes every version, and Autonoetic checks that none is left. |
| `components/documents/deletions-panel.tsx:22` | Removed from every store (a progress step) | 6 | Removed everywhere |
| `lib/documents.ts:17` | No text found: scanned files need OCR (MVP 4) | 6 | No text found. Autonoetic can't read scanned pages. Upload a copy with selectable text. |
| `lib/documents.ts:40` | Some facts may be missing: part of the extraction failed | 6 | Some facts may be missing: Autonoetic couldn't read part of this file |
| `components/documents/upload-panel.tsx:125` | Drop PDF, DOCX or TXT files, or emails saved as EML, here (up to 50 MB each, 100 at a time), or [choose] (a 24-word sentence) | 7 | Drop PDF, DOCX, TXT or EML files here, or [choose files]. Up to 50 MB each, 100 at a time. |


### Memory, People, Chat and Goals: deletion texts (rule 5)

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/memory/fact-detail.tsx:388–389` | Autonoetic forgets every version of "{fact}" now, and won't learn it again from your documents. The documents themselves stay. | 5 (undo not stated) | … The documents themselves stay. You can't undo this. |
| `components/people/person-detail.tsx:303–304` | Autonoetic forgets this person, … and won't learn them again from their email address. The documents that mention them stay. | 5 (undo not stated) | … The documents that mention them stay. You can't undo this. |
| `components/chat/chat-view.tsx:550–551` | Its questions, answers and your feedback on them are deleted, and this can't be undone. Your documents, calendar and memory are not affected. | 5 (the audit record is not mentioned), 7 | Autonoetic deletes its questions, answers and your feedback on them. You can't undo this. Your documents, calendar and memory aren't affected, and its audit log keeps only IDs and hashes of what was deleted. *(`deletion/chat.py` writes an audit entry.)* |
| `components/goals/milestones.tsx:308` | "{title}" is removed from the goal. The goal's history keeps a note of it. | 5 (undo not stated) | … The goal's history keeps a note of it. You can't undo this, but you can add the milestone again. *(Confirm in the fix that a removed milestone can't be restored.)* |

### Conflicts

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `lib/conflicts.ts:26` | Why this one is current: {reason} ({REASON_CODE}: {detail}) | 6 | Why this one is current: {reason}. {detail} |
| `lib/conflicts.ts:28` | Why there is no current value: {reason} ({OPENED_REASON}) | 6 | Why there is no current value: {reason} |

### Briefs

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/briefs/briefs-list.tsx:18` | From your records (no model) | 6 | From your records (written without AI) |

### Observations (correction errors in `behaviour/service.py`)

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `behaviour/service.py:477` | {field}: a whole number from 0 to {max} | 4, 6 | Enter a whole number from 0 to {max}. |
| `behaviour/service.py:485` | part_of_day: morning, afternoon, evening or night | 4, 6 | Choose morning, afternoon, evening or night. |
| `behaviour/service.py:493` | expected sessions_per_week | 4, 6 | Enter how many sessions a week. |
| `behaviour/service.py:495` | {type} cannot be corrected in v1 | 4, 6 | You can't correct this kind of pattern. You can stop using it or delete it. |

### Found on R4's code

| Location | Current | Rules | Proposed |
|---|---|---|---|
| `components/consent/accept-terms.tsx:43` | Delete your data or account | 8 | Delete documents, sources or single items. *(SRS REQ-4.21-07 and the §4.21 priority row put all-data and account deletion in MVP 4. MVP 1–3 delete items, documents, sources and chats only, so the link names those and leads to the deletion guide at `/settings#data`.)* |
| `components/panel-state.tsx:61` (the REQ-4.1-10 screen shown while consent is withdrawn) | … or delete your data or your account. | 8 | … or delete documents, sources or single items. |
| `components/shell/model-banner.tsx:27–28` | The model is having trouble. Answers and briefs may come from a backup model, a fixed template, or say they can't answer for now. | 6 | Autonoetic's AI is having trouble. Answers and briefs may come from a backup AI or a fixed template, or may be unavailable for now. |
| `lib/chat.ts` (`model_unavailable`) | I can't answer right now because the model is unavailable. Try again in a few minutes. | 6 | I can't answer right now because Autonoetic's AI is unavailable. Try again in a few minutes. |
| `api/routes_audit.py` | invalid cursor | 1, 4, 6 | This list changed while you were viewing it. Reload the page. |
| `config/accounts/product-terms.json`, **flag only** | R4 moved the product terms here from `lib/terms.ts`. The "every store" sentence is unchanged. | 6, 7 | Not edited here. The terms-version change was with Rayyan. *Fixed later in product terms 1.1 (section G).* |

## C. Optional polish (not counted as failures)

Rule 7 says "mostly" active. These passives are clear, so they pass. They could be made active in the same change:

- memory-view.tsx:335 and overview.tsx:345: "Facts appear here after your documents are read." Could read "after Autonoetic reads your documents".
- suggestions-v1.yaml: "A draft is made; nothing is added until you confirm it." appears in 8 templates. Could read "Autonoetic makes a draft; nothing is added until you confirm it."
- observation-templates-v1.yaml:35, 40, 45, 50 and 56: "activity … was recorded" and "tasks … were completed". Changing a template's text would need a new template version, so this is left for a later config revision.
- calendar/connection-card.tsx:193: "Syncing stops and Google access is revoked." Could read "Autonoetic stops syncing and gives up its Google access."
- briefs.ts:67–82: "… This brief is outdated." Could read "… Regenerate it to see the latest."; the regenerate button already sits beside it.

## D. Decisions (coordinator, 2027-01-01)

- The findings are accepted. The general fix is at the source: the backend `detail` texts and `describeError`. Error codes and contracts don't change.
- **Deletion texts:** drop "within a minute". Say what is removed and what stays: the audit log keeps IDs and hashes only, with no content.
- **`lib/terms.ts`:** left unchanged. The coordinator is taking the sentence to Rayyan as a terms-version change, because changing it means new consent. *Later the same day Rayyan approved product terms 1.1, which fixes it (section G).*
- **Release names:** "(arrives in MVP 4)", "OCR (MVP 4)", "in v1" and "(no model)" are replaced by what the user can do now, with no release names.
- **`components/section-placeholder.tsx`:** deleted in the same PR, because no page renders it. Its now-unused `epic` and `wireframe` fields in `lib/sections.ts` go with it if nothing else reads them.

## E. Notes for the fix step

- The product terms (`lib/terms.ts`) and the versioned consent texts are flagged only and not edited.
- Each backend detail change means updating the unit and integration tests that assert the detail text, and the web tests that match on it. The connection and document dialog tests match on "can't be undone", which stays.
- Error codes, the contracts and the OpenAPI schema don't change: only `detail` text does. So the contracts version stays where it is.
- After the fixes, each screen and error group above is recorded as pass or fix, with the fixes made, in the readiness record (`mvp1/docs/evidence/`).

## F. Fixes made (`mvp3/m3-26-plain-language`)

All the rows above are fixed except the product-terms sentence, which is flagged only (section D). The optional polish in section C is unchanged. What was done, and where it differs from the proposals:

- **API details:** each user-reachable detail in section A is now a full sentence with a next step.
  - "no such …" reads "This … doesn't exist or was deleted. Reload the page." That covers the routes and also `feedback/handlers.py`, `plans/store.py` and `tasks/store.py`, which the sweep on R4's code turned up.
  - The validation handler names the field in words inside the sentence: "Some of what you entered isn't valid (time zone). Check it and try again." The contracts have no `errors` member to carry the list, and adding one would change them.
  - Error codes don't change.
- **Machine codes inside details:** the goal and plan sub-codes stay, because integrations and tests match on them. Examples: "OPTION_NOT_OFFERED: …", "owner_required: …", "no_allowed_sources: …".
- **`describeError`:** a new `plainDetail` in `apps/web/src/lib/api.ts` drops a leading machine code, capitalises the first letter and ends the detail as a sentence. So a code is never shown, and the remaining lowercase details read as sentences.
- **Deletion texts:** the Sources, Documents, Chat and connection "Stop and delete" texts now say that the audit log keeps only IDs and hashes of what was deleted, with no content. Fact, person, milestone and calendar deletion texts now say that they can't be undone. "Within a minute" is gone. The activity labels "… deleted from every store" (`policy/audit_events.py`, added in R4) now read "Document (Source data) deleted and checked: none of its content is left". Nothing more absolute is claimed, because tombstones stay (content hash, provider item ID, claim key; REQ-4.21-05), and so do audit entries.
- **Release names:** these now say what the user can do now:
  - "OCR (MVP 4)" becomes "… Upload a copy with selectable text.";
  - "(arrives in MVP 4)" becomes "(not available yet: Autonoetic takes no actions for you)";
  - "in v1" becomes "You can't correct this kind of pattern. You can stop using it or delete it.";
  - "(no model)" becomes "(written without AI)".
- **"Testing mode":** now "while Autonoetic is in testing", in the Calendar card, the Gmail card (one more place found on R4's code) and the expiry notification.
- **Sync failures:** "Sync failed" now says "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." This is true because the `error` state is in `connectors/sdk/status.py::_SYNCABLE`, so it is synced again. An unknown state reads "Status unknown".
- **`components/section-placeholder.tsx`:** deleted, with the `epic` and `wireframe` fields in `lib/sections.ts`, which only it read.

### After the fixes

| Screen or error group | Checked | Failing before | Failing after | Result |
|---|---:|---:|---:|---|
| Overview, shell and navigation | 114 | 4 | 0 | pass |
| Sign-in, register and onboarding | 59 | 0 | 0 | pass |
| Consent and product terms | 27 | 2 (+1 flagged) | 0 (+1 flagged) | pass; terms sentence flagged (fixed in 1.1, section G) |
| Settings and deletions | 89 | 2 | 0 | pass |
| Sources | 20 | 1 | 0 | pass |
| Connections | 422 | 31 | 0 | pass |
| Documents | 55 | 6 | 0 | pass |
| Memory | 111 | 1 | 0 | pass |
| People | 73 | 1 | 0 | pass |
| Conflicts | 23 | 2 | 0 | pass |
| Commitments | 38 | 0 | 0 | pass |
| Chat, answers and explanations | 125 | 2 | 0 | pass |
| Suggestions, insights, notifications and digest | 231 | 0 | 0 | pass |
| Goals | 176 | 1 | 0 | pass |
| Plans | 69 | 0 | 0 | pass |
| Briefs and daily briefing | 116 | 1 | 0 | pass |
| Observations | 79 | 4 | 0 | pass |
| Evaluation (internal) | 31 | 0 | 0 | pass: internal by design |
| API error details and web error wording | 152 | 109 | 0 | pass |
| **Total** | **2,010** | **167** | **0 (+1 flagged)** | |

The checked counts were re-taken after the fixes. They moved a little because some strings were split or joined, and the placeholder's strings left with the component.

The sweep after R4 found six more strings, which are fixed and not counted in the before column:
- the Gmail card's "In Testing mode…" (`gmail-card.tsx:146`);
- the four "no such …" texts in `feedback/handlers.py`;
- the two "… deleted from every store" activity labels.

The `plans/store.py` and `tasks/store.py` texts are counted in the API row.

## G. Product terms 1.1 (`mvp3/m3-26-terms-1-1`)

Rayyan approved a terms-version change on 2027-01-01 ([decisions](../decisions/2027-01-01.md)). `config/accounts/product-terms.json` is now version 1.1, and the flagged sentence reads:

> You can withdraw these terms, change source permissions, disconnect sources or delete documents at any time. Autonoetic checks that every deletion is complete. Only IDs and hashes stay, in the audit log and in deletion records that keep deleted items from coming back.

- **Checked against the code (rule 8).** Each deletion is verified store by store before it completes, so "checks that every deletion is complete" holds. The audit log keeps IDs and hashes only. So do the tombstones (REQ-4.21-05), whose `key_hash` stops a deleted item being added again, and the deletion records (`deletion_requests` and `deletion_tasks`). "Only IDs and hashes stay, in the audit log" alone would have left the tombstones out, so the last sentence names both places.
- **Other sentences:** unchanged.
- **Every user re-accepts.** A consent to 1.0 no longer counts (migration `0063_product_terms_version`). The web shows new wording to a user who accepted 1.0. Each string was checked against the eight rules, and all pass:
  - the banner: "The product terms changed." "Your data isn't used, and only account pages work, until you accept the new version." "Read and accept the new terms";
  - Settings → Consents: "The product terms changed", "Read the new version. Accepting it lets Autonoetic keep using your sources for the purposes you allow on each one." and the row label "Older version".
- **Reworded for both states.** A user can be blocked because they withdrew the terms, or because the terms changed, so the shared texts no longer say "withdrawn" (rule 8):
  - the data-panel notice now reads "Not available until you accept the product terms" and "Your data isn't used until you accept the current terms.";
  - the trust panel now reads "Not shown until you accept the product terms."

| Screen or error group | Checked | Failing after 1.1 | Result |
|---|---:|---:|---|
| Consent and product terms | 33 (27 + 6 new) | 0 | pass |
| Every other group | 1,983 | 0 | pass (unchanged) |
| **Total** | **2,016** | **0** | no string flagged |


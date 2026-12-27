# Provider-verification checklist — Google Contacts (`contacts.readonly`, People API, MVP3 M3-03)

Filled in from Google's public documentation on the verification date, alongside the connector code (mvp3/WORK_PLAN.md, M3-03). **The Cloud console rows and the staging proof are not done yet.** They need the team's Google Cloud dev/staging project with the People API enabled and a synthetic test account (mvp2/README.md §2.3), as Z6 did for Gmail and Drive. Never a personal Google account, in any environment (D-08). Re-verify before staging and before the pilot.

Page size, intervals and the field list below go into versioned connector configuration (`GoogleContactsConfig`, `ContactsRuntime`, `PERSON_FIELDS`), not code. They are provisional until the staging proof and frozen at MVP 5.

| Field | Verified value | Source (doc URL or console screen) |
|---|---|---|
| Verification date (UTC) | 2026-12-27 (documentation). Console and staging proof: **open** | — |
| Verified by | M3-03 session (documentation pass). Console check and staging proof: to be assigned (Z6 route) | — |
| Application mode | **Testing** (External user type), the same OAuth client and consent screen as Calendar, Drive, Gmail and Tasks, with registered synthetic test users only (`AUTONOETIC_GOOGLE_OAUTH_MODE=testing`; D-10). | [gmail-checklist.md](gmail-checklist.md) |
| Requested scopes | `https://www.googleapis.com/auth/contacts.readonly` only ("See and download your contacts"), added to the existing Google connection by **incremental authorization** (`POST /connections/google_contacts/start`). The callback refuses a grant without it (granular consent). The connector calls one method, `people.connections.list`, which accepts it. | https://developers.google.com/people/api/rest/v1/people.connections/list; https://developers.google.com/identity/protocols/oauth2/scopes#people |
| Scope classification | To record from the Cloud console's Data access page in the staging proof. | Cloud console → Data access (open) |
| Least-privilege alternative considered | `contacts` (read and write) is not needed before MVP 4. `contacts.other.readonly` ("other contacts", auto-saved from Gmail) and `directory.readonly` (Workspace directory) are other data the product does not use. No narrower scope reads fewer fields: field restriction is **enforced by the connector** (`personFields=names,emailAddresses,organizations`, asserted against the mock's request log in CI) and again by the sink, which keeps only those three. **Decision: `contacts.readonly`.** | as above |
| Consent and verification | As for the other Google scopes on the Testing route: no verification while the app is in Testing with registered synthetic users. | [gmail-checklist.md](gmail-checklist.md) |
| Token lifecycle | Same Google token as Calendar, Drive, Gmail and Tasks (one grant, one token). Testing mode: refresh tokens expire 7 days after consent. **Open:** whether adding `contacts.readonly` by incremental consent restarts the 7-day clock (the Gmail question). | [google-calendar-expiry-check.md](google-calendar-expiry-check.md) |
| Reauthorization behaviour | `invalid_grant` → the contacts source moves to `reauth_required` without data loss; the sync token and the contacts stay. The SDK path is the one the contract suite checks (`test_contract_invalid_grant_requires_reauth_without_data_loss[contacts]`). | `tests/integration/test_connector_contract.py` |
| Synchronization | **Initial:** `GET /v1/people/me/connections` with `personFields=names,emailAddresses,organizations`, `pageSize=1000` (Google's maximum), `requestSyncToken=true`, following `nextPageToken`; the last page's `nextSyncToken` is the cursor. A listing with no `nextSyncToken` is a malformed response. **Incremental:** the same call with `syncToken`; Google states that every other parameter must match the first call, and that a contact deleted since then comes back with `metadata.deleted=true` and no fields. **Expiry:** Google states sync tokens expire after 7 days, and an expired one is refused with 400 `FAILED_PRECONDITION` whose `ErrorInfo.reason` is `EXPIRED_SYNC_TOKEN`; the connector treats exactly that as the cursor-invalid class (SRS Table 15): one full listing replaces the cursor, without duplicates, and a contact missing from it is treated as deleted. **Reconcile:** hourly, the same full listing. **Deletion:** the contact item is `deleted_at_provider`, its alias evidence is retracted and the merges it made are undone by the system. | https://developers.google.com/people/api/rest/v1/people.connections/list; https://developers.google.com/people/v1/contacts#sync_the_users_contacts |
| Minimization window | **Three fields only.** Kept: every name's display name (primary first), every email address (normalized, primary first), and every organization's name; at most 20 of each. Dropped before storage: name parts, email types and labels, organization title, department and dates, and every other person field (phone numbers, addresses, birthdays, biographies, photos, relations, URLs, memberships, user-defined fields). `resourceName` and the etag are kept as the item's identity and version. Nothing is chunked, embedded or sent to extraction: a contact is structured identity evidence only. | `contacts/normalize.py`, schema test in `tests/integration/test_contacts.py` |
| Push or poll | **Poll**: every 15 minutes with the sync token, plus an hourly full reconciliation. The People API has no push notifications. | — |
| Webhook security | Not applicable (no push). | — |
| Limits | To record from the Cloud console's Quotas page for the People API (per-project and per-user read quotas). A 15-minute poll costs one call when fewer than 1,000 contacts changed; the hourly reconciliation costs one call per 1,000 contacts. | Cloud console → Quotas (open) |
| Retry policy | 429, 403 with `RESOURCE_EXHAUSTED` or a rate-limit reason, 5xx and timeouts are retryable (`classify_people`): ≤ 5 attempts, `Retry-After` honoured. 401 → one refresh. 403 otherwise (`PERMISSION_DENIED`, including `ACCESS_TOKEN_SCOPE_INSUFFICIENT`) → permission lost, the source is blocked, no retry. 400 with `EXPIRED_SYNC_TOKEN` → cursor invalid, one full resync. A malformed person (no `resourceName`) is skipped and reported, not retried. | `connectors/google_contacts/connector.py` |
| Data policy | Synthetic accounts only (`AUTONOETIC_ALLOW_REAL_DATA=false`); no dogfooding (D-08). A contact is **authoritative** identity evidence (REQ-4.8-03, policy-v1 `contacts` row): its exact addresses link to one person and may merge two people who each hold one of them, unless the user has answered that pair or one side is the user. A name alone never merges. Role mailboxes in a contact are resolved on their own. The source has per-purpose permissions (chat, suggestions, planning on by default; actions and research export off; REQ-4.2-03, -04). | `identity/contacts.py`, `contact_eligible()` |
| Failure fallback | The mock People v1 (`tools/mock-providers`, `people.py`) serves the smoke and world fixtures with `personFields` filtering, the 1,000-per-page cap, sync tokens, `invalidate_sync_tokens` (400 `EXPIRED_SYNC_TOKEN`), the 7-day expiry and the shared faults. | `tools/mock-providers/README.md` |
| Evidence | Against the mock, 2026-12-27: TC-4.6-02 and the rest of `tests/integration/test_contacts.py` (no other field stored, sync token, an organization-only change, expired-token resync, a deletion undoing its merge, the user's answer outranking a contact, grant required, permissions per purpose and paging, RLS, deletion with no residue, disconnect × 3); the shared contract suite's `contacts` profile; the non-held-out worlds through the mock (`test_google_e2e.py`). Staging proof: **open**. | test files named |

Not stated on Google's pages, **to check in the staging proof**:

- how long a change takes to appear in a sync-token listing (Google mentions a propagation delay of several minutes for sync requests);
- whether a contact that loses its last email or name comes back as changed or as deleted;
- the per-user read quota and the scope's classification;
- whether the incremental consent restarts the 7-day Testing-mode clock.

## Staging proof (listed for the provider proofs, as Z6; not run yet)

1. In the dev/staging Cloud project, enable the **People API**, add `contacts.readonly` to the Testing-mode consent screen, and record its classification from the Data access page and the read quotas from the Quotas page in the table. Confirm the synthetic accounts are listed as test users.
2. In synthetic account A's Google Contacts, create: a contact with two addresses, one of which already appears in a Gmail header of account A's synthetic mail; a contact whose address is a role mailbox (for example a newsletter address); a contact with a name and organization but no address; a contact with a phone number, postal address, birthday and notes as well. Use only synthetic names and `example` domains.
3. On the existing Google connection, choose **Connect Google Contacts** under Connections. Check:
   - the card shows the consent text before Google's consent screen;
   - Google asks only for `contacts.readonly` (Calendar, Drive, Gmail and Tasks stay granted);
   - nothing is read before **Collect contacts**.
4. Choose **Collect contacts**. Check:
   - the first sync completes and the card shows the contacts and people counts;
   - every request's `personFields` is exactly `names,emailAddresses,organizations` (app request log);
   - no phone number, postal address, birthday or note is stored (`GET /api/v1/contacts`; a database search for the values entered);
   - the two-address contact is one person on the People screen, with the decision reason `AUTHORITATIVE_CONTACT`; the role mailbox carries no person name;
   - the source's per-purpose permissions show chat, suggestions and planning allowed.
5. In Google Contacts: change the first contact's organization, add an address to another, and delete the role-mailbox contact. After the next poll (≤ 15 minutes) or **Sync now**, check the organization change leaves identity untouched, the new address links to that person, and the deleted contact's evidence is gone. Record how long each change took to appear.
6. Mark the merged pair "different people" on the People screen, then sync again: the contact must not merge them back.
7. Sync token: leave the account untouched for more than 7 days (or as long as the proof allows), then sync and record Google's answer. If Google refuses the token with `EXPIRED_SYNC_TOKEN`, confirm one full resync and no duplicate contacts.
8. Disconnect Google Contacts three times, once with each choice: Stop Collection (contacts still listed), Stop and Exclude (contacts kept, not used), Stop and Delete (no residue; the contact's merges undone). Google Calendar, Drive, Gmail and Tasks keep working.
9. Record the run in `mvp3/evidence/`: date, account alias (never the address), screenshots of the scope list and the results.

## Decision

- [ ] Scopes approved (least privilege): `contacts.readonly`, Testing route (D-10)
- [ ] Connector configuration updated with the verified values (commit: ______)
- [x] Contract suite green against the mock provider for every fault scenario (2026-12-27)
- [ ] Staging proof recorded with a synthetic test account
- [x] Disconnect × 3 choices and deletion verified against the mock (2026-12-27); on staging: open

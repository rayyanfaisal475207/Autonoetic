# Privacy practices — Autonoetic 1.0.0

Answers for the Chrome Web Store "Privacy practices" tab, and the basis of the public privacy policy. Each statement matches the code and is covered by tests (see `extension/evidence/security-review.md`).

## Single purpose

Autonoetic records the web pages a signed-in user chooses to have remembered, scores how important they are on the device, and sends what the user's privacy settings allow to that user's own Autonoetic account, so their personal assistant can recall it. The user can review and delete it.

## Permission justifications

| Permission | Why it is needed |
|---|---|
| `storage` | Keeps the user's privacy rules, consent and settings, and a short-lived local record of collected pages (deleted after 30 days) until they are sent. |
| `tabs` | Reads the address and title of the active tab when it changes, to decide privacy for that page and record a visit. No content script runs on any page. |
| `idle` | Stops counting reading time when the user is away, so engagement is not inflated. |
| `alarms` | Sends queued items, refreshes settings and removes expired local data on a schedule. Needed because the service worker stops when idle. |
| `identity` | Signs the user in to their Autonoetic account (OAuth with PKCE). |
| `scripting` | Reads the readable text of one page, only when the user allowed full processing for that site and the page is important or saved. Never runs on other pages. |
| `activeTab` | Lets the popup act on the page the user is looking at (for example Save) without broader access. |
| Host permission: the Autonoetic API origin | To send the user's own data to their account. |
| Optional host permissions (`http://*/*`, `https://*/*`) | Requested per site, only when the user chooses "Allow full processing here" or Save. Without it, nothing is read from pages. |

**Remote code:** none. All code is in the package. The content security policy is `script-src 'self'`.

## Data usage disclosures

| Data type (Web Store category) | Collected? | Details |
|---|---|---|
| Web history | Yes, after opt-in | Normalized address, title and visit times of pages the user's rules allow. Private pages are never recorded. Tracking parameters are removed, and token-like addresses are cut to origin and path. |
| User activity | Yes, after opt-in | Active reading time (capped at 30 minutes per visit), and Save, Ignore and Delete feedback. No keystrokes, clicks or mouse movement. |
| Website content | Only with full processing | Readable text of important or saved pages on sites the user allowed, at most 100 KB. Never from form fields, passwords or hidden content. |
| Authentication information | Yes | OAuth tokens for the user's own account. The access token stays in the extension's worker; the refresh token is revoked on sign-out. |
| Personally identifiable information, health, financial, personal communications, location | No | Banking, health, government ID, webmail and sign-in pages are private by default and never collected. |

## Certifications

- The data is not sold to third parties.
- It is not used or transferred for purposes unrelated to the single purpose.
- It is not used or transferred to determine creditworthiness or for lending.

## User controls (for the privacy policy)

- Collection is off until enabled. Pause and Resume are available at any time.
- Private, metadata-only and full-processing rules can be set per site and per page, and apply at once.
- Every collected item is visible, with the reason it was collected.
- Any item, site, period, or everything can be deleted: locally at once, then in the account, with a visible status.
- Disconnecting offers three choices: stop only, stop and ignore what was collected, or stop and delete everything.
- Local data expires after 30 days, and diagnostics after 7.

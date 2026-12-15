# 012 — Google Drive through the Picker and `drive.file`; test tooling in its own Cloud project

| Field | Value |
|---|---|
| Status | Proposed (implemented in MVP2 4 and proven against real Google on 2026-12-13/14; to be accepted by both members) |
| Date | 2026-12-14 |
| Deciders | zarshamwaleed, rayyanfaisal475207 |
| Workstream | Platform / Experience |
| Related | Decision D-11 (`mvp2/README.md` §2.2); SRS REQ-4.3-17 (authority tag), SEC-07 (security headers); [Drive checklist](../connectors/google-drive-checklist.md); [Drive staging proof](../evidence/mvp2-4.md); [world generator README, seeding](../../tools/world-generator/README.md#seeding-a-synthetic-google-test-account-a27); ADR 011 (Gmail) |

## Context

- **The broad scopes are the wrong tool.** Drive's whole-drive scopes (`drive`, `drive.readonly`, `drive.metadata.readonly`) are restricted, and each one exposes every file in the account.
- **`drive.file` is per-file, and the Picker is the user's choice.** `drive.file` is non-sensitive: the console lists it under "Your non-sensitive scopes" (2026-12-14). It gives the app only the files the user opens with it, and Google's Picker is how the user makes that choice.
- **The Picker runs inside our page and needs three credentials:**
  - an OAuth token carrying `drive.file`;
  - an API key, which Google recommends restricting;
  - the Cloud project number, as the app ID.
- **The page's own CSP stands in the way.** The Picker's frame comes from `docs.google.com`, so the strict CSP must let it in.
- **Google merges grants within a project.** It shares a user's grants across every OAuth client of one Cloud project, and the product asks with `include_granted_scopes=true`. That turned out to matter for the test tooling (below).

## Decision

1. **Scope:** `drive.file` only, added to the existing Google connection by incremental consent. No folder sync.
2. **Picking happens in the browser:**
   - Google Identity Services gives the browser a short-lived `drive.file` token for the Picker. The stored server tokens never reach the browser.
   - **Picker API key:** restricted to the web origins (`http://localhost:3000/*`, later the staging origin) **and `https://docs.google.com/*`**, and to the Google Picker API only (`AUTONOETIC_GOOGLE_PICKER_API_KEY`).
   - **App ID:** the project number (`AUTONOETIC_GOOGLE_CLOUD_PROJECT_NUMBER`).
   - The server trusts only the picked file IDs and reads each file again itself. The pick sets the authority tag (Normal or Authoritative).
3. **Security headers are widened only where the Picker needs it** (`apps/web/src/lib/security-headers.ts`):
   - `frame-src` adds `https://docs.google.com` and `https://accounts.google.com/gsi/`;
   - `style-src` adds Google's sign-in stylesheet URL, plus the Picker's one stylesheet **by its SHA-256 hash**. `'unsafe-inline'` stays out;
   - `Cross-Origin-Opener-Policy: same-origin-allow-popups`;
   - **`Referrer-Policy: strict-origin-when-cross-origin`**, so Google can match the key's website restriction. Other sites still get the origin only.
4. **The connector reads only picked files** (`connectors/google_drive/connector.py`). Each picked file is its own source, and the connector only ever asks for that one file.
   - **Content:** Docs are exported as text and Sheets as CSV (first sheet only). Other files are downloaded.
   - **Size:** over 10 MB, the file is `too_large`.
   - **Versions:** a new version only when Drive's `md5Checksum`, or the SHA-256 of the export, changes.
   - **Changes:** `changes.list` from a stored token.
   - **Deletion and loss of access:** a trashed or `removed` file is a provider deletion, and a restored file is read again. A 403 or 404 on the file is `permission_lost`.
5. **Test tooling that asks Google for scopes lives in its own Cloud project.**
   - The seeding tool (A27) holds `gmail.modify` and `drive.file` for loading synthetic data.
   - **Its Desktop client must not be in the product's project.** The seeding tool refuses one whose client ID starts with the product client's project number (`autonoetic_worldgen/seeding.py`).
6. **Cadence:** polling every 15 minutes, plus a reconciliation every hour. One `changes.watch` channel per account where MVP2 11's push is enabled.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| `drive.readonly` (or `drive`) and an in-app file browser | Restricted scope covering every file in the account; verification burden; reads far beyond the user's choice. |
| Folder sync | Needs a whole-drive scope; out of scope for MVP 2 (D-11). |
| An unrestricted Picker key | Anyone could use the key from any site; Google recommends restricting it. |
| `Referrer-Policy: no-referrer` or `same-origin` | Google can't match a referrer-restricted key: the Picker answered "The API developer key is invalid" (proof finding 2). |
| `style-src 'unsafe-inline'` | Allows any injected style to every page; one hash allows the one stylesheet the Picker needs (proof finding 3). |
| The seeding client in the product's project | Google merged its grant into the product's: the product's token gained `gmail.modify`, and `drive.file` made every seeded file readable to the product, unpicked ones too (proof finding 1). |

## Consequences

- **An unpicked file can't be read**, both because Google enforces `drive.file` and because of the code path. The real-Google proof found no trace of the four unpicked files.
- **`drive.file` is per project, not per client.** Any file the project's clients created counts as "opened with the app". So no other tool in the product's project may create files in a test account.
- **The Picker stylesheet's hash must be maintained.** If Google changes the stylesheet, the Picker's file list collapses to 150 px and the browser console prints the new hash. Update it in `security-headers.ts` and its test.
- **Losing a share** shows up as a `removed` change ("Gone from Drive"), not as `permission_lost`. The screen's wording covers both.
- **Not yet proven against real Google:**
  - the 10 MB export limit;
  - the 7-day reauthorization (checked with Gmail's, after 2026-12-20);
  - the three disconnect choices.

# Release record — Autonoetic browser extension 1.0.0 (M30)

Prepared 2026-11-27 on branch `browser-extension`. This covers controlled use (plan D25): an unlisted Chrome Web Store item, with the unpacked build as the fallback.

## Release checklist (plan §11.3)

| Item | Status | Evidence |
|---|---|---|
| Appendix A all green | **Partly.** Every extension-side row is green. The open rows need the real backend (B1–B7). | `extension/ACCEPTANCE_CATALOGUE.md`. The open rows are INV-7, INV-8, AC-05, AC-10 to AC-15, AC-17, the backend column of the fixture table, and the dedupe, memory, identity, temporal and deletion evidence rows. |
| Canary suite green | ✅ | `tests/e2e/canary.spec.ts` (every row of the §10.3 table, with sending on), plus `privacy.spec.ts`, `events.spec.ts` and `extraction.spec.ts`. |
| §9.6 checklist signed | ✅ Extension side, awaiting team sign-off | `security-review.md`. No open high-severity finding; the backend item is open for B1–B7. |
| Performance targets met or deviations recorded | ✅ All met | `performance.md` |
| Version and changelog updated | ✅ | `package.json` 1.0.0; `mvp1/apps/extension/CHANGELOG.md` |
| Zip tested in a clean profile | ✅ | `npm run zip`, then `npm run check:zip -- <extracted dir>`: the worker starts, version is 1.0.0, there is no development key, collection is off, the settings page loads, and nothing is contacted before sign-in. It also runs in CI. |
| Privacy-practices text and permission justifications written | ✅ | `mvp1/apps/extension/store/privacy-practices.md`, `store/listing.md` |
| Team approval recorded | ⏳ **Open (team)** | To record below. |

## Manual checklist (plan §10.6), with the automated tests that cover it

The team should still walk through these once by hand on the release build (with synthetic data) before approving.

| Step | Automated coverage |
|---|---|
| Fresh profile install: collection is off | `smoke.spec.ts`; `check-zip-install.mjs` on the release zip |
| Sign-in shows the right email | `auth.spec.ts`, `popup.spec.ts` |
| Onboarding shows the "never collected" list; Metadata only is preselected | `onboarding.spec.ts` |
| Ten sites browsed appear in activity review with the deciding rule | `activity.spec.ts` |
| Pause, browse, resume: nothing recorded while paused | `canary.spec.ts` (paused) |
| Mark a site private: new visits are dropped | `privacy.spec.ts`, `popup.spec.ts` |
| Full processing extracts only after the threshold or a Save | `extraction.spec.ts`, `canary.spec.ts` (score < 61 and ≥ 61) |
| Save on a metadata-only page asks for permission first | `feedback.spec.ts` |
| Offline, then online: the queue drains once; the offline state is shown | `status.spec.ts`, `drills.spec.ts` |
| Delete an item, a site and everything; the status is shown | `feedback.spec.ts`, `deletion.spec.ts` |
| Each disconnect choice shows its summary first | `disconnect.spec.ts` |

## Building the release artifact

```sh
cd mvp1/apps/extension
AUTONOETIC_API_ORIGIN=https://<production API origin> npm run zip
# .output/autonoeticextension-1.0.0-chrome-pilot.zip
```

The pilot build refuses to build without an https API origin. The installed extension can then reach only that origin, plus the per-site access the user grants. For links to the web app's memory and identity pages, set `AUTONOETIC_WEB_APP_ORIGIN` if the web app is not served from the API origin.

## Open before controlled use (owners: team)

1. Choose the production API origin, and the web app origin if it differs, then build the zip with them.
2. Prepare the store assets (icon, screenshots with synthetic data, privacy policy URL, support email) and submit as **Unlisted** with the texts in `store/`.
3. Walk through the manual checklist above on that build.
4. Record team approval here.
5. Backend modules B1–B7, which close the remaining Appendix A rows. Note for B7: the extension relies on commands being scoped to one device. A disconnect command must never be delivered to a device that registers later.

## Approval

| Role | Name | Date | Decision |
|---|---|---|---|
| | | | |

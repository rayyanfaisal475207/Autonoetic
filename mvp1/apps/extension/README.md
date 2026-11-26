# Autonoetic browser extension

A privacy-first selective memory collector for Chrome (Manifest V3).

- **Plan:** [`extension/EXTENSION_IMPLEMENTATION_PLAN_FINAL.md`](../../../extension/EXTENSION_IMPLEMENTATION_PLAN_FINAL.md)
- **Tooling decision:** [ADR 002](../../docs/adr/002-extension-tooling.md)

**Current state: module M00.** The extension loads and shows "Collection off". It observes nothing and sends nothing until the consent flow (M08) and the privacy gate (M12) exist.

## Requirements

- Node.js 24 LTS. The exact version is in `.nvmrc`; with nvm-windows run `nvm install 24.22.3` and then `nvm use 24.22.3`.
- Google Chrome stable, for manual testing.

## Commands

Run from this folder:

| Command | What it does |
|---|---|
| `npm ci` | Install the exact locked dependencies |
| `npm run dev` | Dev build with automatic reload (local environment) |
| `npm run build` | Production build for the local environment → `.output/chrome-mv3/` |
| `npm run build:staging` / `npm run build:pilot` | Builds for staging or pilot. Both need `AUTONOETIC_API_ORIGIN` set to an https origin. |
| `npm run zip` | Pilot zip for the Chrome Web Store (needs `AUTONOETIC_API_ORIGIN`) |
| `npm run lint` / `npm run typecheck` | ESLint / TypeScript |
| `npm test` | Unit tests. Use this, not `npx vitest`; see ADR 002. |
| `npm run check:manifest` | Fail if the built manifest differs from `tests/manifest/approved-permissions.json` |
| `npm run scan:bundle` | Fail if the build contains secrets, remote code or `eval` |
| `npm run verify` | All of the above, in order |

## Load it in Chrome

1. Run `npm run build`.
2. Open `chrome://extensions` and turn on **Developer mode**.
3. Click **Load unpacked** and select `.output/chrome-mv3`.

The development extension ID is always `jbmbojfpioapmohcmcncpefdggpmknnf`. It is pinned by the public key in `config/dev-extension-key.json`.

## Environments

| WXT mode | Environment | API origin |
|---|---|---|
| `development` (`npm run dev`), `production` (`npm run build`) | local | `http://127.0.0.1:8790` (mock backend, module M03), or `AUTONOETIC_API_ORIGIN` (https, or http on a loopback host) |
| `staging` | staging | `AUTONOETIC_API_ORIGIN` (https, required) |
| `pilot` | pilot | `AUTONOETIC_API_ORIGIN` (https, required); no `key`, because the Web Store assigns the ID |

The API origin is the only per-environment value in the bundle. **Never put a secret in the extension.**

## Permissions

The approved set is in `tests/manifest/approved-permissions.json` (plan §9.1). Changing a permission means changing that file too, which makes it visible in review.

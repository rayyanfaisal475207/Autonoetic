#!/usr/bin/env node
/**
 * Install check for the release zip (plan module M30): load the extracted zip into a brand-new
 * Chromium profile and check that it installs cleanly. The worker starts, the popup and settings
 * pages load, collection is off, and nothing is contacted before sign-in.
 *
 * Usage: node scripts/check-zip-install.mjs <extracted-zip-dir>
 */
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { chromium } from '@playwright/test';

const dir = resolve(process.argv[2] ?? '');
if (!process.argv[2] || !existsSync(join(dir, 'manifest.json'))) {
  console.error('check-zip-install: pass the directory the release zip was extracted to (it must contain manifest.json).');
  process.exit(1);
}
const manifest = JSON.parse(readFileSync(join(dir, 'manifest.json'), 'utf8'));
const profile = mkdtempSync(join(tmpdir(), 'autonoetic-install-'));
const requests = [];
let failed = false;
const check = (ok, what) => {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`);
  if (!ok) failed = true;
};

const context = await chromium.launchPersistentContext(profile, {
  channel: 'chromium',
  headless: true,
  args: [`--disable-extensions-except=${dir}`, `--load-extension=${dir}`],
});
try {
  context.on('request', (r) => {
    if (!r.url().startsWith('chrome-extension://')) requests.push(r.url());
  });
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent('serviceworker', { timeout: 15_000 }));
  const id = new URL(worker.url()).host;
  check(Boolean(id), `service worker started (extension ${id})`);
  check(manifest.version === '1.0.0', `manifest version is ${manifest.version}`);
  check(manifest.key === undefined, 'no development key in the release manifest');

  const popup = await context.newPage();
  await popup.goto(`chrome-extension://${id}/popup.html`);
  await popup.getByTestId('collection-status').waitFor();
  await popup.waitForFunction(() => globalThis.document.querySelector('[data-testid="collection-status"]')?.getAttribute('data-ready') === 'true', null, { timeout: 15_000 });
  check((await popup.getByTestId('collection-status').textContent())?.includes('Collection off') ?? false, 'collection is off after install');

  const options = await context.newPage();
  await options.goto(`chrome-extension://${id}/options.html`);
  check(await options.getByRole('heading', { name: 'Autonoetic settings' }).isVisible(), 'settings page loads');

  await popup.waitForTimeout(1000);
  const external = requests.filter((u) => !u.startsWith('chrome://') && !u.startsWith('about:'));
  check(external.length === 0, `nothing contacted before sign-in (${external.length} request(s))`);
} finally {
  await context.close();
  rmSync(profile, { recursive: true, force: true });
}
process.exit(failed ? 1 : 0);

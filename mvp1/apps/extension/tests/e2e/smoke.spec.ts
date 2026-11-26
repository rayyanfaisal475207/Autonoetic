/**
 * Harness smoke tests (plan module M04) and the first privacy baseline: a fresh install that
 * has not been enabled sends nothing and stores nothing, whatever the user browses (INV-1).
 */
import {
  allCanaries,
  CANARIES,
  EXTENSION_ID,
  expect,
  expectNoCanaries,
  siteUrl,
  test,
} from './support/fixtures';

test('loads with the pinned ID and shows "Collection off"', async ({ extension }) => {
  const worker = await extension.serviceWorker();
  expect(worker.url()).toBe(`chrome-extension://${EXTENSION_ID}/background.js`);
  const popup = await extension.openPopup();
  const errors: string[] = [];
  popup.on('pageerror', (error) => errors.push(String(error)));
  await expect(popup.getByTestId('collection-status')).toHaveText('Collection off');
  expect(errors).toEqual([]);
});

test('a fresh install sends nothing and stores nothing while browsing', async ({ context, extension, mock }) => {
  const page = await context.newPage();
  for (const url of [
    siteUrl('site.test', '/article.html'),
    siteUrl('site.test', `/article.html?token=${CANARIES.token_param as string}`),
    siteUrl('site.test', '/login.html'),
    siteUrl('bank.test', '/'),
    siteUrl('mail.test', '/'),
    siteUrl('localhost', '/'),
    siteUrl('site.test', '/spa/'),
  ]) {
    await page.goto(url);
  }
  await page.click('#to-one');
  await expect(page).toHaveURL(/\/spa\/one$/);
  await page.waitForTimeout(500);

  expect(await mock.sent()).toEqual([]);
  const stored = await extension.readIndexedDb();
  expectNoCanaries(stored, allCanaries(), 'IndexedDB');
  expectNoCanaries(await extension.readStorage(), allCanaries(), 'chrome.storage');
});

test('the test site serves every canary page', async ({ context }) => {
  const page = await context.newPage();
  const checks: [string, string[]][] = [
    [siteUrl('site.test', '/article.html'), ['article']],
    [siteUrl('site.test', '/short.html'), ['short']],
    [siteUrl('site.test', '/inject.html'), ['inject']],
    [siteUrl('site.test', '/iframe.html'), ['iframe']],
    [siteUrl('site.test', '/huge.html'), ['huge']],
    [siteUrl('site.test', '/changing.html'), ['changing']],
    [siteUrl('bank.test', '/'), ['bank']],
    [siteUrl('mail.test', '/'), ['mail']],
    [siteUrl('localhost', '/'), ['localhost']],
  ];
  for (const [url, keys] of checks) {
    await page.goto(url);
    const html = await page.content();
    for (const key of keys) {
      const group = CANARIES[key] as Record<string, string>;
      for (const canary of Object.values(group)) expect(html, url).toContain(canary);
    }
  }
  await page.goto(siteUrl('site.test', '/login.html'));
  await expect(page.locator('input[type=password]')).toHaveValue(
    (CANARIES.login as Record<string, string>).password_value as string,
  );
  const huge = await page.goto(siteUrl('site.test', '/huge.html'));
  expect((await huge?.body())?.byteLength ?? 0).toBeGreaterThan(100 * 1024);
  await page.goto(siteUrl('site.test', '/spa/'));
  await page.click('#to-two');
  await expect(page).toHaveURL(/\/spa\/two$/);
  await expect(page).toHaveTitle(/CANARY-SPA-TWO-TITLE/);
});

test('the mock records requests and the harness can inject faults', async ({ mock }) => {
  await mock.queueFault('server_error', { endpoint: 'compat' });
  const failed = await fetch('http://127.0.0.1:8790/ext/v1/compat?contract=1.0.0');
  expect(failed.status).toBe(500);
  const ok = await fetch('http://127.0.0.1:8790/ext/v1/compat?contract=1.0.0');
  expect(ok.status).toBe(200);
  const sent = await mock.sent();
  expect(sent.map((r) => r.status)).toEqual([500, 200]);
});

test('the service worker can be stopped like Chrome does when idle', async ({ extension }) => {
  expect(await extension.serviceWorkerRunning()).toBe(true);
  await extension.killServiceWorker();
  expect(await extension.serviceWorkerRunning()).toBe(false);
});

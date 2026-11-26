/**
 * Storage layer in real Chromium (plan module M06): durable state survives the service worker
 * being stopped, the database is created at its current version, and web pages cannot reach
 * extension storage.
 */
import { expect, siteUrl, test } from './support/fixtures';

async function installId(extension: { readStorage(): Promise<{ local: Record<string, unknown> }> }): Promise<string> {
  const { local } = await extension.readStorage();
  return (local.install as { installId: string } | undefined)?.installId ?? '';
}

test('the install ID is created once and survives a worker restart', async ({ extension }) => {
  await expect.poll(() => installId(extension)).toMatch(/^[0-9a-f-]{36}$/);
  const before = await installId(extension);
  await extension.killServiceWorker();
  const popup = await extension.openPopup(); // the popup's request wakes the worker
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  expect(await installId(extension)).toBe(before);
});

test('the database exists with every store, all empty before consent', async ({ extension }) => {
  await expect.poll(async () => Object.keys((await extension.readIndexedDb()).autonoetic ?? {}).sort()).toEqual([
    'activity',
    'diag',
    'queue',
    'tombstones',
  ]);
  const db = (await extension.readIndexedDb()).autonoetic ?? {};
  expect(Object.values(db).every((records) => records.length === 0)).toBe(true);
});

test('web pages cannot reach extension storage', async ({ context, extension }) => {
  await extension.serviceWorker();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const exposed = await page.evaluate(() => {
    const chromeApi = (globalThis as unknown as { chrome?: { storage?: unknown } }).chrome;
    return chromeApi?.storage !== undefined;
  });
  expect(exposed).toBe(false);
});

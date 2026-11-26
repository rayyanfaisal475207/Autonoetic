/**
 * Navigation observer in real Chromium (plan module M09): nothing is observed before consent;
 * once enabled, navigations (including SPA pushState routes), activations and closed tabs are
 * observed. Allowed pages leave activity records (M16) and queue session events that are not
 * sent before their window closes (M18; sending is covered by events.spec.ts).
 */
import { expect, siteUrl, test } from './support/fixtures';

type Stats = Record<string, number>;

test('before consent every event is dropped on arrival', async ({ context, extension, mock }) => {
  await extension.serviceWorker();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await expect.poll(async () => (await extension.request<Stats>('observer/stats')).dropped_not_collecting).toBeGreaterThan(0);
  const stats = await extension.request<Stats>('observer/stats');
  expect(stats.navigation).toBe(0);
  expect(await mock.sent()).toEqual([]);
});

test('once enabled, navigations, SPA routes and closed tabs are observed and nothing is sent', async ({
  context,
  extension,
  mock,
}) => {
  await extension.enableCollection();
  const before = await extension.request<Stats>('observer/stats');

  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/spa/'));
  await page.click('#to-one');
  await expect(page).toHaveURL(/\/spa\/one$/);
  await page.click('#to-two');
  await expect(page).toHaveURL(/\/spa\/two$/);
  await expect
    .poll(async () => ((await extension.request<Stats>('observer/stats')).navigation ?? 0) - (before.navigation ?? 0))
    .toBeGreaterThanOrEqual(3); // /spa/, /spa/one and /spa/two
  await page.close();
  await expect.poll(async () => (await extension.request<Stats>('observer/stats')).removed ?? 0).toBeGreaterThan(before.removed ?? 0);

  const sent = await mock.sent();
  expect(sent.filter((r) => r.path.startsWith('/ext/v1/events') || r.path === '/ext/v1/content')).toEqual([]);
  // Session events are queued but wait for their window to close (M18), so nothing is sent yet.
  const db = (await extension.readIndexedDb()).autonoetic ?? {};
  expect((db.queue ?? []).length).toBeGreaterThan(0);
});

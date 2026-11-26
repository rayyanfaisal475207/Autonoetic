/**
 * Visit sessions in real Chromium (plan module M16; extension spec §8): refreshes inside the
 * 30-minute window are one visit and one activity record, and private pages leave no record.
 */
import { canariesFor, expect, expectNoCanaries, siteUrl, test, type ExtensionHandle } from './support/fixtures';

interface ActivityView {
  normalized_url: string;
  visit_count: number;
  is_revisit: boolean;
  privacy_level: string;
}

async function activity(extension: ExtensionHandle): Promise<ActivityView[]> {
  return ((await extension.readIndexedDb()).autonoetic?.activity ?? []) as ActivityView[];
}

test('five refreshes of a page are one activity record with one visit', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  const url = siteUrl('site.test', '/article.html');
  await page.goto(url);
  for (let i = 0; i < 5; i += 1) await page.reload();

  await expect.poll(async () => (await activity(extension)).filter((r) => r.normalized_url === url).length).toBe(1);
  const records = (await activity(extension)).filter((r) => r.normalized_url === url);
  expect(records[0]).toMatchObject({ visit_count: 1, is_revisit: false, privacy_level: 'metadata_only' });
});

test('private pages create no activity record', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  for (const url of [siteUrl('bank.test', '/'), siteUrl('mail.test', '/'), siteUrl('site.test', '/login.html')]) {
    await page.goto(url);
  }
  await page.goto(siteUrl('site.test', '/short.html'));
  // The allowed page arriving shows the private ones before it were processed too.
  await expect.poll(async () => (await activity(extension)).length).toBe(1);
  expect((await activity(extension))[0]?.normalized_url).toBe(siteUrl('site.test', '/short.html'));
  // The allowed page's own title is kept (metadata-only); nothing of the private pages is.
  const privateCanaries = canariesFor('bank', 'mail', 'login');
  expectNoCanaries(await extension.readIndexedDb(), privateCanaries, 'IndexedDB');
  expectNoCanaries(await extension.readStorage(), privateCanaries, 'chrome.storage');
});

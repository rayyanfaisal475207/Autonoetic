/**
 * Activity review in real Chromium (plan module M23): every collected item appears with its
 * fields, private pages never appear, items can be filtered and deleted from the list, and the
 * page works without the backend (local data).
 */
import AxeBuilder from '@axe-core/playwright';
import { canariesFor, expect, expectNoCanaries, siteUrl, test, type ExtensionHandle } from './support/fixtures';

async function openActivity(extension: ExtensionHandle) {
  const options = await extension.context.newPage();
  await options.goto(extension.url('options.html'));
  await options.getByRole('button', { name: 'Activity' }).click();
  return options;
}

test('lists every collected item with its fields; private pages never appear', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  for (const url of [siteUrl('site.test', '/article.html'), siteUrl('bank.test', '/'), siteUrl('mail.test', '/'), siteUrl('site.test', '/short.html')]) {
    await page.goto(url);
  }
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(2);

  const options = await openActivity(extension);
  const rows = options.getByTestId('activity-row');
  await expect(rows).toHaveCount(2);
  await expect(options.getByTestId('activity-total')).toHaveText('2 items');
  expect(await rows.evaluateAll((els) => els.map((e) => e.getAttribute('data-url')).sort())).toEqual([
    siteUrl('site.test', '/article.html'),
    siteUrl('site.test', '/short.html'),
  ]);
  await expect(rows.first().getByTestId('row-privacy')).toContainText('Metadata only, set by your default');
  await expect(rows.first().getByTestId('row-score')).toContainText('/100');
  await rows.first().getByRole('button', { name: 'Why this score?' }).click();
  await expect(rows.first().getByTestId('row-why')).toContainText('/100');

  const axe = await new AxeBuilder({ page: options }).analyze();
  expect(axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([]);

  expectNoCanaries(await options.content(), canariesFor('bank', 'mail'), 'the activity screen');
  expect(await options.content()).not.toMatch(/bank\.test|mail\.test/);
});

test('filters by site and deletes from the list', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await page.goto(siteUrl('site.test', '/short.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(2);

  const options = await openActivity(extension);
  await options.getByLabel('Site').fill('nothing.example');
  await expect(options.getByTestId('activity-empty')).toHaveText('Nothing collected matches these filters.');
  await options.getByLabel('Site').fill('site.test');
  await expect(options.getByTestId('activity-row')).toHaveCount(2);

  const article = options.locator(`[data-testid="activity-row"][data-url="${siteUrl('site.test', '/article.html')}"]`);
  await article.getByRole('button', { name: 'Delete…' }).click();
  await article.getByRole('button', { name: 'Yes, delete everything about this page' }).click();
  await expect(options.getByTestId('activity-row')).toHaveCount(1);
  await expect(options.getByRole('status')).toContainText('It will not be collected again.');
  expect(((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(1);
});

test('works offline: local items are shown when the account cannot be reached', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(1);
  await mock.queueFault('unavailable', { endpoint: 'activity', times: 5 });
  const options = await openActivity(extension);
  await expect(options.getByTestId('activity-row')).toHaveCount(1);
  await expect(options.getByTestId('server-unavailable')).toBeVisible();
  await expect(options.getByTestId('row-account')).toHaveText('Unknown (offline)');
});

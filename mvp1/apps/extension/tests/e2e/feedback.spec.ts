/**
 * Save, Ignore and Delete from the popup in real Chromium (plan module M22): each takes effect
 * once (a double click sends one event), Save on a page that is metadata-only by default first
 * gets page access and a page rule, Ignore suppresses the page, and Delete removes everything
 * about it at once and keeps it from being collected again.
 */
import type { Page } from '@playwright/test';
import { expect, siteUrl, test, type ExtensionHandle, type MockBackend } from './support/fixtures';

async function tabIdOf(extension: ExtensionHandle, page: Page): Promise<number> {
  const helper = await extension.openPopup();
  const id = await helper.evaluate(async (target) => {
    const all = await (globalThis as unknown as { chrome: { tabs: { query(q: object): Promise<{ id?: number; url?: string }[]> } } }).chrome.tabs.query({});
    return all.find((t) => t.url === target)?.id;
  }, page.url());
  await helper.close();
  if (id === undefined) throw new Error('tab not found');
  return id;
}

async function popupFor(extension: ExtensionHandle, page: Page): Promise<Page> {
  const popup = await extension.context.newPage();
  await popup.goto(extension.url(`popup.html?tabId=${await tabIdOf(extension, page)}`));
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  return popup;
}

const ARTICLE = siteUrl('site.test', '/article.html');

async function activity(extension: ExtensionHandle): Promise<{ normalized_url: string; saved?: boolean; suppressed: boolean }[]> {
  return ((await extension.readIndexedDb()).autonoetic?.activity ?? []) as never;
}

async function feedbackSent(mock: MockBackend): Promise<string[]> {
  return (await mock.sent()).filter((r) => r.path === '/ext/v1/feedback').map((r) => (r.body as { feedback_type: string }).feedback_type);
}

test('Save on a full page: a double click sends one save event', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  await extension.request('privacy/setRule', { scope: 'site', level: 'full', pattern: 'site.test' });
  const page = await context.newPage();
  await page.goto(ARTICLE);
  await expect.poll(async () => (await activity(extension)).length).toBe(1);
  const popup = await popupFor(extension, page);
  await popup.getByRole('button', { name: 'Save', exact: true }).dblclick();
  await expect(popup.getByText(/^(Saved\.|Already saved\.)/)).toBeVisible();
  await expect.poll(async () => (await activity(extension))[0]?.saved).toBe(true);
  await extension.request('status/get'); // flush
  await expect.poll(() => feedbackSent(mock)).toEqual(['save']);
  await popup.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(popup.getByText('Already saved.')).toBeVisible();
  await extension.request('status/get');
  expect(await feedbackSent(mock)).toEqual(['save']);
});

test.describe('with page access', () => {
  test.use({ pageAccess: true });

  test('Save on a page that is metadata-only by default allows full processing for that page first', async ({ context, extension, mock }) => {
    await extension.enableCollection('metadata_only');
    const page = await context.newPage();
    await page.goto(ARTICLE);
    await expect.poll(async () => (await activity(extension)).length).toBe(1);
    const popup = await popupFor(extension, page);
    await popup.getByRole('button', { name: 'Save', exact: true }).click();
    await expect(popup.getByText('Saved. This page counts as important and may be processed.')).toBeVisible();
    const { rules } = await extension.request<{ rules: { scope: string; pattern: string; level: string }[] }>('privacy/listRules');
    expect(rules).toEqual([expect.objectContaining({ scope: 'page', pattern: ARTICLE, level: 'full' })]);
    await extension.request('status/get');
    await expect.poll(() => feedbackSent(mock)).toEqual(['save']);
  });
});

test('Ignore suppresses the page and sends one ignore event', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(ARTICLE);
  await expect.poll(async () => (await activity(extension)).length).toBe(1);
  const popup = await popupFor(extension, page);
  await popup.getByRole('button', { name: 'Ignore' }).click();
  await expect(popup.getByText('Ignored. This page will not be processed or promoted.')).toBeVisible();
  expect((await activity(extension))[0]?.suppressed).toBe(true);
  await extension.request('status/get');
  await expect.poll(() => feedbackSent(mock)).toEqual(['ignore']);
});

test('Delete removes everything about the page at once and it is not collected again', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(ARTICLE);
  await expect.poll(async () => (await activity(extension)).length).toBe(1);
  const popup = await popupFor(extension, page);
  await popup.getByRole('button', { name: 'Delete…' }).click();
  await popup.getByRole('button', { name: 'Yes, delete everything about this page' }).click();
  await expect(popup.getByText(/^Deleted\./)).toBeVisible();
  expect(await activity(extension)).toEqual([]); // at once, locally
  await extension.request('status/get'); // opening any popup flushes the deletion request
  await expect
    .poll(async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/deletions').map((r) => (r.body as { scope: string }).scope))
    .toEqual(['item']);

  await page.reload();
  await page.goto(siteUrl('site.test', '/short.html'));
  await expect.poll(async () => (await activity(extension)).map((r) => r.normalized_url)).toEqual([siteUrl('site.test', '/short.html')]);
});

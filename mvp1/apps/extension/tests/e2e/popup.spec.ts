/**
 * Popup in real Chromium (plan module M13; extension spec §7.2, §19): page state and reason in
 * words, quick actions applied at once, pause and resume, starter-list exemption, accessibility.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, siteUrl, test, type ExtensionHandle } from './support/fixtures';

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

async function seriousViolations(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => `${v.id}: ${v.help}`);
}

test('says "Not collected" while collection is off', async ({ context, extension }) => {
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const popup = await popupFor(extension, page);
  await expect(popup.getByTestId('page-state')).toHaveText('Not collected');
  await expect(popup.getByTestId('page-reason')).toHaveText('Collection is off.');
  expect(await seriousViolations(popup)).toEqual([]);
});

test('quick actions change the page at once, and can be undone', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const popup = await popupFor(extension, page);
  await expect(popup.getByRole('heading', { name: 'This page: site.test' })).toBeVisible();
  await expect(popup.getByTestId('page-state')).toHaveText('Metadata only');
  await expect(popup.getByTestId('page-reason')).toHaveText('Your default setting.');
  expect(await seriousViolations(popup)).toEqual([]);

  await popup.getByRole('button', { name: 'Don’t collect this site' }).click();
  await expect(popup.getByTestId('page-state')).toHaveText('Private: nothing is collected');
  await expect(popup.getByTestId('page-reason')).toHaveText('You marked this site private.');
  await popup.getByRole('button', { name: 'Undo my rule here' }).click();
  await expect(popup.getByTestId('page-state')).toHaveText('Metadata only');

  await popup.getByRole('button', { name: 'Don’t collect this page' }).click();
  await expect(popup.getByTestId('page-reason')).toHaveText('You marked this page private.');
  const rules = await extension.request<{ rules: { scope: string; level: string }[] }>('privacy/listRules');
  expect(rules.rules).toEqual([expect.objectContaining({ scope: 'page', level: 'private' })]);
});

test('a starter-list site is private and can be allowed anyway', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('bank.test', '/'));
  const popup = await popupFor(extension, page);
  await expect(popup.getByTestId('page-state')).toHaveText('Private: nothing is collected');
  await expect(popup.getByTestId('page-reason')).toHaveText('Private category: Banking and payments.');
  await popup.getByRole('button', { name: 'Allow this site anyway' }).click();
  await expect(popup.getByTestId('page-state')).toHaveText('Metadata only');
  expect((await extension.request<{ starterExemptions: string[] }>('privacy/listRules')).starterExemptions).toEqual(['bank.test']);
});

test('pause and resume from the popup', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const popup = await popupFor(extension, page);
  await popup.getByRole('button', { name: 'Pause' }).click();
  await expect(popup.getByTestId('collection-status')).toHaveText('Collection paused');
  await expect(popup.getByTestId('page-state')).toHaveText('Not collected');
  await expect(popup.getByTestId('page-reason')).toHaveText('Collection is paused.');
  expect(await extension.request<{ state: string }>('consent/get')).toMatchObject({ state: 'paused' });
  await popup.getByRole('button', { name: 'Resume' }).click();
  await expect(popup.getByTestId('collection-status')).toHaveText('Collection on');
  await expect(popup.getByTestId('page-state')).toHaveText('Metadata only');
});

test('offers no page actions on pages that can never be collected', async ({ extension }) => {
  await extension.enableCollection();
  const popup = await extension.openPopup(); // the popup tab itself is a chrome-extension: page
  await popup.goto(extension.url('popup.html'));
  await expect(popup.getByTestId('page-state')).toHaveText('Not collected');
  await expect(popup.getByRole('group', { name: 'Privacy for this page' })).toHaveCount(0);
});

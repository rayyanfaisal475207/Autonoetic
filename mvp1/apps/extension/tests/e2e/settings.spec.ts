/**
 * Privacy settings in real Chromium (plan module M14; extension spec §7.2, §19).
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, siteUrl, test, type ExtensionHandle } from './support/fixtures';

async function openSettings(extension: ExtensionHandle): Promise<Page> {
  const page = await extension.context.newPage();
  await page.goto(extension.url('options.html'));
  await expect(page.getByRole('heading', { name: 'Autonoetic settings' })).toBeVisible();
  await expect(page.getByRole('radio', { name: /Metadata only/ })).toBeChecked();
  return page;
}

async function decisionOf(extension: ExtensionHandle, url: string): Promise<{ level: string; reason: string }> {
  const helper = await extension.openPopup();
  const tabId = await helper.evaluate(async (target) => {
    const tabs = await (globalThis as unknown as { chrome: { tabs: { query(q: object): Promise<{ id?: number; url?: string }[]> } } }).chrome.tabs.query({});
    return tabs.find((t) => t.url === target)?.id;
  }, url);
  await helper.close();
  return extension.request('privacy/currentPage', { tabId });
}

async function addRule(settings: Page, scope: 'site' | 'page', pattern: string, level: 'Private' | 'Metadata only') {
  const form = settings.getByRole('form', { name: 'Add a rule' });
  await form.getByLabel('Applies to').selectOption(scope);
  await form.getByRole('textbox').fill(pattern);
  await form.getByLabel('Level').selectOption({ label: level });
  await form.getByRole('button', { name: 'Add rule' }).click();
}

test('adds and removes rules, applied to open tabs at once', async ({ context, extension }) => {
  await extension.enableCollection();
  const tab = await context.newPage();
  const article = siteUrl('site.test', '/article.html');
  await tab.goto(article);
  const settings = await openSettings(extension);

  await addRule(settings, 'site', 'site.test', 'Private');
  await expect(settings.getByTestId('rules-private')).toContainText('site.test');
  expect(await decisionOf(extension, article)).toMatchObject({ level: 'private', reason: 'private_site_rule' });

  await settings.getByRole('button', { name: 'Remove rule for site.test' }).click();
  await expect(settings.getByTestId('rules-private')).toHaveCount(0);
  expect(await decisionOf(extension, article)).toMatchObject({ level: 'metadata_only', reason: 'default' });
  expect((await new AxeBuilder({ page: settings }).analyze()).violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

test('normalizes page rules and rejects invalid patterns', async ({ extension }) => {
  await extension.enableCollection();
  const settings = await openSettings(extension);
  await addRule(settings, 'page', 'https://Example.com/a/?utm_source=x&b=2', 'Metadata only');
  await expect(settings.getByTestId('rules-metadata_only')).toContainText('https://example.com/a?b=2');

  await addRule(settings, 'site', 'co.uk', 'Private');
  await expect(settings.getByRole('alert')).toHaveText('Enter a whole site name, not just an ending like co.uk.');
  await addRule(settings, 'page', 'chrome://settings', 'Private');
  await expect(settings.getByRole('alert')).toContainText('full web address');
  expect((await extension.request<{ rules: unknown[] }>('privacy/listRules')).rules).toHaveLength(1);
});

test('a starter category can be turned off only after confirming, and back on', async ({ context, extension }) => {
  await extension.enableCollection();
  const bank = siteUrl('bank.test', '/');
  const tab = await context.newPage();
  await tab.goto(bank);
  const settings = await openSettings(extension);
  const toggle = settings.getByRole('button', { name: 'Turn off Banking and payments' });
  await toggle.click();
  expect(await decisionOf(extension, bank)).toMatchObject({ level: 'private', reason: 'starter_list' }); // not yet
  await settings.getByRole('button', { name: 'Confirm: stop treating as private Banking and payments' }).click();
  await expect(settings.getByRole('button', { name: 'Turn on Banking and payments' })).toBeVisible();
  expect(await decisionOf(extension, bank)).toMatchObject({ level: 'metadata_only', reason: 'default' });
  await settings.getByRole('button', { name: 'Turn on Banking and payments' }).click();
  await expect(settings.getByRole('button', { name: 'Turn off Banking and payments' })).toBeVisible();
  expect(await decisionOf(extension, bank)).toMatchObject({ level: 'private' });
});

test('sites allowed anyway are listed and can be made private again', async ({ context, extension }) => {
  await extension.enableCollection();
  const mail = siteUrl('mail.test', '/');
  const tab = await context.newPage();
  await tab.goto(mail);
  await extension.request('privacy/exemptStarter', { exempt: true, pattern: 'mail.test' });
  const settings = await openSettings(extension);
  await expect(settings.getByTestId('exemptions')).toContainText('mail.test');
  expect(await decisionOf(extension, mail)).toMatchObject({ level: 'metadata_only' });
  await settings.getByRole('button', { name: 'Make private again mail.test' }).click();
  await expect(settings.getByTestId('exemptions')).toHaveCount(0);
  expect(await decisionOf(extension, mail)).toMatchObject({ level: 'private', reason: 'starter_list' });
});

test('the default stays Metadata only unless page access is really granted', async ({ extension }) => {
  await extension.enableCollection();
  const refused = await extension
    .request('privacy/setDefaultMode', { mode: 'full' })
    .then(() => 'accepted')
    .catch((error: Error) => error.message);
  expect(refused).toMatch(/Page access was not granted/);
  expect((await extension.request<{ defaultMode?: string }>('privacy/listRules')).defaultMode).toBeUndefined();
});

test('the popup links to settings', async ({ context, extension }) => {
  const popup = await extension.openPopup();
  await popup.getByRole('button', { name: 'Settings' }).click();
  // The onboarding tab may open on install too, so look for the settings tab specifically.
  await expect.poll(() => context.pages().some((p) => p.url() === extension.url('options.html'))).toBe(true);
});

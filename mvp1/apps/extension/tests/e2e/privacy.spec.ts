/**
 * The local privacy gate in real Chromium (plan module M12; INV-2): decisions per page, rule and
 * pause changes applied at once, and private pages leaving no trace anywhere.
 */
import type { Page } from '@playwright/test';
import { allCanaries, CANARIES, expect, expectNoCanaries, siteUrl, test, type ExtensionHandle } from './support/fixtures';

interface DecisionView {
  supported: boolean;
  host?: string;
  level: string;
  reason: string;
  category?: string;
  capped: boolean;
}

async function tabIdOf(extension: ExtensionHandle, page: Page): Promise<number> {
  const url = page.url();
  const helper = await extension.openPopup();
  const id = await helper.evaluate(async (target) => {
    const tabs = await (globalThis as unknown as {
      chrome: { tabs: { query(q: object): Promise<{ id?: number; url?: string }[]> } };
    }).chrome.tabs.query({});
    return tabs.find((t) => t.url === target)?.id;
  }, url);
  await helper.close();
  if (id === undefined) throw new Error(`no tab for ${url}`);
  return id;
}

async function decisionFor(extension: ExtensionHandle, page: Page): Promise<DecisionView> {
  return extension.request<DecisionView>('privacy/currentPage', { tabId: await tabIdOf(extension, page) });
}

test('decides each page by the precedence rules', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  const expectations: [string, Partial<DecisionView>][] = [
    [siteUrl('bank.test', '/'), { level: 'private', reason: 'starter_list', category: 'banking_payments' }],
    [siteUrl('mail.test', '/'), { level: 'private', reason: 'starter_list', category: 'webmail' }],
    [siteUrl('localhost', '/'), { level: 'private', reason: 'starter_list', category: 'local_network' }],
    [siteUrl('site.test', '/login.html'), { level: 'private', reason: 'starter_list', category: 'sign_in' }],
    [siteUrl('site.test', '/article.html'), { level: 'metadata_only', reason: 'default', host: 'site.test' }],
  ];
  for (const [url, expected] of expectations) {
    await page.goto(url);
    expect(await decisionFor(extension, page), url).toMatchObject(expected);
  }
});

test('rule changes and pause apply at once, without a restart', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const tabId = await tabIdOf(extension, page);

  await extension.request('privacy/setRule', { scope: 'site', level: 'full', tabId });
  expect(await decisionFor(extension, page)).toMatchObject({ level: 'full', reason: 'full_rule' });

  const { ruleId } = await extension.request<{ ruleId: string }>('privacy/setRule', { scope: 'page', level: 'private', tabId });
  expect(await decisionFor(extension, page)).toMatchObject({ level: 'private', reason: 'private_page_rule' });
  await extension.request('privacy/removeRule', { ruleId });
  expect(await decisionFor(extension, page)).toMatchObject({ level: 'full' });

  await extension.request('consent/pause');
  expect(await decisionFor(extension, page)).toMatchObject({ level: 'private', reason: 'paused' });
  await extension.request('consent/resume');
  expect(await decisionFor(extension, page)).toMatchObject({ level: 'full' });

  await page.goto(siteUrl('site.test', `/article.html?token=${CANARIES.token_param as string}`));
  expect(await decisionFor(extension, page)).toMatchObject({ level: 'metadata_only', capped: true });
});

test('private pages leave no trace: nothing sent, nothing stored, no URL in any count', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  for (const url of [siteUrl('bank.test', '/'), siteUrl('mail.test', '/'), siteUrl('localhost', '/'), siteUrl('site.test', '/login.html')]) {
    await page.goto(url);
  }
  await expect
    .poll(async () => (await extension.request<Record<string, number>>('privacy/stats'))['private:starter_list'] ?? 0)
    .toBeGreaterThanOrEqual(4);

  const sent = await mock.sent();
  expect(sent.filter((r) => r.path.startsWith('/ext/v1/events') || r.path === '/ext/v1/content')).toEqual([]);
  expectNoCanaries(sent, allCanaries(), 'requests to the backend');
  expectNoCanaries(await extension.readIndexedDb(), allCanaries(), 'IndexedDB');
  expectNoCanaries(await extension.readStorage(), allCanaries(), 'chrome.storage');
  const stats = JSON.stringify(await extension.request('privacy/stats'));
  expect(stats).not.toMatch(/bank\.test|mail\.test|localhost|login/);
});

/**
 * Consent onboarding in real Chromium (plan module M08; extension spec §5): collection stays off
 * until Enable, Metadata only is preselected, and the worker never trusts a claim of page access.
 */
import type { Page } from '@playwright/test';
import { expect, test, type ExtensionHandle } from './support/fixtures';

async function openOnboarding(extension: ExtensionHandle): Promise<Page> {
  const page = await extension.context.newPage();
  await page.goto(extension.url('onboarding.html'));
  return page;
}

async function walkToEnable(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Start' }).click();
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('onboarding-account')).toHaveText('test.user@example.org', { timeout: 20_000 });
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByTestId('never-collected')).toContainText('Passwords, form fields');
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByRole('radio', { name: /Metadata only/ })).toBeChecked();
  await expect(page.getByRole('radio', { name: /Full processing/ })).not.toBeChecked();
  await page.getByRole('button', { name: 'Continue' }).click();
  const boxes = page.getByTestId('starter-categories').getByRole('checkbox');
  await expect(boxes).toHaveCount(6);
  for (const box of await boxes.all()) await expect(box).toBeChecked();
  await page.getByRole('button', { name: 'Continue' }).click();
}

async function consentRecord(extension: ExtensionHandle): Promise<Record<string, unknown> | undefined> {
  return (await extension.readStorage()).local.consent as Record<string, unknown> | undefined;
}

async function send(extension: ExtensionHandle, type: string, payload: Record<string, unknown> = {}): Promise<unknown> {
  const page = await extension.openPopup();
  const response = await page.evaluate(
    ([t, p]) =>
      (globalThis as unknown as { chrome: { runtime: { sendMessage(m: unknown): Promise<unknown> } } }).chrome.runtime.sendMessage({
        kind: 'autonoetic/request',
        type: t,
        payload: p,
      }),
    [type, payload] as const,
  );
  await page.close();
  return response;
}

test('onboarding opens on install with collection off', async ({ context, extension }) => {
  await extension.serviceWorker();
  await expect.poll(() => context.pages().some((p) => p.url() === extension.url('onboarding.html'))).toBe(true);
  const page = context.pages().find((p) => p.url() === extension.url('onboarding.html'))!;
  await expect(page.getByTestId('onboarding-collection')).toHaveText('Collection off');
});

test('the full flow enables collection with Metadata only and a consent epoch', async ({ extension, mock }) => {
  const page = await openOnboarding(extension);
  await walkToEnable(page);
  const before = Date.now();
  await page.getByRole('button', { name: 'Enable collection' }).click();
  await expect(page.getByTestId('onboarding-mode')).toContainText('Metadata only');
  await expect(page.getByTestId('connection-test')).toHaveText('Connected to Autonoetic.');
  await expect(page.getByTestId('onboarding-collection')).toHaveText('Collection on');

  const consent = await consentRecord(extension);
  expect(consent).toMatchObject({ state: 'enabled', startingMode: 'metadata_only', consentVersion: 'ext-consent-1' });
  expect(consent?.consentEpoch as number).toBeGreaterThanOrEqual(before - 1000);
  expect(consent?.starterCategories).toHaveLength(6);

  const popup = await extension.openPopup();
  await expect(popup.getByTestId('collection-status')).toHaveText('Collection on');
  expect((await mock.sent()).some((r) => r.path === '/ext/v1/devices/register-check' && r.status === 200)).toBe(true);
});

test('leaving onboarding without Enable keeps collection off and sends no events', async ({ context, extension, mock }) => {
  const page = await openOnboarding(extension);
  await walkToEnable(page);
  await page.getByRole('button', { name: 'Not now' }).click();
  await expect(page.getByTestId('onboarding-collection')).toHaveText('Collection off');
  expect((await consentRecord(extension))?.state).toBe('signed_in');

  const browsing = await context.newPage();
  await browsing.goto('http://site.test:8791/article.html');
  await browsing.waitForTimeout(500);
  const sent = await mock.sent();
  expect(sent.filter((r) => r.path.startsWith('/ext/v1/events') || r.path === '/ext/v1/content')).toEqual([]);
  const popup = await extension.openPopup();
  await expect(popup.getByTestId('collection-status')).toHaveText('Collection off');
});

test('the worker downgrades an unbacked claim of full processing to metadata-only', async ({ extension }) => {
  const popup = await extension.openPopup();
  await popup.getByRole('button', { name: 'Sign in' }).click();
  await expect(popup.getByTestId('account-email')).toBeVisible({ timeout: 20_000 });
  await send(extension, 'consent/beginReview');
  const result = (await send(extension, 'consent/enable', { mode: 'full', starterCategories: [] })) as {
    ok: boolean;
    result: { startingMode: string; collecting: boolean };
  };
  expect(result.ok).toBe(true);
  expect(result.result).toMatchObject({ startingMode: 'metadata_only', collecting: true });
});

test('enabling is refused before sign-in, and signing out turns collection off', async ({ extension }) => {
  const refused = (await send(extension, 'consent/enable', { mode: 'metadata_only', starterCategories: [] })) as { ok: boolean };
  expect(refused.ok).toBe(false);

  const page = await openOnboarding(extension);
  await walkToEnable(page);
  await page.getByRole('button', { name: 'Enable collection' }).click();
  await expect(page.getByTestId('onboarding-collection')).toHaveText('Collection on');

  const popup = await extension.openPopup();
  await popup.getByRole('button', { name: 'Sign out' }).click();
  await expect(popup.getByTestId('collection-status')).toHaveText('Collection off');
  expect((await consentRecord(extension))?.state).toBe('installed_off');
});

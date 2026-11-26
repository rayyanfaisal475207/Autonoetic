/**
 * Sign-in in real Chromium against the mock backend (plan module M07): chrome.identity PKCE flow,
 * token storage, no token in any page, sign-out with revocation, and a revoked device.
 */
import type { Page } from '@playwright/test';
import { expect, test, type ExtensionHandle } from './support/fixtures';

async function signIn(popup: Page): Promise<void> {
  await popup.getByRole('button', { name: 'Sign in' }).click();
  await expect(popup.getByTestId('account-email')).toHaveText('test.user@example.org', { timeout: 20_000 });
}

async function sendFromExtensionPage(extension: ExtensionHandle, type: string): Promise<unknown> {
  const page = await extension.openPopup();
  const response = await page.evaluate(
    (requestType) =>
      (globalThis as unknown as { chrome: { runtime: { sendMessage(m: unknown): Promise<unknown> } } }).chrome.runtime.sendMessage({
        kind: 'autonoetic/request',
        type: requestType,
        payload: {},
      }),
    type,
  );
  await page.close();
  return response;
}

test('signs in with PKCE through chrome.identity and shows the account', async ({ extension, mock }) => {
  const popup = await extension.openPopup();
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  await signIn(popup);

  const { local, session } = await extension.readStorage();
  const install = local.install as { installId: string };
  expect(local.auth).toMatchObject({ accountEmail: 'test.user@example.org' });
  expect(session.accessToken).toMatchObject({ token: expect.any(String) });

  const sent = await mock.sent();
  const authorize = sent.find((r) => r.path === '/ext/v1/oauth/authorize');
  expect(new URLSearchParams(authorize?.query).get('code_challenge_method')).toBe('S256');
  const token = sent.find((r) => r.path === '/ext/v1/oauth/token');
  expect(token?.body).toMatchObject({
    grant_type: 'authorization_code',
    install_id: install.installId,
    contract_version: '1.0.0',
    redirect_uri: `https://${extension.id}.chromiumapp.org/cb`,
  });
  // The compatibility check runs once signed in.
  expect(sent.some((r) => r.path === '/ext/v1/compat' && r.status === 200)).toBe(true);
});

test('tokens never reach a page', async ({ extension }) => {
  const popup = await extension.openPopup();
  await signIn(popup);
  const { local, session } = await extension.readStorage();
  const refresh = (local.auth as { refreshToken: string }).refreshToken;
  const access = (session.accessToken as { token: string }).token;
  const html = await popup.content();
  expect(html).not.toContain(refresh);
  expect(html).not.toContain(access);
  const status = JSON.stringify(await sendFromExtensionPage(extension, 'status/get'));
  expect(status).not.toContain(refresh);
  expect(status).not.toContain(access);
});

test('sign-out revokes the session on the backend and forgets it locally', async ({ extension, mock }) => {
  const popup = await extension.openPopup();
  await signIn(popup);
  await popup.getByRole('button', { name: 'Sign out' }).click();
  await expect(popup.getByRole('button', { name: 'Sign in' })).toBeVisible();
  const { local, session } = await extension.readStorage();
  expect(local.auth).toBeUndefined();
  expect(session.accessToken).toBeUndefined();
  const inspection = await mock.inspect();
  expect(inspection.requests.some((r) => r.path === '/ext/v1/oauth/revoke' && r.status === 204)).toBe(true);
  expect((inspection.token_families as { revoked: boolean }[]).every((f) => f.revoked)).toBe(true);
});

test('a revoked device is signed out', async ({ extension, mock }) => {
  const popup = await extension.openPopup();
  await signIn(popup);
  expect(await sendFromExtensionPage(extension, 'auth/connectionTest')).toEqual({ ok: true, result: { connected: true } });

  await mock.setState({ device_status: 'revoked' });
  expect(await sendFromExtensionPage(extension, 'auth/connectionTest')).toEqual({ ok: true, result: { connected: false } });
  const { local } = await extension.readStorage();
  expect(local.auth).toBeUndefined();
});

test('a fresh install still contacts nothing before sign-in', async ({ extension, mock }) => {
  const popup = await extension.openPopup();
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  await popup.waitForTimeout(1000);
  expect(await mock.sent()).toEqual([]);
});

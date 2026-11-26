/**
 * Config, rule sync and commands in real Chromium against the mock (plan module M15; INV-6).
 */
import { expect, test } from './support/fixtures';

const remoteRule = (pattern: string, level: string, n: number) => ({
  rule_id: `00000000-0000-4000-8000-00000000000${n}`,
  scope: 'site',
  pattern_normalized: pattern,
  level,
  origin: 'user',
  author: 'web_app',
  updated_at: '2026-12-01T09:00:00Z',
});

test('config is fetched and rule changes reach the backend, without private page addresses', async ({ extension, mock }) => {
  await extension.enableCollection();
  await extension.request('privacy/setRule', { scope: 'site', level: 'private', pattern: 'news.example' });
  await extension.request('privacy/setRule', { scope: 'page', level: 'private', pattern: 'https://site.test/my-secret-page' });
  await extension.request('privacy/setRule', { scope: 'page', level: 'metadata_only', pattern: 'https://site.test/public-page' });
  await expect
    .poll(async () => ((await mock.inspect()).rules as { rules: { pattern_normalized: string }[] } | null)?.rules.map((r) => r.pattern_normalized).sort())
    .toEqual(['https://site.test/public-page', 'news.example']);
  const inspection = await mock.inspect();
  expect(JSON.stringify(inspection.requests)).not.toContain('my-secret-page');
  expect(inspection.requests.some((r) => r.path === '/ext/v1/config' && r.status === 200)).toBe(true);
});

test('a pause command from the web app is applied once and acknowledged', async ({ extension, mock }) => {
  await extension.enableCollection();
  const commandId = await mock.queueCommand({ type: 'pause_collection' });
  const popup = await extension.openPopup(); // opening the popup picks up commands
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  await expect.poll(async () => (await extension.request<{ state: string }>('consent/get')).state).toBe('paused');
  await expect.poll(async () => (await mock.inspect()).acked_commands).toEqual([commandId]);
});

test('remote rules tighten privacy at once but wait for the user to loosen it', async ({ extension, mock }) => {
  await extension.enableCollection();
  await mock.queueCommand({
    type: 'update_rules',
    rules: { rule_version: 3, rules: [remoteRule('tight.example', 'private', 1), remoteRule('loose.example', 'full', 2)] },
  });
  await extension.request('status/get'); // triggers the command poll
  await expect
    .poll(async () => (await extension.request<{ rules: { pattern: string }[] }>('privacy/listRules')).rules.map((r) => r.pattern))
    .toEqual(['tight.example']);

  const settings = await extension.context.newPage();
  await settings.goto(extension.url('options.html'));
  const pending = settings.getByTestId('pending-changes');
  await expect(pending).toContainText('loose.example');
  await expect(pending).toContainText('full processing');
  await settings.getByRole('button', { name: 'Apply change for loose.example' }).click();
  await expect(pending).toHaveCount(0);
  const rules = await extension.request<{ rules: { pattern: string; level: string; author: string }[] }>('privacy/listRules');
  expect(rules.rules.map((r) => [r.pattern, r.level, r.author]).sort()).toEqual([
    ['loose.example', 'full', 'web_app'],
    ['tight.example', 'private', 'web_app'],
  ]);
});

test('a revoke command signs the extension out', async ({ extension, mock }) => {
  await extension.enableCollection();
  await mock.queueCommand({ type: 'revoke' });
  await extension.request('status/get');
  await expect.poll(async () => (await extension.request<{ account: { signedIn: boolean } }>('status/get')).account.signedIn).toBe(false);
  expect((await extension.request<{ state: string }>('consent/get')).state).toBe('installed_off');
});

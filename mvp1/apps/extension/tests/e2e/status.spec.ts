/**
 * Failures and sync status in real Chromium against every mock fault (plan module M25): each
 * fault shows its own message and safe action, the popup shows the most severe one as a banner,
 * the Status tab lists them, and no failure path changes privacy settings.
 */
import { expect, siteUrl, test, type ExtensionHandle, type MockBackend } from './support/fixtures';

interface FailuresView {
  failures: { kind: string; action: string; title: string; message: string }[];
  queue: { pending: number; failed: number };
}

async function sendOneEventWith(extension: ExtensionHandle, mock: MockBackend, fault: string | null, times = 5): Promise<void> {
  await extension.enableCollection();
  await extension.openControlPage();
  const page = await extension.context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length).toBe(1);
  if (fault) await mock.queueFault(fault, { endpoint: 'events:batch', times });
  await extension.quietRequest('test/releaseEvents');
  await extension.quietRequest('status/get'); // flush
}

const CASES: [fault: string, kind: string, action: string][] = [
  ['unavailable', 'offline', 'retry'],
  ['server_error', 'server_error', 'retry'],
  ['rate_limited', 'rate_limited', 'retry'],
  ['validation', 'items_rejected', 'none'],
  ['payload_too_large', 'items_rejected', 'none'],
  ['tombstoned', 'send_failed', 'retry'],
  ['contract_unsupported', 'update_required', 'update'],
  ['device_revoked', 'device_revoked', 'sign_in'],
  ['consent_withdrawn', 'consent_withdrawn', 'sign_in'],
];

for (const [fault, kind, action] of CASES) {
  test(`mock fault "${fault}" shows ${kind} with the ${action} action, and changes no privacy setting`, async ({ extension, mock }) => {
    await sendOneEventWith(extension, mock, null); // one event goes through cleanly first
    const rulesBefore = await extension.request('privacy/listRules');
    // A second visit gives the faulty request something to carry.
    const page = await extension.context.newPage();
    await page.goto(siteUrl('site.test', '/short.html'));
    await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length).toBeGreaterThanOrEqual(1);
    await mock.queueFault(fault, { endpoint: 'events:batch', times: 5 });
    await extension.quietRequest('test/releaseEvents');
    await extension.quietRequest('status/get');
    await expect
      .poll(async () => (await extension.quietRequest<FailuresView>('status/failures')).failures.map((f) => [f.kind, f.action])[0])
      .toEqual([kind, action]);
    const [failure] = (await extension.quietRequest<FailuresView>('status/failures')).failures;
    expect(failure!.title.length).toBeGreaterThan(0);
    expect(failure!.message.length).toBeGreaterThan(0);
    expect(await extension.request('privacy/listRules')).toEqual(rulesBefore);
  });
}

test('an expired token is refreshed without any failure to show', async ({ extension, mock }) => {
  await sendOneEventWith(extension, mock, 'unauthorized', 1); // one 401: the token is refreshed and the call retried
  await expect.poll(async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch' && r.status === 200).length).toBe(1);
  expect((await extension.quietRequest<FailuresView>('status/failures')).failures).toEqual([]);
});

test('the popup shows the most severe failure as one banner with its action; the Status tab lists all', async ({ extension, mock }) => {
  await sendOneEventWith(extension, mock, 'unavailable', 1); // down once, then back
  await expect.poll(async () => (await extension.quietRequest<FailuresView>('status/failures')).failures[0]?.kind).toBe('offline');

  const popup = await extension.openPopup();
  const banner = popup.getByTestId('failure-banner');
  await expect(banner).toHaveAttribute('data-kind', 'offline');
  await expect(banner).toContainText('Can’t reach Autonoetic');
  await expect(banner.getByRole('button', { name: 'Retry now' })).toBeVisible();

  const options = await extension.context.newPage();
  await options.goto(extension.url('options.html'));
  await options.getByRole('button', { name: 'Status' }).click();
  await expect(options.getByTestId('failure').first()).toHaveAttribute('data-kind', 'offline');
  await expect(options.getByTestId('queue-pending')).toHaveText('1');
  await expect(options.getByTestId('server-status')).toBeVisible();

  // Retry once the backend is reachable again: the failure clears.
  await options.getByRole('button', { name: 'Retry now' }).click();
  await expect(options.getByTestId('no-failures')).toBeVisible({ timeout: 15_000 });
});

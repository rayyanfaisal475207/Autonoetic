/**
 * Reliability drills against the mock (plan module M29). Each prints one `DRILL {...}` line;
 * the outcomes are recorded in extension/evidence/reliability.md.
 *
 * Long outages are compressed: a fault is queued for a number of calls and "Retry now" brings
 * each backed-off attempt forward, so hours of backoff are replayed in seconds with the same
 * attempt counts and the same final behaviour.
 */
import { expect, siteUrl, test, type ExtensionHandle, type MockBackend } from '../e2e/support/fixtures';

function report(name: string, values: Record<string, unknown>): void {
  console.log(`DRILL ${JSON.stringify({ name, ...values })}`);
}

async function queueOf(extension: ExtensionHandle): Promise<{ kind: string; state: string; attempts: number }[]> {
  return ((await extension.readIndexedDb()).autonoetic?.queue ?? []) as never;
}

async function acceptedEventIds(mock: MockBackend): Promise<string[]> {
  return (await mock.sent())
    .filter((r) => r.path === '/ext/v1/events:batch' && r.status === 200)
    .flatMap((r) => (r.body as { events: { event_id: string }[] }).events.map((e) => e.event_id));
}

async function visit(extension: ExtensionHandle, paths: string[]): Promise<void> {
  const page = await extension.context.newPage();
  for (const path of paths) await page.goto(siteUrl('site.test', path));
  await expect.poll(async () => (await queueOf(extension)).filter((q) => q.kind === 'metadata').length).toBe(paths.length);
}

test('offline for a long time: nothing is lost, nothing is sent twice, the worker can be killed meanwhile', async ({ extension, mock }) => {
  await extension.enableCollection();
  await visit(extension, ['/article.html', '/short.html', '/spa/']);
  await mock.queueFault('unavailable', { endpoint: 'events:batch', times: 4 });
  await extension.request('test/releaseEvents');
  for (let attempt = 1; attempt <= 4; attempt += 1) {
    await extension.request('transport/retry');
    if (attempt === 2) await extension.killServiceWorker();
  }
  const waiting = await queueOf(extension);
  expect(waiting.filter((q) => q.kind === 'metadata').every((q) => q.state === 'pending' && q.attempts === 4)).toBe(true);
  await extension.request('transport/retry'); // the network is back
  await expect.poll(async () => (await queueOf(extension)).length).toBe(0);
  const ids = await acceptedEventIds(mock);
  report('offline', { failedAttempts: 4, workerKills: 1, delivered: ids.length, unique: new Set(ids).size });
  expect(ids).toHaveLength(3);
  expect(new Set(ids).size).toBe(3);
});

test('repeated worker kills while browsing: every session is kept once and delivered once', async ({ extension, mock }) => {
  await extension.enableCollection();
  await extension.serviceWorkerRunning();
  const page = await extension.context.newPage();
  const paths = ['/article.html', '/short.html', '/spa/', '/inject.html', '/changing.html'];
  for (const path of paths) {
    await page.goto(siteUrl('site.test', path));
    await extension.killServiceWorker();
  }
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(paths.length);
  await extension.request('test/releaseEvents');
  await extension.request('status/get');
  await expect.poll(() => acceptedEventIds(mock).then((ids) => ids.length)).toBe(paths.length);
  const ids = await acceptedEventIds(mock);
  report('worker_kills', { kills: paths.length, sessions: paths.length, delivered: ids.length, unique: new Set(ids).size });
  expect(new Set(ids).size).toBe(paths.length);
});

test('a revoked device: signed out, unsent items removed, the reason shown, nothing broadened', async ({ extension, mock }) => {
  await extension.enableCollection();
  await visit(extension, ['/article.html']);
  const rulesBefore = await extension.request('privacy/listRules');
  await mock.setState({ device_status: 'revoked' });
  await extension.request('test/releaseEvents');
  await extension.request('status/get');
  await expect.poll(async () => (await extension.request<{ account: { signedIn: boolean } }>('status/get')).account.signedIn).toBe(false);
  const failures = (await extension.quietRequest<{ failures: { kind: string; action: string }[] }>('status/failures')).failures;
  expect(failures[0]).toMatchObject({ kind: 'device_revoked', action: 'sign_in' });
  expect((await queueOf(extension)).length).toBe(0);
  expect(await extension.request('privacy/listRules')).toEqual(rulesBefore);
  report('revoked_device', { signedOut: true, queueAfter: 0, failure: failures[0]?.kind });
});

test('a long run of server errors: bounded attempts, a visible failure, then delivered once on retry', async ({ extension, mock }) => {
  await extension.enableCollection();
  await visit(extension, ['/article.html']);
  await extension.openControlPage(); // quiet requests: opening a popup page would flush once more
  // More errors than attempts: the one-minute flush alarm may add an attempt of its own at any
  // time, so the drill must not depend on exactly how many sends happen.
  await mock.queueFault('server_error', { endpoint: 'events:batch', times: 8 });
  await extension.quietRequest('test/releaseEvents');
  let item: { state: string; attempts: number } | undefined;
  for (let attempt = 1; attempt <= 8 && item?.state !== 'failed'; attempt += 1) {
    await extension.quietRequest('transport/retry');
    [item] = await queueOf(extension);
  }
  expect(item).toMatchObject({ state: 'failed', attempts: 5 }); // bounded: gave up after exactly 5
  const failures = (await extension.quietRequest<{ failures: { kind: string }[] }>('status/failures')).failures.map((f) => f.kind);
  expect(failures).toContain('queue_failed');
  // "Retry now" until the outage is over (the remaining injected errors are used up first).
  await expect
    .poll(
      async () => {
        await extension.quietRequest('transport/retry');
        return (await queueOf(extension)).length;
      },
      { timeout: 30_000 },
    )
    .toBe(0);
  const ids = await acceptedEventIds(mock);
  report('server_errors', { attemptsBeforeGivingUp: 5, failureShown: true, deliveredAfterRetry: ids.length });
  expect(ids).toHaveLength(1);
});

test('a rule tightened with 200 items queued: none of them is sent', async ({ extension, mock }) => {
  test.setTimeout(240_000);
  await extension.enableCollection();
  const page = await extension.context.newPage();
  for (let i = 0; i < 200; i += 1) await page.goto(siteUrl('site.test', `/short.html?n=${i}`));
  await expect.poll(async () => (await queueOf(extension)).filter((q) => q.kind === 'metadata').length, { timeout: 30_000 }).toBe(200);
  await extension.request('privacy/setRule', { scope: 'site', level: 'private', pattern: 'site.test' });
  await extension.request('test/releaseEvents');
  await extension.request('status/get');
  await expect.poll(async () => (await queueOf(extension)).length).toBe(0);
  const sent = (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch');
  report('rule_tightened', { queued: 200, sentAfterRule: sent.length });
  expect(sent).toEqual([]);
});

test('a contract mismatch: nothing more is sent, nothing is lost, "Update" is shown', async ({ extension, mock }) => {
  await extension.enableCollection();
  await visit(extension, ['/article.html', '/short.html']);
  await mock.queueFault('contract_unsupported', { endpoint: 'events:batch', times: 1 });
  await extension.request('test/releaseEvents');
  await extension.request('status/get');
  await expect.poll(async () => (await extension.quietRequest<{ failures: { kind: string }[] }>('status/failures')).failures[0]?.kind).toBe('update_required');
  await extension.request('transport/retry');
  const sentAfter = (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch');
  expect(sentAfter).toHaveLength(1); // only the refused attempt
  expect((await queueOf(extension)).filter((q) => q.kind === 'metadata')).toHaveLength(2); // kept for the updated version
  report('contract_mismatch', { requestsAfterRefusal: 0, keptQueued: 2, shown: 'update_required' });
});

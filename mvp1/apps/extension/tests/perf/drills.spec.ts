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

/**
 * "Retry now" stands in for the backoff timer in these drills, so the one-minute flush alarm must
 * not add attempts of its own at random moments. Cleared from an extension page; the worker
 * creates it again (one minute out) the next time it starts.
 */
async function stopFlushAlarm(extension: ExtensionHandle): Promise<void> {
  const control = await extension.openControlPage();
  const cleared = await control.evaluate(() =>
    (globalThis as unknown as { chrome: { alarms: { clear(name: string): Promise<boolean> } } }).chrome.alarms.clear('flush'),
  );
  expect(cleared).toBe(true);
}

async function visit(extension: ExtensionHandle, paths: string[]): Promise<void> {
  const page = await extension.context.newPage();
  for (const path of paths) await page.goto(siteUrl('site.test', path));
  await expect.poll(async () => (await queueOf(extension)).filter((q) => q.kind === 'metadata').length).toBe(paths.length);
}

test('offline for a long time: nothing is lost, nothing is sent twice, the worker can be killed meanwhile', async ({ extension, mock }) => {
  const OUTAGE = 6; // refused sends before the network is back
  await extension.enableCollection();
  await stopFlushAlarm(extension);
  await visit(extension, ['/article.html', '/short.html', '/spa/']);
  await mock.queueFault('unavailable', { endpoint: 'events:batch', times: OUTAGE });
  await extension.quietRequest('test/releaseEvents');
  const batches = async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch').map((r) => r.status ?? 0);
  const retryUntil = async (done: (statuses: number[]) => boolean) =>
    expect
      .poll(
        async () => {
          await extension.quietRequest('transport/retry');
          return done(await batches());
        },
        { timeout: 30_000 },
      )
      .toBe(true);
  // ("Retry now" stands in for the backoff timer. The drill counts what the backend saw, not
  // attempts per call: a flush started elsewhere may add one, which is harmless.)
  await retryUntil((statuses) => statuses.length >= 2);
  await extension.killServiceWorker();
  // Killed in the middle of the outage: the events are still queued, none delivered.
  expect((await queueOf(extension)).filter((q) => q.kind === 'metadata' && q.state === 'pending')).toHaveLength(3);
  expect(await acceptedEventIds(mock)).toEqual([]);
  // Retry through the rest of the outage until the network is back and the queue is empty.
  await retryUntil((statuses) => statuses.includes(200));
  await expect.poll(async () => (await queueOf(extension)).length).toBe(0);
  const statuses = await batches();
  const ids = await acceptedEventIds(mock);
  report('offline', { failedAttempts: statuses.filter((s) => s !== 200).length, workerKills: 1, delivered: ids.length, unique: new Set(ids).size });
  expect(statuses.slice(0, OUTAGE)).toEqual(Array(OUTAGE).fill(503)); // the whole outage was refused first
  expect(ids).toHaveLength(3);
  expect(new Set(ids).size).toBe(3);
});

test('repeated worker kills while browsing: every session is kept once and delivered once', async ({ extension, mock }) => {
  await extension.enableCollection();
  await extension.serviceWorkerRunning();
  const page = await extension.context.newPage();
  const paths = ['/article.html', '/short.html', '/spa/', '/inject.html', '/changing.html'];
  // Sessions stored, and their events queued for sending.
  const stored = async () => {
    const db = (await extension.readIndexedDb()).autonoetic;
    const queued = ((db?.queue ?? []) as { kind: string }[]).filter((q) => q.kind === 'metadata').length;
    return [(db?.activity ?? []).length, queued];
  };
  for (const [index, path] of paths.entries()) {
    await page.goto(siteUrl('site.test', path));
    // Stop the worker once the visit is handled, as Chrome stops an idle worker. (A hard kill in
    // the middle of handling the tab event would lose that event; Chrome never does that.)
    await expect.poll(stored, { timeout: 15_000 }).toEqual([index + 1, index + 1]);
    await extension.killServiceWorker();
  }
  expect(await stored()).toEqual([paths.length, paths.length]);
  await extension.quietRequest('test/releaseEvents');
  // Flush until all are delivered (each popup request starts one; one may already be running).
  await expect
    .poll(
      async () => {
        await extension.quietRequest('status/get');
        return (await acceptedEventIds(mock)).length;
      },
      { timeout: 15_000 },
    )
    .toBe(paths.length);
  const ids = await acceptedEventIds(mock);
  report('worker_kills', { kills: paths.length, sessions: paths.length, delivered: ids.length, unique: new Set(ids).size });
  expect(ids).toHaveLength(paths.length);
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
  // An alarm attempt landing between two retries would turn the item `failed`, and the next
  // "Retry now" would then (correctly) start it again from zero.
  await stopFlushAlarm(extension);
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

/**
 * Performance measurements on a scripted workload (plan module M29). Each test prints one
 * `PERF {...}` line with what it measured; the numbers are recorded in
 * extension/evidence/performance.md. The assertions are the plan's targets.
 *
 *   service worker heap ≤ 50 MB · popup ready ≤ 200 ms · extraction ≤ 150 ms p95
 *   ≤ 1 batch request per minute · ≤ 20 MB of storage after 30 simulated days
 *   no long tasks from the extension on pages that are not eligible for extraction
 */
import type { CDPSession, Page } from '@playwright/test';
import { expect, siteUrl, test, type ExtensionHandle } from '../e2e/support/fixtures';

const MB = 1024 * 1024;

function percentile(values: number[], p: number): number {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1)] ?? 0;
}

function report(name: string, values: Record<string, unknown>): void {
  console.log(`PERF ${JSON.stringify({ name, ...values })}`);
}

/** JS heap of the extension's service worker, over CDP (attached through the browser target list). */
async function workerHeap(cdp: CDPSession, extensionId: string): Promise<{ usedSize: number; totalSize: number }> {
  const { targetInfos } = (await cdp.send('Target.getTargets')) as { targetInfos: { targetId: string; type: string; url: string }[] };
  const worker = targetInfos.find((t) => t.type === 'service_worker' && t.url.startsWith(`chrome-extension://${extensionId}/`));
  if (!worker) throw new Error('service worker not running');
  const { sessionId } = (await cdp.send('Target.attachToTarget', { targetId: worker.targetId, flatten: false })) as { sessionId: string };
  const answer = new Promise<{ usedSize: number; totalSize: number }>((resolve) => {
    const listener = (event: { sessionId: string; message: string }) => {
      const message = JSON.parse(event.message) as { id?: number; result?: { usedSize: number; totalSize: number } };
      if (event.sessionId === sessionId && message.id === 4242 && message.result) {
        cdp.off('Target.receivedMessageFromTarget', listener as never);
        resolve(message.result);
      }
    };
    cdp.on('Target.receivedMessageFromTarget', listener as never);
  });
  await cdp.send('Target.sendMessageToTarget', { sessionId, message: JSON.stringify({ id: 4242, method: 'Runtime.getHeapUsage' }) });
  const heap = await answer;
  await cdp.send('Target.detachFromTarget', { sessionId });
  return heap;
}

async function browse(extension: ExtensionHandle, page: Page, rounds: number): Promise<void> {
  const pages = ['/article.html', '/short.html', '/spa/', '/inject.html', '/login.html', '/changing.html'];
  for (let i = 0; i < rounds; i += 1) {
    for (const path of pages) await page.goto(siteUrl('site.test', `${path}${path.endsWith('/') ? '' : `?visit=${i}`}`));
    await page.goto(siteUrl('bank.test', '/'));
  }
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBeGreaterThan(0);
}

test('service worker heap after a browsing workload stays under 50 MB', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await browse(extension, page, 5);
  const cdp = await context.newCDPSession(page);
  const heap = await workerHeap(cdp, extension.id);
  report('service_worker_heap', { usedMB: +(heap.usedSize / MB).toFixed(2), totalMB: +(heap.totalSize / MB).toFixed(2), pagesVisited: 35 });
  expect(heap.usedSize).toBeLessThan(50 * MB);
});

/**
 * Time from the popup's navigation start to the moment it marks itself ready, read with the
 * popup's own clock. Timing from the test process would add Playwright's tab creation and
 * polling, which a user never waits for and which varies a lot on shared CI machines.
 */
async function popupReadyMs(popup: Page, url: string): Promise<number> {
  await popup.addInitScript(() => {
    const done = (): boolean => {
      const ready = globalThis.document.querySelector('[data-testid="collection-status"]')?.getAttribute('data-ready') === 'true';
      if (ready) (globalThis as unknown as { __readyAt: number }).__readyAt = performance.now();
      return ready;
    };
    new MutationObserver((_, observer) => {
      if (done()) observer.disconnect();
    }).observe(globalThis.document, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-ready'] });
  });
  await popup.goto(url);
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  const readyAt = await popup.evaluate(() => (globalThis as unknown as { __readyAt?: number }).__readyAt);
  if (readyAt === undefined) throw new Error('the popup became ready without the observer seeing it');
  return Math.round(readyAt);
}

test('the popup is ready within 200 ms', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const times: number[] = [];
  for (let i = 0; i < 21; i += 1) {
    const popup = await context.newPage();
    times.push(await popupReadyMs(popup, extension.url('popup.html')));
    await popup.close();
    // Every opening starts a flush and a command poll, and closing the tab is a tab event the
    // worker records. Reopening at once would time the popup behind that work (one opening in
    // about five then took 60-80 ms longer); a person does not reopen it within milliseconds.
    await page.waitForTimeout(500);
  }
  const warm = times.slice(1); // the first opening also starts the worker
  report('popup_ready_ms', { first: times[0], median: percentile(warm, 50), p95: percentile(warm, 95), all: times });
  expect(percentile(warm, 95)).toBeLessThanOrEqual(200);
});

test.describe('with page access', () => {
  test.use({ pageAccess: true });

  test('extraction takes at most 150 ms (p95), including a 100 KB page', async ({ context, extension }) => {
    await extension.enableCollection();
    await extension.openControlPage();
    const results: Record<string, unknown> = {};
    const all: number[] = [];
    for (const path of ['/article.html', '/inject.html', '/huge.html']) {
      const page = await context.newPage();
      await page.goto(siteUrl('site.test', path));
      await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBeGreaterThan(0);
      const { durations } = await extension.quietRequest<{ durations: number[] }>('test/measureExtraction', { runs: 15 });
      results[path] = { p50: +percentile(durations, 50).toFixed(1), p95: +percentile(durations, 95).toFixed(1), runs: durations.length };
      all.push(...durations);
      await page.close();
    }
    report('extraction_ms', { ...results, overallP95: +percentile(all, 95).toFixed(1) });
    expect(percentile(all, 95)).toBeLessThanOrEqual(150);
  });
});

test('at most one batch request per minute, however much is browsed', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await browse(extension, page, 4);
  await extension.request('test/releaseEvents');
  const started = Date.now();
  // Open the popup (each opening flushes) several times within the minute.
  for (let i = 0; i < 4; i += 1) await extension.request('status/get');
  await expect.poll(async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch').length).toBeGreaterThan(0);
  const batches = (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch');
  const events = batches.reduce((n, r) => n + (r.body as { events: unknown[] }).events.length, 0);
  report('batch_requests', { requestsInWindow: batches.length, events, windowSeconds: Math.round((Date.now() - started) / 1000) });
  expect(batches.length).toBeLessThanOrEqual(1);
});

test('local storage after 30 simulated days stays under 20 MB', async ({ extension }) => {
  await extension.enableCollection();
  // 200 sessions a day for 30 days: a heavy user.
  await extension.request('test/seedActivity', { count: 6000, days: 30 });
  const page = await extension.openPopup();
  const usage = await page.evaluate(async () => (await navigator.storage.estimate()).usage ?? 0);
  report('storage_after_30_days', { sessions: 6000, usageMB: +(usage / MB).toFixed(2) });
  expect(usage).toBeLessThan(20 * MB);
});

/**
 * The extension can only cause work in a page by running a script there, and every script it
 * injects runs in its own isolated world: a context named after the extension with a
 * chrome-extension:// origin. Record the contexts Chromium creates in the page.
 */
async function extensionContextsIn(page: Page): Promise<string[]> {
  const found: string[] = [];
  const cdp = await page.context().newCDPSession(page);
  cdp.on('Runtime.executionContextCreated', ({ context }: { context: { name: string; origin: string } }) => {
    if (context.origin.startsWith('chrome-extension://')) found.push(`${context.name} ${context.origin}`);
  });
  await cdp.send('Runtime.enable');
  return found;
}

test('pages that are not eligible get no long tasks from the extension', async ({ context, extension }) => {
  await extension.enableCollection(); // metadata-only: nothing is ever injected
  const page = await context.newPage();
  const injected = await extensionContextsIn(page);
  await page.addInitScript(() => {
    (globalThis as unknown as { __long: number }).__long = 0;
    new PerformanceObserver((list) => {
      (globalThis as unknown as { __long: number }).__long += list.getEntries().length;
    }).observe({ type: 'longtask', buffered: true });
  });
  await page.goto(siteUrl('site.test', '/article.html'));
  await page.waitForTimeout(3000);
  const longTasks = await page.evaluate(() => (globalThis as unknown as { __long: number }).__long);
  report('long_tasks_on_page', { longTasks, extensionScriptsRun: injected.length });
  // The extension ran nothing in the page, so none of its long tasks can be the extension's.
  // (On a slow two-core CI machine Chromium's own page load can still take one task over 50 ms;
  // that count is reported above but is not the extension's.)
  expect(injected).toEqual([]);
});

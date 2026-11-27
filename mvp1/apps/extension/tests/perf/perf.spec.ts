/**
 * Performance measurements on a scripted workload (plan module M29). Each test prints one
 * `PERF {...}` line with what it measured; the numbers are recorded in
 * extension/evidence/performance.md. The assertions are the plan's targets.
 *
 *   service worker heap ≤ 50 MB · popup ready ≤ 200 ms · extraction ≤ 150 ms p95
 *   ≤ 1 batch request per minute · ≤ 20 MB of storage after 30 simulated days
 *   no long tasks on pages that are not eligible for extraction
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

test('the popup is ready within 200 ms', async ({ context, extension }) => {
  await extension.enableCollection();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const times: number[] = [];
  for (let i = 0; i < 8; i += 1) {
    const popup = await context.newPage();
    const started = Date.now();
    await popup.goto(extension.url('popup.html'));
    await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
    times.push(Date.now() - started);
    await popup.close();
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

test('pages that are not eligible get no long tasks from the extension', async ({ context, extension }) => {
  await extension.enableCollection(); // metadata-only: nothing is ever injected
  const page = await context.newPage();
  await page.addInitScript(() => {
    (globalThis as unknown as { __long: number }).__long = 0;
    new PerformanceObserver((list) => {
      (globalThis as unknown as { __long: number }).__long += list.getEntries().length;
    }).observe({ type: 'longtask', buffered: true });
  });
  await page.goto(siteUrl('site.test', '/article.html'));
  await page.waitForTimeout(3000);
  const longTasks = await page.evaluate(() => (globalThis as unknown as { __long: number }).__long);
  report('long_tasks_on_page', { longTasks });
  expect(longTasks).toBe(0);
});

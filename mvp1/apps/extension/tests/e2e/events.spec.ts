/**
 * Metadata events in real Chromium against the mock backend (plan module M18; INV-2 re-run):
 * one event per visit session, nothing about private pages on the wire, and a worker stopped in
 * the middle of a flush retries with the same IDs and bytes, so nothing is counted twice.
 *
 * Session events wait until their 30-minute window closes; the local-build `test/releaseEvents`
 * hook makes them due now.
 */
import { canariesFor, expect, expectNoCanaries, siteUrl, test, type ExtensionHandle, type MockBackend, type RecordedRequest } from './support/fixtures';

interface WireEvent {
  event_id: string;
  normalized_url: string | null;
  url_id: string;
  visit_count_in_session: number;
  privacy_level: string;
}

const batches = async (mock: MockBackend): Promise<RecordedRequest[]> => (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch');

const eventsIn = (requests: RecordedRequest[]): WireEvent[] => requests.flatMap((r) => (r.body as { events: WireEvent[] }).events);

async function sendNow(extension: ExtensionHandle): Promise<void> {
  await extension.quietRequest('test/releaseEvents');
  await extension.quietRequest('status/get'); // opening the popup flushes the queue
}

test('one event per session reaches the backend, and none for private pages', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  const page = await context.newPage();
  const article = siteUrl('site.test', '/article.html');
  await page.goto(article);
  for (let i = 0; i < 3; i += 1) await page.reload();
  for (const url of [siteUrl('bank.test', '/'), siteUrl('mail.test', '/'), siteUrl('site.test', '/login.html')]) await page.goto(url);
  await page.goto(siteUrl('site.test', '/short.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length).toBe(2);

  await sendNow(extension);
  await expect.poll(async () => eventsIn(await batches(mock)).length).toBe(2);
  const sent = eventsIn(await batches(mock));
  expect(sent.map((e) => e.normalized_url).sort()).toEqual([article, siteUrl('site.test', '/short.html')]);
  expect(sent.every((e) => e.visit_count_in_session === 1 && e.privacy_level === 'metadata_only')).toBe(true);
  expect((await batches(mock)).every((r) => r.status === 200)).toBe(true);

  // INV-2 with real sending: nothing of the private pages anywhere.
  const privateCanaries = canariesFor('bank', 'mail', 'login');
  expectNoCanaries(await mock.sent(), privateCanaries, 'requests to the backend');
  expectNoCanaries(await extension.readIndexedDb(), privateCanaries, 'IndexedDB');
  expect(JSON.stringify(await mock.sent())).not.toMatch(/bank\.test|mail\.test|login\.html/);
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length).toBe(0);
});

test('a worker stopped mid-flush retries with the same IDs and bytes', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await extension.serviceWorkerRunning(); // opens the CDP helper tab now
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await page.goto(siteUrl('site.test', '/short.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length).toBe(2);

  await mock.queueFault('latency:4000', { endpoint: 'events:batch', times: 1 });
  await sendNow(extension);
  await expect.poll(async () => (await batches(mock)).length).toBe(1); // the slow request has arrived
  await extension.killServiceWorker();

  // The mock finishes the first request on its own; the extension never saw the answer.
  await page.waitForTimeout(4_500);
  await extension.quietRequest('status/get'); // wakes the worker and flushes again
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length, { timeout: 15_000 }).toBe(0);

  const requests = await batches(mock);
  expect(requests.length).toBeGreaterThanOrEqual(2);
  const [first, ...retries] = requests;
  for (const retry of retries) {
    expect(retry.headers['idempotency-key']).toBe(first!.headers['idempotency-key']);
    expect(retry.body).toEqual(first!.body);
  }
  expect(new Set(eventsIn(requests).map((e) => e.event_id)).size).toBe(2);
});

/**
 * Transport wiring in real Chromium (plan module M10). Delivery itself is unit-tested against a
 * backend stand-in (src/transport/transport.test.ts) and end to end in events.spec.ts (M18).
 */
import { expect, siteUrl, test } from './support/fixtures';

test('the flush alarm is scheduled, and a session event waits for its window to close', async ({ context, extension, mock }) => {
  await extension.enableCollection();
  const popup = await extension.openPopup();
  const alarms = await popup.evaluate(async () =>
    (await (globalThis as unknown as { chrome: { alarms: { getAll(): Promise<{ name: string; periodInMinutes?: number }[]> } } }).chrome.alarms.getAll())
      .map((a) => [a.name, a.periodInMinutes])
      .sort(),
  );
  expect(alarms).toEqual([
    ['commands', 1],
    ['compat', 360],
    ['config', 360],
    ['flush', 1],
    ['heartbeat', 1],
    ['retention', 1440],
    ['scoring-context', 360],
  ]);

  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await page.waitForTimeout(500);
  // The visit queues its session event, which is not sent before the 30-minute window closes
  // (sending itself: events.spec.ts).
  expect(await extension.request('transport/status')).toEqual({
    pending: 1,
    failed: 0,
    droppedForCap: 0,
    lastSuccessAt: null,
    lastErrorCode: null,
    failures: {},
  });
  const sent = await mock.sent();
  expect(sent.filter((r) => r.path.startsWith('/ext/v1/events') || r.path === '/ext/v1/content')).toEqual([]);
});

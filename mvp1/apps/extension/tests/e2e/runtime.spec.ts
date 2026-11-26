/**
 * Runtime core in real Chromium (plan module M05): the popup reads its state from the service
 * worker through the message router, also after Chrome stopped the worker.
 */
import { expect, test } from './support/fixtures';

test('the popup gets its status from the service worker', async ({ extension }) => {
  const popup = await extension.openPopup();
  const status = popup.getByTestId('collection-status');
  await expect(status).toHaveAttribute('data-ready', 'true');
  await expect(status).toHaveText('Collection off');
  await expect(popup.getByText(/^Version \d+\.\d+\.\d+$/)).toBeVisible();
});

test('a stopped service worker wakes up to answer the popup', async ({ extension }) => {
  await extension.killServiceWorker();
  expect(await extension.serviceWorkerRunning()).toBe(false);
  const popup = await extension.openPopup();
  await expect(popup.getByTestId('collection-status')).toHaveAttribute('data-ready', 'true');
  expect(await extension.serviceWorkerRunning()).toBe(true);
});

test('web pages cannot message the service worker', async ({ context, extension }) => {
  await extension.serviceWorker();
  const page = await context.newPage();
  await page.goto('http://site.test:8791/article.html');
  const reachable = await page.evaluate(() => {
    const runtime = (globalThis as unknown as { chrome?: { runtime?: { sendMessage?: unknown } } }).chrome?.runtime;
    return typeof runtime?.sendMessage === 'function';
  });
  // No externally_connectable: the page has no messaging channel to the extension at all.
  expect(reachable).toBe(false);
});

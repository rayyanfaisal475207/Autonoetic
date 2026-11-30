/**
 * Active engagement in real Chromium (plan module M17; extension spec §8): time counts only for
 * the active tab of the focused window while the user is not idle, and survives the worker being
 * stopped. chrome.idle reports the whole machine's input, so the idle state is simulated through
 * the local-build `test/idle` hook (advanceIdle) and every test starts by setting it to active.
 */
import type { Page } from '@playwright/test';
import { expect, siteUrl, test, type ExtensionHandle } from './support/fixtures';

interface ActivityView {
  normalized_url: string;
  engagement_active_s: number;
}

async function activeSeconds(extension: ExtensionHandle, url: string): Promise<number> {
  const records = ((await extension.readIndexedDb()).autonoetic?.activity ?? []) as ActivityView[];
  return records.filter((r) => r.normalized_url === url).reduce((sum, r) => sum + r.engagement_active_s, 0);
}

/**
 * The credit is written when the next tab event closes the interval, and that event can be the
 * very page `readIndexedDb` opens. So wait until at least `min` seconds are recorded (the upper
 * bounds below still catch any over-counting).
 */
async function settledSeconds(extension: ExtensionHandle, url: string, min: number): Promise<number> {
  await expect.poll(() => activeSeconds(extension, url), { timeout: 10_000 }).toBeGreaterThanOrEqual(min);
  return activeSeconds(extension, url);
}

async function openAndFocus(page: Page, url: string): Promise<void> {
  await page.goto(url);
  await page.bringToFront();
}

const ARTICLE = siteUrl('site.test', '/article.html');
const SHORT = siteUrl('site.test', '/short.html');

test('only the active tab is credited, and only while it is active', async ({ context, extension }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await extension.advanceIdle('active'); // chrome.idle is system-wide: an untouched test machine is "idle"
  const article = await context.newPage();
  await openAndFocus(article, ARTICLE);
  await article.waitForTimeout(3_000);
  const short = await context.newPage();
  await openAndFocus(short, SHORT); // the article tab is now in the background
  await short.waitForTimeout(3_000);
  await article.bringToFront();

  const articleSeconds = await settledSeconds(extension, ARTICLE, 2);
  const shortSeconds = await settledSeconds(extension, SHORT, 2);
  expect(articleSeconds).toBeGreaterThanOrEqual(2);
  expect(articleSeconds).toBeLessThan(6); // the 3 s in the background were not counted
  expect(shortSeconds).toBeGreaterThanOrEqual(2);
  expect(shortSeconds).toBeLessThan(6);
});

test('idle time is not credited', async ({ context, extension }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await extension.advanceIdle('active'); // chrome.idle is system-wide: an untouched test machine is "idle"
  const page = await context.newPage();
  await openAndFocus(page, ARTICLE);
  await page.waitForTimeout(2_000);
  await extension.advanceIdle('locked');
  await page.waitForTimeout(6_000);
  await extension.advanceIdle('active');
  await page.waitForTimeout(2_000);
  const seconds = await settledSeconds(extension, ARTICLE, 3); // opening the reader tab ends the interval
  expect(seconds).toBeGreaterThanOrEqual(3);
  expect(seconds).toBeLessThan(7); // not the 10 s that passed
});

test('a stopped worker keeps the open interval (heartbeat rule)', async ({ context, extension }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await extension.advanceIdle('active'); // chrome.idle is system-wide: an untouched test machine is "idle"
  await extension.serviceWorkerRunning(); // opens the CDP helper tab now, not mid-scenario
  const page = await context.newPage();
  await openAndFocus(page, ARTICLE);
  await page.waitForTimeout(1_500);
  await extension.heartbeat();
  await extension.killServiceWorker();
  expect(await extension.serviceWorkerRunning()).toBe(false);
  await page.waitForTimeout(2_000);
  // Any tab event wakes the worker; the interval opened before the stop is credited in full.
  const seconds = await settledSeconds(extension, ARTICLE, 3);
  expect(seconds).toBeGreaterThanOrEqual(3);
  expect(seconds).toBeLessThan(10);
});

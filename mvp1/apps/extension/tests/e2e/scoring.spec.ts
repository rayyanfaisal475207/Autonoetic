/**
 * Scoring context in real Chromium against the mock backend (plan module M19): fetched after
 * sign-in, revalidated with If-None-Match (a 304 is not downloaded again), removed on sign-out.
 */
import { expect, test } from './support/fixtures';

test('the scoring context is fetched after sign-in, revalidated with 304, and removed on sign-out', async ({ extension, mock }) => {
  const contextRequests = async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/scoring-context');

  await extension.enableCollection();
  await expect.poll(async () => (await contextRequests()).some((r) => r.status === 200)).toBe(true);
  await expect.poll(async () => Boolean((await extension.readStorage()).local.scoringContext)).toBe(true);
  const etag = ((await extension.readStorage()).local.scoringContext as { etag: string }).etag;
  expect(etag).toMatch(/^"[0-9a-f]+"$/);

  // A worker restart fetches again, with the ETag: unchanged, so nothing is downloaded.
  await extension.killServiceWorker();
  await extension.request('status/get');
  await expect
    .poll(async () => (await contextRequests()).some((r) => r.status === 304 && r.headers['if-none-match'] === etag))
    .toBe(true);

  await extension.request('auth/signOut');
  await expect.poll(async () => (await extension.readStorage()).local.scoringContext).toBeUndefined();
});

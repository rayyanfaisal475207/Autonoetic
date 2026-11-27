/**
 * Local retention in real Chromium (plan module M28): the job runs at every worker start (a
 * browser closed for days catches up at once) and records counts only.
 */
import { expect, test } from './support/fixtures';

test('retention runs at startup and records counts only', async ({ extension }) => {
  await extension.serviceWorker();
  await expect.poll(async () => (await extension.readStorage()).local.retention).toMatchObject({
    removed: { activity: 0, diagnostics: 0, queue: 0, tombstones: 0 },
  });
  const report = (await extension.readStorage()).local.retention as { at: number; removed: Record<string, number> };
  expect(Object.keys(report).sort()).toEqual(['at', 'removed']);
});

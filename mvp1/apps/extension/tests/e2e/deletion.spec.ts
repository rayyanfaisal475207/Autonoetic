/**
 * Scoped deletion in real Chromium against the mock (plan module M26): every scope leaves no
 * local rows, the request reaches the backend and its status is followed to completed or
 * partially_failed (with a safe retry), deleting a site can also stop collecting it, and a deleted
 * page that is visited again is neither collected nor extracted.
 */
import { expect, siteUrl, test, type ExtensionHandle } from './support/fixtures';

async function activityCount(extension: ExtensionHandle): Promise<number> {
  return ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length;
}

async function openDelete(extension: ExtensionHandle) {
  const options = await extension.context.newPage();
  await options.goto(extension.url('options.html'));
  await options.getByRole('button', { name: 'Delete', exact: true }).click();
  return options;
}

async function visitTwo(extension: ExtensionHandle) {
  const page = await extension.context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await page.goto(siteUrl('site.test', '/short.html'));
  await expect.poll(() => activityCount(extension)).toBe(2);
  return page;
}

test('deleting a site: explained first, gone locally at once, followed to completed; can also stop collecting it', async ({ extension, mock }) => {
  await extension.enableCollection();
  await visitTwo(extension);
  const options = await openDelete(extension);
  await options.getByLabel('Site', { exact: true }).fill('site.test');
  await options.getByLabel('Also stop collecting this site').check();
  await options.getByRole('button', { name: 'Delete this site…' }).click();
  await expect(options.getByTestId('delete-summary')).toContainText('2 pages (2 visits) will be removed from this browser at once');
  await options.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click();
  await expect(options.getByRole('status')).toContainText('This site will not be collected any more.');
  expect(await activityCount(extension)).toBe(0);
  const { rules } = await extension.request<{ rules: { scope: string; pattern: string; level: string }[] }>('privacy/listRules');
  expect(rules).toEqual([expect.objectContaining({ scope: 'site', pattern: 'site.test', level: 'private' })]);

  await extension.request('status/get'); // flush: the request reaches the backend
  await expect.poll(async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/deletions').map((r) => (r.body as { scope: string; domain: string }).domain)).toEqual(['site.test']);
  await expect
    .poll(async () => (await extension.request<{ deletions: { state: string }[] }>('deletion/list')).deletions[0]?.state, { timeout: 15_000 })
    .toBe('completed');
  await options.reload();
  await options.getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(options.getByTestId('deletion-state').first()).toHaveText('Completed: removed everywhere');
});

test('the period and everything scopes leave no local rows', async ({ extension }) => {
  await extension.enableCollection();
  await visitTwo(extension);
  const now = Date.now();
  await extension.request('deletion/run', { scope: 'period', from: now - 60 * 60_000, to: now + 60_000 });
  expect(await activityCount(extension)).toBe(0);

  const page = await extension.context.newPage();
  await page.goto(siteUrl('site.test', '/spa/'));
  await expect.poll(() => activityCount(extension)).toBeGreaterThan(0);
  await extension.request('deletion/run', { scope: 'all' });
  const db = (await extension.readIndexedDb()).autonoetic ?? {};
  expect(db.activity).toEqual([]);
  expect((db.queue ?? []).every((q) => ['deletion', 'disconnect'].includes((q as { kind: string }).kind))).toBe(true);
});

test('a partially failed deletion is shown and can be retried safely', async ({ extension, mock }) => {
  await extension.enableCollection();
  await visitTwo(extension);
  await mock.setState({ deletion_outcome: 'partially_failed' });
  await extension.request('deletion/run', { scope: 'all' });
  await extension.request('status/get');
  await expect
    .poll(async () => (await extension.request<{ deletions: { state: string }[] }>('deletion/list')).deletions[0]?.state, { timeout: 15_000 })
    .toBe('partially_failed');
  expect((await extension.quietRequest<{ failures: { kind: string }[] }>('status/failures')).failures.map((f) => f.kind)).toContain('deletion_incomplete');

  const options = await openDelete(extension);
  await expect(options.getByTestId('deletion').first()).toHaveAttribute('data-state', 'partially_failed');
  await mock.setState({ deletion_outcome: 'completed' });
  await options.getByRole('button', { name: 'Retry' }).click();
  await expect(options.getByRole('status')).toHaveText('Asked your account to finish the deletion again.');
  await expect
    .poll(async () => (await extension.request<{ deletions: { state: string }[] }>('deletion/list')).deletions.map((d) => d.state), { timeout: 15_000 })
    .toEqual(['completed']);
  expect((await mock.sent()).filter((r) => r.path === '/ext/v1/deletions')).toHaveLength(2);
});

test.describe('with page access', () => {
  test.use({ pageAccess: true });

  test('a deleted page that is visited again is neither collected nor extracted', async ({ extension }) => {
    await extension.enableCollection();
    await extension.request('privacy/setRule', { scope: 'site', level: 'full', pattern: 'site.test' });
    const page = await extension.context.newPage();
    await page.goto(siteUrl('site.test', '/article.html'));
    await expect.poll(() => activityCount(extension)).toBe(1);
    const [record] = ((await extension.readIndexedDb()).autonoetic?.activity ?? []) as { url_id: string }[];
    await extension.request('deletion/run', { scope: 'item', urlId: record!.url_id });
    expect(await activityCount(extension)).toBe(0);

    await page.reload();
    await page.goto(siteUrl('site.test', '/article.html'));
    await extension.openControlPage();
    expect((await extension.quietRequest<{ outcomes: string[] }>('test/extractNow')).outcomes).toEqual([]);
    expect(await activityCount(extension)).toBe(0);
    const queue = ((await extension.readIndexedDb()).autonoetic?.queue ?? []) as { kind: string }[];
    expect(queue.filter((q) => q.kind === 'content' || q.kind === 'metadata')).toEqual([]);
  });
});

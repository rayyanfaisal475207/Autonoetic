/**
 * Disconnect in real Chromium against the mock (plan module M27): each of the three choices,
 * explained before confirming, stops this browser at once, reaches the account with its choice
 * (mock policy usable / excluded / delete_requested) and signs out; it finishes when the network
 * comes back; re-enabling imports nothing from before; the account's disconnect command runs the
 * same flow.
 */
import { expect, siteUrl, test, type ExtensionHandle, type MockBackend } from './support/fixtures';

async function collectOne(extension: ExtensionHandle) {
  await extension.enableCollection();
  const page = await extension.context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(1);
  return page;
}

async function disconnectFromSettings(extension: ExtensionHandle, title: RegExp) {
  const options = await extension.context.newPage();
  await options.goto(extension.url('options.html'));
  await options.getByRole('button', { name: 'Disconnect', exact: true }).click();
  await options.getByRole('radio', { name: title }).check();
  await options.getByRole('button', { name: 'Disconnect…' }).click();
  await expect(options.getByRole('alertdialog')).toBeVisible();
  await options.getByRole('alertdialog').getByRole('button', { name: 'Disconnect' }).click();
  return options;
}

async function sentChoices(mock: MockBackend): Promise<string[]> {
  return (await mock.sent()).filter((r) => r.path === '/ext/v1/disconnect' && r.status === 200).map((r) => (r.body as { choice: string }).choice);
}

const CASES: [choice: string, title: RegExp, local: 'kept' | 'excluded' | 'deleted'][] = [
  ['stop_collection', /Stop collection only/, 'kept'],
  ['stop_and_exclude', /Stop and ignore what was collected/, 'excluded'],
  ['stop_and_delete', /Stop and delete everything/, 'deleted'],
];

for (const [choice, title, effect] of CASES) {
  test(`"${choice}": stops at once, tells the account, signs out; local data ${effect}`, async ({ extension, mock }) => {
    await collectOne(extension);
    const options = await disconnectFromSettings(extension, title);
    await expect(options.getByTestId('disconnect-state')).toHaveAttribute('data-done', 'true');
    expect(await sentChoices(mock)).toEqual([choice]);
    expect((await mock.inspect()).devices).toEqual([expect.objectContaining({ disconnected: true })]);
    expect((await extension.request<{ account: { signedIn: boolean }; collection: string }>('status/get')).account.signedIn).toBe(false);
    const activity = ((await extension.readIndexedDb()).autonoetic?.activity ?? []) as { suppressed: boolean }[];
    if (effect === 'kept') expect(activity.map((a) => a.suppressed)).toEqual([false]);
    if (effect === 'excluded') expect(activity.map((a) => a.suppressed)).toEqual([true]);
    if (effect === 'deleted') expect(activity).toEqual([]);
    const queue = ((await extension.readIndexedDb()).autonoetic?.queue ?? []) as { kind: string }[];
    expect(queue.filter((q) => q.kind === 'metadata' || q.kind === 'content')).toEqual([]);
  });
}

test('offline: stops at once and finishes the disconnect when the account can be reached', async ({ extension, mock }) => {
  await collectOne(extension);
  await mock.queueFault('unavailable', { endpoint: 'disconnect', times: 1 });
  const options = await disconnectFromSettings(extension, /Stop collection only/);
  await expect(options.getByTestId('disconnect-state')).toHaveAttribute('data-done', 'false');
  expect((await extension.request<{ state: string }>('consent/get')).state).toBe('stopped');
  expect((await extension.quietRequest<{ failures: { kind: string }[] }>('status/failures')).failures[0]?.kind).toBe('disconnect_pending');
  await extension.request('transport/retry');
  await expect.poll(() => sentChoices(mock)).toEqual(['stop_collection']);
  expect((await extension.request<{ account: { signedIn: boolean } }>('status/get')).account.signedIn).toBe(false);
});

test('re-enabling starts over: nothing from before the disconnect is sent', async ({ extension, mock }) => {
  const page = await collectOne(extension);
  await disconnectFromSettings(extension, /Stop collection only/);
  await expect.poll(() => sentChoices(mock)).toEqual(['stop_collection']);

  await extension.enableCollection(); // sign in again, review and enable: a new consent epoch
  expect((await extension.request<{ disconnect: unknown }>('disconnect/status')).disconnect).toBeNull();
  await page.goto(siteUrl('site.test', '/short.html'));
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).length).toBe(1);
  await extension.request('test/releaseEvents');
  await extension.request('status/get');
  await expect.poll(async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch').length).toBe(1);
  const events = (await mock.sent())
    .filter((r) => r.path === '/ext/v1/events:batch')
    .flatMap((r) => (r.body as { events: { normalized_url: string }[] }).events.map((e) => e.normalized_url));
  expect(events).toEqual([siteUrl('site.test', '/short.html')]);
});

test('a disconnect command from the account runs the same flow', async ({ extension, mock }) => {
  await collectOne(extension);
  await mock.queueCommand({ type: 'disconnect', choice: 'stop_and_exclude' });
  await extension.request('status/get'); // picks up commands
  await expect.poll(async () => (await extension.request<{ account: { signedIn: boolean } }>('status/get')).account.signedIn).toBe(false);
  const activity = ((await extension.readIndexedDb()).autonoetic?.activity ?? []) as { suppressed: boolean }[];
  expect(activity.map((a) => a.suppressed)).toEqual([true]);
  expect(await sentChoices(mock)).toEqual([]); // the account already knows
});

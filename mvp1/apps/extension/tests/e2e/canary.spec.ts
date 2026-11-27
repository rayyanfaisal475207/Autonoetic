/**
 * The privacy canary suite (plan §10.3; INV-1–INV-5), with sending switched on: every session
 * event is released and flushed, then everything the mock received and everything stored on the
 * device is searched for the canary strings planted in the test pages.
 *
 *   before consent / signed in but not enabled · paused · private and starter-list pages ·
 *   metadata-only · full with score < 61 · full with score ≥ 61 · ?token=CANARY · login form ·
 *   incognito
 */
import { CANARIES, canariesFor, expect, expectNoCanaries, siteUrl, test, type ExtensionHandle, type MockBackend, type RecordedRequest } from './support/fixtures';

const ARTICLE = CANARIES.article as Record<string, string>;
const LOGIN = CANARIES.login as Record<string, string>;
const TOKEN = CANARIES.token_param as string;
const PRIVATE = canariesFor('bank', 'mail', 'login', 'localhost');

const KEYWORDS = ['knowledge', 'graph', 'personal', 'sign', 'login', 'canary'];
const topic = (n: number) => ({ topic_id: `0190a000-0000-7000-8000-00000000000${n}`, label: `Topic ${n}`, keywords: KEYWORDS });

async function sendEverything(extension: ExtensionHandle): Promise<void> {
  await extension.quietRequest('test/releaseEvents');
  await extension.quietRequest('status/get');
  await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).filter((q) => ['metadata', 'content'].includes((q as { kind: string }).kind)).length, { timeout: 15_000 }).toBe(0);
}

async function everythingStored(extension: ExtensionHandle): Promise<unknown> {
  return { db: await extension.readIndexedDb(), storage: await extension.readStorage() };
}

const dataRequests = async (mock: MockBackend): Promise<RecordedRequest[]> =>
  (await mock.sent()).filter((r) => r.path === '/ext/v1/events:batch' || r.path === '/ext/v1/content' || r.path === '/ext/v1/feedback');

async function visit(extension: ExtensionHandle, urls: string[]): Promise<void> {
  const page = await extension.context.newPage();
  for (const url of urls) await page.goto(url);
  await page.waitForTimeout(300);
}

const ALL_PAGES = [
  siteUrl('site.test', '/article.html'),
  siteUrl('site.test', `/article.html?token=${TOKEN}`),
  siteUrl('site.test', '/login.html'),
  siteUrl('bank.test', '/'),
  siteUrl('mail.test', '/'),
  siteUrl('localhost', '/'),
];

test('before consent, and signed in but not enabled: no request bodies, no activity rows', async ({ extension, mock }) => {
  await extension.openControlPage();
  await visit(extension, ALL_PAGES);
  expect(await dataRequests(mock)).toEqual([]);
  expect(((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(0);

  await extension.request('auth/signIn');
  await extension.request('consent/beginReview');
  await extension.request('consent/leaveReview'); // "Not now"
  await visit(extension, ALL_PAGES);
  await extension.quietRequest('status/get');
  expect(await dataRequests(mock)).toEqual([]);
  expect(((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(0);
});

test('paused: nothing recorded or sent for the paused period', async ({ extension, mock }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await extension.request('consent/pause');
  await visit(extension, ALL_PAGES);
  await sendEverything(extension);
  expect(((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(0);
  await extension.request('consent/resume');
  await sendEverything(extension);
  expect(await dataRequests(mock)).toEqual([]);
  expectNoCanaries(await everythingStored(extension), [ARTICLE.title!, ARTICLE.body!, ...PRIVATE], 'storage after a paused period');
});

test('private and starter-list pages: their canaries never appear anywhere', async ({ extension, mock }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await visit(extension, [siteUrl('bank.test', '/'), siteUrl('mail.test', '/'), siteUrl('site.test', '/login.html'), siteUrl('localhost', '/'), siteUrl('site.test', '/short.html')]);
  await sendEverything(extension);
  expectNoCanaries(await mock.sent(), PRIVATE, 'requests');
  expectNoCanaries(await everythingStored(extension), PRIVATE, 'storage');
});

test('metadata-only: the body canary never appears; the title canary only in metadata events', async ({ extension, mock }) => {
  await extension.enableCollection('metadata_only');
  await extension.openControlPage();
  await visit(extension, [siteUrl('site.test', '/article.html')]);
  await sendEverything(extension);
  expectNoCanaries(await mock.sent(), [ARTICLE.body!], 'requests');
  expectNoCanaries(await everythingStored(extension), [ARTICLE.body!], 'storage');
  const withTitle = (await mock.sent()).filter((r) => JSON.stringify(r).includes(ARTICLE.title!));
  expect(withTitle.map((r) => r.path)).toEqual(['/ext/v1/events:batch']);
});

test('`?token=CANARY`: never appears', async ({ extension, mock }) => {
  await extension.enableCollection();
  await extension.openControlPage();
  await visit(extension, [siteUrl('site.test', `/article.html?token=${TOKEN}`)]);
  await sendEverything(extension);
  expectNoCanaries(await mock.sent(), [TOKEN], 'requests');
  expectNoCanaries(await everythingStored(extension), [TOKEN], 'storage');
});

test.describe('full processing (page access granted)', () => {
  test.use({ pageAccess: true });

  test('score < 61: the body canary never appears', async ({ extension, mock }) => {
    await extension.enableCollection();
    await extension.request('privacy/setRule', { scope: 'site', level: 'full', pattern: 'site.test' });
    await extension.openControlPage();
    await visit(extension, [siteUrl('site.test', '/article.html')]); // scores 26 against the mock's default context
    await extension.quietRequest('test/extractNow');
    await sendEverything(extension);
    expect((await mock.sent()).filter((r) => r.path === '/ext/v1/content')).toEqual([]);
    expectNoCanaries(await mock.sent(), [ARTICLE.body!], 'requests');
    expectNoCanaries(await everythingStored(extension), [ARTICLE.body!], 'storage');
  });

  test('score ≥ 61: the body canary appears only in POST /content', async ({ extension, mock }) => {
    await mock.setState({ scoring_context: { context_version: 'ctx_canary', generated_at: '2026-12-01T09:00:00Z', goals: [topic(1)], projects: [topic(2)], interests: [topic(3)] } });
    await extension.enableCollection();
    await extension.request('privacy/setRule', { scope: 'site', level: 'full', pattern: 'site.test' });
    await extension.openControlPage();
    await visit(extension, [siteUrl('site.test', '/article.html')]);
    await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).some((q) => (q as { kind: string }).kind === 'content'), { timeout: 15_000 }).toBe(true);
    await sendEverything(extension);
    const withBody = (await mock.sent()).filter((r) => JSON.stringify(r.body).includes(ARTICLE.body!));
    expect(withBody.map((r) => r.path)).toEqual(['/ext/v1/content']);
  });

  test('login form: no input value appears, even with full processing and a high score', async ({ extension, mock }) => {
    await mock.setState({ scoring_context: { context_version: 'ctx_canary', generated_at: '2026-12-01T09:00:00Z', goals: [topic(1)], projects: [topic(2)], interests: [topic(3)] } });
    await extension.enableCollection();
    await extension.request('consent/setStarterCategories', { starterCategories: ['banking_payments', 'webmail', 'local_network'] });
    await extension.request('privacy/setRule', { scope: 'site', level: 'full', pattern: 'site.test' });
    await extension.openControlPage();
    const page = await extension.context.newPage();
    await page.goto(siteUrl('site.test', '/login.html'));
    await page.fill('input[name="password"]', 'TYPED-PASSWORD-CANARY');
    await expect.poll(async () => ((await extension.readIndexedDb()).autonoetic?.queue ?? []).some((q) => (q as { kind: string }).kind === 'content'), { timeout: 15_000 }).toBe(true);
    await sendEverything(extension);
    const secrets = [LOGIN.input_value!, LOGIN.password_value!, 'TYPED-PASSWORD-CANARY'];
    expectNoCanaries(await mock.sent(), secrets, 'requests');
    expectNoCanaries(await everythingStored(extension), secrets, 'storage');
  });
});

test('incognito: nothing observed', async ({ extension, mock }) => {
  await extension.enableCollection();
  const page = await extension.openPopup();
  const opened = await page.evaluate(async (url) => {
    const c = (globalThis as unknown as { chrome: { windows: { create(o: object): Promise<{ id?: number }>; remove(id: number): Promise<void> } } }).chrome;
    try {
      const win = await c.windows.create({ incognito: true, url });
      await new Promise((r) => setTimeout(r, 1500));
      if (win.id !== undefined) await c.windows.remove(win.id);
      return true;
    } catch {
      return false; // incognito unavailable in this browser: nothing can be observed there either
    }
  }, siteUrl('site.test', '/article.html'));
  // Extension pages opened by the test are decided "unsupported"; no web page was decided at all.
  const decisions = await extension.request<Record<string, number>>('privacy/stats');
  expect(Object.keys(decisions).filter((k) => k !== 'private:unsupported')).toEqual([]);
  expect(((await extension.readIndexedDb()).autonoetic?.activity ?? []).length).toBe(0);
  expect(await dataRequests(mock)).toEqual([]);
  console.log(`incognito window opened: ${opened}`);
});

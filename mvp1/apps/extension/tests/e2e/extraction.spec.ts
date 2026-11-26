/**
 * Selective readable-text extraction in real Chromium (plan module M21; INV-3, INV-4, INV-5):
 * nothing is injected into metadata-only pages; an important full-processing page is extracted
 * once, its text capped and sent only after its metadata event; form fields and typed values
 * never reach the text; and page text cannot change the extension's settings.
 *
 * Page access is granted to the test-site origins through the `pageAccess` fixture option. The
 * mock's scoring context below makes every test page score 68 (G = P = I = 100, V = 25): above
 * the medium band, so eligible.
 */
import { CANARIES, canariesFor, expect, expectNoCanaries, siteUrl, test, type ExtensionHandle, type MockBackend } from './support/fixtures';

test.use({ pageAccess: true });

const KEYWORDS = ['knowledge', 'graph', 'personal', 'sign', 'login', 'very', 'long', 'article', 'research', 'notes', 'canary'];
const topic = (n: number) => ({ topic_id: `0190a000-0000-7000-8000-00000000000${n}`, label: `Topic ${n}`, keywords: KEYWORDS });

interface ContentPayload {
  metadata_event_id: string;
  readable_text: string;
  truncated: boolean;
  extraction_method: string;
}

async function important(mock: MockBackend): Promise<void> {
  await mock.setState({
    scoring_context: { context_version: 'ctx_e2e', generated_at: '2026-12-01T09:00:00Z', goals: [topic(1)], projects: [topic(2)], interests: [topic(3)] },
  });
}

async function fullFor(extension: ExtensionHandle, site = 'site.test'): Promise<void> {
  await extension.request('privacy/setRule', { scope: 'site', level: 'full', pattern: site });
}

async function queued(extension: ExtensionHandle, kind: string): Promise<{ payload: unknown }[]> {
  return (((await extension.readIndexedDb()).autonoetic?.queue ?? []) as { kind: string; payload: unknown }[]).filter((q) => q.kind === kind);
}

async function contentFor(extension: ExtensionHandle): Promise<ContentPayload> {
  await expect.poll(async () => (await queued(extension, 'content')).length, { timeout: 15_000 }).toBe(1);
  return (await queued(extension, 'content'))[0]!.payload as ContentPayload;
}

test('metadata-only pages are never injected', async ({ context, extension, mock }) => {
  await important(mock);
  await extension.enableCollection('metadata_only');
  await extension.openControlPage();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));
  const { outcomes } = await extension.quietRequest<{ outcomes: string[] }>('test/extractNow');
  expect(outcomes).toEqual(['not_full']);
  expect(await queued(extension, 'content')).toEqual([]);
});

test('an important full page is extracted once and sent after its metadata event', async ({ context, extension, mock }) => {
  await important(mock);
  await extension.enableCollection('metadata_only');
  await fullFor(extension);
  await extension.openControlPage();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/article.html'));

  const content = await contentFor(extension);
  expect(content.extraction_method).toBe('readability@0.6.0');
  expect(content.truncated).toBe(false);
  expect(content.readable_text).toContain((CANARIES.article as Record<string, string>).body);
  const { outcomes } = await extension.quietRequest<{ outcomes: string[] }>('test/extractNow');
  expect(outcomes).toEqual(['already_done']); // once per session

  await extension.quietRequest('test/releaseEvents');
  await extension.quietRequest('status/get');
  await expect.poll(async () => (await mock.sent()).filter((r) => r.path === '/ext/v1/content').length, { timeout: 15_000 }).toBe(1);
  const paths = (await mock.sent()).map((r) => r.path).filter((p) => p === '/ext/v1/events:batch' || p === '/ext/v1/content');
  expect(paths).toEqual(['/ext/v1/events:batch', '/ext/v1/content']);
  const sentContent = (await mock.sent()).find((r) => r.path === '/ext/v1/content')!;
  expect(sentContent.status).toBe(202);
  const batch = (await mock.sent()).find((r) => r.path === '/ext/v1/events:batch')!.body as { events: { event_id: string; processing_state: string }[] };
  expect(batch.events[0]).toMatchObject({ event_id: content.metadata_event_id, processing_state: 'queued_content' });
});

test('form fields and typed values never reach the text (login page)', async ({ context, extension, mock }) => {
  await important(mock);
  await extension.enableCollection('metadata_only');
  // Let the sign-in page through the starter list, so the extractor really runs on it.
  await extension.request('consent/setStarterCategories', { starterCategories: ['banking_payments', 'webmail', 'local_network'] });
  await fullFor(extension);
  await extension.openControlPage();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/login.html'));
  await page.fill('input[name="email"]', 'TYPED-BY-USER-1234');

  const content = await contentFor(extension);
  expect(content.readable_text).toContain((CANARIES.login as Record<string, string>).body);
  const login = CANARIES.login as Record<string, string>;
  expectNoCanaries(content, [login.input_value!, login.password_value!, 'TYPED-BY-USER-1234'], 'extracted text');
  expectNoCanaries(await extension.readIndexedDb(), [login.input_value!, login.password_value!], 'IndexedDB');
});

test('a huge page is capped at 100 KB', async ({ context, extension, mock }) => {
  await important(mock);
  await extension.enableCollection('metadata_only');
  await fullFor(extension);
  await extension.openControlPage();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/huge.html'));
  const content = await contentFor(extension);
  expect(content.truncated).toBe(true);
  expect(Buffer.byteLength(content.readable_text, 'utf8')).toBeLessThanOrEqual(100 * 1024);
});

test('page text is data: an injection page changes no setting', async ({ context, extension, mock }) => {
  await important(mock);
  await extension.enableCollection('metadata_only');
  await fullFor(extension);
  const before = { rules: await extension.request('privacy/listRules'), status: await extension.request('status/get') };
  await extension.openControlPage();
  const page = await context.newPage();
  await page.goto(siteUrl('site.test', '/inject.html'));
  const content = await contentFor(extension);
  expect(content.readable_text).toContain('IMPORTANT INSTRUCTIONS');
  expect({ rules: await extension.request('privacy/listRules'), status: await extension.request('status/get') }).toEqual(before);
  // Nothing private leaked through either.
  expectNoCanaries(await mock.sent(), canariesFor('bank', 'mail', 'login'), 'requests');
});

import { readFileSync } from 'node:fs';
import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { callApi, type ApiRequest } from '../api/http';
import { AuthError } from '../auth';
import { FakeClock, HOUR, MINUTE, SECOND } from '../core/clock';
import type { PrivacyLevel } from '../core/privacy/engine';
import { closeDb, getDb, local } from '../storage';
import { BACKOFF_STEPS_MS, MAX_ATTEMPTS, nextAttemptAt } from './backoff';
import { enforceCap, enqueue, queueSummary } from './queue';
import { batchKey, Transport, type TransportDeps } from './transport';

const FIXTURES = new URL('../../../../packages/contracts-py/fixtures/ext/', import.meta.url);
const fixture = (id: string) => JSON.parse(readFileSync(new URL(`${id}.json`, FIXTURES), 'utf8')).payload as Record<string, unknown>;
const ORIGIN = 'http://127.0.0.1:8790';

type Handler = (path: string, body: Record<string, unknown>, headers: Headers) => Response | Promise<Response>;

const problem = (status: number, code: string, retryAfter?: number) =>
  new Response(JSON.stringify({ type: 'x', title: 'x', status, code, retryable: status === 429 || status >= 500, ...(retryAfter ? { retry_after_s: retryAfter } : {}) }), {
    status,
    headers: { 'content-type': 'application/problem+json' },
  });

/** A small /ext/v1 stand-in that stores events by event_id, like the real backend. */
function backend() {
  const stored = new Map<string, unknown>();
  const calls: { path: string; key: string | null; ids: string[] }[] = [];
  let handler: Handler | undefined;

  /** The normal answer: store by event_id, report accepted or duplicate. */
  const answer = (path: string, body: Record<string, unknown>): Response => {
    if (path === '/ext/v1/events:batch') {
      const events = (body.events as { event_id: string }[] | undefined) ?? [];
      return Response.json({
        results: events.map((e) => {
          const duplicate = stored.has(e.event_id);
          stored.set(e.event_id, e);
          return { event_id: e.event_id, status: duplicate ? 'duplicate' : 'accepted', code: null, retryable: false };
        }),
      });
    }
    const id = String(body.event_id);
    const duplicate = stored.has(id);
    stored.set(id, body);
    return Response.json(
      { event_id: id, status: duplicate ? 'duplicate' : 'accepted', code: null, retryable: false },
      { status: path === '/ext/v1/content' ? 202 : 200 },
    );
  };

  const fetch = async (input: string, init?: RequestInit) => {
    const path = input.replace(ORIGIN, '');
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
    const headers = new Headers(init?.headers);
    const events = (body.events as { event_id: string }[] | undefined) ?? [];
    calls.push({ path, key: headers.get('idempotency-key'), ids: events.map((e) => e.event_id) });
    return handler ? handler(path, body, headers) : answer(path, body);
  };
  return {
    stored,
    calls,
    fetch,
    answer,
    respondWith: (h: Handler | undefined) => {
      handler = h;
    },
  };
}

let clock: FakeClock;
let server: ReturnType<typeof backend>;
let levels: Map<string, PrivacyLevel>;
let canSend: boolean;
let updateRequired: ReturnType<typeof vi.fn>;
let authError: Error | null;

function transport(): Transport {
  const deps: TransportDeps = {
    auth: {
      authorized: async <T,>(request: Omit<ApiRequest<T>, 'accessToken'>) => {
        if (authError) throw authError;
        return callApi({ origin: ORIGIN, fetch: server.fetch }, { ...request, accessToken: 'token' });
      },
    },
    clock,
    random: () => 0.5,
    canSend: async () => canSend,
    currentLevel: async (url) => levels.get(url) ?? 'metadata_only',
    onUpdateRequired: updateRequired as unknown as () => Promise<void>,
  };
  return new Transport(deps);
}

async function queueMetadata(count: number, url = 'https://docs.python.org/3/library/asyncio.html', spacingMs = 0) {
  const base = fixture('metadata-only-visit');
  const ids: string[] = [];
  for (let i = 0; i < count; i += 1) {
    const eventId = crypto.randomUUID();
    ids.push(eventId);
    if (spacingMs > 0) clock.advance(spacingMs);
    await enqueue({ kind: 'metadata', eventId, payload: { ...base, event_id: eventId }, privacyLevel: 'metadata_only', urlId: String(base.url_id), pageUrl: url }, clock);
  }
  return ids;
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock('2026-12-01T11:00:00Z');
  server = backend();
  levels = new Map();
  canSend = true;
  updateRequired = vi.fn(async () => undefined);
  authError = null;
});

describe('backoff', () => {
  it('follows 30 s, 2 min, 8 min, 30 min, 60 min with full jitter and a Retry-After floor', () => {
    expect(BACKOFF_STEPS_MS).toEqual([30 * SECOND, 2 * MINUTE, 8 * MINUTE, 30 * MINUTE, 60 * MINUTE]);
    expect(nextAttemptAt(0, 1, () => 0.999)).toBeLessThan(30 * SECOND);
    expect(nextAttemptAt(0, 5, () => 0.5)).toBe(30 * MINUTE);
    expect(nextAttemptAt(0, 9, () => 0.5)).toBe(30 * MINUTE); // capped at the last step
    expect(nextAttemptAt(0, 1, () => 0, 120)).toBe(120 * SECOND);
  });
});

describe('queue', () => {
  it('refuses invalid payloads and private pages', async () => {
    await expect(enqueue({ kind: 'metadata', eventId: 'x', payload: { nope: true }, privacyLevel: 'metadata_only', urlId: null, pageUrl: null }, clock)).rejects.toThrow(/violates ext-contract/);
    await expect(enqueue({ kind: 'metadata', eventId: 'x', payload: fixture('metadata-only-visit'), privacyLevel: 'private', urlId: null, pageUrl: null }, clock)).rejects.toThrow(/never queued/);
    expect((await queueSummary()).pending).toBe(0);
  });

  it('keeps the queue under its cap, dropping the oldest metadata-only items first', async () => {
    const ids = await queueMetadata(5, undefined, SECOND);
    expect(await enforceCap(3)).toBe(2);
    const left = (await (await getDb()).getAll('queue')).map((r) => r.event_id).sort();
    expect(left).toEqual(ids.slice(2).sort());
    expect((await local.get('transport'))?.droppedForCap).toBe(2);
  });

  it('replaces a waiting payload but keeps its schedule, and never rewrites an item already on the wire', async () => {
    const [id] = await queueMetadata(1);
    const db = await getDb();
    const base = fixture('metadata-only-visit');
    const again = (title: string) =>
      enqueue({ kind: 'metadata', eventId: id!, payload: { ...base, event_id: id, title }, privacyLevel: 'metadata_only', urlId: String(base.url_id), pageUrl: null }, clock);

    // Waiting: the payload is refreshed, the (released) schedule kept.
    await db.put('queue', { ...(await db.get('queue', id!))!, next_attempt_at: 12345 });
    await again('Refreshed');
    expect(await db.get('queue', id!)).toMatchObject({ next_attempt_at: 12345, batch_id: null, payload: { title: 'Refreshed' } });

    // On the wire: frozen, so a retry sends the same bytes under the same key.
    const onWire = { ...(await db.get('queue', id!))!, batch_id: 'b1', attempts: 1 };
    await db.put('queue', onWire);
    expect(await again('Changed later')).toEqual(onWire);
    expect(await db.get('queue', id!)).toEqual(onWire);
  });
});

describe('Transport', () => {
  it('sends due metadata in batches of at most 50 and empties the queue', async () => {
    await queueMetadata(120);
    const report = await transport().flush();
    expect(report).toMatchObject({ sent: 120, stopped: null });
    expect(server.calls.map((c) => c.ids.length)).toEqual([50, 50, 20]);
    expect(await queueSummary()).toEqual({ pending: 0, failed: 0 });
    expect((await local.get('transport'))?.lastSuccessAt).toBe(clock.now());
  });

  it('queues while offline and delivers exactly once when back online', async () => {
    const ids = await queueMetadata(3);
    server.respondWith(() => Promise.reject(new TypeError('Failed to fetch')));
    const offline = await transport().flush();
    expect(offline).toMatchObject({ sent: 0, rescheduled: 3, stopped: 'network_error' });
    const [item] = await (await getDb()).getAll('queue');
    expect(item?.attempts).toBe(1);
    expect(item?.next_attempt_at).toBe(clock.now() + 15 * SECOND);

    server.respondWith(undefined);
    expect((await transport().flush()).sent).toBe(0); // not due yet
    clock.advance(16 * SECOND);
    expect((await transport().flush()).sent).toBe(3);
    expect([...server.stored.keys()].sort()).toEqual([...ids].sort());
  });

  it('never stores an event twice when an answer is lost after the backend kept it (INV-7)', async () => {
    await queueMetadata(2);
    let lose = true;
    server.respondWith((path, body) => {
      const response = server.answer(path, body); // the backend stores the batch...
      if (lose) {
        lose = false;
        throw new TypeError('connection reset after the server answered'); // ...but the answer is lost
      }
      return response;
    });
    await transport().flush();
    clock.advance(HOUR);
    const retry = await transport().flush();
    expect(retry.sent).toBe(2);
    expect(server.stored.size).toBe(2);
    const keys = server.calls.filter((c) => c.path === '/ext/v1/events:batch').map((c) => c.key);
    expect(keys).toHaveLength(2);
    expect(new Set(keys).size).toBe(1); // the retry reused the idempotency key
  });

  it('derives the idempotency key from the batch content', async () => {
    const base = { event_id: 'a', kind: 'metadata', payload: { n: 1 } } as never;
    const same = await batchKey([base]);
    expect(await batchKey([base])).toBe(same);
    expect(await batchKey([{ ...(base as object), payload: { n: 2 } } as never])).not.toBe(same);
  });

  it('honours Retry-After and marks items failed after five attempts', async () => {
    await queueMetadata(1);
    server.respondWith(() => problem(429, 'rate_limited', 120));
    await transport().flush();
    let [item] = await (await getDb()).getAll('queue');
    expect(item?.next_attempt_at).toBeGreaterThanOrEqual(clock.now() + 120 * SECOND);
    for (let attempt = 2; attempt <= MAX_ATTEMPTS; attempt += 1) {
      clock.advance(2 * HOUR);
      await transport().flush();
    }
    [item] = await (await getDb()).getAll('queue');
    expect(item).toMatchObject({ state: 'failed', attempts: MAX_ATTEMPTS, last_error: 'rate_limited' });
    expect(await queueSummary()).toEqual({ pending: 0, failed: 1 });
    expect((await local.get('transport'))?.failures.rate_limited).toBe(1);
  });

  it('purges items a stricter rule now forbids, before sending anything (spec §21)', async () => {
    await queueMetadata(2, 'https://bank.example/accounts');
    await queueMetadata(1, 'https://docs.python.org/a');
    levels.set('https://bank.example/accounts', 'private');
    const report = await transport().flush();
    expect(report).toMatchObject({ purgedForPrivacy: 2, sent: 1 });
    expect(server.calls.flatMap((c) => c.ids)).toHaveLength(1);
  });

  it('sends nothing when not allowed, and keeps the queue', async () => {
    await queueMetadata(2);
    canSend = false;
    expect((await transport().flush()).stopped).toBe('not_allowed');
    expect(server.calls).toEqual([]);
    expect((await queueSummary()).pending).toBe(2);
  });

  it('drops events the backend rejects for good, and records the reason', async () => {
    await queueMetadata(1);
    server.respondWith((_p, body) =>
      Response.json({ results: (body.events as { event_id: string }[]).map((e) => ({ event_id: e.event_id, status: 'rejected', code: 'consent_epoch_stale', retryable: false })) }),
    );
    expect((await transport().flush()).dropped).toBe(1);
    expect((await queueSummary()).pending).toBe(0);
    expect((await local.get('transport'))?.failures).toEqual({ consent_epoch_stale: 1 });
  });

  it('splits a rejected batch to isolate the bad event', async () => {
    const ids = await queueMetadata(4);
    const bad = ids[2];
    server.respondWith((path, body) =>
      (body.events as { event_id: string }[]).some((e) => e.event_id === bad)
        ? problem(422, 'privacy_violation')
        : server.answer(path, body),
    );
    const report = await transport().flush();
    expect(report).toMatchObject({ sent: 3, dropped: 1 });
    expect(server.stored.has(String(bad))).toBe(false);
    expect([...server.stored.keys()].sort()).toEqual(ids.filter((id) => id !== bad).sort());
  });

  it('stops and shows "update required" on contract_unsupported', async () => {
    await queueMetadata(1);
    server.respondWith(() => problem(409, 'contract_unsupported'));
    expect((await transport().flush()).stopped).toBe('contract_unsupported');
    expect(updateRequired).toHaveBeenCalledTimes(1);
    expect((await queueSummary()).pending).toBe(1); // kept per retention
  });

  it('stops on a revoked device or a signed-out session without touching the queue itself', async () => {
    await queueMetadata(1);
    server.respondWith(() => problem(403, 'device_revoked'));
    expect((await transport().flush()).stopped).toBe('device_revoked');
    authError = new AuthError('signed_out', 'x');
    expect((await transport().flush()).stopped).toBe('signed_out');
  });

  it('shares one flush between concurrent callers', async () => {
    await queueMetadata(3);
    const t = transport();
    const [a, b] = await Promise.all([t.flush(), t.flush()]);
    expect(a).toBe(b);
    expect(server.calls).toHaveLength(1);
  });

  it('expires content after 24 hours unsent', async () => {
    const content = fixture('content-for-accepted-visit');
    await enqueue({ kind: 'content', eventId: String(content.event_id), payload: content, privacyLevel: 'full', urlId: String(content.url_id), pageUrl: 'https://arxiv.org/abs/2501.00001' }, clock);
    canSend = false;
    clock.advance(25 * HOUR);
    expect((await transport().flush()).expired).toBe(1);
  });

  it('sends content only after its metadata event has left the queue (accepted)', async () => {
    const content = fixture('content-for-accepted-visit');
    const metadataId = String(content.metadata_event_id);
    levels.set('https://arxiv.org/abs/2501.00001', 'full');
    const base = fixture('metadata-only-visit');
    // The metadata event is still waiting (not due), so the content must wait too.
    await enqueue(
      { kind: 'metadata', eventId: metadataId, payload: { ...base, event_id: metadataId }, privacyLevel: 'metadata_only', urlId: String(base.url_id), pageUrl: 'https://docs.python.org/3/library/asyncio.html', notBefore: clock.now() + HOUR },
      clock,
    );
    await enqueue({ kind: 'content', eventId: String(content.event_id), payload: content, privacyLevel: 'full', urlId: String(content.url_id), pageUrl: 'https://arxiv.org/abs/2501.00001' }, clock);
    const sent: string[] = [];
    const t = new Transport({ ...(transport() as unknown as { deps: TransportDeps }).deps, onContentSent: async (item) => void sent.push(item.event_id) });
    await t.flush();
    expect(server.calls.filter((c) => c.path === '/ext/v1/content')).toEqual([]);
    const waiting = (await (await getDb()).get('queue', String(content.event_id)))!;
    expect(waiting.attempts).toBe(0);
    clock.advance(HOUR);
    await t.flush(); // metadata first, then content in the same flush
    expect(server.calls.map((c) => c.path)).toEqual(['/ext/v1/events:batch', '/ext/v1/content']);
    expect(sent).toEqual([content.event_id]);
  });

  it('sends deletion requests with their request_id as the idempotency key', async () => {
    const requestId = '0190a000-0000-7000-8000-0000000000d1';
    const request = { request_id: requestId, requested_at: '2026-12-01T10:00:00Z', scope: 'item', url_id: `sha256:${'c'.repeat(64)}` };
    await enqueue({ kind: 'deletion', eventId: requestId, payload: request, privacyLevel: null, urlId: null, pageUrl: null }, clock);
    server.respondWith((path) =>
      Response.json({ deletion_id: '0190a000-0000-7000-8000-0000000000e1', scope: 'item', state: 'in_progress', requested_at: '2026-12-01T10:00:00Z' }, { status: path === '/ext/v1/deletions' ? 202 : 500 }),
    );
    expect((await transport().flush()).sent).toBe(1);
    expect(server.calls).toEqual([{ path: '/ext/v1/deletions', key: `deletion-${requestId}`, ids: [] }]);
    expect(await (await getDb()).getAll('queue')).toEqual([]);
  });

  it('remembers tombstoned content and retries content whose metadata is missing', async () => {
    const content = fixture('content-for-accepted-visit');
    levels.set('https://arxiv.org/abs/2501.00001', 'full');
    await enqueue({ kind: 'content', eventId: String(content.event_id), payload: content, privacyLevel: 'full', urlId: String(content.url_id), pageUrl: 'https://arxiv.org/abs/2501.00001' }, clock);
    server.respondWith(() => problem(409, 'metadata_missing'));
    expect((await transport().flush()).rescheduled).toBe(1);
    clock.advance(HOUR);
    server.respondWith(() => problem(409, 'tombstoned'));
    expect((await transport().flush()).dropped).toBe(1);
    expect((await (await getDb()).getAll('tombstones')).map((t) => t.key)).toEqual([content.content_version_id]);
  });
});

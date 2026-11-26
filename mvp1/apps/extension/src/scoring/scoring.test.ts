import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { callApi, type ApiRequest } from '../api/http';
import type { ScoringContext } from '../contract';
import { FakeClock, HOUR } from '../core/clock';
import { local } from '../storage';
import { ScoringContextService } from './context';
import { relevanceForPage } from './relevance';

const ORIGIN = 'http://127.0.0.1:8790';

const CONTEXT: ScoringContext = {
  context_version: 'ctx_1',
  generated_at: '2026-12-01T09:00:00Z',
  goals: [{ topic_id: '0190a000-0000-7000-8000-000000000001', label: 'Learn knowledge graphs', keywords: ['knowledge graph', 'ontology'] }],
  projects: [],
  interests: [{ topic_id: '0190a000-0000-7000-8000-000000000002', label: 'Python', keywords: ['python'] }],
};

let clock: FakeClock;
let signedIn: boolean;
let calls: { ifNoneMatch: string | null }[];
let served: ScoringContext;

function service(): ScoringContextService {
  const fetch = async (_input: string, init?: RequestInit) => {
    const ifNoneMatch = new Headers(init?.headers).get('if-none-match');
    calls.push({ ifNoneMatch });
    const etag = `"${served.context_version}"`;
    if (ifNoneMatch === etag) return new Response(null, { status: 304, headers: { etag } });
    return Response.json(served, { headers: { etag } });
  };
  return new ScoringContextService({
    clock,
    auth: {
      status: async () => ({ signedIn, accountEmail: null, deviceId: null }) as never,
      authorized: async <T,>(request: Omit<ApiRequest<T>, 'accessToken'>) => callApi({ origin: ORIGIN, fetch }, { ...request, accessToken: 't' }),
    },
  });
}

beforeEach(() => {
  fakeBrowser.reset();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  signedIn = true;
  calls = [];
  served = CONTEXT;
});

describe('scoring context', () => {
  it('fetches and caches the context, then revalidates with If-None-Match (304: no re-download)', async () => {
    const s = service();
    expect(await s.get()).toBeNull();
    expect(await s.refresh()).toBe('updated');
    expect(await s.get()).toEqual(CONTEXT);
    clock.advance(6 * HOUR);
    expect(await s.refresh()).toBe('unchanged');
    expect(calls).toEqual([{ ifNoneMatch: null }, { ifNoneMatch: '"ctx_1"' }]);
    expect(await local.get('scoringContext')).toMatchObject({ etag: '"ctx_1"', contextVersion: 'ctx_1', fetchedAt: clock.now() });
  });

  it('downloads a changed context', async () => {
    const s = service();
    await s.refresh();
    served = { ...CONTEXT, context_version: 'ctx_2', projects: [{ topic_id: '0190a000-0000-7000-8000-000000000003', label: 'FYP', keywords: ['autonoetic'] }] };
    expect(await s.refresh()).toBe('updated');
    expect((await s.get())?.context_version).toBe('ctx_2');
  });

  it('contacts nothing when signed out, and concurrent refreshes share one request', async () => {
    signedIn = false;
    expect(await service().refresh()).toBe('skipped');
    expect(calls).toEqual([]);
    signedIn = true;
    const s = service();
    await Promise.all([s.refresh(), s.refresh(), s.refresh()]);
    expect(calls).toHaveLength(1);
    await s.clear();
    expect(await s.get()).toBeNull();
  });
});

describe('page relevance guard', () => {
  it('never scores private pages or anything while paused', async () => {
    expect(await relevanceForPage({ privacy_level: 'private', title: 'Python ontology' }, CONTEXT, { paused: false })).toBeNull();
    expect(await relevanceForPage({ privacy_level: 'full', title: 'Python ontology' }, CONTEXT, { paused: true })).toBeNull();
  });

  it('uses text only on full-processing pages', async () => {
    const page = { title: 'Notes', privacy_level: 'metadata_only' as const };
    const text = 'python ontology knowledge graph';
    expect((await relevanceForPage(page, CONTEXT, { paused: false, text }))?.G.score).toBe(0);
    const full = await relevanceForPage({ ...page, privacy_level: 'full' }, CONTEXT, { paused: false, text });
    expect(full?.G.score).toBe(100); // (2·sat(1) + sat(1)) / min(3, 3)
    expect(full?.I.score).toBe(100);
  });

  it('an empty context scores 0 and says so', async () => {
    const r = await relevanceForPage({ privacy_level: 'metadata_only', title: 'Python' }, null, { paused: false });
    expect(r).toMatchObject({ G: { score: 0 }, P: { score: 0 }, I: { score: 0 }, emptyContext: true });
  });
});

import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { callApi, type ApiRequest } from '../api/http';
import { ConsentService } from '../consent/service';
import { validators, type MetadataEvent } from '../contract';
import { FakeClock, MINUTE, SECOND } from '../core/clock';
import { UUID_V7, uuidv7Time } from '../core/identity/event-id';
import { urlId } from '../core/normalize';
import { SESSION_WINDOW_MS } from '../core/sessions/visit-session';
import { addTombstone } from '../dedupe/tombstones';
import type { Candidate } from '../observe/observer';
import { PrivacyGate } from '../privacy/gate';
import { setRule } from '../privacy/rules-store';
import { closeDb, getDb, type QueueRecord } from '../storage';
import { Transport } from '../transport';
import { EngagementTracker } from './engagement';
import { buildMetadataEvent, EventBuilder, UNSCORED } from './events';
import { SessionTracker } from './sessions';

const ORIGIN = 'http://127.0.0.1:8790';
const ARTICLE = 'http://site.test:8791/article.html';

let clock: FakeClock;
let consent: ConsentService;
let gate: PrivacyGate;
let engagement: EngagementTracker;
let events: EventBuilder;

const nav = (url: string, title = 'Article', tabId = 1): Candidate => ({ kind: 'navigation', at: clock.now(), tabId, windowId: 1, url, title });

async function queued(): Promise<QueueRecord[]> {
  return (await (await getDb()).getAll('queue')).filter((q) => q.kind === 'metadata');
}

const payload = (item: QueueRecord | undefined) => item?.payload as MetadataEvent;

function build(): void {
  const allowed = async (url: string) => (await gate.decideUrl(url, { ignorePause: true })).decision.level !== 'private';
  engagement = new EngagementTracker({
    clock,
    snapshot: async () => ({ focusedWindowId: 1, activeTabId: 1, idle: 'active' }),
    isCollecting: async () => (await consent.get()).collecting,
    isAllowed: allowed,
  });
  events = new EventBuilder({ clock, consentEpoch: async () => (await consent.get()).consentEpoch, isAllowed: allowed });
  const sessions = new SessionTracker({
    clock,
    next: async (u) => {
      await engagement.sessionSink(u);
      await events.sessionSink(u);
    },
    onOther: engagement.otherSink,
  });
  gate = new PrivacyGate(consent, sessions.sink);
}

/** A backend stand-in that stores events by event_id, like the real one. */
function backend() {
  const stored = new Map<string, MetadataEvent>();
  const calls: { key: string | null; ids: string[]; body: string }[] = [];
  let failNext = 0;
  const fetch = async (input: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body)) as { events: MetadataEvent[] };
    calls.push({ key: new Headers(init?.headers).get('idempotency-key'), ids: body.events.map((e) => e.event_id), body: String(init?.body) });
    if (failNext > 0) {
      failNext -= 1;
      return new Response(JSON.stringify({ type: 'x', title: 'x', status: 503, code: 'unavailable', retryable: true }), {
        status: 503,
        headers: { 'content-type': 'application/problem+json' },
      });
    }
    void input;
    return Response.json({
      results: body.events.map((e) => {
        const duplicate = stored.has(e.event_id);
        stored.set(e.event_id, e);
        return { event_id: e.event_id, status: duplicate ? 'duplicate' : 'accepted', code: null, retryable: false };
      }),
    });
  };
  return { stored, calls, fetch, failNext: (n: number) => void (failNext = n) };
}

function transportFor(server: ReturnType<typeof backend>): Transport {
  return new Transport({
    auth: { authorized: async <T,>(request: Omit<ApiRequest<T>, 'accessToken'>) => callApi({ origin: ORIGIN, fetch: server.fetch }, { ...request, accessToken: 't' }) },
    clock,
    random: () => 0,
    canSend: async () => true,
    currentLevel: async () => 'metadata_only',
    onUpdateRequired: async () => undefined,
  });
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  consent = new ConsentService({ clock, hasFullAccess: async () => true });
  await consent.signedIn();
  await consent.apply({ type: 'begin_review' });
  await consent.enable({ mode: 'metadata_only', starterCategories: ['banking_payments', 'webmail', 'sign_in', 'local_network'] });
  clock.advance(SECOND);
  build();
});

describe('metadata events', () => {
  it('a session queues one contract-valid event with a UUIDv7, due when its window closes', async () => {
    await gate.sink(nav(ARTICLE));
    const items = await queued();
    expect(items).toHaveLength(1);
    const event = payload(items[0]);
    expect(validators.validateMetadataEvent(event)).toBe(true);
    expect(event.event_id).toMatch(UUID_V7);
    expect(uuidv7Time(event.event_id)).toBe(clock.now());
    expect(event).toMatchObject({
      url_id: await urlId(ARTICLE),
      normalized_url: ARTICLE,
      privacy_level: 'metadata_only',
      privacy_rule_ref: { scope: 'default', rule_version: 0 },
      processing_state: 'metadata_only',
      content_version_id: null,
      visit_count_in_session: 1,
      is_revisit: false,
      importance: UNSCORED,
    });
    expect(items[0]?.next_attempt_at).toBe(clock.now() + SESSION_WINDOW_MS);
    const [record] = await (await getDb()).getAll('activity');
    expect(record?.event_id).toBe(event.event_id);
  });

  it('refreshes add no event; a counted visit and engagement update the same event', async () => {
    await gate.sink(nav(ARTICLE, 'Draft'));
    const id = payload((await queued())[0]).event_id;
    for (let i = 0; i < 5; i += 1) {
      clock.advance(10 * SECOND);
      await gate.sink(nav(ARTICLE, 'Draft'));
    }
    clock.advance(MINUTE);
    await gate.sink({ kind: 'title', at: clock.now(), tabId: 1, windowId: 1, url: ARTICLE, title: 'Final' });
    for (let i = 0; i < 4; i += 1) {
      clock.advance(MINUTE);
      await engagement.heartbeat();
    }
    await events.checkpoint();
    const items = await queued();
    expect(items).toHaveLength(1);
    expect(payload(items[0])).toMatchObject({ event_id: id, visit_count_in_session: 2, title: 'Final' });
    expect(payload(items[0]).engagement_active_s).toBe(290); // 5 min 50 s read, credited up to 60 s before the last heartbeat
  });

  it('a revisit is a new session with a new event', async () => {
    await gate.sink(nav(ARTICLE));
    clock.advance(31 * MINUTE);
    await gate.sink(nav(ARTICLE));
    const items = await queued();
    expect(items.map((i) => payload(i).is_revisit).sort()).toEqual([false, true]);
    expect(new Set(items.map((i) => i.event_id)).size).toBe(2);
  });

  it('tombstoned pages and pages made private produce no event', async () => {
    await addTombstone(await urlId(ARTICLE), 'url', clock);
    await gate.sink(nav(ARTICLE));
    expect(await queued()).toEqual([]);

    const other = 'http://site.test:8791/short.html';
    await gate.sink(nav(other));
    expect(await queued()).toHaveLength(1);
    await setRule({ scope: 'page', pattern: other, level: 'private' }, clock);
    await events.checkpoint();
    expect(await queued()).toEqual([]);
  });

  it('sessions from before the current consent epoch produce no event', async () => {
    await gate.sink(nav(ARTICLE));
    const [record] = await (await getDb()).getAll('activity');
    await (await getDb()).clear('queue');
    clock.advance(MINUTE);
    await consent.apply({ type: 'stop' });
    await consent.signedIn();
    await consent.apply({ type: 'begin_review' });
    await consent.enable({ mode: 'metadata_only', starterCategories: [] });
    expect(await events.commit(record!)).toBe(false);
  });

  it('keeps only scope and version of the rule on the wire, and caps title and engagement', async () => {
    const event = buildMetadataEvent(
      {
        url_id: `sha256:${'a'.repeat(64)}`,
        visit_session_id: crypto.randomUUID(),
        event_id: '01900000-0000-7000-8000-000000000000',
        domain: 'a.test',
        normalized_url: 'https://a.test/x',
        title: 'x'.repeat(600),
        first_observed_at: clock.now(),
        last_observed_at: clock.now(),
        visit_count: 1,
        visit_times: [clock.now()],
        engagement_active_s: 1800.9,
        is_revisit: false,
        privacy_level: 'metadata_only',
        privacy_rule: { scope: 'site', rule_version: 3, rule_id: 'local-rule' },
        content_version_id: null,
        processing_state: 'metadata_only',
        deletion_state: 'active',
        suppressed: false,
      },
      crypto.randomUUID(),
      clock.now() - MINUTE,
    );
    expect(event.privacy_rule_ref).toEqual({ scope: 'site', rule_version: 3 });
    expect(event.title).toHaveLength(512);
    expect(event.engagement_active_s).toBe(1800);
    expect(validators.validateMetadataEvent(event)).toBe(true);
  });

  it('a payload already on the wire is frozen, even with no attempt recorded (worker stopped mid-request)', async () => {
    await gate.sink(nav(ARTICLE));
    const [item] = await queued();
    await (await getDb()).put('queue', { ...item!, batch_id: 'in-flight' });
    for (let i = 0; i < 3; i += 1) {
      clock.advance(MINUTE);
      await engagement.heartbeat();
    }
    await events.checkpoint();
    expect(payload((await queued())[0])).toEqual(payload(item));
  });

  it('a retried batch keeps its IDs and bytes; a replay is all duplicates', async () => {
    await gate.sink(nav(ARTICLE));
    await gate.sink(nav('http://site.test:8791/short.html', 'Short', 2));
    const server = backend();
    const transport = transportFor(server);
    clock.advance(SESSION_WINDOW_MS);
    await events.checkpoint();
    server.failNext(1);
    await transport.flush(); // 503: rescheduled
    expect(await queued()).toHaveLength(2);
    // Engagement after the first attempt must not change what is retried.
    await events.checkpoint();
    clock.advance(10 * MINUTE);
    await events.checkpoint();
    await transport.flush();
    expect(await queued()).toEqual([]);
    const [first, second] = server.calls;
    expect(second?.ids).toEqual(first?.ids);
    expect(second?.key).toBe(first?.key);
    expect(second?.body).toBe(first?.body);

    // Replaying the same events (a lost response, a restored queue) is all duplicates.
    const replay = await server.fetch(`${ORIGIN}/ext/v1/events:batch`, { method: 'POST', body: first!.body, headers: { 'idempotency-key': 'other' } });
    const { results } = (await replay.json()) as { results: { status: string }[] };
    expect(results.map((r) => r.status)).toEqual(['duplicate', 'duplicate']);
    expect(server.stored.size).toBe(2);
  });
});

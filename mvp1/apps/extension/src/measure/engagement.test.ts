import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ConsentService } from '../consent/service';
import { FakeClock, MINUTE, SECOND } from '../core/clock';
import type { Snapshot } from '../core/engagement/intervals';
import { urlId } from '../core/normalize';
import type { Candidate } from '../observe/observer';
import { PrivacyGate } from '../privacy/gate';
import { setRule } from '../privacy/rules-store';
import { closeDb, getDb, session } from '../storage';
import { EngagementTracker } from './engagement';
import { SessionTracker } from './sessions';

const ARTICLE = 'http://site.test:8791/article.html';
const SHORT = 'http://site.test:8791/short.html';

let clock: FakeClock;
let consent: ConsentService;
let snapshot: Snapshot;
let gate: PrivacyGate;

function build(): { engagement: EngagementTracker; gate: PrivacyGate } {
  const engagement: EngagementTracker = new EngagementTracker({
    clock,
    snapshot: async () => snapshot,
    isCollecting: async () => (await consent.get()).collecting,
    isAllowed: async (url) => (await g.decideUrl(url, { ignorePause: true })).decision.level !== 'private',
  });
  const sessions = new SessionTracker({ clock, next: engagement.sessionSink, onOther: engagement.otherSink });
  const g: PrivacyGate = new PrivacyGate(consent, sessions.sink);
  return { engagement, gate: g };
}

const nav = (url: string, tabId = 1): Candidate => ({ kind: 'navigation', at: clock.now(), tabId, windowId: 1, url, title: 'T' });

async function activeSeconds(url: string): Promise<number> {
  const records = await (await getDb()).getAllFromIndex('activity', 'by_url', await urlId(url));
  return records.reduce((sum, r) => sum + r.engagement_active_s, 0);
}

async function readFor(engagement: EngagementTracker, ms: number): Promise<void> {
  const end = clock.now() + ms;
  while (clock.now() + MINUTE <= end) {
    clock.advance(MINUTE);
    await engagement.heartbeat();
  }
  clock.set(end);
}

let engagement: EngagementTracker;

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  consent = new ConsentService({ clock, hasFullAccess: async () => true });
  await consent.signedIn();
  await consent.apply({ type: 'begin_review' });
  await consent.enable({ mode: 'metadata_only', starterCategories: ['banking_payments', 'webmail', 'sign_in', 'local_network'] });
  snapshot = { focusedWindowId: 1, activeTabId: 1, idle: 'active' };
  ({ engagement, gate } = build());
});

describe('EngagementTracker', () => {
  it('credits reading time to the page session, capped at 1,800 s', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, 45 * MINUTE);
    await gate.sink({ kind: 'activated', at: clock.now(), tabId: 2, windowId: 1 });
    expect(await activeSeconds(ARTICLE)).toBe(1800);
  });

  it('navigating moves the count to the new page', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, 2 * MINUTE);
    await gate.sink(nav(SHORT));
    await readFor(engagement, 3 * MINUTE + 30 * SECOND);
    await gate.sink({ kind: 'removed', at: clock.now(), tabId: 1, windowId: 1 });
    expect(await activeSeconds(ARTICLE)).toBe(120);
    expect(await activeSeconds(SHORT)).toBe(210);
  });

  it('moving to a private page stops the count without storing anything about it', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, MINUTE);
    await gate.sink(nav('http://bank.test/accounts'));
    await readFor(engagement, 10 * MINUTE);
    expect(await activeSeconds(ARTICLE)).toBe(60);
    expect(JSON.stringify(await session.get('attention'))).not.toMatch(/bank/);
  });

  it('a page made private while being read is not credited further', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, 2 * MINUTE); // 60 s credited (heartbeats lag by the idle window)
    await setRule({ scope: 'site', pattern: 'site.test', level: 'private' }, clock);
    await readFor(engagement, 5 * MINUTE);
    expect(await activeSeconds(ARTICLE)).toBe(60);
    expect((await session.get('attention'))?.open).toBeNull();
  });

  it('pausing stops the count at once', async () => {
    await gate.sink(nav(ARTICLE));
    clock.advance(30 * SECOND);
    await consent.apply({ type: 'pause' });
    await engagement.collecting(false); // what the consent onChange hook does in the background
    await readFor(engagement, 10 * MINUTE);
    expect(await activeSeconds(ARTICLE)).toBe(30);
  });

  it('idle time is excluded', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, 3 * MINUTE);
    // Last input at 3 min; chrome reports idle 60 s later.
    clock.advance(MINUTE);
    await gate.sink({ kind: 'idle', at: clock.now(), idleState: 'idle' });
    snapshot = { ...snapshot, idle: 'idle' };
    await readFor(engagement, 10 * MINUTE);
    snapshot = { ...snapshot, idle: 'active' };
    await gate.sink({ kind: 'idle', at: clock.now(), idleState: 'active' });
    await readFor(engagement, MINUTE);
    await gate.sink({ kind: 'focus', at: clock.now(), windowId: -1 });
    expect(await activeSeconds(ARTICLE)).toBe(4 * 60);
  });

  it('survives a worker restart: a fresh tracker continues from chrome.storage.session', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, 2 * MINUTE);
    const restarted = build();
    clock.advance(MINUTE);
    await restarted.engagement.heartbeat();
    await restarted.gate.sink({ kind: 'activated', at: clock.now(), tabId: 2, windowId: 1 });
    expect(await activeSeconds(ARTICLE)).toBe(180);
  });

  it('a worker stopped without heartbeats for an hour credits only up to its last heartbeat', async () => {
    await gate.sink(nav(ARTICLE));
    await readFor(engagement, 2 * MINUTE);
    clock.advance(60 * MINUTE);
    await build().gate.sink({ kind: 'activated', at: clock.now(), tabId: 2, windowId: 1 });
    expect(await activeSeconds(ARTICLE)).toBe(120);
  });

  it('a background tab gets nothing', async () => {
    snapshot = { focusedWindowId: 1, activeTabId: 2, idle: 'active' };
    ({ engagement, gate } = build());
    await gate.sink({ kind: 'activated', at: clock.now(), tabId: 2, windowId: 1 });
    await gate.sink(nav(ARTICLE, 1)); // loads in tab 1, which is in the background
    await readFor(engagement, 60 * MINUTE);
    expect(await activeSeconds(ARTICLE)).toBe(0);
  });
});

import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ConsentService } from '../consent/service';
import { FakeClock, MINUTE, SECOND } from '../core/clock';
import { urlId } from '../core/normalize';
import type { Candidate } from '../observe/observer';
import { PrivacyGate } from '../privacy/gate';
import { setRule } from '../privacy/rules-store';
import { closeDb, getDb, session } from '../storage';
import { latestSession, SessionTracker, tabLinks, type SessionUpdate } from './sessions';

let clock: FakeClock;
let consent: ConsentService;
let updates: SessionUpdate[];
let tracker: SessionTracker;
let gate: PrivacyGate;
let ids: number;

const ARTICLE = 'http://site.test:8791/article.html';

const nav = (url: string, title = 'Article', tabId = 1): Candidate => ({ kind: 'navigation', at: clock.now(), tabId, windowId: 1, url, title });

async function allActivity() {
  return (await getDb()).getAll('activity');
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
  updates = [];
  ids = 0;
  tracker = new SessionTracker({ clock, newId: () => `vs-${(ids += 1)}`, next: (u) => void updates.push(u) });
  gate = new PrivacyGate(consent, tracker.sink);
});

describe('SessionTracker', () => {
  it('10 refreshes in 5 minutes give one activity record with one visit', async () => {
    for (let i = 0; i < 10; i += 1) {
      await gate.sink(nav(ARTICLE));
      clock.advance(30 * SECOND);
    }
    const records = await allActivity();
    expect(records).toHaveLength(1);
    expect(records[0]).toMatchObject({
      url_id: await urlId(ARTICLE),
      visit_session_id: 'vs-1',
      domain: 'site.test',
      normalized_url: ARTICLE,
      title: 'Article',
      visit_count: 1,
      is_revisit: false,
      privacy_level: 'metadata_only',
      processing_state: 'metadata_only',
      deletion_state: 'active',
      content_version_id: null,
    });
    expect(records[0]!.last_observed_at).toBe(clock.now() - 30 * SECOND);
    expect(updates.filter((u) => u.counted)).toHaveLength(1);
    expect(await tabLinks()).toEqual({ '1': { urlId: await urlId(ARTICLE), visitSessionId: 'vs-1' } });
  });

  it('events for one page load arriving together still open one session', async () => {
    await Promise.all([gate.sink(nav(ARTICLE)), gate.sink(nav(ARTICLE)), gate.sink(nav(ARTICLE))]);
    expect(await allActivity()).toHaveLength(1);
  });

  it('a return after 31 minutes is a new record marked as a revisit', async () => {
    await gate.sink(nav(ARTICLE));
    clock.advance(31 * MINUTE);
    await gate.sink(nav(ARTICLE));
    const records = (await allActivity()).sort((a, b) => a.first_observed_at - b.first_observed_at);
    expect(records.map((r) => [r.visit_session_id, r.is_revisit])).toEqual([
      ['vs-1', false],
      ['vs-2', true],
    ]);
    expect((await latestSession(await urlId(ARTICLE)))?.visit_session_id).toBe('vs-2');
  });

  it('a title change inside the window is a second counted visit', async () => {
    await gate.sink(nav(ARTICLE, 'Draft'));
    clock.advance(MINUTE);
    await gate.sink({ kind: 'title', at: clock.now(), tabId: 1, windowId: 1, url: ARTICLE, title: 'Final' });
    const [record] = await allActivity();
    expect(record).toMatchObject({ visit_count: 2, title: 'Final' });
    expect(updates.map((u) => u.counted)).toEqual([true, true]);
  });

  it('keeps state across a service-worker restart (a fresh tracker reads the stored session)', async () => {
    await gate.sink(nav(ARTICLE));
    clock.advance(2 * MINUTE);
    const restarted = new SessionTracker({ clock, newId: () => 'never-used' });
    await new PrivacyGate(consent, restarted.sink).sink(nav(ARTICLE));
    const records = await allActivity();
    expect(records).toHaveLength(1);
    expect(records[0]?.visit_session_id).toBe('vs-1');
  });

  it('private pages create no record and unlink the tab from its previous page', async () => {
    await gate.sink(nav(ARTICLE));
    expect(Object.keys(await tabLinks())).toEqual(['1']);
    await gate.sink(nav('http://bank.test/accounts', 'Balance 9876'));
    await gate.sink(nav('chrome://settings'));
    expect(await tabLinks()).toEqual({});
    const records = await allActivity();
    expect(records).toHaveLength(1);
    expect(JSON.stringify(records)).not.toMatch(/bank|9876|chrome:/);
    expect(JSON.stringify(await session.get('tabs'))).not.toMatch(/bank/);
  });

  it('closing a tab removes its link', async () => {
    await gate.sink(nav(ARTICLE, 'A', 7));
    await gate.sink({ kind: 'removed', at: clock.now(), tabId: 7, windowId: 1 });
    expect(await tabLinks()).toEqual({});
  });

  it('records the rule that decided the page', async () => {
    await setRule({ scope: 'site', pattern: 'site.test', level: 'full' }, clock, () => 'rule-1');
    await gate.sink(nav(ARTICLE));
    const [record] = await allActivity();
    expect(record).toMatchObject({
      privacy_level: 'full',
      privacy_rule: { scope: 'site', rule_id: 'rule-1' },
      processing_state: 'eligible',
    });
  });

  it('passes URL-less candidates on to the next stage', async () => {
    const others: unknown[] = [];
    const t = new SessionTracker({ clock, onOther: (g) => void others.push(g) });
    await new PrivacyGate(consent, t.sink).sink({ kind: 'activated', at: clock.now(), tabId: 1, windowId: 1 });
    expect(others).toHaveLength(1);
  });
});

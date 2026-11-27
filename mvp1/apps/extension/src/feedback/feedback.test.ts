import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ConsentService } from '../consent/service';
import { validators, type DeletionRequest, type FeedbackEvent } from '../contract';
import { FakeClock, MINUTE } from '../core/clock';
import { urlId } from '../core/normalize';
import { isTombstoned } from '../dedupe/tombstones';
import { EventBuilder } from '../measure/events';
import { SessionTracker, tabLinks } from '../measure/sessions';
import type { Candidate } from '../observe/observer';
import { PrivacyGate } from '../privacy/gate';
import { getRules, setRule } from '../privacy/rules-store';
import { closeDb, getDb, type QueueRecord } from '../storage';
import { DeletionService } from '../deletion/request';
import { FeedbackService } from './service';

const ARTICLE = 'http://site.test:8791/article.html';

let clock: FakeClock;
let consent: ConsentService;
let gate: PrivacyGate;
let events: EventBuilder;
let feedback: FeedbackService;
let access: boolean;

const nav = (url: string): Candidate => ({ kind: 'navigation', at: clock.now(), tabId: 1, windowId: 1, url, title: 'Article' });
const queue = async (kind?: QueueRecord['kind']) => (await (await getDb()).getAll('queue')).filter((q) => !kind || q.kind === kind);
const sessions = async () => (await getDb()).getAllFromIndex('activity', 'by_url', await urlId(ARTICLE));

async function setup(mode: 'metadata_only' | 'full') {
  consent = new ConsentService({ clock, hasFullAccess: async () => true });
  await consent.signedIn();
  await consent.apply({ type: 'begin_review' });
  await consent.enable({ mode, starterCategories: ['banking_payments', 'webmail', 'sign_in', 'local_network'] });
  clock.advance(1000);
  events = new EventBuilder({
    clock,
    consentEpoch: async () => (await consent.get()).consentEpoch,
    isAllowed: async (url) => (await gate.decideUrl(url, { ignorePause: true })).decision.level !== 'private',
  });
  gate = new PrivacyGate(consent, new SessionTracker({ clock, next: (u) => events.sessionSink(u) }).sink);
  const deletion = new DeletionService({ clock, auth: { status: async () => ({ signedIn: true }) as never, authorized: async () => ({ status: 200, data: undefined, headers: new Headers() }) as never } });
  feedback = new FeedbackService({
    clock,
    decide: async (url) => (await gate.decideUrl(url)).decision,
    hasOriginAccess: async () => access,
    allowFullForPage: async (url) => void (await setRule({ scope: 'page', pattern: url, level: 'full' }, clock)),
    installId: async () => '0190a000-0000-4000-8000-00000000beef',
    afterChange: async (record) => void (await events.commit(record)),
    deleteItem: (urlId) => deletion.delete({ scope: 'item', urlId }),
  });
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  access = false;
});

describe('Save', () => {
  it('marks the page saved and sends one contract-valid feedback event, even on a double click', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    const outcomes = await Promise.all([feedback.save({ url: ARTICLE }), feedback.save({ url: ARTICLE })]);
    expect(outcomes.sort()).toEqual(['already_saved', 'saved']);
    const items = await queue('feedback');
    expect(items).toHaveLength(1);
    const event = items[0]!.payload as FeedbackEvent;
    expect(validators.validateFeedbackEvent(event)).toBe(true);
    expect(event).toMatchObject({ feedback_type: 'save', target: { url_id: await urlId(ARTICLE) } });
    expect((await sessions())[0]?.saved).toBe(true);
    expect(await feedback.save({ url: ARTICLE })).toBe('already_saved');
    expect(await queue('feedback')).toHaveLength(1);
  });

  it('on a page that is metadata-only by default, asks first; declining sends nothing', async () => {
    await setup('metadata_only');
    await gate.sink(nav(ARTICLE));
    expect(await feedback.save({ url: ARTICLE })).toBe('needs_full');
    expect(await feedback.save({ url: ARTICLE }, { allowFull: true })).toBe('needs_full'); // access was not granted
    expect(await queue('feedback')).toEqual([]);
    expect((await getRules()).rules).toEqual([]);

    access = true;
    expect(await feedback.save({ url: ARTICLE }, { allowFull: true })).toBe('saved');
    expect((await getRules()).rules).toEqual([expect.objectContaining({ scope: 'page', pattern: ARTICLE, level: 'full' })]);
    expect((await sessions())[0]).toMatchObject({ saved: true, privacy_level: 'full', processing_state: 'eligible' });
    expect(await queue('feedback')).toHaveLength(1);
  });

  it('never overrides a private page or the user’s own metadata-only rule', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    access = true;
    await setRule({ scope: 'site', pattern: 'site.test', level: 'metadata_only' }, clock);
    expect(await feedback.save({ url: ARTICLE }, { allowFull: true })).toBe('blocked_by_rule');
    await setRule({ scope: 'site', pattern: 'site.test', level: 'private' }, clock);
    expect(await feedback.save({ url: ARTICLE }, { allowFull: true })).toBe('private');
    expect(await feedback.save({ url: 'http://bank.test/' })).toBe('not_collected');
    expect(await queue('feedback')).toEqual([]);
  });

  it('a new session of a saved page stays saved', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    await feedback.save({ url: ARTICLE });
    clock.advance(31 * MINUTE);
    await gate.sink(nav(ARTICLE));
    expect((await sessions()).map((s) => s.saved)).toEqual([true, true]);
  });
});

describe('Ignore', () => {
  it('suppresses the page, withdraws unsent items, and sends one ignore event', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    const id = await urlId(ARTICLE);
    // A queued content item for the page (shape only; the transport is not involved here).
    await (await getDb()).put('queue', { event_id: 'c1', kind: 'content', payload: {}, privacy_level: 'full', url_id: id, page_url: ARTICLE, created_at: 0, expires_at: clock.now() + MINUTE * 60, attempts: 0, next_attempt_at: 0, batch_id: null, state: 'pending', last_error: null });
    expect(await queue('metadata')).toHaveLength(1);

    expect(await feedback.ignore({ url: ARTICLE })).toBe('ignored');
    expect(await feedback.ignore({ url: ARTICLE })).toBe('already_ignored');
    expect((await sessions())[0]?.suppressed).toBe(true);
    expect(await queue('metadata')).toEqual([]); // never promoted
    expect(await queue('content')).toEqual([]); // never processed
    const items = await queue('feedback');
    expect(items.map((i) => (i.payload as FeedbackEvent).feedback_type)).toEqual(['ignore']);

    clock.advance(31 * MINUTE);
    await gate.sink(nav(ARTICLE));
    expect((await sessions()).every((s) => s.suppressed)).toBe(true);
    expect(await queue('metadata')).toEqual([]);
  });
});

describe('Delete', () => {
  it('removes everything locally at once, tombstones the page and queues a deletion request', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    const id = await urlId(ARTICLE);
    expect(Object.keys(await tabLinks())).toEqual(['1']);

    expect(await feedback.remove({ url: ARTICLE })).toBe('deleted');
    expect(await sessions()).toEqual([]);
    expect(await queue('metadata')).toEqual([]);
    expect(await tabLinks()).toEqual({});
    expect(await isTombstoned([id], clock)).toBe(true);
    const [deletion] = await queue('deletion');
    const request = deletion?.payload as DeletionRequest;
    expect(validators.validateDeletionRequest(request)).toBe(true);
    expect(request).toMatchObject({ scope: 'item', url_id: id });

    // Never collected again.
    clock.advance(MINUTE);
    await gate.sink(nav(ARTICLE));
    expect(await sessions()).toEqual([]);
    expect(await queue('metadata')).toEqual([]);
    expect(await tabLinks()).toEqual({});
  });
});

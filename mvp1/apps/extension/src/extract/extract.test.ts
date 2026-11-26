import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ConsentService } from '../consent/service';
import { validators, type ContentEvent, type MetadataEvent } from '../contract';
import { FakeClock, MINUTE } from '../core/clock';
import { contentVersionId } from '../core/identity/content-version';
import { urlId } from '../core/normalize';
import { SPEC_BANDS } from '../core/scoring/bands';
import { addTombstone } from '../dedupe/tombstones';
import { EventBuilder } from '../measure/events';
import { SessionTracker } from '../measure/sessions';
import type { Candidate } from '../observe/observer';
import { PrivacyGate } from '../privacy/gate';
import { setRule } from '../privacy/rules-store';
import { closeDb, getDb, updateActivity, type ActivityRecord, type QueueRecord } from '../storage';
import { ContentExtractor, EXTRACTION_METHOD } from './content';
import { extractionEligibility, type EligibilityInput } from './eligibility';
import { MAX_READABLE_TEXT_BYTES, prepareText, truncateUtf8 } from './text';

const ARTICLE = 'http://site.test:8791/article.html';
const TEXT = 'Knowledge graphs connect facts.\n\nThey help an assistant remember.';

describe('extraction eligibility (INV-3, INV-4)', () => {
  const base: EligibilityInput = {
    collecting: true,
    privacyLevel: 'full',
    hostPermission: true,
    normalPage: true,
    tombstoned: false,
    suppressed: false,
    score: 61,
    saved: false,
    bands: SPEC_BANDS,
    processingState: 'eligible',
  };

  it('needs every condition; the first failing one is reported', () => {
    expect(extractionEligibility(base)).toEqual({ eligible: true });
    const cases: [Partial<EligibilityInput>, string][] = [
      [{ collecting: false }, 'collection_off'],
      [{ privacyLevel: 'metadata_only' }, 'not_full'],
      [{ privacyLevel: 'private' }, 'not_full'],
      [{ hostPermission: false }, 'no_permission'],
      [{ normalPage: false }, 'not_normal'],
      [{ tombstoned: true }, 'tombstoned'],
      [{ suppressed: true }, 'ignored'],
      [{ score: 60 }, 'low_score'],
      [{ score: null }, 'low_score'],
      [{ processingState: 'processed' }, 'already_done'],
      [{ processingState: 'failed' }, 'already_done'],
    ];
    for (const [change, reason] of cases) expect(extractionEligibility({ ...base, ...change })).toEqual({ eligible: false, reason });
  });

  it('60 → no extraction; 61 → extraction; Save overrides a low score but never privacy', () => {
    expect(extractionEligibility({ ...base, score: 60 }).eligible).toBe(false);
    expect(extractionEligibility({ ...base, score: 61 }).eligible).toBe(true);
    expect(extractionEligibility({ ...base, score: 5, saved: true }).eligible).toBe(true);
    expect(extractionEligibility({ ...base, score: 5, saved: true, privacyLevel: 'metadata_only' }).eligible).toBe(false);
  });
});

describe('readable text limits', () => {
  it('cuts at a UTF-8 character boundary', () => {
    expect(truncateUtf8('aé€😀', 4)).toEqual({ text: 'aé', truncated: true }); // 1 + 2 bytes; € would need 3 more
    expect(truncateUtf8('abc', 3)).toEqual({ text: 'abc', truncated: false });
  });

  it('caps huge text at 100 KB and hashes exactly what is sent', async () => {
    const prepared = await prepareText('word '.repeat(60_000));
    expect(prepared?.truncated).toBe(true);
    expect(new TextEncoder().encode(prepared!.text).length).toBeLessThanOrEqual(MAX_READABLE_TEXT_BYTES);
    expect(prepared?.contentVersionId).toBe(await contentVersionId(prepared!.text));
    expect(await prepareText('   \n  ')).toBeNull();
  });
});

describe('ContentExtractor', () => {
  let clock: FakeClock;
  let consent: ConsentService;
  let gate: PrivacyGate;
  let events: EventBuilder;
  let inject: ReturnType<typeof vi.fn>;
  let tabUrl: string | undefined;
  let access: boolean;
  let extractor: ContentExtractor;

  const nav = (url: string): Candidate => ({ kind: 'navigation', at: clock.now(), tabId: 1, windowId: 1, url, title: 'Knowledge graphs' });
  const queue = async (kind: QueueRecord['kind']) => (await (await getDb()).getAll('queue')).filter((q) => q.kind === kind);
  const session = async (): Promise<ActivityRecord> => (await (await getDb()).getAllFromIndex('activity', 'by_url', await urlId(ARTICLE))).sort((a, b) => b.first_observed_at - a.first_observed_at)[0]!;
  async function scoreSession(score: number): Promise<ActivityRecord> {
    const record = await session();
    return (await updateActivity([record.url_id, record.visit_session_id], (r) => ({
      ...r,
      importance: { score, components: { G: 0, P: 0, I: 0, V: 0, E: 0, F: 0 }, weights_version: 'test' },
    })))!;
  }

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
    extractor = new ContentExtractor({
      clock,
      collecting: async () => (await consent.get()).state === 'enabled',
      decide: async (url) => {
        const { page, decision } = await gate.decideUrl(url);
        return { level: decision.level, supported: page.supported, capped: decision.capped };
      },
      hasOriginAccess: async () => access,
      tabUrl: async () => tabUrl,
      inject: inject as unknown as (tabId: number) => Promise<unknown>,
      config: async () => null,
      installId: async () => '0190a000-0000-4000-8000-00000000beef',
      recommit: (r) => events.commit(r),
    });
  }

  beforeEach(async () => {
    fakeBrowser.reset();
    await closeDb();
    globalThis.indexedDB = new IDBFactory();
    clock = new FakeClock('2026-12-01T10:00:00Z');
    inject = vi.fn(async () => ({ ok: true, text: TEXT, lang: 'en' }));
    tabUrl = ARTICLE;
    access = true;
  });

  it('metadata-only pages never reach the injector (INV-3)', async () => {
    await setup('metadata_only');
    await gate.sink(nav(ARTICLE));
    expect(await extractor.consider(await scoreSession(100))).toBe('not_full');
    expect(await extractor.considerOpenTabs()).toEqual(['not_full']);
    expect(inject).not.toHaveBeenCalled();
  });

  it('score 60 → no extraction (INV-4); 61 → one contract-valid content event after its metadata', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    expect(await extractor.consider(await scoreSession(60))).toBe('low_score');
    expect(inject).not.toHaveBeenCalled();

    expect(await extractor.consider(await scoreSession(61))).toBe('queued');
    expect(inject).toHaveBeenCalledTimes(1);
    const [content] = await queue('content');
    const event = content?.payload as ContentEvent;
    expect(validators.validateContentEvent(event)).toBe(true);
    const record = await session();
    expect(event).toMatchObject({
      metadata_event_id: record.event_id,
      privacy_level: 'full',
      readable_text: TEXT,
      truncated: false,
      extraction_method: EXTRACTION_METHOD,
      language: 'en',
      content_version_id: await contentVersionId(TEXT),
    });
    expect(record).toMatchObject({ processing_state: 'queued', content_version_id: event.content_version_id });
    const [metadata] = await queue('metadata');
    expect(metadata?.payload as MetadataEvent).toMatchObject({ processing_state: 'queued_content', content_version_id: event.content_version_id });
    expect(content?.next_attempt_at).toBe(metadata?.next_attempt_at);

    // Once per session.
    expect(await extractor.consider(record)).toBe('already_done');
    expect(inject).toHaveBeenCalledTimes(1);
  });

  it('unchanged content is not sent again in a later session; changed content gets a new version', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    await extractor.consider(await scoreSession(80));
    clock.advance(31 * MINUTE);
    await gate.sink(nav(ARTICLE));
    expect(await extractor.consider(await scoreSession(80))).toBe('unchanged');
    expect(await queue('content')).toHaveLength(1);
    expect((await session()).processing_state).toBe('processed');

    clock.advance(31 * MINUTE);
    await gate.sink(nav(ARTICLE));
    inject.mockResolvedValueOnce({ ok: true, text: `${TEXT} Updated.` });
    expect(await extractor.consider(await scoreSession(80))).toBe('queued');
    expect(await queue('content')).toHaveLength(2);
  });

  it('deleted (tombstoned) content never returns', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    await addTombstone(await contentVersionId(TEXT), 'content', clock);
    expect(await extractor.consider(await scoreSession(90))).toBe('unchanged');
    expect(await queue('content')).toEqual([]);
    expect((await session()).content_version_id).toBeNull();
  });

  it('needs host access for the page, and the tab still showing the page', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    access = false;
    expect(await extractor.consider(await scoreSession(90))).toBe('no_permission');
    access = true;
    tabUrl = 'http://site.test:8791/short.html';
    expect(await extractor.consider(await scoreSession(90))).toBe('tab_moved');
    expect(inject).not.toHaveBeenCalled();
  });

  it('a failed extraction is visible and keeps the metadata event', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    inject.mockResolvedValueOnce({ ok: false, error: 'no_readable_text' });
    expect(await extractor.consider(await scoreSession(90))).toBe('failed');
    expect((await session()).processing_state).toBe('failed');
    expect(await queue('metadata')).toHaveLength(1);
    expect(await queue('content')).toEqual([]);
  });

  it('a page made private while extracting keeps no text', async () => {
    await setup('full');
    await gate.sink(nav(ARTICLE));
    inject.mockImplementationOnce(async () => {
      await setRule({ scope: 'site', pattern: 'site.test', level: 'private' }, clock);
      return { ok: true, text: TEXT };
    });
    expect(await extractor.consider(await scoreSession(90))).toBe('not_full');
    expect(await queue('content')).toEqual([]);
    expect(JSON.stringify(await (await getDb()).getAll('activity'))).not.toContain('Knowledge graphs connect');
  });
});

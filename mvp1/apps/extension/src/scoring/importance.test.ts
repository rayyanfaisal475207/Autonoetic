import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import type { Config, MetadataEvent, ScoringContext } from '../contract';
import { DAY, FakeClock, MINUTE } from '../core/clock';
import { closeDb, getDb, type ActivityRecord } from '../storage';
import { EventBuilder } from '../measure/events';
import { ImportanceScorer } from './importance';

const NOW = new Date('2026-12-01T10:00:00Z').getTime();
const URL_ID = `sha256:${'b'.repeat(64)}`;

const CONTEXT: ScoringContext = {
  context_version: 'ctx_1',
  generated_at: '2026-12-01T09:00:00Z',
  goals: [{ topic_id: '0190a000-0000-7000-8000-000000000001', label: 'Learn knowledge graphs', keywords: ['knowledge graph'] }],
};

let clock: FakeClock;
let context: ScoringContext | null;
let config: Config | null;
let paused: boolean;

function record(overrides: Partial<ActivityRecord> = {}): ActivityRecord {
  return {
    url_id: URL_ID,
    visit_session_id: crypto.randomUUID(),
    event_id: '0190a000-0000-7000-8000-0000000000aa',
    domain: 'site.test',
    normalized_url: 'http://site.test:8791/article.html',
    title: 'Knowledge graph basics',
    first_observed_at: NOW,
    last_observed_at: NOW,
    visit_count: 1,
    visit_times: [NOW],
    engagement_active_s: 900,
    is_revisit: false,
    privacy_level: 'metadata_only',
    privacy_rule: { scope: 'default', rule_version: 0 },
    content_version_id: null,
    processing_state: 'metadata_only',
    deletion_state: 'active',
    suppressed: false,
    ...overrides,
  };
}

const scorer = () =>
  new ImportanceScorer({ clock, context: async () => context, config: async () => config, paused: async () => paused });

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock(NOW);
  context = CONTEXT;
  config = null;
  paused = false;
});

describe('ImportanceScorer', () => {
  it('combines relevance, visits across sessions, engagement and feedback', async () => {
    const db = await getDb();
    await db.put('activity', record({ visit_session_id: crypto.randomUUID(), visit_times: [NOW - 7 * DAY], first_observed_at: NOW - 7 * DAY }));
    const current = record();
    await db.put('activity', current);
    const scored = await scorer().score(current);
    // G: "knowledge graph" phrase, 2·sat(1)/min(3,2) = 1 → 100. V: 25·(1 + e^-1) = 34.2 → 34. E: 900/1800 → 50.
    expect(scored?.importance).toEqual({ score: 38, components: { G: 100, P: 0, I: 0, V: 34, E: 50, F: 0 }, weights_version: 'spec-v1' });
    // 0.30·100 + 0.10·34 + 0.10·50 = 38.4 → 38
    expect(scored?.visitsLast30Days).toBe(2);
    const saved = await scorer().score({ ...current, saved: true });
    expect(saved?.importance.score).toBe(53); // + 0.15·100
  });

  it('caps the score at 35 with no goals, projects or interests', async () => {
    context = null;
    const scored = await scorer().score(record({ saved: true, engagement_active_s: 1800, visit_times: [NOW, NOW, NOW, NOW] }));
    expect(scored?.importance.components).toMatchObject({ G: 0, P: 0, I: 0, V: 100, E: 100, F: 100 });
    expect(scored?.importance.score).toBe(35);
    const explanation = await scorer().explain(record());
    expect(explanation?.reasons[0]).toBe('You have no goals, projects or interests yet, so the score is at most 35');
  });

  it('uses weights, bands and weights_version from central config', async () => {
    config = { config_version: 'cfg_9', weights_version: 'w-2027', weights: { G: 0.6, P: 0, I: 0, V: 0, E: 0, F: 0.4 }, bands: { low_max: 20, medium_max: 40, important_max: 70 } };
    const scored = await scorer().score(record());
    expect(scored?.importance).toMatchObject({ score: 60, weights_version: 'w-2027' });
    expect((await scorer().explain(record()))?.band).toBe('important');
  });

  it('does not score while paused, or ignored (suppressed) and deleted pages', async () => {
    paused = true;
    expect(await scorer().score(record())).toBeNull();
    paused = false;
    expect(await scorer().score(record({ suppressed: true }))).toBeNull();
    expect(await scorer().score(record({ deletion_state: 'delete_requested' }))).toBeNull();
  });

  it('the event carries the score, and the record keeps it', async () => {
    const r = record();
    await (await getDb()).put('activity', r);
    const s = scorer();
    const builder = new EventBuilder({
      clock,
      consentEpoch: async () => NOW - MINUTE,
      isAllowed: async () => true,
      importance: async (rec) => (await s.score(rec))?.importance ?? null,
    });
    expect(await builder.commit(r)).toBe(true);
    const [item] = await (await getDb()).getAll('queue');
    const event = item?.payload as MetadataEvent;
    // 0.30·100 + 0.10·25 + 0.10·50 = 37.5 → 38 (half up)
    expect(event.importance).toEqual({ score: 38, components: { G: 100, P: 0, I: 0, V: 25, E: 50, F: 0 }, weights_version: 'spec-v1' });
    expect((await (await getDb()).get('activity', [r.url_id, r.visit_session_id]))?.importance).toEqual(event.importance);
  });
});

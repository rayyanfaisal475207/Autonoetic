import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { DAY, FakeClock, HOUR } from '../core/clock';
import { addTombstone, TOMBSTONE_RETENTION_MS } from '../dedupe/tombstones';
import { closeDb, getDb, local, type ActivityRecord, type QueueRecord } from '../storage';
import { ACTIVITY_RETENTION_MS, DIAGNOSTICS_RETENTION_MS, runRetention } from './jobs';

const START = new Date('2026-12-01T10:00:00Z').getTime();
let clock: FakeClock;

function activity(id: string, lastObserved: number): ActivityRecord {
  return {
    url_id: `sha256:${id.padEnd(64, '0')}`,
    visit_session_id: id,
    domain: 'site.test',
    normalized_url: `https://site.test/${id}`,
    title: null,
    first_observed_at: lastObserved,
    last_observed_at: lastObserved,
    visit_count: 1,
    visit_times: [lastObserved],
    engagement_active_s: 0,
    is_revisit: false,
    privacy_level: 'metadata_only',
    privacy_rule: { scope: 'default', rule_version: 0 },
    content_version_id: null,
    processing_state: 'metadata_only',
    deletion_state: 'active',
    suppressed: false,
  };
}

function queued(id: string, kind: QueueRecord['kind'], expiresAt: number): QueueRecord {
  return { event_id: id, kind, payload: {}, privacy_level: null, url_id: null, page_url: null, created_at: 0, expires_at: expiresAt, attempts: 0, next_attempt_at: 0, batch_id: null, state: 'pending', last_error: null };
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock(START);
});

describe('local retention (M28, D20)', () => {
  it('removes exactly the expired rows at each boundary', async () => {
    const db = await getDb();
    const now = clock.now();
    // Activity: 30 days after it was last observed.
    await db.put('activity', activity('a-kept', now - ACTIVITY_RETENTION_MS));
    await db.put('activity', activity('a-gone', now - ACTIVITY_RETENTION_MS - 1));
    // Diagnostics: 7 days.
    await db.add('diag', { at: now - DIAGNOSTICS_RETENTION_MS, event: 'kept' });
    await db.add('diag', { at: now - DIAGNOSTICS_RETENTION_MS - 1, event: 'gone' });
    // Queue: content 24 h and metadata 30 days, as their expiry times.
    await db.put('queue', queued('content-kept', 'content', now));
    await db.put('queue', queued('content-gone', 'content', now - 1));
    await db.put('queue', queued('metadata-kept', 'metadata', now + HOUR));
    await db.put('queue', queued('metadata-gone', 'metadata', now - DAY));
    // Tombstones: 2 years.
    await addTombstone('t-gone', 'url', new FakeClock(now - TOMBSTONE_RETENTION_MS - 1));
    await addTombstone('t-kept', 'url', new FakeClock(now - TOMBSTONE_RETENTION_MS));

    const report = await runRetention(clock);
    expect(report.removed).toEqual({ activity: 1, diagnostics: 1, queue: 2, tombstones: 1 });
    expect((await db.getAll('activity')).map((a) => a.visit_session_id)).toEqual(['a-kept']);
    expect((await db.getAll('diag')).map((d) => d.event)).toEqual(['kept']);
    expect((await db.getAll('queue')).map((q) => q.event_id).sort()).toEqual(['content-kept', 'metadata-kept']);
    expect((await db.getAll('tombstones')).map((t) => t.key)).toEqual(['t-kept']);
  });

  it('a page last seen 31 days ago is gone; one seen 29 days ago stays; the next day it goes too', async () => {
    const db = await getDb();
    await db.put('activity', activity('old', clock.now() - 31 * DAY));
    await db.put('activity', activity('recent', clock.now() - 29 * DAY));
    await runRetention(clock);
    expect((await db.getAll('activity')).map((a) => a.visit_session_id)).toEqual(['recent']);
    clock.advance(DAY + 1);
    await runRetention(clock);
    expect(await db.getAll('activity')).toEqual([]);
  });

  it('records counts only', async () => {
    await (await getDb()).put('activity', activity('secret-page', clock.now() - 40 * DAY));
    await runRetention(clock);
    const stored = await local.get('retention');
    expect(stored).toEqual({ at: clock.now(), removed: { activity: 1, diagnostics: 0, queue: 0, tombstones: 0 } });
    expect(JSON.stringify(stored)).not.toContain('secret');
  });
});

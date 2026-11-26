import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { DAY, FakeClock } from '../core/clock';
import {
  closeDb,
  counts,
  DB_VERSION,
  ensureInstall,
  getDb,
  local,
  MIGRATIONS,
  openDatabase,
  purgeAll,
  purgeBefore,
  purgeWhere,
  session,
  type ActivityRecord,
  type QueueRecord,
} from './index';

const NOW = new Date('2026-12-01T10:00:00Z').getTime();

function activity(urlId: string, at: number, domain = 'arxiv.org'): ActivityRecord {
  return {
    url_id: urlId,
    visit_session_id: `s-${urlId}-${at}`,
    domain,
    normalized_url: `https://${domain}/x`,
    title: 'Title',
    first_observed_at: at,
    last_observed_at: at,
    visit_count: 1,
    visit_times: [at],
    engagement_active_s: 10,
    is_revisit: false,
    privacy_level: 'metadata_only',
    privacy_rule: { scope: 'default', rule_version: 1 },
    content_version_id: null,
    processing_state: 'metadata_only',
    deletion_state: 'active',
    suppressed: false,
  };
}

function queued(id: string, expiresAt: number): QueueRecord {
  return {
    event_id: id,
    kind: 'metadata',
    payload: {},
    privacy_level: 'metadata_only',
    url_id: null,
    page_url: null,
    created_at: NOW,
    expires_at: expiresAt,
    attempts: 0,
    next_attempt_at: NOW,
    batch_id: null,
    state: 'pending',
    last_error: null,
  };
}

beforeEach(async () => {
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  fakeBrowser.reset();
});

describe('database', () => {
  it('opens at the latest version with every store and index', async () => {
    const db = await getDb();
    expect(db.version).toBe(DB_VERSION);
    expect([...db.objectStoreNames].sort()).toEqual(['activity', 'diag', 'queue', 'tombstones']);
    const tx = db.transaction(['activity', 'queue', 'tombstones', 'diag']);
    expect([...tx.objectStore('activity').indexNames].sort()).toEqual(['by_domain', 'by_last_observed', 'by_url']);
    expect([...tx.objectStore('queue').indexNames].sort()).toEqual(['by_expires', 'by_next_attempt', 'by_url']);
    expect([...tx.objectStore('tombstones').indexNames]).toEqual(['by_expires']);
    expect([...tx.objectStore('diag').indexNames]).toEqual(['by_at']);
  });

  it('upgrading keeps data written by the previous version', async () => {
    const v1 = await openDatabase('upgrade-test', MIGRATIONS);
    await v1.put('activity', activity('sha256:aa', NOW));
    await v1.add('diag', { at: NOW, event: 'started' });
    v1.close();

    const v2Migrations = [
      ...MIGRATIONS,
      (_db: unknown, tx: { objectStore(name: 'activity'): { createIndex(n: string, k: string): void } }) => {
        tx.objectStore('activity').createIndex('by_first_observed', 'first_observed_at');
      },
    ] as unknown as typeof MIGRATIONS;
    const v2 = await openDatabase('upgrade-test', v2Migrations);
    expect(v2.version).toBe(MIGRATIONS.length + 1);
    expect(await v2.get('activity', ['sha256:aa', `s-sha256:aa-${NOW}`])).toMatchObject({ url_id: 'sha256:aa' });
    expect(await v2.count('diag')).toBe(1);
    expect([...v2.transaction('activity').store.indexNames]).toContain('by_first_observed');
    v2.close();
  });
});

describe('chrome.storage accessors', () => {
  it('get, set, update and remove typed keys', async () => {
    expect(await local.get('consent')).toBeUndefined();
    await local.set('consent', { state: 'installed_off' });
    expect(await local.get('consent')).toEqual({ state: 'installed_off' });
    await local.update('consent', (current) => ({ ...current, state: 'signed_in' }));
    expect((await local.get('consent'))?.state).toBe('signed_in');
    await local.remove('consent');
    expect(await local.get('consent')).toBeUndefined();

    await session.set('accessToken', { token: 'a'.repeat(32), expiresAt: NOW });
    expect((await session.get('accessToken'))?.expiresAt).toBe(NOW);
  });

  it('creates the install ID once', async () => {
    const clock = new FakeClock(NOW);
    const first = await ensureInstall(clock, () => '11111111-1111-4111-8111-111111111111');
    const second = await ensureInstall(clock, () => '22222222-2222-4222-8222-222222222222');
    expect(second).toEqual(first);
    expect(first).toEqual({ installId: '11111111-1111-4111-8111-111111111111', installedAt: NOW });
  });
});

describe('purging', () => {
  it('purgeAll leaves every store and both storage areas empty', async () => {
    const db = await getDb();
    await db.put('activity', activity('sha256:aa', NOW));
    await db.put('queue', queued('e1', NOW + DAY));
    await db.put('tombstones', { key: 'sha256:bb', kind: 'url', created_at: NOW, expires_at: NOW + DAY });
    await db.add('diag', { at: NOW, event: 'x' });
    await local.set('consent', { state: 'enabled', consentEpoch: NOW });
    await session.set('tabs', { '1': { urlId: 'sha256:aa' } });
    await ensureInstall(new FakeClock(NOW));

    await purgeAll();
    expect(await counts()).toEqual({ activity: 0, queue: 0, tombstones: 0, diag: 0 });
    expect(await local.get('consent')).toBeUndefined();
    expect(await local.get('install')).toBeUndefined();
    expect(await session.get('tabs')).toBeUndefined();
  });

  it('purgeAll can keep the install ID', async () => {
    const install = await ensureInstall(new FakeClock(NOW));
    await purgeAll({ keepInstall: true });
    expect(await local.get('install')).toEqual(install);
  });

  it('purgeWhere deletes only matching records', async () => {
    const db = await getDb();
    await db.put('activity', activity('sha256:aa', NOW, 'arxiv.org'));
    await db.put('activity', activity('sha256:bb', NOW, 'bank.example'));
    await db.put('activity', activity('sha256:cc', NOW + 1, 'bank.example'));
    expect(await purgeWhere('activity', (r) => r.domain === 'bank.example')).toBe(2);
    expect((await db.getAll('activity')).map((r) => r.url_id)).toEqual(['sha256:aa']);
  });

  it('purgeBefore removes exactly the records older than the cut-off', async () => {
    const db = await getDb();
    const cutOff = NOW - 30 * DAY;
    await db.put('activity', activity('sha256:old', cutOff - 1));
    await db.put('activity', activity('sha256:edge', cutOff));
    await db.put('activity', activity('sha256:new', NOW));
    await db.put('queue', queued('expired', NOW - 1));
    await db.put('queue', queued('live', NOW + DAY));
    expect(await purgeBefore('activity', cutOff)).toBe(1);
    expect((await db.getAll('activity')).map((r) => r.url_id).sort()).toEqual(['sha256:edge', 'sha256:new']);
    expect(await purgeBefore('queue', NOW)).toBe(1);
    expect((await db.getAll('queue')).map((r) => r.event_id)).toEqual(['live']);
  });
});

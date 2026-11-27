import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ConsentService } from '../consent/service';
import { validators, type DisconnectRequest } from '../contract';
import { FakeClock } from '../core/clock';
import { isTombstoned } from '../dedupe/tombstones';
import { closeDb, getDb, local, type ActivityRecord, type QueueRecord } from '../storage';
import { DisconnectService } from './disconnect';

const NOW = new Date('2026-12-01T10:00:00Z').getTime();
const URL_ID = `sha256:${'d'.repeat(64)}`;
let clock: FakeClock;
let consent: ConsentService;
let signOut: ReturnType<typeof vi.fn>;
let flush: ReturnType<typeof vi.fn>;
let tracked: string[];

const RECORD: ActivityRecord = {
  url_id: URL_ID,
  visit_session_id: 's1',
  domain: 'site.test',
  normalized_url: 'http://site.test/a',
  title: 'A',
  first_observed_at: NOW - 1000,
  last_observed_at: NOW,
  visit_count: 1,
  visit_times: [NOW - 1000],
  engagement_active_s: 0,
  is_revisit: false,
  privacy_level: 'metadata_only',
  privacy_rule: { scope: 'default', rule_version: 0 },
  content_version_id: null,
  processing_state: 'metadata_only',
  deletion_state: 'active',
  suppressed: false,
};

const item = (id: string, kind: QueueRecord['kind']): QueueRecord => ({
  event_id: id,
  kind,
  payload: {},
  privacy_level: null,
  url_id: kind === 'deletion' ? null : URL_ID,
  page_url: null,
  created_at: 0,
  expires_at: NOW + 1e9,
  attempts: 0,
  next_attempt_at: 0,
  batch_id: null,
  state: 'pending',
  last_error: null,
});

function service() {
  return new DisconnectService({
    clock,
    consent,
    signOut: signOut as unknown as () => Promise<void>,
    flush: flush as unknown as () => Promise<unknown>,
    trackDeletion: async (id) => void tracked.push(id),
    newId: () => '0190a000-0000-7000-8000-0000000000aa',
  });
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock(NOW);
  consent = new ConsentService({ clock, hasFullAccess: async () => true });
  await consent.signedIn();
  await consent.apply({ type: 'begin_review' });
  await consent.enable({ mode: 'metadata_only', starterCategories: [] });
  signOut = vi.fn(async () => undefined);
  flush = vi.fn(async () => undefined);
  tracked = [];
  const db = await getDb();
  await db.put('activity', RECORD);
  for (const q of [item('m', 'metadata'), item('c', 'content'), item('f', 'feedback'), item('del', 'deletion')]) await db.put('queue', q);
});

describe('disconnect (M27)', () => {
  it('"Stop collection only": stops at once, keeps what was collected, withdraws unsent events, queues the request', async () => {
    const record = await service().disconnect('stop_collection');
    expect((await consent.get()).state).toBe('stopped');
    const db = await getDb();
    expect(await db.getAll('activity')).toEqual([RECORD]);
    const queue = await db.getAll('queue');
    expect(queue.map((q) => q.kind).sort()).toEqual(['deletion', 'disconnect']); // the user's deletion still goes
    const request = queue.find((q) => q.kind === 'disconnect')!.payload as DisconnectRequest;
    expect(validators.validateDisconnectRequest(request)).toBe(true);
    expect(request.choice).toBe('stop_collection');
    expect(flush).toHaveBeenCalled();
    expect(record).toMatchObject({ choice: 'stop_collection', done: false });
    expect(signOut).not.toHaveBeenCalled(); // not before the account has it
  });

  it('"Stop and ignore": everything collected is excluded (never processed or promoted)', async () => {
    await service().disconnect('stop_and_exclude');
    expect((await (await getDb()).getAll('activity'))[0]).toMatchObject({ suppressed: true });
  });

  it('"Stop and delete everything": deleted here at once and tombstoned', async () => {
    await service().disconnect('stop_and_delete');
    const db = await getDb();
    expect(await db.getAll('activity')).toEqual([]);
    expect(await isTombstoned([URL_ID], clock)).toBe(true);
    expect((await db.getAll('queue')).map((q) => q.kind).sort()).toEqual(['deletion', 'disconnect']);
  });

  it('signs out once the account accepted it, and tracks the deletion it started', async () => {
    const s = service();
    await s.disconnect('stop_and_delete');
    await s.accepted('0190a000-0000-7000-8000-0000000000aa', { choice: 'stop_and_delete', retained_data_policy: 'delete_requested', deletion_id: '0190a000-0000-7000-8000-0000000000d1' });
    expect(signOut).toHaveBeenCalledTimes(1);
    expect(tracked).toEqual(['0190a000-0000-7000-8000-0000000000d1']);
    expect(await s.current()).toMatchObject({ done: true, retainedDataPolicy: 'delete_requested' });
    await s.clear();
    expect(await local.get('disconnect')).toBeUndefined();
  });

  it('a disconnect command from the account runs the same local flow and sends nothing back', async () => {
    await service().fromCommand('stop_and_exclude');
    const db = await getDb();
    expect((await db.getAll('activity'))[0]?.suppressed).toBe(true);
    expect((await db.getAll('queue')).map((q) => q.kind)).toEqual(['deletion']);
    expect(signOut).toHaveBeenCalledTimes(1);
    expect((await consent.get()).state).toBe('stopped');
  });
});

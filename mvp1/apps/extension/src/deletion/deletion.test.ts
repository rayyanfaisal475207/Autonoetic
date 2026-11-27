import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import type { ApiRequest } from '../api/http';
import { validators, type DeletionRequest } from '../contract';
import { DAY, FakeClock } from '../core/clock';
import { isTombstoned } from '../dedupe/tombstones';
import { closeDb, getDb, type ActivityRecord, type QueueRecord } from '../storage';
import { purgeLocal, previewPurge } from './local-purge';
import { DeletionService } from './request';
import { describeTarget, matches, normalizeDomain, requestFor, validTarget, type DeletionTarget } from './scopes';

const NOW = new Date('2026-12-01T10:00:00Z').getTime();
let clock: FakeClock;

function record(domain: string, path: string, at: number, version: string | null = null): ActivityRecord {
  const id = `sha256:${Buffer.from(`${domain}${path}`).toString('hex').padEnd(64, '0').slice(0, 64)}`;
  return {
    url_id: id,
    visit_session_id: `${domain}${path}-${at}`,
    domain,
    normalized_url: `https://${domain}${path}`,
    title: null,
    first_observed_at: at,
    last_observed_at: at + 60_000,
    visit_count: 1,
    visit_times: [at],
    engagement_active_s: 0,
    is_revisit: false,
    privacy_level: version ? 'full' : 'metadata_only',
    privacy_rule: { scope: 'default', rule_version: 0 },
    content_version_id: version,
    processing_state: version ? 'processed' : 'metadata_only',
    deletion_state: 'active',
    suppressed: false,
  };
}

const ARXIV = record('arxiv.org', '/abs/1', NOW - 2 * DAY, `sha256:${'c'.repeat(64)}`);
const ARXIV_SUB = record('export.arxiv.org', '/abs/2', NOW - 10 * DAY);
const PYTHON = record('docs.python.org', '/3/', NOW - DAY);

function queueItem(id: string, kind: QueueRecord['kind'], urlId: string | null): QueueRecord {
  return { event_id: id, kind, payload: {}, privacy_level: null, url_id: urlId, page_url: null, created_at: 0, expires_at: NOW + DAY, attempts: 0, next_attempt_at: NOW + DAY, batch_id: null, state: 'pending', last_error: null };
}

async function seed() {
  const db = await getDb();
  for (const r of [ARXIV, ARXIV_SUB, PYTHON]) await db.put('activity', r);
  await db.put('queue', queueItem('m-arxiv', 'metadata', ARXIV.url_id));
  await db.put('queue', queueItem('c-arxiv', 'content', ARXIV.url_id));
  await db.put('queue', queueItem('m-python', 'metadata', PYTHON.url_id));
  await db.put('queue', queueItem('old-deletion', 'deletion', null));
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  globalThis.indexedDB = new IDBFactory();
  clock = new FakeClock(NOW);
});

describe('deletion scopes', () => {
  it('normalizes a site the user types', () => {
    expect(normalizeDomain(' https://Docs.Python.org/3/library ')).toBe('docs.python.org');
    expect(normalizeDomain('arxiv.org:443')).toBe('arxiv.org');
    expect(normalizeDomain('not a site')).toBeNull();
    expect(normalizeDomain('')).toBeNull();
  });

  it('a site includes its subdomains; a period includes overlapping sessions', () => {
    const site: DeletionTarget = { scope: 'site', domain: 'arxiv.org' };
    expect([ARXIV, ARXIV_SUB, PYTHON].map((r) => matches(r, site))).toEqual([true, true, false]);
    const period: DeletionTarget = { scope: 'period', from: NOW - 3 * DAY, to: NOW - DAY + 30_000 };
    expect([ARXIV, ARXIV_SUB, PYTHON].map((r) => matches(r, period))).toEqual([true, false, true]);
  });

  it('builds a contract-valid request for every scope, with only that scope’s fields', () => {
    const targets: DeletionTarget[] = [
      { scope: 'item', urlId: ARXIV.url_id },
      { scope: 'site', domain: 'arxiv.org' },
      { scope: 'period', from: NOW - DAY, to: NOW },
      { scope: 'all' },
    ];
    for (const t of targets) {
      const request = requestFor(t, '0190a000-0000-7000-8000-000000000001', NOW);
      expect(validators.validateDeletionRequest(request)).toBe(true);
      expect(validTarget(t)).toBe(true);
      expect(describeTarget(t)).not.toMatch(/https?:/);
    }
    expect(requestFor({ scope: 'site', domain: 'arxiv.org' }, 'x', NOW)).toEqual({ request_id: 'x', requested_at: '2026-12-01T10:00:00.000Z', scope: 'site', domain: 'arxiv.org' });
    expect(validTarget({ scope: 'period', from: NOW, to: NOW - 1 })).toBe(false);
  });
});

describe('local purge', () => {
  it.each([
    [{ scope: 'item', urlId: ARXIV.url_id } as DeletionTarget, ['m-python', 'old-deletion'], [ARXIV_SUB, PYTHON]],
    [{ scope: 'site', domain: 'arxiv.org' } as DeletionTarget, ['m-python', 'old-deletion'], [PYTHON]],
    [{ scope: 'period', from: NOW - 3 * DAY, to: NOW } as DeletionTarget, ['old-deletion'], [ARXIV_SUB]],
    [{ scope: 'all' } as DeletionTarget, ['old-deletion'], []],
  ])('%o leaves no matching local rows, withdraws their queued items and tombstones them', async (target, queueLeft, activityLeft) => {
    await seed();
    expect((await previewPurge(target)).sessions).toBe(3 - activityLeft.length);
    await purgeLocal(target, clock);
    const db = await getDb();
    expect((await db.getAll('activity')).map((r) => r.visit_session_id).sort()).toEqual(activityLeft.map((r) => r.visit_session_id).sort());
    expect((await db.getAll('queue')).map((q) => q.event_id).sort()).toEqual(queueLeft.sort());
    expect((await db.getAll('activity')).filter((r) => matches(r, target))).toEqual([]);
    expect(await isTombstoned([ARXIV.url_id], clock)).toBe(true);
  });

  it('tombstones the content versions of deleted pages', async () => {
    await seed();
    await purgeLocal({ scope: 'site', domain: 'arxiv.org' }, clock);
    expect(await isTombstoned([ARXIV.content_version_id], clock)).toBe(true);
    expect(await isTombstoned([PYTHON.url_id], clock)).toBe(false);
  });
});

describe('DeletionService: request and status', () => {
  function service(states: string[]) {
    const calls: string[] = [];
    let n = 0;
    const deletion = new DeletionService({
      clock,
      newId: () => `0190a000-0000-7000-8000-${String((n += 1)).padStart(12, '0')}`,
      auth: {
        status: async () => ({ signedIn: true }) as never,
        authorized: async <T,>(request: Omit<ApiRequest<T>, 'accessToken'>) => {
          calls.push(request.path);
          const state = states.shift() ?? 'completed';
          return {
            status: 200,
            data: { deletion_id: '0190a000-0000-7000-8000-0000000000d1', scope: 'site', state, requested_at: '2026-12-01T10:00:00Z', ...(state === 'partially_failed' ? { failed_stores: ['chroma'] } : {}) } as T,
            headers: new Headers(),
          };
        },
      },
    });
    return { deletion, calls };
  }

  it('deletes locally, queues the request and tracks it to completed', async () => {
    await seed();
    const { deletion, calls } = service(['completed']);
    const result = await deletion.delete({ scope: 'site', domain: 'arxiv.org' });
    expect(result).toMatchObject({ sessions: 2, pages: 2 });
    const queued = (await (await getDb()).getAll('queue')).find((q) => q.event_id === result.requestId);
    expect(validators.validateDeletionRequest(queued?.payload as DeletionRequest)).toBe(true);
    expect((await deletion.list())[0]).toMatchObject({ state: 'queued', label: 'Everything from arxiv.org' });

    await deletion.accepted(result.requestId, { deletion_id: '0190a000-0000-7000-8000-0000000000d1', scope: 'site', state: 'in_progress', requested_at: '2026-12-01T10:00:00Z' });
    expect((await deletion.list())[0]?.state).toBe('in_progress');
    expect(await deletion.poll()).toBe(1);
    expect(calls).toEqual(['/ext/v1/deletions/0190a000-0000-7000-8000-0000000000d1']);
    expect((await deletion.list())[0]?.state).toBe('completed');
    expect(await deletion.poll()).toBe(0); // nothing left to ask about
  });

  it('shows a partial failure and retries it safely with a new request', async () => {
    const { deletion } = service(['partially_failed']);
    const { requestId } = await deletion.delete({ scope: 'all' });
    expect(await deletion.retry(requestId)).toBeNull(); // only a partial failure can be retried
    await deletion.accepted(requestId, { deletion_id: '0190a000-0000-7000-8000-0000000000d1', scope: 'all', state: 'in_progress', requested_at: '2026-12-01T10:00:00Z' });
    await deletion.poll();
    expect((await deletion.list())[0]).toMatchObject({ state: 'partially_failed', failedStores: ['chroma'] });
    const again = await deletion.retry(requestId);
    expect(again).not.toBe(requestId);
    expect((await deletion.list()).map((e) => [e.requestId, e.state])).toEqual([[again, 'queued']]);
  });
});

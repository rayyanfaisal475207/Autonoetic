/**
 * Local purge for a deletion (plan module M26): runs first and at once, before anything is sent.
 *
 * - The matching sessions are removed from IndexedDB.
 * - Everything still queued for those pages (session events, content, feedback) is withdrawn;
 *   for "everything", the whole queue except deletion and disconnect requests.
 * - Tabs showing those pages are unlinked, so no more engagement is credited to them.
 * - The pages and their content versions are tombstoned: they are never collected again.
 */
import type { Clock } from '../core/clock';
import { addTombstone } from '../dedupe/tombstones';
import { tabLinks, unlinkTab } from '../measure/sessions';
import { getDb } from '../storage';
import { removeItems } from '../transport';
import { matches, type DeletionTarget } from './scopes';

export interface PurgeCounts {
  sessions: number;
  pages: number;
  queued: number;
  /** The one content version of an item deletion, if it had exactly one. */
  contentVersionId?: string;
}

const KEEP_KINDS = new Set(['deletion', 'disconnect']);

/** What a deletion would remove locally, for the confirmation. */
export async function previewPurge(target: DeletionTarget): Promise<{ sessions: number; pages: number }> {
  const records = (await (await getDb()).getAll('activity')).filter((r) => matches(r, target));
  return { sessions: records.length, pages: new Set(records.map((r) => r.url_id)).size };
}

export async function purgeLocal(target: DeletionTarget, clock: Clock): Promise<PurgeCounts> {
  const db = await getDb();
  const records = (await db.getAll('activity')).filter((r) => matches(r, target));
  const urlIds = new Set(records.map((r) => r.url_id));
  if (target.scope === 'item') urlIds.add(target.urlId);
  const versions = [...new Set(records.map((r) => r.content_version_id).filter((v): v is string => Boolean(v)))];

  const tx = db.transaction('activity', 'readwrite');
  for (const record of records) await tx.store.delete([record.url_id, record.visit_session_id]);
  await tx.done;

  const queue = await db.getAll('queue');
  const withdraw = queue.filter((q) => !KEEP_KINDS.has(q.kind) && (target.scope === 'all' || (q.url_id !== null && urlIds.has(q.url_id))));
  await removeItems(withdraw.map((q) => q.event_id));

  for (const [tab, link] of Object.entries(await tabLinks())) {
    if (target.scope === 'all' || urlIds.has(link.urlId)) await unlinkTab(Number(tab));
  }
  for (const id of urlIds) await addTombstone(id, 'url', clock);
  for (const version of versions) await addTombstone(version, 'content', clock);

  return {
    sessions: records.length,
    pages: new Set(records.map((r) => r.url_id)).size,
    queued: withdraw.length,
    ...(versions.length === 1 ? { contentVersionId: versions[0]! } : {}),
  };
}

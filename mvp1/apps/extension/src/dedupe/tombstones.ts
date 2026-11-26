/**
 * Tombstone cache (plan module M18; extension spec §17 "deleted content never returns").
 *
 * A tombstone blocks a deleted page (`url_id`) or a deleted content version
 * (`content_version_id`) from being collected or sent again. Only the identifiers are kept, for
 * two years. Tombstones come from the user's deletions (M25) and from the backend: a `tombstoned`
 * reply to an event adds one.
 */
import { DAY, type Clock } from '../core/clock';
import { getDb, type TombstoneRecord } from '../storage';

export const TOMBSTONE_RETENTION_MS = 2 * 365 * DAY;

export async function addTombstone(key: string, kind: TombstoneRecord['kind'], clock: Clock): Promise<void> {
  const now = clock.now();
  await (await getDb()).put('tombstones', { key, kind, created_at: now, expires_at: now + TOMBSTONE_RETENTION_MS });
}

/** True if any of the given identifiers (url_id, content_version_id) is tombstoned and not expired. */
export async function isTombstoned(keys: readonly (string | null | undefined)[], clock: Clock): Promise<boolean> {
  const db = await getDb();
  for (const key of keys) {
    if (!key) continue;
    const record = await db.get('tombstones', key);
    if (record && record.expires_at > clock.now()) return true;
  }
  return false;
}

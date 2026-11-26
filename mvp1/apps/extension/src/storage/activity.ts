/**
 * Atomic read-modify-write of one activity record. Engagement credits, importance and later
 * feedback all update the same records from different stages; doing the read and the write in
 * one IndexedDB transaction means no stage can overwrite another's change.
 *
 * `change` must be synchronous (an IndexedDB transaction ends at the first unrelated await).
 * Returning null leaves the record as it is.
 */
import { getDb } from './db';
import type { ActivityRecord } from './schema';

export async function updateActivity(
  key: [string, string],
  change: (current: ActivityRecord) => ActivityRecord | null,
): Promise<ActivityRecord | undefined> {
  const db = await getDb();
  const tx = db.transaction('activity', 'readwrite');
  const current = await tx.store.get(key);
  let result = current;
  if (current) {
    const next = change(current);
    if (next) {
      await tx.store.put(next);
      result = next;
    }
  }
  await tx.done;
  return result;
}

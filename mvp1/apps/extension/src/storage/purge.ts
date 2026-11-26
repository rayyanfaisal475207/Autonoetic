/**
 * Removing local data (plan module M06): everything (disconnect "Stop and delete", delete-all),
 * a filtered subset (scoped deletion, M26), or expired records (retention jobs, M28).
 */
import { getDb } from './db';
import { local, session } from './kv';
import { STORE_NAMES, type ExtensionDb, type StoreName } from './schema';

/** Empty every IndexedDB store and both chrome.storage areas. The install ID is kept unless asked. */
export async function purgeAll(options: { keepInstall?: boolean } = {}): Promise<void> {
  const db = await getDb();
  const tx = db.transaction([...STORE_NAMES], 'readwrite');
  await Promise.all([...STORE_NAMES.map((name) => tx.objectStore(name).clear()), tx.done]);
  const install = options.keepInstall ? await local.get('install') : undefined;
  await local.clear();
  await session.clear();
  if (install) await local.set('install', install);
}

/** Delete records of `store` for which `predicate` is true. Returns how many were deleted. */
export async function purgeWhere<S extends StoreName>(
  store: S,
  predicate: (value: ExtensionDb[S]['value']) => boolean,
): Promise<number> {
  const db = await getDb();
  const tx = db.transaction(store, 'readwrite');
  let deleted = 0;
  for (let cursor = await tx.store.openCursor(); cursor; cursor = await cursor.continue()) {
    if (predicate(cursor.value as ExtensionDb[S]['value'])) {
      await cursor.delete();
      deleted += 1;
    }
  }
  await tx.done;
  return deleted;
}

type TimeIndex = {
  activity: 'by_last_observed';
  queue: 'by_expires';
  tombstones: 'by_expires';
  diag: 'by_at';
};

const TIME_INDEX: TimeIndex = {
  activity: 'by_last_observed',
  queue: 'by_expires',
  tombstones: 'by_expires',
  diag: 'by_at',
};

/**
 * Delete records whose time index is strictly before `before` (ms since epoch). For activity and
 * diagnostics that is the observation time; for the queue and tombstones the expiry time.
 */
export async function purgeBefore(store: StoreName, before: number): Promise<number> {
  const db = await getDb();
  const tx = db.transaction(store, 'readwrite');
  const index = tx.store.index(TIME_INDEX[store] as never);
  let deleted = 0;
  for (
    let cursor = await index.openCursor(IDBKeyRange.upperBound(before, true));
    cursor;
    cursor = await cursor.continue()
  ) {
    await cursor.delete();
    deleted += 1;
  }
  await tx.done;
  return deleted;
}

/** Number of records per store (status screens, tests). */
export async function counts(): Promise<Record<StoreName, number>> {
  const db = await getDb();
  const entries = await Promise.all(STORE_NAMES.map(async (name) => [name, await db.count(name)] as const));
  return Object.fromEntries(entries) as Record<StoreName, number>;
}

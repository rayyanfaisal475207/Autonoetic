/**
 * Versioned IndexedDB access (plan module M06).
 *
 * Each schema version is one migration step. Upgrading runs every step after the stored
 * version, inside the upgrade transaction, so data written by older versions is kept.
 * Never edit a released step: add a new one.
 */
import { openDB, type IDBPDatabase, type IDBPTransaction, type StoreNames } from 'idb';
import { DB_NAME, type ExtensionDb } from './schema';

export type Db = IDBPDatabase<ExtensionDb>;
export type UpgradeTx = IDBPTransaction<ExtensionDb, StoreNames<ExtensionDb>[], 'versionchange'>;
export type Migration = (db: Db, tx: UpgradeTx) => void;

/** MIGRATIONS[i] upgrades the database from version i to version i + 1. */
export const MIGRATIONS: readonly Migration[] = [
  // v1: initial stores.
  (db) => {
    const activity = db.createObjectStore('activity', { keyPath: ['url_id', 'visit_session_id'] });
    activity.createIndex('by_url', 'url_id');
    activity.createIndex('by_domain', 'domain');
    activity.createIndex('by_last_observed', 'last_observed_at');

    const queue = db.createObjectStore('queue', { keyPath: 'event_id' });
    queue.createIndex('by_next_attempt', 'next_attempt_at');
    queue.createIndex('by_expires', 'expires_at');
    queue.createIndex('by_url', 'url_id');

    const tombstones = db.createObjectStore('tombstones', { keyPath: 'key' });
    tombstones.createIndex('by_expires', 'expires_at');

    const diag = db.createObjectStore('diag', { keyPath: 'seq', autoIncrement: true });
    diag.createIndex('by_at', 'at');
  },
];

export const DB_VERSION = MIGRATIONS.length;

export function openDatabase(
  name: string = DB_NAME,
  migrations: readonly Migration[] = MIGRATIONS,
): Promise<Db> {
  return openDB<ExtensionDb>(name, migrations.length, {
    upgrade(db, oldVersion, _newVersion, tx) {
      for (let version = oldVersion; version < migrations.length; version += 1) {
        migrations[version]?.(db, tx);
      }
    },
    blocking(_current, _blocked, event) {
      // A newer version (after an extension update) wants to upgrade: step aside.
      (event.target as IDBDatabase).close();
      shared = undefined;
    },
  });
}

let shared: Promise<Db> | undefined;

/** The extension's database, opened once per worker lifetime. */
export function getDb(): Promise<Db> {
  shared ??= openDatabase().catch((error: unknown) => {
    shared = undefined;
    throw error;
  });
  return shared;
}

/** Forget the cached connection (tests, and after purgeAll deletes the database). */
export async function closeDb(): Promise<void> {
  const current = shared;
  shared = undefined;
  if (current) (await current).close();
}

/**
 * The storage layer (plan module M06). Every read and write of local data goes through here;
 * lint forbids `chrome.storage`, `browser.storage` and `indexedDB` anywhere else.
 */
export { updateActivity } from './activity';
export { closeDb, DB_VERSION, getDb, MIGRATIONS, openDatabase, type Db, type Migration } from './db';
export { ensureInstall } from './install';
export { local, restrictSessionStorage, session } from './kv';
export { counts, purgeAll, purgeBefore, purgeWhere } from './purge';
export * from './schema';

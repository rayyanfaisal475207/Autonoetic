/**
 * The install record: a random ID created once per install. It identifies this browser to the
 * backend (bound to the device at sign-in) and never contains anything about browsing.
 */
import type { Clock } from '../core/clock';
import { local } from './kv';
import type { InstallRecord } from './schema';

export async function ensureInstall(clock: Clock, newId: () => string = () => crypto.randomUUID()): Promise<InstallRecord> {
  const existing = await local.get('install');
  if (existing) return existing;
  const record: InstallRecord = { installId: newId(), installedAt: clock.now() };
  await local.set('install', record);
  return record;
}

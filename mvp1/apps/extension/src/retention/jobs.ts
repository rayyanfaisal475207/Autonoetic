/**
 * Local retention (plan module M28; extension spec §18; decision D20). No local data outlives
 * its period:
 *
 *   activity (visit sessions)   30 days after the page was last observed
 *   diagnostics                  7 days
 *   queued content              24 hours after it was queued  (expiry set when queued)
 *   queued metadata and others  30 days after they were queued (expiry set when queued)
 *   tombstones                   2 years                        (expiry set when created)
 *
 * Runs daily on the `retention` alarm and at every worker start, so a browser closed for days
 * catches up at once. Only the number of deleted rows is recorded, never what they were.
 */
import { DAY, type Clock } from '../core/clock';
import { local, purgeBefore } from '../storage';

export const ACTIVITY_RETENTION_MS = 30 * DAY;
export const DIAGNOSTICS_RETENTION_MS = 7 * DAY;
export const RETENTION_ALARM = 'retention' as const;
export const RETENTION_PERIOD_MINUTES = 24 * 60;

export interface RetentionReport {
  at: number;
  removed: { activity: number; diagnostics: number; queue: number; tombstones: number };
}

export async function runRetention(clock: Clock): Promise<RetentionReport> {
  const now = clock.now();
  const removed = {
    activity: await purgeBefore('activity', now - ACTIVITY_RETENTION_MS),
    diagnostics: await purgeBefore('diag', now - DIAGNOSTICS_RETENTION_MS),
    // Queue items and tombstones carry their own expiry time.
    queue: await purgeBefore('queue', now),
    tombstones: await purgeBefore('tombstones', now),
  };
  const report: RetentionReport = { at: now, removed };
  await local.set('retention', report);
  return report;
}

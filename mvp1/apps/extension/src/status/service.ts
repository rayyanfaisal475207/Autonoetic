/**
 * Failure and sync status (plan module M25): local state merged with the backend's counts-only
 * `GET /ext/v1/status` (no payloads, no URLs), cached for a minute.
 */
import type { AuthService } from '../auth';
import { validators, type SyncStatus } from '../contract';
import { MINUTE, type Clock } from '../core/clock';
import { getDb, local } from '../storage';
import { queueSummary } from '../transport';
import { deriveFailures, type Failure } from './failures';

export const SERVER_STATUS_MAX_AGE_MS = MINUTE;

export interface StatusView {
  failures: Failure[];
  queue: { pending: number; failed: number };
  lastSuccessAt: number | null;
  server: SyncStatus | null;
}

export interface StatusDeps {
  clock: Clock;
  auth: Pick<AuthService, 'authorized' | 'status'>;
  /** Origins of full-processing choices that Chrome no longer grants. */
  permissionMissing: () => Promise<string[]>;
  log?: (message: string, error?: unknown) => void;
}

export class StatusService {
  constructor(private readonly deps: StatusDeps) {}

  /** The backend's status, at most a minute old; null when signed out or unreachable. */
  async serverStatus(): Promise<SyncStatus | null> {
    if (!(await this.deps.auth.status()).signedIn) return null;
    const cached = await local.get('serverStatus');
    if (cached && this.deps.clock.now() - cached.fetchedAt < SERVER_STATUS_MAX_AGE_MS) return cached.value;
    try {
      const { data } = await this.deps.auth.authorized({ method: 'GET', path: '/ext/v1/status', validate: validators.validateSyncStatus });
      await local.set('serverStatus', { value: data as SyncStatus, fetchedAt: this.deps.clock.now() });
      return data as SyncStatus;
    } catch (error) {
      this.deps.log?.('fetching the sync status failed', error);
      return cached?.value ?? null;
    }
  }

  async view(): Promise<StatusView> {
    const db = await getDb();
    const [account, compat, signOut, transport, queue, activity, queueItems, missing, server] = await Promise.all([
      this.deps.auth.status(),
      local.get('compat'),
      local.get('lastSignOut'),
      local.get('transport'),
      queueSummary(),
      db.getAll('activity'),
      db.getAll('queue'),
      this.deps.permissionMissing(),
      this.serverStatus(),
    ]);
    const failures = deriveFailures({
      updateRequired: compat?.supported === false,
      signedIn: account.signedIn,
      lastSignOut: account.signedIn ? null : (signOut?.reason ?? null),
      lastAttemptError: transport?.lastAttemptError ?? null,
      lastDropped:
        transport?.lastDropped && this.deps.clock.now() - transport.lastDropped.at < 24 * 60 * MINUTE ? transport.lastDropped : null,
      queue,
      droppedForCap: transport?.droppedForCap ?? 0,
      processingFailed: activity.filter((a) => a.processing_state === 'failed' && a.deletion_state === 'active').length,
      deletionsFailed: queueItems.filter((q) => q.kind === 'deletion' && q.state === 'failed').length,
      deletionsIncomplete: ((await local.get('deletions')) ?? []).filter((d) => d.state === 'partially_failed').length,
      disconnectPending: ((await local.get('disconnect'))?.done ?? true) === false,
      permissionMissing: missing,
      server,
    });
    return { failures, queue, lastSuccessAt: transport?.lastSuccessAt ?? null, server };
  }
}

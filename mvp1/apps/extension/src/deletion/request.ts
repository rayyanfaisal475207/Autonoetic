/**
 * Deletion requests and their status (plan module M26).
 *
 * After the local purge, a DeletionRequest is queued (the transport sends it with its request_id
 * as the Idempotency-Key, and retries it). Each deletion is listed locally with its state:
 *
 *   queued → in_progress → completed | partially_failed
 *
 * `poll` reads GET /deletions/{id} until the backend reports completed or partially_failed. A
 * partially failed deletion can be retried safely: a new request for the same scope. The list
 * keeps labels and identifiers only (never a URL), and its last 50 entries.
 */
import type { AuthService } from '../auth';
import { validators, type DeletionStatus } from '../contract';
import type { Clock } from '../core/clock';
import { uuidv7 } from '../core/identity/event-id';
import { local } from '../storage';
import { enqueue } from '../transport';
import { purgeLocal, type PurgeCounts } from './local-purge';
import { describeTarget, requestFor, type DeletionTarget } from './scopes';

export const MAX_DELETIONS_KEPT = 50;

export type DeletionEntryState = 'queued' | 'in_progress' | 'completed' | 'partially_failed';

export interface DeletionEntry {
  requestId: string;
  target: DeletionTarget;
  label: string;
  requestedAt: number;
  state: DeletionEntryState;
  deletionId: string | null;
  completedAt: number | null;
  failedStores: string[];
}

export interface DeletionDeps {
  clock: Clock;
  auth: Pick<AuthService, 'authorized' | 'status'>;
  newId?: (at: number) => string;
  log?: (message: string, error?: unknown) => void;
}

export class DeletionService {
  private readonly newId: (at: number) => string;
  private chain: Promise<unknown> = Promise.resolve();

  constructor(private readonly deps: DeletionDeps) {
    this.newId = deps.newId ?? ((at) => uuidv7(at, crypto.getRandomValues(new Uint8Array(10))));
  }

  private serial<T>(action: () => Promise<T>): Promise<T> {
    const run = this.chain.then(action);
    this.chain = run.catch(() => undefined);
    return run;
  }

  async list(): Promise<DeletionEntry[]> {
    return (await local.get('deletions')) ?? [];
  }

  private async update(change: (entries: DeletionEntry[]) => DeletionEntry[]): Promise<void> {
    await local.update('deletions', (entries) => change(entries ?? []).slice(0, MAX_DELETIONS_KEPT));
  }

  /** Delete locally at once, then queue the request for the backend. */
  delete(target: DeletionTarget): Promise<PurgeCounts & { requestId: string }> {
    return this.serial(async () => {
      const counts = await purgeLocal(target, this.deps.clock);
      const requestId = await this.request(target, counts.contentVersionId);
      return { ...counts, requestId };
    });
  }

  private async request(target: DeletionTarget, contentVersionId?: string): Promise<string> {
    const now = this.deps.clock.now();
    const requestId = this.newId(now);
    const payload = requestFor(target, requestId, now, contentVersionId);
    await enqueue({ kind: 'deletion', eventId: requestId, payload, privacyLevel: null, urlId: null, pageUrl: null }, this.deps.clock);
    const entry: DeletionEntry = {
      requestId,
      target,
      label: describeTarget(target),
      requestedAt: now,
      state: 'queued',
      deletionId: null,
      completedAt: null,
      failedStores: [],
    };
    await this.update((entries) => [entry, ...entries]);
    return requestId;
  }

  /** A deletion of everything that the account started itself (disconnect "Stop and delete"). */
  async track(deletionId: string, requestedAt: number): Promise<void> {
    const entry: DeletionEntry = {
      requestId: deletionId,
      target: { scope: 'all' },
      label: 'Everything (disconnect)',
      requestedAt,
      state: 'in_progress',
      deletionId,
      completedAt: null,
      failedStores: [],
    };
    await this.update((entries) => [entry, ...entries.filter((e) => e.deletionId !== deletionId)]);
  }

  /** The transport delivered a request: remember the backend's deletion ID and first state. */
  async accepted(requestId: string, status: DeletionStatus): Promise<void> {
    await this.update((entries) => entries.map((e) => (e.requestId === requestId ? this.withStatus(e, status) : e)));
  }

  private withStatus(entry: DeletionEntry, status: DeletionStatus): DeletionEntry {
    return {
      ...entry,
      deletionId: status.deletion_id,
      state: status.state,
      completedAt: status.completed_at ? Date.parse(status.completed_at) : null,
      failedStores: [...(status.failed_stores ?? [])],
    };
  }

  /** Ask the backend how deletions in progress are doing. */
  async poll(): Promise<number> {
    if (!(await this.deps.auth.status()).signedIn) return 0;
    const open = (await this.list()).filter((e) => e.state === 'in_progress' && e.deletionId);
    let updated = 0;
    for (const entry of open) {
      try {
        const { data } = await this.deps.auth.authorized({
          method: 'GET',
          path: `/ext/v1/deletions/${encodeURIComponent(entry.deletionId!)}`,
          validate: validators.validateDeletionStatus,
        });
        await this.accepted(entry.requestId, data as DeletionStatus);
        updated += 1;
      } catch (error) {
        this.deps.log?.('checking a deletion failed', error);
      }
    }
    return updated;
  }

  /** Retry a partially failed deletion: a new request for the same scope. */
  retry(requestId: string): Promise<string | null> {
    return this.serial(async () => {
      const entry = (await this.list()).find((e) => e.requestId === requestId);
      if (!entry || entry.state !== 'partially_failed') return null;
      await this.update((entries) => entries.filter((e) => e.requestId !== requestId));
      return this.request(entry.target);
    });
  }
}

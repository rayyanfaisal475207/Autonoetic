/**
 * Sending queued events (plan module M10; extension spec §21; main plan "Retry classification").
 *
 * Before every flush: collection must be enabled or paused, the user signed in, and the contract
 * supported. Before every send: each item's privacy decision is taken again from the current
 * rules; an item that a stricter rule now forbids is purged, never sent (spec §21). Expired items
 * are dropped.
 *
 * Responses:
 *   per-event accepted / duplicate          -> remove
 *   per-event rejected, not retryable       -> remove, record a visible failure
 *   per-event rejected, retryable           -> back off
 *   401 / signed out                        -> stop (auth handles refresh and sign-out)
 *   403 device_revoked / consent_withdrawn  -> stop (auth signs out and purges the queue)
 *   409 contract_unsupported                -> stop and show "Update required"
 *   409 tombstoned (content)                -> remove, remember the tombstone
 *   409 metadata_missing (content)          -> back off: its metadata may still be queued
 *   413 / 422                               -> split the batch to isolate the bad event, drop it
 *   429 / 5xx / network                     -> back off (Retry-After is a floor); visible after 5 tries
 *
 * Retries reuse the same idempotency key for the same batch content, so the backend can never
 * store an event twice (INV-7); a changed batch gets a new key.
 */
import { validators, type BatchResult, type DeletionStatus, type DisconnectResult, type MetadataEvent } from '../contract';
import { ApiProblem } from '../api/http';
import { AuthError, type AuthService } from '../auth';
import type { Clock } from '../core/clock';
import { atLeastAsRestrictive, type PrivacyLevel } from '../core/privacy/engine';
import { addTombstone } from '../dedupe/tombstones';
import { getDb, local, purgeBefore, type QueueRecord } from '../storage';
import { MAX_ATTEMPTS, nextAttemptAt } from './backoff';
import { dueItems, emptyTransportRecord, removeItems, updateItems } from './queue';

export const MAX_BATCH = 50;
/** Flush as soon as this many items are waiting (plus the 60 s flush alarm). */
export const FLUSH_THRESHOLD = 10;

export interface TransportDeps {
  auth: Pick<AuthService, 'authorized'>;
  clock: Clock;
  random: () => number;
  /** Collection enabled or paused, signed in, and the contract supported. */
  canSend: () => Promise<boolean>;
  /**
   * Deletion and disconnect requests may still be sent when collection is stopped (signed in,
   * contract supported): the user's deletions and the disconnect must reach the account (M27).
   */
  canSendLifecycle?: () => Promise<boolean>;
  /** The privacy level a page would get now; 'private' for anything not allowed. */
  currentLevel: (pageUrl: string) => Promise<PrivacyLevel>;
  onUpdateRequired: () => Promise<void>;
  log?: (message: string, error?: unknown) => void;
  /** A content event was accepted (the session's text is processed). */
  onContentSent?: (item: QueueRecord) => Promise<void>;
  /** The backend has no metadata event for a content event: queue that metadata again. */
  onMetadataMissing?: (item: QueueRecord) => Promise<void>;
  /** A deletion request was accepted, with the backend's first status (M26). */
  onDeletionAccepted?: (requestId: string, status: DeletionStatus) => Promise<void>;
  /** The disconnect request was accepted (M27). */
  onDisconnectAccepted?: (requestId: string, result: DisconnectResult) => Promise<void>;
}

export interface FlushReport {
  sent: number;
  dropped: number;
  purgedForPrivacy: number;
  expired: number;
  rescheduled: number;
  stopped: string | null;
}

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

/** Same batch content, same key; any change (an item purged, a checkpoint updated), a new key. */
export async function batchKey(items: readonly QueueRecord[]): Promise<string> {
  const content = JSON.stringify(items.map((i) => [i.event_id, i.payload]));
  return `batch-${(await sha256Hex(content)).slice(0, 48)}`;
}

class Stop extends Error {
  constructor(readonly reason: string) {
    super(reason);
  }
}

export class Transport {
  private running: Promise<FlushReport> | undefined;

  constructor(private readonly deps: TransportDeps) {}

  /** Send what is due. Single-flight: concurrent callers share one flush. */
  flush(): Promise<FlushReport> {
    this.running ??= this.run().finally(() => {
      this.running = undefined;
    });
    return this.running;
  }

  private report(): FlushReport {
    return { sent: 0, dropped: 0, purgedForPrivacy: 0, expired: 0, rescheduled: 0, stopped: null };
  }

  private async run(): Promise<FlushReport> {
    const report = this.report();
    report.expired = await purgeBefore('queue', this.deps.clock.now());
    const full = await this.deps.canSend();
    const lifecycle = full || ((await this.deps.canSendLifecycle?.()) ?? false);
    if (!lifecycle) {
      report.stopped = 'not_allowed';
      return report;
    }
    const dueNow = await dueItems(this.deps.clock.now());
    // Collection stopped: only deletion and disconnect requests may leave.
    const allowed = full ? dueNow : dueNow.filter((i) => i.kind === 'deletion' || i.kind === 'disconnect');
    const due = await this.purgeIncompatible(allowed, report);
    try {
      const metadata = due.filter((i) => i.kind === 'metadata');
      for (let start = 0; start < metadata.length; start += MAX_BATCH) {
        await this.sendBatch(metadata.slice(start, start + MAX_BATCH), report);
      }
      for (const item of due.filter((i) => i.kind === 'content' || i.kind === 'feedback')) {
        // Content follows its metadata event: wait (without an attempt) while that is still queued.
        if (item.kind === 'content' && (await this.metadataWaiting(item))) continue;
        await this.sendSingle(item, report);
      }
      for (const item of due.filter((i) => i.kind === 'deletion')) await this.sendDeletion(item, report);
      // Last: after the disconnect the account no longer accepts anything from this browser.
      for (const item of due.filter((i) => i.kind === 'disconnect')) await this.sendDisconnect(item, report);
    } catch (error) {
      if (error instanceof Stop) report.stopped = error.reason;
      else throw error;
    }
    return report;
  }

  private async metadataWaiting(item: QueueRecord): Promise<boolean> {
    const id = (item.payload as { metadata_event_id?: string }).metadata_event_id;
    return id !== undefined && (await getDb().then((db) => db.get('queue', id))) !== undefined;
  }

  /** Spec §21: a stricter rule applied while items wait purges them before they can be sent. */
  private async purgeIncompatible(items: QueueRecord[], report: FlushReport): Promise<QueueRecord[]> {
    const keep: QueueRecord[] = [];
    const purge: string[] = [];
    for (const item of items) {
      if (item.privacy_level === null || item.page_url === null) {
        keep.push(item);
        continue;
      }
      const now = await this.deps.currentLevel(item.page_url);
      const stricter = now !== item.privacy_level && atLeastAsRestrictive(now, item.privacy_level);
      if (stricter) purge.push(item.event_id);
      else keep.push(item);
    }
    await removeItems(purge);
    report.purgedForPrivacy += purge.length;
    return keep;
  }

  private async sendBatch(items: QueueRecord[], report: FlushReport): Promise<void> {
    if (items.length === 0) return;
    const key = await batchKey(items);
    // Mark the items as on the wire before they leave: if the worker stops mid-request, the
    // payloads are frozen, so the retry sends the same bytes under the same key.
    const marked = items.map((i): QueueRecord => ({ ...i, batch_id: key }));
    await updateItems(marked);
    items = marked;
    try {
      const { data } = await this.deps.auth.authorized({
        method: 'POST',
        path: '/ext/v1/events:batch',
        body: { events: items.map((i) => i.payload as MetadataEvent) },
        idempotencyKey: key,
        validate: validators.validateBatchResult,
      });
      await this.applyResults(items, data as BatchResult, report);
    } catch (error) {
      await this.onFailure(items, error, report);
    }
  }

  private async applyResults(items: QueueRecord[], result: BatchResult, report: FlushReport): Promise<void> {
    const byId = new Map(result.results.map((r) => [r.event_id, r]));
    const done: string[] = [];
    const retry: QueueRecord[] = [];
    for (const item of items) {
      const outcome = byId.get(item.event_id);
      if (!outcome) {
        retry.push(item); // not answered: try again
      } else if (outcome.status === 'accepted' || outcome.status === 'duplicate') {
        done.push(item.event_id);
        report.sent += 1;
      } else if (outcome.retryable) {
        retry.push(item);
      } else {
        done.push(item.event_id);
        report.dropped += 1;
        // The page was deleted on the server: never collect or send it again.
        if (outcome.code === 'tombstoned' && item.url_id) await addTombstone(item.url_id, 'url', this.deps.clock);
        await this.recordFailure(outcome.code ?? 'rejected');
        await this.recordDropped(outcome.code ?? 'rejected', 1);
      }
    }
    await removeItems(done);
    await this.reschedule(retry, null, 'not answered', report);
    if (done.length > 0) await this.recordSuccess();
  }

  private async sendSingle(item: QueueRecord, report: FlushReport): Promise<void> {
    const path = item.kind === 'content' ? '/ext/v1/content' : '/ext/v1/feedback';
    await updateItems([{ ...item, batch_id: `${item.kind}-${item.event_id}` }]);
    try {
      await this.deps.auth.authorized({
        method: 'POST',
        path,
        body: item.payload,
        idempotencyKey: `${item.kind}-${item.event_id}`,
        validate: validators.validateEventResult,
      });
      await removeItems([item.event_id]);
      report.sent += 1;
      await this.recordSuccess();
      if (item.kind === 'content') await this.deps.onContentSent?.(item);
    } catch (error) {
      if (error instanceof ApiProblem && error.code === 'tombstoned' && item.url_id) {
        const version = (item.payload as { content_version_id?: string }).content_version_id;
        await addTombstone(version ?? item.url_id, version ? 'content' : 'url', this.deps.clock);
        await removeItems([item.event_id]);
        report.dropped += 1;
        return;
      }
      if (error instanceof ApiProblem && error.code === 'metadata_missing') {
        // Send the metadata event first (same event_id, so the backend deduplicates), then retry.
        await this.deps.onMetadataMissing?.(item);
        await this.reschedule([item], null, error.code, report);
        return;
      }
      await this.onFailure([item], error, report);
    }
  }

  /** POST /ext/v1/deletions. The request_id is the idempotency key, so a retry is safe. */
  private async sendDeletion(item: QueueRecord, report: FlushReport): Promise<void> {
    await updateItems([{ ...item, batch_id: `deletion-${item.event_id}` }]);
    try {
      const { data } = await this.deps.auth.authorized({
        method: 'POST',
        path: '/ext/v1/deletions',
        body: item.payload,
        idempotencyKey: `deletion-${item.event_id}`,
        validate: validators.validateDeletionStatus,
      });
      await removeItems([item.event_id]);
      report.sent += 1;
      await this.recordSuccess();
      if (data) await this.deps.onDeletionAccepted?.(item.event_id, data as DeletionStatus);
    } catch (error) {
      await this.onFailure([item], error, report);
    }
  }

  /** POST /ext/v1/disconnect, keyed by its request_id. */
  private async sendDisconnect(item: QueueRecord, report: FlushReport): Promise<void> {
    await updateItems([{ ...item, batch_id: `disconnect-${item.event_id}` }]);
    try {
      const { data } = await this.deps.auth.authorized({
        method: 'POST',
        path: '/ext/v1/disconnect',
        body: item.payload,
        idempotencyKey: `disconnect-${item.event_id}`,
        validate: validators.validateDisconnectResult,
      });
      await removeItems([item.event_id]);
      report.sent += 1;
      await this.recordSuccess();
      if (data) await this.deps.onDisconnectAccepted?.(item.event_id, data as DisconnectResult);
    } catch (error) {
      await this.onFailure([item], error, report);
    }
  }

  private async onFailure(items: QueueRecord[], error: unknown, report: FlushReport): Promise<void> {
    if (error instanceof AuthError) throw new Stop('signed_out');
    if (!(error instanceof ApiProblem)) {
      this.deps.log?.('unexpected transport error', error);
      await this.reschedule(items, null, 'unexpected_error', report);
      return;
    }
    if (error.status === 403) throw new Stop(error.code);
    if (error.code === 'contract_unsupported') {
      await this.deps.onUpdateRequired();
      throw new Stop('contract_unsupported');
    }
    if (error.status === 413 || error.status === 422) {
      if (items.length > 1) {
        const middle = Math.ceil(items.length / 2);
        await this.sendBatch(items.slice(0, middle), report);
        await this.sendBatch(items.slice(middle), report);
        return;
      }
      await removeItems(items.map((i) => i.event_id));
      report.dropped += items.length;
      await this.recordFailure(error.code);
      await this.recordDropped(error.code, items.length);
      return;
    }
    await this.reschedule(items, error.retryAfterS, error.code, report);
    if (error.status === 429 || error.status >= 500 || error.status === 0) throw new Stop(error.code);
  }

  private async reschedule(items: QueueRecord[], retryAfterS: number | null, code: string, report: FlushReport): Promise<void> {
    if (items.length === 0) return;
    const now = this.deps.clock.now();
    const updated = items.map((item): QueueRecord => {
      const attempts = item.attempts + 1;
      return attempts >= MAX_ATTEMPTS
        ? { ...item, attempts, state: 'failed', last_error: code }
        : { ...item, attempts, next_attempt_at: nextAttemptAt(now, attempts, this.deps.random, retryAfterS), last_error: code };
    });
    await updateItems(updated);
    report.rescheduled += updated.length;
    await local.update('transport', (t) => ({ ...emptyTransportRecord(), ...t, lastAttemptError: { code, at: now } }));
    if (updated.some((u) => u.state === 'failed')) await this.recordFailure(code);
  }

  private async recordSuccess(): Promise<void> {
    await local.update('transport', (t) => ({ ...emptyTransportRecord(), ...t, lastSuccessAt: this.deps.clock.now(), lastAttemptError: null }));
  }

  private async recordDropped(code: string, count: number): Promise<void> {
    await local.update('transport', (t) => ({ ...emptyTransportRecord(), ...t, lastDropped: { code, count, at: this.deps.clock.now() } }));
  }

  private async recordFailure(code: string): Promise<void> {
    await local.update('transport', (t) => {
      const current = { ...emptyTransportRecord(), ...t };
      return { ...current, lastErrorCode: code, failures: { ...current.failures, [code]: (current.failures[code] ?? 0) + 1 } };
    });
  }
}

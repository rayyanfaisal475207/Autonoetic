/**
 * The outgoing queue (plan module M10; extension spec §21).
 *
 * - Only already-authorized, contract-valid payloads are queued: `enqueue` validates first.
 * - Metadata events live up to 30 days unsent; content up to 24 hours (it carries page text).
 * - The queue is capped at QUEUE_CAP. When full, the oldest metadata-only items go first, and the
 *   number dropped is recorded so the user can be told.
 * - Nothing is queued while collection is off: the observer and gate stop that upstream.
 */
import { assertValid, validators } from '../contract';
import { DAY, HOUR, type Clock } from '../core/clock';
import type { PrivacyLevel } from '../core/privacy/engine';
import { getDb, local, type QueueKind, type QueueRecord } from '../storage';

export const QUEUE_CAP = 5000;
export const RETENTION_MS: Record<QueueKind, number> = {
  metadata: 30 * DAY,
  content: 24 * HOUR,
  feedback: 30 * DAY,
  deletion: 30 * DAY,
  disconnect: 30 * DAY,
};

const VALIDATORS = {
  metadata: validators.validateMetadataEvent,
  content: validators.validateContentEvent,
  feedback: validators.validateFeedbackEvent,
  deletion: validators.validateDeletionRequest,
  disconnect: validators.validateDisconnectRequest,
} as const;

export interface EnqueueRequest {
  kind: QueueKind;
  eventId: string;
  payload: unknown;
  /** Privacy level the payload was built under; null for kinds that carry no page data. */
  privacyLevel: PrivacyLevel | null;
  urlId: string | null;
  /** Normalized URL, kept locally only, so the privacy decision can be re-checked before sending. */
  pageUrl: string | null;
  /** Not sent before this time (a session's event waits until its window closes, M18). */
  notBefore?: number;
}

/**
 * Validate and queue, or replace the payload of the item with the same event_id (checkpointed
 * sessions). A replaced item keeps its schedule and attempts.
 *
 * The read and the write are one transaction: otherwise a write landing in between (the
 * transport putting the item on the wire, or a schedule change) would be overwritten with the
 * stale fields read before it. An item already on the wire (batch_id set; for a metadata event,
 * also any attempt made) is frozen and returned unchanged, so a retry sends the same bytes.
 */
export async function enqueue(request: EnqueueRequest, clock: Clock): Promise<QueueRecord> {
  if (request.privacyLevel === 'private') throw new Error('private pages are never queued');
  assertValid(VALIDATORS[request.kind] as never, request.payload, `${request.kind} payload`);
  const db = await getDb();
  const now = clock.now();
  const tx = db.transaction('queue', 'readwrite');
  const existing = await tx.store.get(request.eventId);
  if (existing && (existing.batch_id !== null || (existing.kind === 'metadata' && existing.attempts > 0))) {
    await tx.done;
    return existing;
  }
  const record: QueueRecord = {
    event_id: request.eventId,
    kind: request.kind,
    payload: request.payload,
    privacy_level: request.privacyLevel,
    url_id: request.urlId,
    page_url: request.pageUrl,
    created_at: existing?.created_at ?? now,
    expires_at: (existing?.created_at ?? now) + RETENTION_MS[request.kind],
    attempts: existing?.attempts ?? 0,
    next_attempt_at: existing?.next_attempt_at ?? Math.max(now, request.notBefore ?? now),
    batch_id: null,
    state: 'pending',
    last_error: null,
  };
  await tx.store.put(record);
  await tx.done;
  await enforceCap();
  return record;
}

/** Keep the queue at or below QUEUE_CAP, dropping the oldest metadata-only items first. */
export async function enforceCap(cap = QUEUE_CAP): Promise<number> {
  const db = await getDb();
  const excess = (await db.count('queue')) - cap;
  if (excess <= 0) return 0;
  const all = (await db.getAll('queue')).sort((a, b) => a.created_at - b.created_at);
  const victims = [
    ...all.filter((r) => r.kind === 'metadata' && r.privacy_level === 'metadata_only'),
    ...all.filter((r) => !(r.kind === 'metadata' && r.privacy_level === 'metadata_only')),
  ].slice(0, excess);
  const tx = db.transaction('queue', 'readwrite');
  await Promise.all([...victims.map((r) => tx.store.delete(r.event_id)), tx.done]);
  await local.update('transport', (t) => ({ ...emptyTransportRecord(), ...t, droppedForCap: (t?.droppedForCap ?? 0) + victims.length }));
  return victims.length;
}

export function emptyTransportRecord() {
  return { droppedForCap: 0, failures: {} as Record<string, number>, lastSuccessAt: null as number | null, lastErrorCode: null as string | null };
}

/** Pending items whose next attempt is due, oldest first. */
export async function dueItems(now: number): Promise<QueueRecord[]> {
  const db = await getDb();
  const due = await db.getAllFromIndex('queue', 'by_next_attempt', IDBKeyRange.upperBound(now));
  return due.filter((r) => r.state === 'pending').sort((a, b) => a.created_at - b.created_at);
}

export async function removeItems(eventIds: readonly string[]): Promise<void> {
  if (eventIds.length === 0) return;
  const db = await getDb();
  const tx = db.transaction('queue', 'readwrite');
  await Promise.all([...eventIds.map((id) => tx.store.delete(id)), tx.done]);
}

export async function updateItems(records: readonly QueueRecord[]): Promise<void> {
  if (records.length === 0) return;
  const db = await getDb();
  const tx = db.transaction('queue', 'readwrite');
  await Promise.all([...records.map((r) => tx.store.put(r)), tx.done]);
}

/** Counts for the status screen. */
export async function queueSummary(): Promise<{ pending: number; failed: number }> {
  const all = await (await getDb()).getAll('queue');
  return { pending: all.filter((r) => r.state === 'pending').length, failed: all.filter((r) => r.state === 'failed').length };
}

/** Make failed items pending again (the user pressed Retry). */
/**
 * The user's "Retry now": failed items start over, and items waiting in backoff after a failed
 * attempt are due at once. Items that were never attempted keep their schedule (a session event
 * still waits for its window to close).
 */
export async function retryFailed(clock: Clock): Promise<number> {
  const now = clock.now();
  const items = await (await getDb()).getAll('queue');
  const failed = items.filter((r) => r.state === 'failed');
  const backingOff = items.filter((r) => r.state === 'pending' && r.attempts > 0 && r.next_attempt_at > now);
  await updateItems([
    ...failed.map((r): QueueRecord => ({ ...r, state: 'pending', attempts: 0, next_attempt_at: now, last_error: null })),
    ...backingOff.map((r): QueueRecord => ({ ...r, next_attempt_at: now })),
  ]);
  return failed.length + backingOff.length;
}

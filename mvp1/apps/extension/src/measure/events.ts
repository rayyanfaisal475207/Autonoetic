/**
 * Metadata events (plan module M18; extension spec §21): one event per visit session.
 *
 * - The event ID is minted when the session opens (sessions.ts) and never changes.
 * - The event is queued at once but not due until the session's 30-minute window closes. Until
 *   it is first attempted, every checkpoint (each flush alarm, and every counted visit) rebuilds
 *   its payload from the session record under the same event ID, so visits and engagement are
 *   up to date when it leaves.
 * - Once the transport has put the payload on the wire (batch_id set) it is frozen: a retry,
 *   even after the worker was stopped mid-request, sends the same bytes under the same key.
 * - Deleted pages (tombstones), suppressed or deleted records, pages that are private now, and
 *   sessions from before the current consent epoch never produce an event.
 * - Every build scores the page again (M20), so the importance sent is that of the final
 *   checkpoint; the score is also kept on the activity record.
 */
import { EXT_CONTRACT_VERSION, type MetadataEvent, type ProcessingState } from '../contract';
import type { Clock } from '../core/clock';
import { SESSION_WINDOW_MS } from '../core/sessions/visit-session';
import { isTombstoned } from '../dedupe/tombstones';
import { ensureInstall, getDb, updateActivity, type ActivityRecord, type ProcessingStateStored, type QueueRecord } from '../storage';
import { enqueue, removeItems } from '../transport';
import type { SessionUpdate } from './sessions';

/** Sent only when a page could not be scored yet (for example paused before its first score). */
export const UNSCORED: MetadataEvent['importance'] = {
  score: 0,
  components: { V: 0, E: 0, F: 0, G: 0, P: 0, I: 0 },
  weights_version: 'unscored',
};

const WIRE_PROCESSING: Record<ProcessingStateStored, ProcessingState> = {
  metadata_only: 'metadata_only',
  eligible: 'eligible',
  queued: 'queued_content',
  processed: 'eligible',
  failed: 'eligible',
};

const MAX_TITLE = 512;
const MAX_URL = 2048;

export interface EventBuilderDeps {
  clock: Clock;
  /** The consent epoch (ms) in force, or undefined if collection was never enabled. */
  consentEpoch: () => Promise<number | undefined>;
  /** False if the page (normalized URL) is private now. */
  isAllowed: (normalizedUrl: string) => Promise<boolean>;
  /** The page's importance now (M20), or null if it must not be scored (paused, suppressed). */
  importance?: (record: ActivityRecord) => Promise<MetadataEvent['importance'] | null>;
}

/** The wire payload for a session record. Pure apart from its arguments. */
export function buildMetadataEvent(record: ActivityRecord & { event_id: string }, installId: string, consentEpoch: number): MetadataEvent {
  const full = record.privacy_level === 'full';
  const contentVersion = full ? record.content_version_id : null;
  let processing: ProcessingState = full ? WIRE_PROCESSING[record.processing_state] : 'metadata_only';
  if (processing === 'queued_content' && !contentVersion) processing = 'eligible';
  return {
    event_id: record.event_id,
    event_version: EXT_CONTRACT_VERSION,
    install_id: installId,
    consent_epoch: new Date(consentEpoch).toISOString(),
    observed_at: new Date(record.first_observed_at).toISOString(),
    visit_session_id: record.visit_session_id,
    privacy_level: record.privacy_level,
    // Only scope and version go on the wire; the local rule ID stays local.
    privacy_rule_ref: { scope: record.privacy_rule.scope, rule_version: record.privacy_rule.rule_version },
    url_id: record.url_id,
    normalized_url: record.normalized_url && record.normalized_url.length <= MAX_URL ? record.normalized_url : null,
    domain: record.domain,
    title: record.title === null ? null : record.title.slice(0, MAX_TITLE),
    visit_count_in_session: Math.min(1000, Math.max(1, record.visit_count)),
    engagement_active_s: Math.min(1800, Math.floor(record.engagement_active_s)),
    is_revisit: record.is_revisit,
    importance: record.importance ?? UNSCORED,
    content_version_id: contentVersion,
    processing_state: processing,
  };
}

export class EventBuilder {
  constructor(private readonly deps: EventBuilderDeps) {}

  /** Session stage: a session opened or changed. */
  readonly sessionSink = async (update: SessionUpdate): Promise<void> => {
    await this.commit(update.record);
  };

  /** Queue (or refresh) the event of one session. Returns false if the session gets no event. */
  async commit(record: ActivityRecord): Promise<boolean> {
    const { event_id: eventId } = record;
    if (!eventId) return false;
    const db = await getDb();
    const queued = await db.get('queue', eventId);
    if (queued && (queued.attempts > 0 || queued.batch_id !== null)) return true; // frozen: already on the wire
    if (!(await this.eligible(record))) {
      if (queued) await removeItems([eventId]);
      return false;
    }
    const epoch = await this.deps.consentEpoch();
    if (epoch === undefined) return false;
    const { installId } = await ensureInstall(this.deps.clock);
    // Score now; if scoring is not allowed at the moment, keep the last score.
    const importance = (await this.deps.importance?.(record)) ?? null;
    if (importance && JSON.stringify(importance) !== JSON.stringify(record.importance)) {
      await updateActivity([record.url_id, record.visit_session_id], (current) => ({ ...current, importance }));
    }
    const scoredRecord = importance ? { ...record, importance } : record;
    await enqueue(
      {
        kind: 'metadata',
        eventId,
        payload: buildMetadataEvent({ ...scoredRecord, event_id: eventId }, installId, epoch),
        privacyLevel: record.privacy_level,
        urlId: record.url_id,
        pageUrl: record.normalized_url,
        notBefore: record.first_observed_at + SESSION_WINDOW_MS,
      },
      this.deps.clock,
    );
    return true;
  }

  private async eligible(record: ActivityRecord): Promise<boolean> {
    if (record.deletion_state !== 'active' || record.suppressed) return false;
    if (await isTombstoned([record.url_id, record.content_version_id], this.deps.clock)) return false;
    const epoch = await this.deps.consentEpoch();
    if (epoch === undefined || record.first_observed_at < epoch) return false;
    return this.deps.isAllowed(record.normalized_url ?? `https://${record.domain}/`);
  }

  /**
   * Refresh every queued session event that has not been attempted yet (run before each flush),
   * so engagement credited since the last change is included.
   */
  async checkpoint(): Promise<number> {
    const db = await getDb();
    const waiting = (await db.getAll('queue')).filter(
      (item: QueueRecord) => item.kind === 'metadata' && item.attempts === 0 && item.batch_id === null && item.state === 'pending',
    );
    let refreshed = 0;
    for (const item of waiting) {
      const payload = item.payload as Partial<MetadataEvent>;
      if (!payload.url_id || !payload.visit_session_id) continue;
      const record = await db.get('activity', [payload.url_id, payload.visit_session_id]);
      if (!record) {
        await removeItems([item.event_id]); // the session was deleted
        continue;
      }
      if (await this.commit(record)) refreshed += 1;
    }
    return refreshed;
  }
}

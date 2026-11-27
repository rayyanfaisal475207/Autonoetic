/**
 * Disconnect: the three choices (plan module M27; extension spec §17; decision D05).
 *
 *   stop_collection   (default) stop collecting; what was collected stays usable and can still
 *                     be deleted later (M26)
 *   stop_and_exclude  stop, and mark everything collected as excluded: never processed, promoted
 *                     or used again
 *   stop_and_delete   stop, and delete everything collected, here and in the account
 *
 * The local part happens first and at once, whatever the network does: collection stops, the
 * local data is kept, excluded or deleted, and unsent events are withdrawn. Then a
 * DisconnectRequest is queued; the transport sends it (after any pending deletions) and retries it
 * while offline. When the backend has accepted it, the extension revokes its token and signs out.
 * Re-enabling later goes through onboarding and starts a new consent epoch, so nothing from
 * before is ever sent.
 *
 * A `disconnect` command from the account runs the same local flow; the backend already knows,
 * so no request is sent back.
 */
import type { DisconnectChoice, DisconnectRequest, DisconnectResult } from '../contract';
import type { ConsentService } from '../consent/service';
import { toIso, type Clock } from '../core/clock';
import { uuidv7 } from '../core/identity/event-id';
import { tabLinks, unlinkTab } from '../measure/sessions';
import { getDb, local, updateActivity } from '../storage';
import { enqueue, removeItems } from '../transport';
import { purgeLocal } from './local-purge';

export interface DisconnectRecord {
  choice: DisconnectChoice;
  requestId: string | null;
  requestedAt: number;
  /** Set when the backend accepted it. */
  retainedDataPolicy: DisconnectResult['retained_data_policy'] | null;
  deletionId: string | null;
  done: boolean;
}

export interface DisconnectDeps {
  clock: Clock;
  consent: Pick<ConsentService, 'get' | 'apply'>;
  /** Revoke the token and sign out (reason "disconnect"). */
  signOut: () => Promise<void>;
  /** Try to send now (the disconnect request, after pending deletions). */
  flush: () => Promise<unknown>;
  /** The account started a deletion of everything: track it like the user's own (M26). */
  trackDeletion?: (deletionId: string, requestedAt: number) => Promise<void>;
  newId?: (at: number) => string;
}

export const CHOICE_SUMMARIES: Record<DisconnectChoice, { title: string; keeps: string; removes: string }> = {
  stop_collection: {
    title: 'Stop collection only',
    keeps: 'What was already collected stays in your account and on this browser, and can still be used. You can delete it later.',
    removes: 'Nothing is deleted. This browser stops collecting and signs out.',
  },
  stop_and_exclude: {
    title: 'Stop and ignore what was collected',
    keeps: 'What was collected stays stored until it expires, but it is never processed, promoted or used again.',
    removes: 'Nothing is deleted now. This browser stops collecting and signs out.',
  },
  stop_and_delete: {
    title: 'Stop and delete everything',
    keeps: 'Nothing that was collected is kept. Your settings on this browser stay.',
    removes: 'Everything collected from this browser is deleted here at once and then in your account. This browser stops collecting and signs out.',
  },
};

export class DisconnectService {
  private readonly newId: (at: number) => string;

  constructor(private readonly deps: DisconnectDeps) {
    this.newId = deps.newId ?? ((at) => uuidv7(at, crypto.getRandomValues(new Uint8Array(10))));
  }

  async current(): Promise<DisconnectRecord | null> {
    return (await local.get('disconnect')) ?? null;
  }

  /** The local part: stop, keep / exclude / delete, withdraw unsent events. */
  private async stopLocally(choice: DisconnectChoice): Promise<void> {
    const state = (await this.deps.consent.get()).state;
    if (state === 'enabled' || state === 'paused') await this.deps.consent.apply({ type: 'stop' });
    for (const tab of Object.keys(await tabLinks())) await unlinkTab(Number(tab));

    const db = await getDb();
    if (choice === 'stop_and_delete') {
      await purgeLocal({ scope: 'all' }, this.deps.clock);
    } else {
      if (choice === 'stop_and_exclude') {
        for (const record of await db.getAll('activity')) {
          await updateActivity([record.url_id, record.visit_session_id], (current) => ({ ...current, suppressed: true, saved: false }));
        }
      }
      // Nothing from before the disconnect is sent any more (deletions still are).
      const events = (await db.getAll('queue')).filter((q) => q.kind === 'metadata' || q.kind === 'content' || q.kind === 'feedback');
      await removeItems(events.map((q) => q.event_id));
    }
  }

  /** The user chose to disconnect. Local first, then the backend (retried until it is reached). */
  async disconnect(choice: DisconnectChoice): Promise<DisconnectRecord> {
    await this.stopLocally(choice);
    const now = this.deps.clock.now();
    const requestId = this.newId(now);
    const request: DisconnectRequest = { request_id: requestId, choice, requested_at: toIso(now) };
    await enqueue({ kind: 'disconnect', eventId: requestId, payload: request, privacyLevel: null, urlId: null, pageUrl: null }, this.deps.clock);
    const record: DisconnectRecord = { choice, requestId, requestedAt: now, retainedDataPolicy: null, deletionId: null, done: false };
    await local.set('disconnect', record);
    await this.deps.flush().catch(() => undefined);
    return (await this.current()) ?? record;
  }

  /** The transport delivered the request: the account has it; now sign out. */
  async accepted(requestId: string, result: DisconnectResult): Promise<void> {
    const record = await this.current();
    if (!record || record.requestId !== requestId) return;
    await local.set('disconnect', { ...record, retainedDataPolicy: result.retained_data_policy, deletionId: result.deletion_id ?? null, done: true });
    if (result.deletion_id) await this.deps.trackDeletion?.(result.deletion_id, record.requestedAt);
    await this.deps.signOut();
  }

  /** A disconnect command from the account: the same local flow, then sign out. */
  async fromCommand(choice: DisconnectChoice): Promise<void> {
    await this.stopLocally(choice);
    await local.set('disconnect', { choice, requestId: null, requestedAt: this.deps.clock.now(), retainedDataPolicy: null, deletionId: null, done: true });
    await this.deps.signOut();
  }

  /** After signing in again and re-enabling, the disconnect is history. */
  async clear(): Promise<void> {
    await local.remove('disconnect');
  }
}

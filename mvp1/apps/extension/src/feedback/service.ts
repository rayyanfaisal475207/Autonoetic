/**
 * Explicit feedback: Save, Ignore and Delete (plan module M22; extension spec §11).
 *
 * Every action applies at most once: actions run one at a time, and an action that is already in
 * effect (a saved page saved again, a double click) changes nothing and sends nothing.
 *
 * - Save: F = 100, and the page becomes eligible for review and extraction. On a page that is
 *   metadata-only only because of the default mode, the user is first asked for full processing
 *   of that page: the popup requests host access for its origin inside the click, and the worker
 *   then adds a page rule. Declining sends nothing. Save never overrides a private page, the
 *   user's own metadata-only rule, or a sensitive-URL cap.
 * - Ignore: the page is suppressed (never scored up, processed or promoted). Unsent events and
 *   content for it are withdrawn; local records stay until retention.
 * - Delete: instantly removes the page's local records and unsent items, tombstones it (never
 *   collected again), stops engagement for it, and queues a deletion request (scope `item`).
 *
 * Each effect is reported to the backend: Save and Ignore as a feedback event, Delete as a
 * deletion request.
 */
import { EXT_CONTRACT_VERSION, type DeletionRequest, type FeedbackEvent } from '../contract';
import { toIso, type Clock } from '../core/clock';
import { uuidv7 } from '../core/identity/event-id';
import { normalizeUrl, urlId as computeUrlId } from '../core/normalize';
import type { Decision } from '../core/privacy/engine';
import { addTombstone } from '../dedupe/tombstones';
import { tabLinks, unlinkTab } from '../measure/sessions';
import { getDb, updateActivity, type ActivityRecord } from '../storage';
import { enqueue, removeItems } from '../transport';

export type SaveOutcome = 'saved' | 'already_saved' | 'needs_full' | 'private' | 'blocked_by_rule' | 'not_collected';
export type IgnoreOutcome = 'ignored' | 'already_ignored' | 'not_collected';
export type DeleteOutcome = 'deleted' | 'not_collected';

export interface FeedbackDeps {
  clock: Clock;
  decide: (url: string) => Promise<Decision>;
  hasOriginAccess: (url: string) => Promise<boolean>;
  /** Add a page rule granting full processing (after the user allowed it). */
  allowFullForPage: (normalizedUrl: string) => Promise<void>;
  installId: () => Promise<string>;
  /** Re-score and refresh the session's event; may start extraction. */
  afterChange: (record: ActivityRecord) => Promise<void>;
  newId?: (at: number) => string;
}

export interface Target {
  /** A raw page URL (from a tab) or a normalized one. */
  url?: string;
  /** Or the page's url_id (from the review screens). */
  urlId?: string;
}

export class FeedbackService {
  private chain: Promise<unknown> = Promise.resolve();
  private readonly newId: (at: number) => string;

  constructor(private readonly deps: FeedbackDeps) {
    this.newId = deps.newId ?? ((at) => uuidv7(at, crypto.getRandomValues(new Uint8Array(10))));
  }

  private serial<T>(action: () => Promise<T>): Promise<T> {
    const run = this.chain.then(action);
    this.chain = run.catch(() => undefined);
    return run;
  }

  save(target: Target, options: { allowFull?: boolean } = {}): Promise<SaveOutcome> {
    return this.serial(() => this.saveNow(target, options));
  }

  ignore(target: Target): Promise<IgnoreOutcome> {
    return this.serial(() => this.ignoreNow(target));
  }

  remove(target: Target): Promise<DeleteOutcome> {
    return this.serial(() => this.removeNow(target));
  }

  private async resolve(target: Target): Promise<{ urlId: string; url: string | null } | null> {
    if (target.urlId) return { urlId: target.urlId, url: target.url ?? null };
    if (!target.url) return null;
    const page = normalizeUrl(target.url);
    if (!page.supported) return null;
    return { urlId: await computeUrlId(page.normalizedUrl), url: page.normalizedUrl };
  }

  private async sessions(urlId: string): Promise<ActivityRecord[]> {
    const records = await (await getDb()).getAllFromIndex('activity', 'by_url', urlId);
    return records.filter((r) => r.deletion_state === 'active').sort((a, b) => b.first_observed_at - a.first_observed_at);
  }

  private async saveNow(target: Target, options: { allowFull?: boolean }): Promise<SaveOutcome> {
    const resolved = await this.resolve(target);
    if (!resolved) return 'not_collected';
    const sessions = await this.sessions(resolved.urlId);
    const latest = sessions[0];
    if (!latest) return 'not_collected';
    if (sessions.some((s) => s.saved)) return 'already_saved';
    const url = resolved.url ?? latest.normalized_url;
    if (!url) return 'not_collected';

    let decision = await this.deps.decide(url);
    if (decision.level === 'private') return 'private';
    if (decision.level === 'metadata_only') {
      // Only the default mode may be lifted, and only with the user's say-so in this click.
      if (decision.reason !== 'default' || decision.capped) return 'blocked_by_rule';
      if (!options.allowFull || !(await this.deps.hasOriginAccess(url))) return 'needs_full';
      await this.deps.allowFullForPage(url);
      decision = await this.deps.decide(url);
      if (decision.level !== 'full') return 'blocked_by_rule';
    }

    let updated: ActivityRecord | undefined;
    for (const session of sessions) {
      const isLatest = session.visit_session_id === latest.visit_session_id;
      const next = await updateActivity([session.url_id, session.visit_session_id], (current) => ({
        ...current,
        saved: true,
        suppressed: false,
        // The page the user is on now becomes full processing, as they just allowed.
        ...(isLatest && current.privacy_level !== 'full'
          ? {
              privacy_level: 'full' as const,
              privacy_rule: {
                scope: decision.ruleRef.scope,
                rule_version: decision.ruleRef.rule_version,
                ...(decision.ruleId ? { rule_id: decision.ruleId } : {}),
              },
              processing_state: 'eligible' as const,
            }
          : {}),
      }));
      if (isLatest) updated = next;
    }
    await this.feedback('save', latest);
    if (updated) await this.deps.afterChange(updated);
    return 'saved';
  }

  private async ignoreNow(target: Target): Promise<IgnoreOutcome> {
    const resolved = await this.resolve(target);
    if (!resolved) return 'not_collected';
    const sessions = await this.sessions(resolved.urlId);
    const latest = sessions[0];
    if (!latest) return 'not_collected';
    if (sessions.every((s) => s.suppressed)) return 'already_ignored';
    for (const session of sessions) {
      await updateActivity([session.url_id, session.visit_session_id], (current) => ({ ...current, suppressed: true, saved: false }));
    }
    // Withdraw what has not left yet: content, and session events (refreshing them removes them).
    await this.withdrawUnsent(resolved.urlId, ['content']);
    for (const session of sessions) {
      const current = await (await getDb()).get('activity', [session.url_id, session.visit_session_id]);
      if (current) await this.deps.afterChange(current);
    }
    await this.feedback('ignore', latest);
    return 'ignored';
  }

  private async removeNow(target: Target): Promise<DeleteOutcome> {
    const resolved = await this.resolve(target);
    if (!resolved) return 'not_collected';
    const db = await getDb();
    const sessions = await db.getAllFromIndex('activity', 'by_url', resolved.urlId);
    const versions = [...new Set(sessions.map((s) => s.content_version_id).filter((v): v is string => Boolean(v)))];

    // Instantly, locally: records, anything queued for the page, and engagement on it.
    const tx = db.transaction('activity', 'readwrite');
    for (const session of sessions) await tx.store.delete([session.url_id, session.visit_session_id]);
    await tx.done;
    await this.withdrawUnsent(resolved.urlId, ['metadata', 'content', 'feedback'], { includeOnWire: true });
    for (const [tab, link] of Object.entries(await tabLinks())) if (link.urlId === resolved.urlId) await unlinkTab(Number(tab));
    // Never collected again.
    await addTombstone(resolved.urlId, 'url', this.deps.clock);
    for (const version of versions) await addTombstone(version, 'content', this.deps.clock);

    const now = this.deps.clock.now();
    const request: DeletionRequest = {
      request_id: this.newId(now),
      requested_at: toIso(now),
      scope: 'item',
      url_id: resolved.urlId,
      ...(versions.length === 1 ? { content_version_id: versions[0]! } : {}),
    };
    await enqueue({ kind: 'deletion', eventId: request.request_id, payload: request, privacyLevel: null, urlId: null, pageUrl: null }, this.deps.clock);
    return sessions.length > 0 ? 'deleted' : 'not_collected';
  }

  private async withdrawUnsent(urlId: string, kinds: string[], options: { includeOnWire?: boolean } = {}): Promise<void> {
    const items = await (await getDb()).getAllFromIndex('queue', 'by_url', urlId);
    const withdraw = items.filter((i) => kinds.includes(i.kind) && (options.includeOnWire || (i.attempts === 0 && i.batch_id === null)));
    await removeItems(withdraw.map((i) => i.event_id));
  }

  private async feedback(type: 'save' | 'ignore', record: ActivityRecord): Promise<void> {
    const now = this.deps.clock.now();
    const event: FeedbackEvent = {
      event_id: this.newId(now),
      event_version: EXT_CONTRACT_VERSION,
      install_id: await this.deps.installId(),
      observed_at: toIso(now),
      feedback_type: type,
      target: { url_id: record.url_id, ...(record.content_version_id ? { content_version_id: record.content_version_id } : {}) },
    };
    await enqueue({ kind: 'feedback', eventId: event.event_id, payload: event, privacyLevel: null, urlId: record.url_id, pageUrl: null }, this.deps.clock);
  }
}

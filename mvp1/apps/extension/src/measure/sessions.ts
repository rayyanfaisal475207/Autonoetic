/**
 * Session tracking in the pipeline (plan module M16): gate -> sessions -> engagement / events.
 *
 * Each visit session of an allowed page is one `activity` record (key url_id + visit_session_id),
 * so the session state survives the service worker being stopped: the latest record for a page
 * is the page's current session. The tab -> session link (for engagement, M17) lives in
 * chrome.storage.session.
 *
 * Private pages never get here: the gate only passes a URL-less "blocked" marker, which simply
 * unlinks the tab from its previous page.
 */
import type { Clock } from '../core/clock';
import { uuidv7 } from '../core/identity/event-id';
import { urlId as computeUrlId } from '../core/normalize';
import { meaningfulTitle, recordVisit, type SessionState } from '../core/sessions/visit-session';
import type { GatedCandidate, GatedSink } from '../privacy/gate';
import { isTombstoned } from '../dedupe/tombstones';
import { getDb, session, updateActivity, type ActivityRecord } from '../storage';

export interface SessionUpdate {
  at: number;
  record: ActivityRecord;
  counted: boolean;
  newSession: boolean;
  tabId?: number;
}

export type SessionSink = (update: SessionUpdate) => Promise<void> | void;

export interface TabLink {
  urlId: string;
  visitSessionId: string;
}

export async function tabLinks(): Promise<Record<string, TabLink>> {
  const tabs = (await session.get('tabs')) ?? {};
  const links: Record<string, TabLink> = {};
  for (const [tab, state] of Object.entries(tabs)) {
    if (state.urlId && state.visitSessionId) links[tab] = { urlId: state.urlId, visitSessionId: state.visitSessionId };
  }
  return links;
}

/** Forget which page a tab shows (it closed, or its page is private now). */
export function unlinkTab(tabId: number): Promise<void> {
  return setTabLink(tabId, null);
}

async function setTabLink(tabId: number, link: TabLink | null): Promise<void> {
  await session.update('tabs', (tabs) => {
    const next = { ...(tabs ?? {}) };
    if (link) next[String(tabId)] = { ...next[String(tabId)], urlId: link.urlId, visitSessionId: link.visitSessionId };
    else delete next[String(tabId)];
    return next;
  });
}

/** The page's most recent session record, if any. */
export async function latestSession(urlId: string): Promise<ActivityRecord | undefined> {
  const records = await (await getDb()).getAllFromIndex('activity', 'by_url', urlId);
  return records.sort((a, b) => b.first_observed_at - a.first_observed_at)[0];
}

function toState(record: ActivityRecord): SessionState {
  return {
    visitSessionId: record.visit_session_id,
    startedAt: record.first_observed_at,
    visitCount: record.visit_count,
    visitTimes: record.visit_times,
    title: record.title,
    contentVersionId: record.content_version_id,
    isRevisit: record.is_revisit,
  };
}

export interface SessionTrackerDeps {
  clock: Clock;
  newId?: () => string;
  /** Mints the session's event ID (UUIDv7) when the session opens. */
  newEventId?: (at: number) => string;
  /** Next stages (engagement, event building). */
  next?: SessionSink;
  /** For URL-less candidates (activation, removal, focus, idle, blocked) after the tab links are updated. */
  onOther?: GatedSink;
}

export class SessionTracker {
  private readonly newId: () => string;
  private readonly newEventId: (at: number) => string;
  /**
   * Candidates are handled one at a time. Chrome fires several events for one page load, and each
   * one reads the page's latest session before writing it: run concurrently, two would both find
   * no session and open two.
   */
  private chain: Promise<void> = Promise.resolve();

  constructor(private readonly deps: SessionTrackerDeps) {
    this.newId = deps.newId ?? (() => crypto.randomUUID());
    this.newEventId = deps.newEventId ?? ((at) => uuidv7(at, crypto.getRandomValues(new Uint8Array(10))));
  }

  /** Gated sink. */
  readonly sink: GatedSink = (gated: GatedCandidate) => {
    const run = this.chain.then(() => this.handle(gated));
    this.chain = run.catch(() => undefined);
    return run;
  };

  private async handle(gated: GatedCandidate): Promise<void> {
    const { candidate } = gated;
    if (gated.blocked || candidate.kind === 'removed') {
      if (candidate.tabId !== undefined) await setTabLink(candidate.tabId, null);
      await this.deps.onOther?.(gated);
      return;
    }
    if (!gated.page || !gated.decision || (candidate.kind !== 'navigation' && candidate.kind !== 'title')) {
      await this.deps.onOther?.(gated);
      return;
    }
    const { page, decision } = gated;
    if (decision.level === 'private') return; // the gate never passes these; defence in depth

    const id = await computeUrlId(page.normalizedUrl);
    // A page the user deleted is never collected again (tombstone, M22): like a private page,
    // the tab just leaves its previous page.
    if (await isTombstoned([id], this.deps.clock)) {
      if (candidate.tabId !== undefined && candidate.kind === 'navigation') await setTabLink(candidate.tabId, null);
      await this.deps.onOther?.({ candidate: { kind: 'navigation', at: candidate.at, ...(candidate.tabId !== undefined ? { tabId: candidate.tabId } : {}) }, blocked: true });
      return;
    }
    const previous = await latestSession(id);
    const outcome = recordVisit(
      previous ? toState(previous) : undefined,
      { at: candidate.at, title: meaningfulTitle(candidate.title, candidate.url ?? page.normalizedUrl), contentVersionId: null },
      this.newId,
    );
    const base = outcome.newSession || !previous ? undefined : previous;
    const record: ActivityRecord = {
      url_id: id,
      visit_session_id: outcome.state.visitSessionId,
      // Minted once, when the session is committed locally; reused by every checkpoint and retry.
      event_id: base?.event_id ?? this.newEventId(outcome.state.startedAt),
      domain: page.host,
      normalized_url: page.normalizedUrl,
      title: outcome.state.title,
      first_observed_at: outcome.state.startedAt,
      last_observed_at: Math.max(candidate.at, base?.last_observed_at ?? 0),
      visit_count: outcome.state.visitCount,
      visit_times: outcome.state.visitTimes,
      engagement_active_s: base?.engagement_active_s ?? 0,
      is_revisit: outcome.state.isRevisit,
      privacy_level: decision.level,
      privacy_rule: {
        scope: decision.ruleRef.scope,
        rule_version: decision.ruleRef.rule_version,
        ...(decision.ruleId ? { rule_id: decision.ruleId } : {}),
      },
      // A page that is now metadata-only keeps no content identity.
      content_version_id: decision.level === 'full' ? (base?.content_version_id ?? null) : null,
      processing_state: decision.level === 'full' ? (base?.processing_state === 'metadata_only' ? 'eligible' : (base?.processing_state ?? 'eligible')) : 'metadata_only',
      deletion_state: base?.deletion_state ?? 'active',
      // Save and Ignore apply to the page: a new session keeps them.
      suppressed: (base ?? previous)?.suppressed ?? false,
      ...((base ?? previous)?.saved ? { saved: true } : {}),
      ...(base?.importance ? { importance: base.importance } : {}),
    };
    // Other stages own some fields of an existing record (engagement credits, importance, the
    // user's feedback): merge into the stored record atomically instead of overwriting them.
    const stored = await updateActivity([id, record.visit_session_id], (current) => ({
      ...record,
      engagement_active_s: current.engagement_active_s,
      deletion_state: current.deletion_state,
      suppressed: current.suppressed,
      ...(current.importance ? { importance: current.importance } : {}),
      ...(current.saved !== undefined ? { saved: current.saved } : {}),
    }));
    if (!stored) await (await getDb()).put('activity', record);
    if (candidate.tabId !== undefined && candidate.kind === 'navigation') {
      await setTabLink(candidate.tabId, { urlId: id, visitSessionId: record.visit_session_id });
    }
    await this.deps.next?.({
      at: candidate.at,
      record: stored ?? record,
      counted: outcome.counted,
      newSession: outcome.newSession,
      ...(candidate.tabId !== undefined ? { tabId: candidate.tabId } : {}),
    });
  }
}

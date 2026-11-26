/**
 * Active engagement in the pipeline (plan module M17): sessions -> engagement.
 *
 * Browser attention events (activation, focus, idle, tab close, navigation) and the 60-second
 * heartbeat alarm are turned into the pure `step` events of core/engagement. The attention state
 * lives in chrome.storage.session, so a stopped worker loses nothing; credits are added to the
 * session's activity record (`engagement_active_s`, capped at 1,800 s).
 *
 * Before time is credited the page is checked again: if the user has made it private since it
 * was observed, the credit is dropped and the interval closed.
 */
import type { Clock } from '../core/clock';
import {
  addCredit,
  initialState,
  step,
  type AttentionEvent,
  type AttentionState,
  type Credit,
  type IdleState,
  type Snapshot,
} from '../core/engagement/intervals';
import type { GatedCandidate } from '../privacy/gate';
import { getDb, session, updateActivity } from '../storage';
import { tabLinks, unlinkTab, type SessionUpdate } from './sessions';

export const HEARTBEAT_ALARM = 'heartbeat';

const WINDOW_ID_NONE = -1;

export interface EngagementDeps {
  clock: Clock;
  /** What the browser reports right now: focused window, its active tab, idle state. */
  snapshot: () => Promise<Snapshot>;
  isCollecting: () => Promise<boolean>;
  /** False if a page (by normalized URL) is private by the rules now (a pause does not count). */
  isAllowed: (normalizedUrl: string) => Promise<boolean>;
  onError?: (error: unknown) => void;
  /**
   * Local builds only: a simulated idle state (E2E). While set, it replaces what chrome.idle
   * reports, and real idle events are ignored.
   */
  idleOverride?: () => Promise<IdleState | undefined>;
}

export class EngagementTracker {
  private chain: Promise<void> = Promise.resolve();

  constructor(private readonly deps: EngagementDeps) {}

  /** Apply one event. Events are applied one at a time, in arrival order. */
  apply(event: AttentionEvent): Promise<void> {
    const run = this.chain.then(() => this.applyNow(event));
    this.chain = run.catch((error: unknown) => this.deps.onError?.(error));
    return run;
  }

  private async load(at: number): Promise<AttentionState> {
    const stored = await session.get('attention');
    if (stored) return stored;
    const [snapshot, collecting] = await Promise.all([this.snapshot(), this.deps.isCollecting()]);
    return initialState(at, snapshot, collecting);
  }

  private async snapshot(): Promise<Snapshot> {
    const [snapshot, override] = await Promise.all([this.deps.snapshot(), this.deps.idleOverride?.()]);
    return override ? { ...snapshot, idle: override } : snapshot;
  }

  private async realIdle(at: number, state: IdleState): Promise<void> {
    if (await this.deps.idleOverride?.()) return;
    await this.apply({ type: 'idle', at, state });
  }

  private async applyNow(event: AttentionEvent): Promise<void> {
    const state = await this.load(event.at);
    const out = step(state, event, await tabLinks());
    let next = out.state;
    for (const credit of out.credits) {
      if (!(await this.credit(credit)) && next.open?.visitSessionId === credit.visitSessionId) {
        // The page became private while being read: stop the interval without crediting it, and
        // unlink the tab so it is not reopened.
        await unlinkTab(next.open.tabId);
        next = { ...next, open: null };
      }
    }
    await session.set('attention', next);
  }

  /** Add a credit to its session record. False if the page is no longer allowed. */
  private async credit(credit: Credit): Promise<boolean> {
    const key: [string, string] = [credit.urlId, credit.visitSessionId];
    const record = await (await getDb()).get('activity', key);
    if (!record || record.deletion_state !== 'active') return true; // deleted meanwhile: drop silently
    // A record without its URL is checked by its site.
    if (!(await this.deps.isAllowed(record.normalized_url ?? `https://${record.domain}/`))) return false;
    // Re-read inside the write, so a change made while the rules were checked is not lost.
    await updateActivity(key, (current) => {
      if (current.deletion_state !== 'active') return null;
      const engagement = addCredit(current.engagement_active_s, credit.ms);
      return engagement === current.engagement_active_s ? null : { ...current, engagement_active_s: engagement };
    });
    return true;
  }

  /** The 60-second heartbeat alarm: checkpoint the interval and resynchronise with the browser. */
  async heartbeat(): Promise<void> {
    const at = this.deps.clock.now();
    const [snapshot, collecting] = await Promise.all([this.snapshot(), this.deps.isCollecting()]);
    await this.apply({ type: 'collecting', at, value: collecting });
    await this.apply({ type: 'heartbeat', at, snapshot });
  }

  /** Consent changed (enable, pause, resume, sign-out). */
  collecting(value: boolean): Promise<void> {
    return this.apply({ type: 'collecting', at: this.deps.clock.now(), value });
  }

  /** Session stage: a page was observed in a tab. */
  readonly sessionSink = (update: SessionUpdate): Promise<void> => this.apply({ type: 'link', at: update.at });

  /** Session stage, URL-less candidates (and the "tab moved to a private page" marker). */
  readonly otherSink = (gated: GatedCandidate): Promise<void> | undefined => {
    const c = gated.candidate;
    if (gated.blocked) return this.apply({ type: 'link', at: c.at });
    switch (c.kind) {
      case 'activated':
        return c.tabId !== undefined && c.windowId !== undefined
          ? this.apply({ type: 'activated', at: c.at, tabId: c.tabId, windowId: c.windowId })
          : undefined;
      case 'removed':
        return c.tabId !== undefined ? this.apply({ type: 'removed', at: c.at, tabId: c.tabId }) : undefined;
      case 'focus':
        return this.apply({ type: 'focus', at: c.at, windowId: c.windowId === undefined || c.windowId === WINDOW_ID_NONE ? null : c.windowId });
      case 'idle':
        return c.idleState ? this.realIdle(c.at, c.idleState) : undefined;
      default:
        return undefined;
    }
  };
}

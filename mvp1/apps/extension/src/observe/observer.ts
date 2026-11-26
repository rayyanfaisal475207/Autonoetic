/**
 * Tab and navigation observer (plan module M09; extension spec §6, §27).
 *
 * Turns browser events into candidate observations without any content script:
 *   tabs.onUpdated (URL or title change, including SPA pushState), tabs.onActivated,
 *   tabs.onRemoved, windows.onFocusChanged and idle.onStateChanged.
 *
 * Rules:
 * - Nothing happens unless collection is enabled: before consent, while paused or stopped,
 *   events are dropped on arrival and nothing is stored.
 * - Incognito tabs are ignored (the manifest already keeps the extension out of incognito).
 * - Candidates are handed to the next stage (normalizer + privacy gate) before anything is
 *   stored. Until the privacy gate exists (M12) that stage is `dropAll`.
 *
 * Only counts are kept in memory, for diagnostics; never a URL or title.
 */
import type { Clock } from '../core/clock';
import type { IdleState, Tab, TabChangeInfo, Unsubscribe } from '../platform/browser';

export type CandidateKind = 'navigation' | 'title' | 'activated' | 'removed' | 'focus' | 'idle';

export interface Candidate {
  kind: CandidateKind;
  at: number;
  tabId?: number;
  windowId?: number;
  /** Raw tab URL; the normalizer decides what may be kept. */
  url?: string;
  title?: string;
  idleState?: IdleState;
}

export type Sink = (candidate: Candidate) => Promise<void> | void;

/** The stage used until the privacy gate exists: observe nothing, keep nothing. */
export const dropAll: Sink = () => undefined;

export interface ObserverEvents {
  onTabUpdated(cb: (tabId: number, change: TabChangeInfo, tab: Tab) => void): Unsubscribe;
  onTabActivated(cb: (info: { tabId: number; windowId: number }) => void): Unsubscribe;
  onTabRemoved(cb: (tabId: number, info: { windowId: number; isWindowClosing: boolean }) => void): Unsubscribe;
  onFocusChanged(cb: (windowId: number) => void): Unsubscribe;
  onIdleStateChanged(cb: (state: IdleState) => void): Unsubscribe;
  setIdleDetectionInterval(seconds: number): void;
}

export interface ObserverDeps {
  events: ObserverEvents;
  clock: Clock;
  /** True only while consent says collection is enabled. Checked for every event. */
  isCollecting: () => Promise<boolean>;
  sink: Sink;
  onError?: (error: unknown) => void;
}

/** chrome.idle detection interval: the documented default (plan D-M17). */
export const IDLE_DETECTION_SECONDS = 60;

export class Observer {
  private readonly counts: Record<CandidateKind | 'dropped_not_collecting' | 'dropped_incognito', number> = {
    navigation: 0,
    title: 0,
    activated: 0,
    removed: 0,
    focus: 0,
    idle: 0,
    dropped_not_collecting: 0,
    dropped_incognito: 0,
  };

  constructor(private readonly deps: ObserverDeps) {}

  /** Attach every listener. Call synchronously at worker start. */
  start(): Unsubscribe {
    const { events } = this.deps;
    events.setIdleDetectionInterval(IDLE_DETECTION_SECONDS);
    const subscriptions = [
      events.onTabUpdated((tabId, change, tab) => {
        if (tab.incognito) return this.drop('dropped_incognito');
        if (change.url !== undefined) {
          this.emit({ kind: 'navigation', tabId, windowId: tab.windowId, url: change.url, ...(tab.title ? { title: tab.title } : {}) });
        } else if (change.title !== undefined && tab.url) {
          this.emit({ kind: 'title', tabId, windowId: tab.windowId, url: tab.url, title: change.title });
        }
      }),
      events.onTabActivated(({ tabId, windowId }) => this.emit({ kind: 'activated', tabId, windowId })),
      events.onTabRemoved((tabId, { windowId }) => this.emit({ kind: 'removed', tabId, windowId })),
      events.onFocusChanged((windowId) => this.emit({ kind: 'focus', windowId })),
      events.onIdleStateChanged((idleState) => this.emit({ kind: 'idle', idleState })),
    ];
    return () => subscriptions.forEach((unsubscribe) => unsubscribe());
  }

  private drop(reason: 'dropped_not_collecting' | 'dropped_incognito'): void {
    this.counts[reason] += 1;
  }

  private emit(candidate: Omit<Candidate, 'at'>): void {
    const at = this.deps.clock.now();
    void (async () => {
      try {
        if (!(await this.deps.isCollecting())) return this.drop('dropped_not_collecting');
        this.counts[candidate.kind] += 1;
        await this.deps.sink({ ...candidate, at });
      } catch (error) {
        this.deps.onError?.(error);
      }
    })();
  }

  /** Counts only; no URL or title is ever kept here. */
  stats(): Readonly<typeof this.counts> {
    return { ...this.counts };
  }
}

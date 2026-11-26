/**
 * Active engagement intervals (plan module M17; extension spec §8 "Active time"). Pure: time,
 * tab links and the browser's attention state come in as arguments.
 *
 * Time counts only while all of these hold:
 *   - collection is on;
 *   - the tab is the active tab of the focused browser window;
 *   - the idle state is `active` (chrome.idle, 60-second detection);
 *   - the tab is on an allowed page (it has a session link from M16).
 *
 * The open interval is checkpointed by a 60-second heartbeat. A heartbeat credits time only up to
 * 60 s before itself, because Chrome reports "idle" 60 s after the last input: when it does, the
 * interval is closed at that earlier point, so idle time is never credited. Any other change
 * (tab switch, focus loss, navigation, lock, close) closes the interval at once.
 *
 * If no heartbeat has been seen for more than 2 minutes (the browser was suspended, or the worker
 * could not run), the interval is closed at its last heartbeat.
 *
 * The per-session cap (1,800 s) is applied where credits are added to a session (`addCredit`).
 */
import { MINUTE, SECOND } from '../clock';

export const ENGAGEMENT_CAP_S = 1800;
export const HEARTBEAT_MS = MINUTE;
export const STALE_AFTER_MS = 2 * MINUTE;
export const IDLE_DETECTION_MS = 60 * SECOND;

export type IdleState = 'active' | 'idle' | 'locked';

export interface TabLinkRef {
  urlId: string;
  visitSessionId: string;
}

export interface Target extends TabLinkRef {
  tabId: number;
}

export interface OpenInterval extends Target {
  /** When attention on this page began. */
  start: number;
  /** Time up to which this interval has already been credited. */
  credited: number;
}

export interface AttentionState {
  collecting: boolean;
  /** null: no browser window has focus. */
  focusedWindowId: number | null;
  /** Active tab per window (keyed by window ID). */
  activeTabs: Record<string, number>;
  idle: IdleState;
  /** Last time the worker was known to be running (any event or heartbeat). */
  lastHeartbeat: number;
  open: OpenInterval | null;
}

/** What the browser reports right now (queried at start and on every heartbeat). */
export interface Snapshot {
  focusedWindowId: number | null;
  activeTabId: number | null;
  idle: IdleState;
}

export type AttentionEvent =
  | { type: 'activated'; at: number; tabId: number; windowId: number }
  | { type: 'focus'; at: number; windowId: number | null }
  | { type: 'idle'; at: number; state: IdleState }
  | { type: 'removed'; at: number; tabId: number }
  /** A tab's page changed (navigation, or it moved to a private page). */
  | { type: 'link'; at: number }
  | { type: 'collecting'; at: number; value: boolean }
  | { type: 'heartbeat'; at: number; snapshot?: Snapshot };

export interface Credit extends TabLinkRef {
  ms: number;
}

export interface StepResult {
  state: AttentionState;
  credits: Credit[];
}

function applySnapshot(state: AttentionState, snapshot: Snapshot): void {
  state.focusedWindowId = snapshot.focusedWindowId;
  state.idle = snapshot.idle;
  if (snapshot.focusedWindowId !== null && snapshot.activeTabId !== null) {
    state.activeTabs[String(snapshot.focusedWindowId)] = snapshot.activeTabId;
  }
}

export function initialState(at: number, snapshot: Snapshot, collecting: boolean): AttentionState {
  const state: AttentionState = { collecting, focusedWindowId: null, activeTabs: {}, idle: 'active', lastHeartbeat: at, open: null };
  applySnapshot(state, snapshot);
  return state;
}

/** The page that has the user's attention right now, if any. */
export function targetOf(state: AttentionState, links: Readonly<Record<string, TabLinkRef>>): Target | null {
  if (!state.collecting || state.idle !== 'active' || state.focusedWindowId === null) return null;
  const tabId = state.activeTabs[String(state.focusedWindowId)];
  if (tabId === undefined) return null;
  const link = links[String(tabId)];
  return link ? { tabId, urlId: link.urlId, visitSessionId: link.visitSessionId } : null;
}

const sameTarget = (a: Target, b: Target | null): boolean =>
  b !== null && a.tabId === b.tabId && a.urlId === b.urlId && a.visitSessionId === b.visitSessionId;

/** Apply one event. Never credits negative time, and never credits the same time twice. */
export function step(previous: AttentionState, event: AttentionEvent, links: Readonly<Record<string, TabLinkRef>>): StepResult {
  const state: AttentionState = { ...previous, activeTabs: { ...previous.activeTabs } };
  // Time never runs backwards: a late event is treated as happening at the last known time.
  const at = Math.max(event.at, previous.lastHeartbeat);
  const credits: Credit[] = [];
  let open = state.open;

  const creditTo = (to: number): void => {
    if (!open) return;
    const end = Math.max(open.credited, to);
    if (end > open.credited) credits.push({ urlId: open.urlId, visitSessionId: open.visitSessionId, ms: end - open.credited });
    open = { ...open, credited: end };
  };

  // The worker was not running for too long: close the interval at the last sign of life.
  if (open && at - previous.lastHeartbeat > STALE_AFTER_MS) {
    creditTo(previous.lastHeartbeat);
    open = null;
  }

  switch (event.type) {
    case 'activated':
      state.activeTabs[String(event.windowId)] = event.tabId;
      break;
    case 'focus':
      state.focusedWindowId = event.windowId;
      break;
    case 'idle':
      state.idle = event.state;
      break;
    case 'removed':
      for (const [windowId, tabId] of Object.entries(state.activeTabs)) {
        if (tabId === event.tabId) delete state.activeTabs[windowId];
      }
      break;
    case 'collecting':
      state.collecting = event.value;
      break;
    case 'heartbeat':
      if (event.snapshot) applySnapshot(state, event.snapshot);
      break;
    case 'link':
      break;
  }

  const target = targetOf(state, links);
  if (open && !sameTarget(open, target)) {
    // Going idle is reported one detection interval after the last input: credit only up to then.
    creditTo(event.type === 'idle' && event.state === 'idle' ? at - IDLE_DETECTION_MS : at);
    open = null;
  } else if (open && event.type === 'heartbeat') {
    creditTo(at - IDLE_DETECTION_MS);
  }
  if (!open && target) open = { ...target, start: at, credited: at };

  state.open = open;
  state.lastHeartbeat = at;
  return { state, credits };
}

/** Add a credit to a session's active seconds, never above the cap. */
export function addCredit(activeSeconds: number, ms: number): number {
  const total = activeSeconds + Math.max(0, ms) / 1000;
  return Math.min(ENGAGEMENT_CAP_S, Math.round(total * 1000) / 1000);
}

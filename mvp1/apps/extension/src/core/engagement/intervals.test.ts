import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { MINUTE, SECOND } from '../clock';
import {
  addCredit,
  ENGAGEMENT_CAP_S,
  HEARTBEAT_MS,
  initialState,
  step,
  type AttentionEvent,
  type AttentionState,
  type TabLinkRef,
} from './intervals';

const T0 = new Date('2026-12-01T10:00:00Z').getTime();
const WINDOW = 1;
const READING = { urlId: 'sha256:a', visitSessionId: 'vs-a' };
const OTHER = { urlId: 'sha256:b', visitSessionId: 'vs-b' };

/** Tab 1 is focused and active; it shows the reading page. */
function start(at = T0): AttentionState {
  return initialState(at, { focusedWindowId: WINDOW, activeTabId: 1, idle: 'active' }, true);
}

function replay(
  events: AttentionEvent[],
  links: Record<string, TabLinkRef> = { '1': READING },
  state: AttentionState = start(),
): { totals: Record<string, number>; state: AttentionState } {
  // The first event opens the interval (as the navigation that created the link would).
  let current = step(state, { type: 'link', at: state.lastHeartbeat }, links).state;
  const totals: Record<string, number> = {};
  for (const event of events) {
    const out = step(current, event, links);
    for (const c of out.credits) totals[c.visitSessionId] = (totals[c.visitSessionId] ?? 0) + c.ms;
    current = out.state;
  }
  return { totals, state: current };
}

const heartbeats = (from: number, to: number): AttentionEvent[] => {
  const out: AttentionEvent[] = [];
  for (let at = from + HEARTBEAT_MS; at <= to; at += HEARTBEAT_MS) out.push({ type: 'heartbeat', at });
  return out;
};

const seconds = (ms: number | undefined) => (ms ?? 0) / 1000;

describe('active engagement (extension spec §8)', () => {
  it('45 minutes of reading is capped at 1,800 s', () => {
    const end = T0 + 45 * MINUTE;
    const { totals } = replay([...heartbeats(T0, end), { type: 'activated', at: end, tabId: 2, windowId: WINDOW }]);
    expect(seconds(totals['vs-a'])).toBe(45 * 60);
    expect(addCredit(0, totals['vs-a']!)).toBe(ENGAGEMENT_CAP_S);
  });

  it('a page in a background tab for an hour gets 0 s', () => {
    const end = T0 + 60 * MINUTE;
    // Tab 1 (active) is on a private page (no link); tab 2 has the allowed page in the background.
    const { totals } = replay([...heartbeats(T0, end), { type: 'removed', at: end, tabId: 2 }], { '2': OTHER });
    expect(totals).toEqual({});
  });

  it('10 minutes idle are excluded, including the detection minute', () => {
    const lastInput = T0 + 5 * MINUTE;
    const idleAt = lastInput + 60 * SECOND; // chrome.idle reports idle 60 s after the last input
    const back = idleAt + 10 * MINUTE;
    const end = back + 4 * MINUTE;
    const { totals } = replay([
      ...heartbeats(T0, idleAt - 1),
      { type: 'idle', at: idleAt, state: 'idle' },
      ...heartbeats(idleAt, back - 1),
      { type: 'idle', at: back, state: 'active' },
      ...heartbeats(back, end - 1),
      { type: 'activated', at: end, tabId: 2, windowId: WINDOW },
    ]);
    expect(seconds(totals['vs-a'])).toBe(9 * 60); // 5 min before going idle + 4 min after
  });

  it('a locked screen stops the count at once', () => {
    const { totals } = replay([
      ...heartbeats(T0, T0 + 2 * MINUTE),
      { type: 'idle', at: T0 + 2 * MINUTE + 30 * SECOND, state: 'locked' },
      ...heartbeats(T0 + 3 * MINUTE, T0 + 10 * MINUTE),
    ]);
    expect(seconds(totals['vs-a'])).toBe(150);
  });

  it('losing window focus stops the count; regaining it restarts it', () => {
    const { totals } = replay([
      { type: 'focus', at: T0 + MINUTE, windowId: null },
      { type: 'focus', at: T0 + 30 * MINUTE, windowId: WINDOW },
      { type: 'activated', at: T0 + 31 * MINUTE, tabId: 2, windowId: WINDOW },
    ]);
    expect(seconds(totals['vs-a'])).toBe(2 * 60);
  });

  it('switching tabs moves the count to the other page', () => {
    const { totals } = replay(
      [
        { type: 'activated', at: T0 + MINUTE, tabId: 2, windowId: WINDOW },
        { type: 'activated', at: T0 + 3 * MINUTE, tabId: 1, windowId: WINDOW },
        { type: 'removed', at: T0 + 4 * MINUTE, tabId: 1 },
      ],
      { '1': READING, '2': OTHER },
    );
    expect(totals).toEqual({ 'vs-a': 2 * MINUTE, 'vs-b': 2 * MINUTE });
  });

  it('pausing collection stops the count', () => {
    const { totals } = replay([
      { type: 'collecting', at: T0 + MINUTE, value: false },
      ...heartbeats(T0 + MINUTE, T0 + 20 * MINUTE),
      { type: 'removed', at: T0 + 20 * MINUTE, tabId: 1 },
    ]);
    expect(seconds(totals['vs-a'])).toBe(60);
  });

  it('a stopped worker with no heartbeat for over 2 minutes closes the interval at its last heartbeat', () => {
    const { totals, state } = replay([...heartbeats(T0, T0 + 3 * MINUTE), { type: 'activated', at: T0 + 60 * MINUTE, tabId: 2, windowId: WINDOW }]);
    expect(seconds(totals['vs-a'])).toBe(3 * 60);
    expect(state.open).toBeNull();
  });

  it('a heartbeat that finds the browser unfocused closes the interval (missed events)', () => {
    const { totals } = replay([
      { type: 'heartbeat', at: T0 + MINUTE },
      { type: 'heartbeat', at: T0 + 2 * MINUTE, snapshot: { focusedWindowId: null, activeTabId: null, idle: 'active' } },
    ]);
    expect(seconds(totals['vs-a'])).toBe(2 * 60);
  });

  it('events arriving out of order never credit negative time', () => {
    const { totals } = replay([{ type: 'heartbeat', at: T0 + 2 * MINUTE }, { type: 'activated', at: T0 + MINUTE, tabId: 2, windowId: WINDOW }]);
    expect(seconds(totals['vs-a'])).toBe(2 * 60);
  });

  it('property: credits are positive, never exceed elapsed time, and capped totals stay in [0, cap]', () => {
    const event = fc.oneof(
      fc.record({ type: fc.constant('activated' as const), tabId: fc.integer({ min: 1, max: 3 }), windowId: fc.integer({ min: 1, max: 2 }) }),
      fc.record({ type: fc.constant('focus' as const), windowId: fc.option(fc.integer({ min: 1, max: 2 }), { nil: null }) }),
      fc.record({ type: fc.constant('idle' as const), state: fc.constantFrom('active' as const, 'idle' as const, 'locked' as const) }),
      fc.record({ type: fc.constant('removed' as const), tabId: fc.integer({ min: 1, max: 3 }) }),
      fc.record({ type: fc.constant('collecting' as const), value: fc.boolean() }),
      fc.record({ type: fc.constant('heartbeat' as const) }),
      fc.record({ type: fc.constant('link' as const) }),
    );
    fc.assert(
      fc.property(fc.array(fc.tuple(fc.integer({ min: 0, max: 10 * MINUTE }), event), { maxLength: 80 }), (script) => {
        let at = T0;
        let state = start();
        let creditedMs = 0;
        let capped = 0;
        for (const [gap, e] of script) {
          at += gap;
          const out = step(state, { ...e, at } as AttentionEvent, { '1': READING, '2': OTHER });
          for (const c of out.credits) {
            if (!(c.ms > 0)) return false;
            creditedMs += c.ms;
            capped = addCredit(capped, c.ms);
          }
          state = out.state;
        }
        return creditedMs <= at - T0 && capped >= 0 && capped <= ENGAGEMENT_CAP_S;
      }),
      { numRuns: 500 },
    );
  });
});

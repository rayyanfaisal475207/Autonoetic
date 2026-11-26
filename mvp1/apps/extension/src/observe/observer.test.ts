import { describe, expect, it, vi } from 'vitest';
import { FakeClock } from '../core/clock';
import type { IdleState, Tab, TabChangeInfo } from '../platform/browser';
import { IDLE_DETECTION_SECONDS, Observer, type Candidate, type ObserverEvents } from './observer';

type Listener<A extends unknown[]> = (...args: A) => void;

function fakeEvents() {
  const listeners = {
    updated: [] as Listener<[number, TabChangeInfo, Tab]>[],
    activated: [] as Listener<[{ tabId: number; windowId: number }]>[],
    removed: [] as Listener<[number, { windowId: number; isWindowClosing: boolean }]>[],
    focus: [] as Listener<[number]>[],
    idle: [] as Listener<[IdleState]>[],
  };
  const add = <A extends unknown[]>(list: Listener<A>[], cb: Listener<A>) => {
    list.push(cb);
    return () => list.splice(list.indexOf(cb), 1);
  };
  const events: ObserverEvents & { interval?: number } = {
    onTabUpdated: (cb) => add(listeners.updated, cb),
    onTabActivated: (cb) => add(listeners.activated, cb),
    onTabRemoved: (cb) => add(listeners.removed, cb),
    onFocusChanged: (cb) => add(listeners.focus, cb),
    onIdleStateChanged: (cb) => add(listeners.idle, cb),
    setIdleDetectionInterval: (s) => {
      events.interval = s;
    },
  };
  return { events, listeners };
}

const tab = (url: string, extra: Partial<Tab> = {}): Tab =>
  ({ id: 1, windowId: 7, url, title: 'Title', incognito: false, active: true, index: 0, pinned: false, highlighted: true, ...extra }) as Tab;

function setup(collecting = true) {
  const { events, listeners } = fakeEvents();
  const seen: Candidate[] = [];
  const state = { collecting };
  const observer = new Observer({
    events,
    clock: new FakeClock('2026-12-01T10:00:00Z'),
    isCollecting: async () => state.collecting,
    sink: (c) => {
      seen.push(c);
    },
  });
  const stop = observer.start();
  return { events, listeners, seen, observer, state, stop };
}

describe('Observer', () => {
  it('turns URL changes (including SPA pushState) into navigation candidates', async () => {
    const { listeners, seen } = setup();
    listeners.updated[0]?.(1, { url: 'http://site.test/spa/one' }, tab('http://site.test/spa/one'));
    await vi.waitFor(() => expect(seen).toHaveLength(1));
    expect(seen[0]).toMatchObject({ kind: 'navigation', tabId: 1, windowId: 7, url: 'http://site.test/spa/one' });
    expect(seen[0]?.at).toBe(new Date('2026-12-01T10:00:00Z').getTime());
  });

  it('reports a title-only change as a title candidate for the same URL', async () => {
    const { listeners, seen } = setup();
    listeners.updated[0]?.(1, { title: 'New title' }, tab('http://site.test/a', { title: 'New title' }));
    await vi.waitFor(() => expect(seen).toHaveLength(1));
    expect(seen[0]).toMatchObject({ kind: 'title', url: 'http://site.test/a', title: 'New title' });
  });

  it('ignores status-only updates', async () => {
    const { listeners, seen } = setup();
    listeners.updated[0]?.(1, { status: 'loading' }, tab('http://site.test/a'));
    await new Promise((r) => setTimeout(r, 10));
    expect(seen).toEqual([]);
  });

  it('reports activation, removal, focus and idle changes', async () => {
    const { listeners, seen } = setup();
    listeners.activated[0]?.({ tabId: 2, windowId: 7 });
    listeners.removed[0]?.(2, { windowId: 7, isWindowClosing: false });
    listeners.focus[0]?.(-1);
    listeners.idle[0]?.('idle');
    await vi.waitFor(() => expect(seen).toHaveLength(4));
    expect(seen.map((c) => c.kind)).toEqual(['activated', 'removed', 'focus', 'idle']);
    expect(seen[3]?.idleState).toBe('idle');
  });

  it('drops everything while collection is not enabled', async () => {
    const { listeners, seen, observer, state } = setup(false);
    listeners.updated[0]?.(1, { url: 'http://site.test/a' }, tab('http://site.test/a'));
    listeners.activated[0]?.({ tabId: 1, windowId: 7 });
    await vi.waitFor(() => expect(observer.stats().dropped_not_collecting).toBe(2));
    expect(seen).toEqual([]);
    state.collecting = true;
    listeners.activated[0]?.({ tabId: 1, windowId: 7 });
    await vi.waitFor(() => expect(seen).toHaveLength(1));
  });

  it('ignores incognito tabs', async () => {
    const { listeners, seen, observer } = setup();
    listeners.updated[0]?.(1, { url: 'http://site.test/a' }, tab('http://site.test/a', { incognito: true }));
    await new Promise((r) => setTimeout(r, 10));
    expect(seen).toEqual([]);
    expect(observer.stats().dropped_incognito).toBe(1);
  });

  it('sets the idle detection interval and detaches every listener on stop', () => {
    const { events, listeners, stop } = setup();
    expect(events.interval).toBe(IDLE_DETECTION_SECONDS);
    stop();
    expect(Object.values(listeners).every((list) => list.length === 0)).toBe(true);
  });

  it('keeps only counts in its stats', async () => {
    const { listeners, observer } = setup();
    listeners.updated[0]?.(1, { url: 'http://site.test/secret-path' }, tab('http://site.test/secret-path', { title: 'Secret' }));
    await vi.waitFor(() => expect(observer.stats().navigation).toBe(1));
    expect(JSON.stringify(observer.stats())).not.toMatch(/secret/i);
  });

  it('reports sink errors without throwing from the event listener', async () => {
    const { events, listeners } = fakeEvents();
    const onError = vi.fn();
    const observer = new Observer({
      events,
      clock: new FakeClock(),
      isCollecting: async () => true,
      sink: () => {
        throw new Error('boom');
      },
      onError,
    });
    observer.start();
    expect(() => listeners.activated[0]?.({ tabId: 1, windowId: 7 })).not.toThrow();
    await vi.waitFor(() => expect(onError).toHaveBeenCalledWith(expect.any(Error)));
  });
});

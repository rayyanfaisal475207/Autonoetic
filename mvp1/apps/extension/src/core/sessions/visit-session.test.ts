import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { MINUTE, SECOND } from '../clock';
import { meaningfulTitle, recordVisit, SESSION_WINDOW_MS, type SessionState } from './visit-session';

const T0 = new Date('2026-12-01T10:00:00Z').getTime();
let ids = 0;
const nextId = () => `session-${(ids += 1)}`;

function replay(events: { at: number; title?: string | null; content?: string | null }[]): { sessions: SessionState[]; counted: number } {
  const sessions: SessionState[] = [];
  let current: SessionState | undefined;
  let counted = 0;
  for (const e of events) {
    const out = recordVisit(current, { at: e.at, title: e.title === undefined ? 'Title' : e.title, contentVersionId: e.content ?? null }, nextId);
    if (out.newSession) sessions.push(out.state);
    else if (current) sessions[sessions.length - 1] = out.state;
    if (out.counted) counted += 1;
    current = out.state;
  }
  return { sessions, counted };
}

describe('visit sessions (extension spec §8)', () => {
  it('10 refreshes in 5 minutes are one visit', () => {
    const { sessions, counted } = replay(Array.from({ length: 10 }, (_, i) => ({ at: T0 + i * 30 * SECOND })));
    expect(counted).toBe(1);
    expect(sessions).toHaveLength(1);
    expect(sessions[0]).toMatchObject({ visitCount: 1, isRevisit: false, startedAt: T0 });
  });

  it('a return after 31 minutes is a new session and a revisit', () => {
    const { sessions } = replay([{ at: T0 }, { at: T0 + 31 * MINUTE }]);
    expect(sessions).toHaveLength(2);
    expect(sessions[1]).toMatchObject({ visitCount: 1, isRevisit: true, startedAt: T0 + 31 * MINUTE });
  });

  it('the window is fixed from the first visit, so refreshing cannot extend it', () => {
    const events = Array.from({ length: 40 }, (_, i) => ({ at: T0 + i * MINUTE })); // a refresh every minute for 40 min
    const { sessions } = replay(events);
    expect(sessions.map((s) => s.startedAt)).toEqual([T0, T0 + 30 * MINUTE]);
  });

  it('counts a title change inside the window as new information (no content known)', () => {
    const { sessions, counted } = replay([{ at: T0, title: 'A' }, { at: T0 + MINUTE, title: 'A' }, { at: T0 + 2 * MINUTE, title: 'B' }]);
    expect(counted).toBe(2);
    expect(sessions[0]).toMatchObject({ visitCount: 2, visitTimes: [T0, T0 + 2 * MINUTE], title: 'B' });
  });

  it('a title first becoming known while the page loads is not a new visit', () => {
    const { counted } = replay([{ at: T0, title: null }, { at: T0 + 3, title: 'Loaded' }, { at: T0 + MINUTE, title: 'Loaded' }]);
    expect(counted).toBe(1);
  });

  it('treats the browser placeholder title as unknown', () => {
    expect(meaningfulTitle('site.test:8791/article.html', 'http://site.test:8791/article.html')).toBeNull();
    expect(meaningfulTitle('https://a.test/', 'https://a.test/')).toBeNull();
    expect(meaningfulTitle('a.test', 'https://a.test/')).toBeNull();
    expect(meaningfulTitle('  ', 'https://a.test/')).toBeNull();
    expect(meaningfulTitle(' Real title ', 'https://a.test/')).toBe('Real title');
  });

  it('counts a content change on full-processing pages, but not a title change', () => {
    const { counted } = replay([
      { at: T0, title: 'A', content: 'sha256:1' },
      { at: T0 + MINUTE, title: 'B', content: 'sha256:1' },
      { at: T0 + 2 * MINUTE, title: 'B', content: 'sha256:2' },
    ]);
    expect(counted).toBe(2);
  });

  it('ignores events older than the session and never rewinds it', () => {
    const first = recordVisit(undefined, { at: T0, title: 'A', contentVersionId: null }, nextId);
    const late = recordVisit(first.state, { at: T0 - MINUTE, title: 'Z', contentVersionId: null }, nextId);
    expect(late).toEqual({ state: first.state, counted: false, newSession: false });
  });

  it('is deterministic: the same script gives the same sessions', () => {
    const script = [{ at: T0 }, { at: T0 + 5 * MINUTE, title: 'X' }, { at: T0 + 45 * MINUTE }, { at: T0 + 46 * MINUTE }];
    ids = 0;
    const a = replay(script);
    ids = 0;
    const b = replay(script);
    expect(a).toEqual(b);
  });

  it('property: never more than one counted visit per window without new information', () => {
    fc.assert(
      fc.property(fc.array(fc.integer({ min: 0, max: 3 * SESSION_WINDOW_MS }), { minLength: 1, maxLength: 60 }), (offsets) => {
        const times = [...offsets].sort((x, y) => x - y).map((o) => ({ at: T0 + o }));
        const { sessions } = replay(times);
        return sessions.every((s) => s.visitCount === 1) && sessions.every((s, i) => i === 0 || s.startedAt >= sessions[i - 1]!.startedAt + SESSION_WINDOW_MS);
      }),
      { numRuns: 500 },
    );
  });
});

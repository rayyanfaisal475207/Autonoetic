import { describe, expect, it } from 'vitest';
import { FakeClock, MINUTE, toIso } from './clock';

describe('FakeClock', () => {
  it('starts at the given time and only moves forward', () => {
    const clock = new FakeClock('2026-12-01T10:00:00Z');
    expect(toIso(clock.now())).toBe('2026-12-01T10:00:00.000Z');
    clock.advance(30 * MINUTE);
    expect(toIso(clock.now())).toBe('2026-12-01T10:30:00.000Z');
    clock.set('2026-12-01T11:00:00Z');
    expect(() => clock.advance(-1)).toThrow(/backwards/);
    expect(() => clock.set('2026-12-01T10:59:59Z')).toThrow(/backwards/);
  });

  it('rejects an invalid start', () => {
    expect(() => new FakeClock('not a date')).toThrow(/valid start/);
  });
});

/**
 * Injected time (plan module M05).
 *
 * Code in `src/core` never reads the wall clock (lint enforces it): it receives a `Clock`, so
 * sessions, engagement, scoring and retention replay deterministically in tests. The real clock
 * lives in `src/platform/clock.ts`.
 *
 * Times are milliseconds since the Unix epoch (UTC).
 */
export interface Clock {
  now(): number;
}

/** Manually controlled clock for tests and replay. Time never moves backwards. */
export class FakeClock implements Clock {
  private current: number;

  constructor(start: number | string | Date = '2026-12-01T10:00:00Z') {
    this.current = typeof start === 'number' ? start : new Date(start).getTime();
    if (!Number.isFinite(this.current)) throw new Error('FakeClock needs a valid start time');
  }

  now(): number {
    return this.current;
  }

  advance(ms: number): number {
    if (!Number.isFinite(ms) || ms < 0) throw new Error('FakeClock cannot move backwards');
    this.current += ms;
    return this.current;
  }

  set(at: number | string | Date): number {
    const next = typeof at === 'number' ? at : new Date(at).getTime();
    if (!Number.isFinite(next) || next < this.current) throw new Error('FakeClock cannot move backwards');
    this.current = next;
    return this.current;
  }
}

export const SECOND = 1000;
export const MINUTE = 60 * SECOND;
export const HOUR = 60 * MINUTE;
export const DAY = 24 * HOUR;

/** ISO 8601 UTC with a "Z" suffix, as the contract's date-time fields require. */
export function toIso(ms: number): string {
  return new Date(ms).toISOString();
}

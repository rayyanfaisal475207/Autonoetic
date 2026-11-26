/**
 * Retry timing (plan module M10, decision D18). Chrome alarms cannot fire more often than every
 * 30 s, so the schedule starts there: 30 s, 2 min, 8 min, 30 min, 60 min, each with full jitter
 * (a uniform random delay up to the step). A Retry-After from the backend is a floor.
 * After MAX_ATTEMPTS failed attempts an item stops retrying and is shown as failed.
 */
import { MINUTE, SECOND } from '../core/clock';

export const BACKOFF_STEPS_MS = [30 * SECOND, 2 * MINUTE, 8 * MINUTE, 30 * MINUTE, 60 * MINUTE] as const;
export const MAX_ATTEMPTS = BACKOFF_STEPS_MS.length;

/**
 * Next attempt time after `attempts` failures (1 = first failure).
 * `random` returns a number in [0, 1).
 */
export function nextAttemptAt(now: number, attempts: number, random: () => number, retryAfterS: number | null = null): number {
  const step = BACKOFF_STEPS_MS[Math.min(Math.max(attempts, 1), MAX_ATTEMPTS) - 1] ?? BACKOFF_STEPS_MS[0];
  const jittered = Math.floor(random() * step);
  const floor = retryAfterS !== null && retryAfterS > 0 ? retryAfterS * SECOND : 0;
  return now + Math.max(jittered, floor);
}

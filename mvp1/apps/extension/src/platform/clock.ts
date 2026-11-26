import type { Clock } from '../core/clock';

/** Wall-clock time. The only place outside tests that reads `Date.now()`. */
export const systemClock: Clock = {
  now: () => Date.now(),
};

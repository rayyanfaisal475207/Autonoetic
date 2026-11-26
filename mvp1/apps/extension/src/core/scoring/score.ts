/**
 * The importance score (plan module M20; extension spec §10; decisions D13, D15). Pure.
 *
 *   score = round(wG·G + wP·P + wI·I + wV·V + wE·E + wF·F)
 *
 * - Every component is an integer 0–100, and the score is computed from those integers, so it
 *   can be recomputed exactly from what is stored and sent.
 * - Rounding is half up, once per component and once at the end (one documented rule, shared
 *   with the backend). Weights are used to 4 decimal places in integer arithmetic, so there is
 *   no floating-point drift.
 * - V = min(100, 25 × Σ exp(−age_days / 7)) over counted visits of the last 30 days: the only
 *   place recency decay is applied.
 * - E = min(100, 100 × active_s / 1800).
 * - F = 100 when the page is saved, else 0. Ignore is not a negative score: ignored pages are
 *   suppressed and never scored or processed.
 * - With no goals, projects or interests (empty context), G = P = I = 0 and the score is capped
 *   at 35 (D13).
 */
import { DAY } from '../clock';
import { ENGAGEMENT_CAP_S } from '../engagement/intervals';

export type ComponentName = 'G' | 'P' | 'I' | 'V' | 'E' | 'F';
export type Components = Record<ComponentName, number>;
export type Weights = Record<ComponentName, number>;

/** The extension spec's initial weights. Central config may replace them. */
export const SPEC_WEIGHTS: Weights = { G: 0.3, P: 0.2, I: 0.15, V: 0.1, E: 0.1, F: 0.15 };
export const SPEC_WEIGHTS_VERSION = 'spec-v1';
export const EMPTY_CONTEXT_CAP = 35;
export const VISIT_WINDOW_DAYS = 30;
export const RECENCY_HALF_LIFE_DAYS = 7;
const VISIT_FACTOR = 25;
const WEIGHT_SCALE = 10_000;

/** Round half up (towards +∞ at .5), for non-negative values. */
export function roundHalfUp(value: number): number {
  // Guard against representation error just below .5 (e.g. 2.4999999999999996).
  return Math.floor(value + 0.5 + 1e-9);
}

const clamp100 = (value: number): number => Math.min(100, Math.max(0, value));

/** V from the times of counted visits (any session of the page). */
export function visitComponent(visitTimes: readonly number[], now: number): number {
  let sum = 0;
  for (const at of visitTimes) {
    const ageDays = (now - at) / DAY;
    if (ageDays < 0 || ageDays > VISIT_WINDOW_DAYS) continue;
    sum += Math.exp(-ageDays / RECENCY_HALF_LIFE_DAYS);
  }
  return clamp100(roundHalfUp(Math.min(100, VISIT_FACTOR * sum)));
}

/** E from capped active seconds. */
export function engagementComponent(activeSeconds: number): number {
  return clamp100(roundHalfUp((100 * Math.min(activeSeconds, ENGAGEMENT_CAP_S)) / ENGAGEMENT_CAP_S));
}

export function feedbackComponent(saved: boolean): number {
  return saved ? 100 : 0;
}

/** The score from integer components. */
export function scoreFrom(components: Components, weights: Weights = SPEC_WEIGHTS, options: { emptyContext?: boolean } = {}): number {
  let total = 0;
  for (const name of ['G', 'P', 'I', 'V', 'E', 'F'] as const) {
    const c = clamp100(Math.round(components[name]));
    total += Math.round(weights[name] * WEIGHT_SCALE) * c;
  }
  const score = clamp100(Math.floor((total + WEIGHT_SCALE / 2) / WEIGHT_SCALE));
  return options.emptyContext ? Math.min(score, EMPTY_CONTEXT_CAP) : score;
}

/** Weights from central config, falling back to the spec's for anything missing or invalid. */
export function weightsFrom(config: Partial<Record<ComponentName, number>> | undefined): Weights {
  const weights = { ...SPEC_WEIGHTS };
  for (const name of Object.keys(weights) as ComponentName[]) {
    const value = config?.[name];
    if (typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1) weights[name] = value;
  }
  return weights;
}

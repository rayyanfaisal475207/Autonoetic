/**
 * Human-readable explanation of a score, for the review screens (plan module M20). Pure.
 *
 * Says what contributed, in plain words, and says plainly when there are no goals, projects or
 * interests to compare against (D13). Never includes page text.
 */
import { BAND_LABELS, bandOf, type Bands } from './bands';
import type { Relevance } from './relevance';
import type { Components, Weights } from './score';

export interface Explanation {
  score: number;
  band: ReturnType<typeof bandOf>;
  headline: string;
  reasons: string[];
}

const quote = (s: string) => `“${s}”`;

export function explain(input: {
  score: number;
  components: Components;
  weights: Weights;
  bands: Bands;
  relevance: Relevance | null;
  visitsLast30Days: number;
  activeSeconds: number;
  saved: boolean;
}): Explanation {
  const band = bandOf(input.score, input.bands);
  const reasons: string[] = [];
  const r = input.relevance;
  const topic = (kind: string, c: Relevance['G']) => {
    if (c.score > 0 && c.label) {
      const words = c.matched.length > 0 ? ` (${c.matched.join(', ')})` : '';
      reasons.push(`Matches your ${kind} ${quote(c.label)}${words}`);
    }
  };
  if (r && !r.emptyContext) {
    topic('goal', r.G);
    topic('project', r.P);
    topic('interest', r.I);
    if (r.G.score === 0 && r.P.score === 0 && r.I.score === 0) reasons.push('Does not match any of your goals, projects or interests');
  } else {
    reasons.push('You have no goals, projects or interests yet, so the score is at most 35');
  }
  if (input.visitsLast30Days > 0) {
    reasons.push(input.visitsLast30Days === 1 ? 'Visited once in the last 30 days' : `Visited ${input.visitsLast30Days} times in the last 30 days`);
  }
  if (input.activeSeconds >= 60) reasons.push(`Read actively for ${Math.round(input.activeSeconds / 60)} min`);
  else if (input.activeSeconds > 0) reasons.push('Read actively for less than a minute');
  if (input.saved) reasons.push('You saved it');
  return { score: input.score, band, headline: `${BAND_LABELS[band]} (${input.score}/100)`, reasons };
}

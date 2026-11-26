import { readFileSync } from 'node:fs';
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { DAY } from '../clock';
import { bandOf, bandsFrom, scoreAllowsExtraction, SPEC_BANDS } from './bands';
import { explain } from './explain';
import { keywordRelevance } from './relevance';
import {
  engagementComponent,
  feedbackComponent,
  roundHalfUp,
  scoreFrom,
  SPEC_WEIGHTS,
  visitComponent,
  weightsFrom,
  type Components,
  type Weights,
} from './score';

const golden = JSON.parse(readFileSync(new URL('../../../tests/golden/scores.json', import.meta.url), 'utf8')) as {
  scores: { name: string; components: Components; weights?: Weights; emptyContext?: true; expected: { score: number; band: string } }[];
  visits: { ages_days: number[]; expected: number }[];
  engagement: { active_s: number; expected: number }[];
};

const NOW = new Date('2026-12-01T10:00:00Z').getTime();

describe('importance score (D15), golden vectors from an independent Decimal oracle', () => {
  it('has 50 score vectors', () => expect(golden.scores).toHaveLength(50));

  it.each(golden.scores.map((v) => [v.name, v] as const))('%s', (_name, v) => {
    const score = scoreFrom(v.components, v.weights ? weightsFrom(v.weights) : SPEC_WEIGHTS, { emptyContext: v.emptyContext === true });
    expect(score).toBe(v.expected.score);
    expect(bandOf(score)).toBe(v.expected.band);
  });

  it.each(golden.visits.map((v) => [JSON.stringify(v.ages_days), v] as const))('V for visits aged %s days', (_name, v) => {
    expect(visitComponent(v.ages_days.map((d) => NOW - d * DAY), NOW)).toBe(v.expected);
  });

  it.each(golden.engagement.map((v) => [v.active_s, v] as const))('E for %s active seconds', (_s, v) => {
    expect(engagementComponent(v.active_s)).toBe(v.expected);
  });
});

describe('bands and extraction gate', () => {
  it('puts the boundaries 30/31, 60/61 and 80/81 in the right bands', () => {
    expect([0, 30, 31, 60, 61, 80, 81, 100].map((s) => bandOf(s))).toEqual([
      'low',
      'low',
      'medium',
      'medium',
      'important',
      'important',
      'very_important',
      'very_important',
    ]);
  });

  it('never lets a low or medium score trigger extraction; Save always can', () => {
    expect(scoreAllowsExtraction(60, false)).toBe(false);
    expect(scoreAllowsExtraction(61, false)).toBe(true);
    expect(scoreAllowsExtraction(0, true)).toBe(true);
  });

  it('takes bands and weights from config, falling back to the spec for invalid values', () => {
    expect(bandsFrom({ low_max: 20, medium_max: 50, important_max: 75 })).toEqual({ low_max: 20, medium_max: 50, important_max: 75 });
    expect(bandsFrom({ low_max: 70, medium_max: 50 })).toEqual(SPEC_BANDS);
    expect(weightsFrom({ G: 0.5, P: -1, I: Number.NaN })).toEqual({ ...SPEC_WEIGHTS, G: 0.5 });
  });
});

describe('score properties', () => {
  const component = fc.integer({ min: 0, max: 100 });
  const components = fc.record({ G: component, P: component, I: component, V: component, E: component, F: fc.constantFrom(0, 100) });

  it('property: 0 ≤ score ≤ 100, and the score is recomputable from the stored components', () => {
    fc.assert(
      fc.property(components, fc.boolean(), (c, empty) => {
        const score = scoreFrom(c, SPEC_WEIGHTS, { emptyContext: empty });
        const stored = JSON.parse(JSON.stringify({ score, components: c })) as { score: number; components: Components };
        return score >= 0 && score <= 100 && Number.isInteger(score) && scoreFrom(stored.components, SPEC_WEIGHTS, { emptyContext: empty }) === stored.score;
      }),
      { numRuns: 1000 },
    );
  });

  it('property: never decreases when a component increases', () => {
    fc.assert(
      fc.property(components, fc.constantFrom('G', 'P', 'I', 'V', 'E') as fc.Arbitrary<keyof Components>, component, (c, name, extra) => {
        const higher = { ...c, [name]: Math.min(100, c[name] + extra) };
        return scoreFrom(higher) >= scoreFrom(c);
      }),
    );
  });

  it('rounds half up and ignores out-of-window visits', () => {
    expect([0.5, 1.5, 2.5, 2.4999999999999996, 0.49].map(roundHalfUp)).toEqual([1, 2, 3, 3, 0]);
    expect(visitComponent([NOW + DAY, NOW - 31 * DAY], NOW)).toBe(0);
    expect(feedbackComponent(true)).toBe(100);
  });
});

describe('explanation', () => {
  const context = { goals: [{ topic_id: 'g', label: 'Learn knowledge graphs', keywords: ['knowledge graph'] }] };

  it('names the matching goal and the signals, never page text', () => {
    const relevance = keywordRelevance({ title: 'Knowledge graph basics' }, context);
    const e = explain({
      score: 66,
      components: { G: relevance.G.score, P: 0, I: 0, V: 25, E: 50, F: 100 },
      weights: SPEC_WEIGHTS,
      bands: SPEC_BANDS,
      relevance,
      visitsLast30Days: 1,
      activeSeconds: 900,
      saved: true,
    });
    expect(e).toEqual({
      score: 66,
      band: 'important',
      headline: 'Important (66/100)',
      reasons: ['Matches your goal “Learn knowledge graphs” (knowledge graph)', 'Visited once in the last 30 days', 'Read actively for 15 min', 'You saved it'],
    });
  });

  it('says plainly when there is nothing to compare against', () => {
    const e = explain({
      score: 12,
      components: { G: 0, P: 0, I: 0, V: 25, E: 40, F: 0 },
      weights: SPEC_WEIGHTS,
      bands: SPEC_BANDS,
      relevance: keywordRelevance({ title: 'x' }, null),
      visitsLast30Days: 3,
      activeSeconds: 20,
      saved: false,
    });
    expect(e.reasons).toEqual([
      'You have no goals, projects or interests yet, so the score is at most 35',
      'Visited 3 times in the last 30 days',
      'Read actively for less than a minute',
    ]);
    expect(e.band).toBe('low');
  });
});

import { readFileSync } from 'node:fs';
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { keywordRelevance, keywordRelevanceProvider, saturate, stem, tokenize, type RelevanceInput, type ScoringContextInput } from './relevance';

interface GoldenCase {
  name: string;
  input: RelevanceInput;
  expected: { G: number; P: number; I: number; G_topic?: string; P_topic?: string; I_topic?: string };
}

const golden = JSON.parse(readFileSync(new URL('../../../tests/golden/relevance.json', import.meta.url), 'utf8')) as {
  context: ScoringContextInput;
  cases: GoldenCase[];
};

describe('keyword relevance (D12)', () => {
  it.each(golden.cases.map((c) => [c.name, c] as const))('golden: %s', (_name, c) => {
    const r = keywordRelevance(c.input, golden.context);
    expect({ G: r.G.score, P: r.P.score, I: r.I.score }).toEqual({ G: c.expected.G, P: c.expected.P, I: c.expected.I });
    if (c.expected.G_topic) expect(r.G.topicId).toBe(c.expected.G_topic);
    if (c.expected.P_topic) expect(r.P.topicId).toBe(c.expected.P_topic);
    if (c.expected.I_topic) expect(r.I.topicId).toBe(c.expected.I_topic);
    expect(r.emptyContext).toBe(false);
  });

  it('an empty or missing context gives 0 everywhere and says so (D13)', () => {
    for (const context of [null, {}, { goals: [], projects: [], interests: [] }]) {
      const r = keywordRelevance({ title: 'Building Knowledge Graphs' }, context);
      expect(r).toEqual({
        G: { score: 0, topicId: null, label: null, matched: [] },
        P: { score: 0, topicId: null, label: null, matched: [] },
        I: { score: 0, topicId: null, label: null, matched: [] },
        emptyContext: true,
      });
    }
  });

  it('reports which keywords matched, for the explanation', () => {
    const r = keywordRelevance({ title: 'Graph theory and my marathon training' }, golden.context);
    expect(r.G).toMatchObject({ topicId: 'g-fit', label: 'Run a marathon', matched: ['marathon'] });
  });

  it('tokenizes and stems consistently', () => {
    expect(tokenize('The Embeddings of an Embedded embedding!')).toEqual(['embedd', 'embedd', 'embedd']);
    expect(['analysis', 'status', 'class', 'studies', 'boxes'].map(stem)).toEqual(['analysis', 'status', 'class', 'study', 'box']);
    expect(saturate(0)).toBe(0);
    expect(saturate(1)).toBe(1);
  });

  it('property: scores are integers in [0, 100] and deterministic', async () => {
    const word = fc.constantFrom('graph', 'knowledge', 'python', 'privacy', 'marathon', 'browser', 'extension', 'café', 'other', 'the');
    await fc.assert(
      fc.asyncProperty(fc.array(word, { maxLength: 30 }), fc.array(word, { maxLength: 200 }), async (title, text) => {
        const input = { title: title.join(' '), text: text.join(' ') };
        const a = await keywordRelevanceProvider.relevance(input, golden.context);
        const b = keywordRelevance(input, golden.context);
        return [a.G, a.P, a.I].every((c) => Number.isInteger(c.score) && c.score >= 0 && c.score <= 100) && JSON.stringify(a) === JSON.stringify(b);
      }),
      { numRuns: 300 },
    );
  });
});

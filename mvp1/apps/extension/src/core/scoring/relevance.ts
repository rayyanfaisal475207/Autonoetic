/**
 * Goal, project and interest relevance (plan module M19; decisions D12, D13). Pure and
 * deterministic, so the same page and context always give the same numbers.
 *
 * Each goal, project and interest arrives as a label plus keywords (the minimum the extension
 * needs, spec §20). A page is matched on its title and, only when full processing is already
 * permitted, its readable text.
 *
 * BM25-style keyword overlap, without corpus statistics (the extension has no corpus):
 *   - text and keywords are tokenized the same way (lower case, accents removed, stop words
 *     dropped, a light suffix stemmer);
 *   - a keyword phrase matches when all its terms occur; its term frequency is that of its
 *     rarest term; title terms count twice when text is present (field boost);
 *   - each match contributes weight × tf·(k1+1)/(tf+k1) with k1 = 1.2 (saturation: repeating a
 *     word has diminishing effect); a phrase of two or more terms weighs 2, a single word 1;
 *   - the topic score is the sum divided by min(3, the topic's total keyword weight), capped at 1
 *     and scaled to 0–100: three plain keyword hits make a page fully relevant to a topic;
 *   - each category (G, P, I) takes its best-matching topic.
 *
 * An empty context gives G = P = I = 0 (D13) and says so. Embeddings can replace this through the
 * `RelevanceProvider` interface without changing the score formula.
 */

export interface ScoringTopicInput {
  topic_id: string;
  label: string;
  keywords: readonly string[];
}

export interface ScoringContextInput {
  goals?: readonly ScoringTopicInput[];
  projects?: readonly ScoringTopicInput[];
  interests?: readonly ScoringTopicInput[];
}

export interface RelevanceInput {
  title: string | null;
  /** Readable text: pass it only for pages whose privacy level is `full`. */
  text?: string | null;
}

export interface CategoryRelevance {
  /** 0–100. */
  score: number;
  topicId: string | null;
  label: string | null;
  /** The keywords that matched (for the explanation). */
  matched: string[];
}

export interface Relevance {
  G: CategoryRelevance;
  P: CategoryRelevance;
  I: CategoryRelevance;
  /** True when the context has no goals, projects or interests at all. */
  emptyContext: boolean;
}

export interface RelevanceProvider {
  readonly name: string;
  relevance(input: RelevanceInput, context: ScoringContextInput | null): Promise<Relevance>;
}

export const K1 = 1.2;
const FULL_MATCH_WEIGHT = 3;
const TITLE_BOOST = 2;

const STOP_WORDS = new Set(
  (
    'a an and are as at be but by for from has have how i in into is it its of on or our that the their ' +
    'this to was we what when where which who why will with you your'
  ).split(' '),
);

/** Plural first, then -ing / -ed, so "embeddings", "embedding" and "embedded" share a stem. */
export function stem(token: string): string {
  let t = token;
  if (t.length > 4 && t.endsWith('ies')) t = `${t.slice(0, -3)}y`;
  else if (t.length > 4 && /(?:ch|sh|x|ss)es$/.test(t)) t = t.slice(0, -2);
  else if (t.length > 3 && t.endsWith('s') && !/(?:ss|us|is)$/.test(t)) t = t.slice(0, -1);
  if (t.length > 5 && t.endsWith('ing')) t = t.slice(0, -3);
  else if (t.length > 4 && t.endsWith('ed')) t = t.slice(0, -2);
  return t;
}

/** Lower case, accents removed, split on anything that is not a letter or digit, stop words dropped, stemmed. */
export function tokenize(text: string): string[] {
  return text
    .normalize('NFKD')
    .replace(/\p{M}+/gu, '')
    .toLowerCase()
    .split(/[^\p{L}\p{N}]+/u)
    .filter((t) => t.length > 0 && !STOP_WORDS.has(t))
    .map(stem);
}

/** tf·(k1+1)/(tf+k1): 1 for one occurrence, approaching k1+1 for many. */
export function saturate(tf: number): number {
  return tf <= 0 ? 0 : (tf * (K1 + 1)) / (tf + K1);
}

function termCounts(input: RelevanceInput): Map<string, number> {
  const counts = new Map<string, number>();
  const add = (tokens: string[], weight: number) => {
    for (const t of tokens) counts.set(t, (counts.get(t) ?? 0) + weight);
  };
  const hasText = Boolean(input.text && input.text.trim());
  add(tokenize(input.title ?? ''), hasText ? TITLE_BOOST : 1);
  if (hasText) add(tokenize(input.text ?? ''), 1);
  return counts;
}

function topicScore(counts: Map<string, number>, topic: ScoringTopicInput): { score: number; matched: string[] } {
  let sum = 0;
  let totalWeight = 0;
  const matched: string[] = [];
  const seen = new Set<string>();
  for (const keyword of topic.keywords) {
    const terms = [...new Set(tokenize(keyword))];
    const key = terms.join(' ');
    if (terms.length === 0 || seen.has(key)) continue;
    seen.add(key);
    const weight = terms.length >= 2 ? 2 : 1;
    totalWeight += weight;
    const tf = Math.min(...terms.map((t) => counts.get(t) ?? 0));
    if (tf > 0) {
      sum += weight * saturate(tf);
      matched.push(keyword);
    }
  }
  if (totalWeight === 0) return { score: 0, matched: [] };
  const score = Math.min(1, sum / Math.min(FULL_MATCH_WEIGHT, totalWeight));
  return { score: Math.round(score * 100), matched };
}

function best(counts: Map<string, number>, topics: readonly ScoringTopicInput[] | undefined): CategoryRelevance {
  let result: CategoryRelevance = { score: 0, topicId: null, label: null, matched: [] };
  for (const topic of topics ?? []) {
    const { score, matched } = topicScore(counts, topic);
    // Ties keep the first topic, so the result does not depend on anything but the order sent.
    if (score > result.score) result = { score, topicId: topic.topic_id, label: topic.label, matched };
  }
  return result;
}

export function keywordRelevance(input: RelevanceInput, context: ScoringContextInput | null): Relevance {
  const emptyContext = !context || ((context.goals?.length ?? 0) + (context.projects?.length ?? 0) + (context.interests?.length ?? 0) === 0);
  const counts = emptyContext ? new Map<string, number>() : termCounts(input);
  return {
    G: best(counts, context?.goals),
    P: best(counts, context?.projects),
    I: best(counts, context?.interests),
    emptyContext,
  };
}

export const keywordRelevanceProvider: RelevanceProvider = {
  name: 'keywords-v1',
  relevance: async (input, context) => keywordRelevance(input, context),
};

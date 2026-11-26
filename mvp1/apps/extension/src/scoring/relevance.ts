/**
 * Relevance of one page (plan module M19): the guard around the pure relevance core.
 *
 * - Private pages are never scored, and nothing is scored while collection is paused.
 * - Readable text is used only for pages whose privacy level is `full`; a metadata-only page is
 *   matched on its title alone.
 */
import type { ScoringContext } from '../contract';
import { keywordRelevanceProvider, type Relevance, type RelevanceProvider } from '../core/scoring/relevance';

export interface ScorablePage {
  privacy_level: 'private' | 'metadata_only' | 'full';
  title: string | null;
}

export async function relevanceForPage(
  page: ScorablePage,
  context: ScoringContext | null,
  options: { paused: boolean; text?: string | null },
  provider: RelevanceProvider = keywordRelevanceProvider,
): Promise<Relevance | null> {
  if (options.paused || page.privacy_level === 'private') return null;
  const text = page.privacy_level === 'full' ? (options.text ?? null) : null;
  return provider.relevance({ title: page.title, text }, context);
}

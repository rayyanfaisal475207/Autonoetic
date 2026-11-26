/**
 * What the popup says about the current page (plan module M13; extension spec §19 "Current page
 * state"): one of private, metadata-only, eligible for processing, processed, queued, failed or
 * not collected, plus why. Pure, so it is unit-tested; the popup only renders it.
 */
import { STARTER_CATEGORY_LABELS, type StarterCategory } from '../core/privacy/starter-list';
import type { PageDecisionView } from '../messaging/protocol';

export type PageState = 'not_collected' | 'private' | 'metadata_only' | 'eligible' | 'queued' | 'processed' | 'failed';

export const PAGE_STATE_LABELS: Record<PageState, string> = {
  not_collected: 'Not collected',
  private: 'Private: nothing is collected',
  metadata_only: 'Metadata only',
  eligible: 'Eligible for processing',
  queued: 'Queued to send',
  processed: 'Processed',
  failed: 'Processing failed',
};

export interface PageStateInput {
  collection: 'off' | 'on' | 'paused';
  decision: PageDecisionView | null;
  /** Processing state from local activity, once pages are recorded (M16-M21). */
  processing?: 'queued' | 'processed' | 'failed';
}

export function pageState({ collection, decision, processing }: PageStateInput): PageState {
  if (collection !== 'on' || !decision || !decision.supported) return 'not_collected';
  if (decision.level === 'private') return 'private';
  if (processing) return processing;
  return decision.level === 'full' ? 'eligible' : 'metadata_only';
}

/** Why the page has its level, in words. */
export function decisionReason(decision: PageDecisionView | null, collection: PageStateInput['collection']): string {
  if (collection === 'off') return 'Collection is off.';
  if (collection === 'paused') return 'Collection is paused.';
  if (!decision || !decision.supported) return 'This kind of page is never collected.';
  switch (decision.reason) {
    case 'starter_list':
      return decision.category && decision.category in STARTER_CATEGORY_LABELS
        ? `Private category: ${STARTER_CATEGORY_LABELS[decision.category as StarterCategory]}.`
        : 'Private category.';
    case 'private_page_rule':
      return 'You marked this page private.';
    case 'private_site_rule':
      return 'You marked this site private.';
    case 'metadata_rule':
      return 'You chose metadata only here.';
    case 'full_rule':
      return decision.capped ? 'Full processing, limited to metadata on this page.' : 'You allowed full processing here.';
    case 'default':
      return decision.capped ? 'This page is limited to metadata (sensitive address or PDF).' : 'Your default setting.';
    default:
      return '';
  }
}

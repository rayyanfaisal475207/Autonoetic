/**
 * Extraction eligibility (plan module M21; INV-3, INV-4). Pure.
 *
 * Readable text may be extracted only when ALL of these hold:
 *   - collection is enabled (not paused or off);
 *   - the page's privacy level is `full`, and Chrome has granted host access to its origin;
 *   - the page is an ordinary supported page (not capped by a token-like URL);
 *   - nothing about it is tombstoned, and it is not ignored (suppressed);
 *   - its score is above the medium band, or the user saved it;
 *   - it has not been extracted (or failed) in this session already.
 * The first rule that fails is reported, for the review screens and diagnostics.
 */
import { scoreAllowsExtraction, type Bands } from '../core/scoring/bands';

export interface EligibilityInput {
  collecting: boolean;
  privacyLevel: 'private' | 'metadata_only' | 'full';
  hostPermission: boolean;
  /** A supported page whose decision was not capped. */
  normalPage: boolean;
  tombstoned: boolean;
  suppressed: boolean;
  score: number | null;
  saved: boolean;
  bands: Bands;
  processingState: 'metadata_only' | 'eligible' | 'queued' | 'processed' | 'failed';
}

export type Ineligible =
  | 'collection_off'
  | 'not_full'
  | 'no_permission'
  | 'not_normal'
  | 'tombstoned'
  | 'ignored'
  | 'low_score'
  | 'already_done';

export type Eligibility = { eligible: true } | { eligible: false; reason: Ineligible };

export function extractionEligibility(i: EligibilityInput): Eligibility {
  const no = (reason: Ineligible): Eligibility => ({ eligible: false, reason });
  if (!i.collecting) return no('collection_off');
  if (i.privacyLevel !== 'full') return no('not_full');
  if (!i.hostPermission) return no('no_permission');
  if (!i.normalPage) return no('not_normal');
  if (i.tombstoned) return no('tombstoned');
  if (i.suppressed) return no('ignored');
  if (!scoreAllowsExtraction(i.score ?? 0, i.saved, i.bands)) return no('low_score');
  if (i.processingState !== 'eligible') return no('already_done');
  return { eligible: true };
}

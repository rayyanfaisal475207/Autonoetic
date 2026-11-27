/**
 * Activity review: "what was collected and why" (plan module M23; decision D24). Pure.
 *
 * Lists the visit sessions kept on this device, newest first, filtered by site and date and
 * paginated. Private pages never appear because they are never stored. Every field the extension
 * holds about an item is shown, so nothing is collected that the user cannot see.
 */
import { bandOf, bandsFrom, type Band, type Bands } from '../core/scoring/bands';
import type { ActivityRecord } from '../storage';

export interface ActivityQuery {
  /** Part of the site (domain), case-insensitive. */
  site?: string;
  /** Inclusive range on the last time the page was observed (ms). */
  from?: number;
  to?: number;
  offset?: number;
  limit?: number;
}

export interface ActivityRow {
  urlId: string;
  visitSessionId: string;
  domain: string;
  url: string | null;
  title: string | null;
  firstObservedAt: number;
  lastObservedAt: number;
  visitCount: number;
  engagementSeconds: number;
  isRevisit: boolean;
  privacyLevel: 'metadata_only' | 'full';
  privacyRule: { scope: 'site' | 'page' | 'default'; ruleVersion: number; ruleId: string | null };
  score: number | null;
  band: Band | null;
  components: Record<string, number> | null;
  processingState: ActivityRecord['processing_state'];
  deletionState: ActivityRecord['deletion_state'];
  saved: boolean;
  ignored: boolean;
}

export interface ActivityResult {
  rows: ActivityRow[];
  total: number;
  /** Offset of the next page, or null on the last one. */
  nextOffset: number | null;
}

export const DEFAULT_PAGE_SIZE = 25;
export const MAX_PAGE_SIZE = 100;

export function toRow(record: ActivityRecord, bands: Bands = bandsFrom(undefined)): ActivityRow {
  const score = record.importance?.score ?? null;
  return {
    urlId: record.url_id,
    visitSessionId: record.visit_session_id,
    domain: record.domain,
    url: record.normalized_url,
    title: record.title,
    firstObservedAt: record.first_observed_at,
    lastObservedAt: record.last_observed_at,
    visitCount: record.visit_count,
    engagementSeconds: Math.floor(record.engagement_active_s),
    isRevisit: record.is_revisit,
    privacyLevel: record.privacy_level,
    privacyRule: { scope: record.privacy_rule.scope, ruleVersion: record.privacy_rule.rule_version, ruleId: record.privacy_rule.rule_id ?? null },
    score,
    band: score === null ? null : bandOf(score, bands),
    components: record.importance ? { ...record.importance.components } : null,
    processingState: record.processing_state,
    deletionState: record.deletion_state,
    saved: record.saved === true,
    ignored: record.suppressed,
  };
}

export function queryActivity(records: readonly ActivityRecord[], query: ActivityQuery = {}, bands?: Bands): ActivityResult {
  const site = query.site?.trim().toLowerCase();
  const matching = records
    .filter((r) => !site || r.domain.toLowerCase().includes(site))
    .filter((r) => query.from === undefined || r.last_observed_at >= query.from)
    .filter((r) => query.to === undefined || r.last_observed_at <= query.to)
    .sort((a, b) => b.last_observed_at - a.last_observed_at || a.url_id.localeCompare(b.url_id));
  const limit = Math.min(MAX_PAGE_SIZE, Math.max(1, query.limit ?? DEFAULT_PAGE_SIZE));
  const offset = Math.max(0, query.offset ?? 0);
  const rows = matching.slice(offset, offset + limit).map((r) => toRow(r, bands));
  return { rows, total: matching.length, nextOffset: offset + limit < matching.length ? offset + limit : null };
}

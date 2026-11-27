import { describe, expect, it } from 'vitest';
import { DAY } from '../core/clock';
import type { ActivityRecord } from '../storage';
import { queryActivity, toRow } from './activity';

const NOW = new Date('2026-12-01T10:00:00Z').getTime();

function record(domain: string, at: number, overrides: Partial<ActivityRecord> = {}): ActivityRecord {
  return {
    url_id: `sha256:${domain.padEnd(64, '0').slice(0, 64).replace(/[^0-9a-f]/g, 'a')}`,
    visit_session_id: `${domain}-${at}`,
    domain,
    normalized_url: `https://${domain}/page`,
    title: `Title ${domain}`,
    first_observed_at: at,
    last_observed_at: at,
    visit_count: 1,
    visit_times: [at],
    engagement_active_s: 90.7,
    is_revisit: false,
    privacy_level: 'metadata_only',
    privacy_rule: { scope: 'default', rule_version: 2 },
    content_version_id: null,
    processing_state: 'metadata_only',
    deletion_state: 'active',
    suppressed: false,
    ...overrides,
  };
}

const RECORDS = [
  record('arxiv.org', NOW - 3 * DAY),
  record('docs.python.org', NOW - DAY),
  record('news.example', NOW),
  record('arxiv.org', NOW - 10 * DAY, { visit_session_id: 'older' }),
];

describe('activity review (M23)', () => {
  it('lists newest first with the total', () => {
    const result = queryActivity(RECORDS);
    expect(result.rows.map((r) => r.domain)).toEqual(['news.example', 'docs.python.org', 'arxiv.org', 'arxiv.org']);
    expect(result).toMatchObject({ total: 4, nextOffset: null });
  });

  it('filters by site and date range', () => {
    expect(queryActivity(RECORDS, { site: 'ARXIV' }).rows.map((r) => r.visitSessionId)).toEqual([`arxiv.org-${NOW - 3 * DAY}`, 'older']);
    expect(queryActivity(RECORDS, { from: NOW - 5 * DAY, to: NOW - DAY }).rows.map((r) => r.domain)).toEqual(['docs.python.org', 'arxiv.org']);
    expect(queryActivity(RECORDS, { site: 'nothing' })).toEqual({ rows: [], total: 0, nextOffset: null });
  });

  it('paginates', () => {
    const first = queryActivity(RECORDS, { limit: 3 });
    expect(first).toMatchObject({ total: 4, nextOffset: 3 });
    expect(first.rows).toHaveLength(3);
    const second = queryActivity(RECORDS, { limit: 3, offset: first.nextOffset! });
    expect(second.rows.map((r) => r.visitSessionId)).toEqual(['older']);
    expect(second.nextOffset).toBeNull();
  });

  it('shows every field the extension holds, including the rule and the score components', () => {
    const row = toRow(
      record('arxiv.org', NOW, {
        privacy_level: 'full',
        privacy_rule: { scope: 'site', rule_version: 5, rule_id: 'r1' },
        importance: { score: 66, components: { G: 100, P: 50, I: 0, V: 25, E: 5, F: 0 }, weights_version: 'spec-v1' },
        processing_state: 'processed',
        saved: true,
      }),
    );
    expect(row).toMatchObject({
      privacyLevel: 'full',
      privacyRule: { scope: 'site', ruleVersion: 5, ruleId: 'r1' },
      score: 66,
      band: 'important',
      components: { G: 100, P: 50, I: 0, V: 25, E: 5, F: 0 },
      processingState: 'processed',
      engagementSeconds: 90,
      saved: true,
      ignored: false,
    });
    expect(toRow(record('a.test', NOW)).score).toBeNull();
  });
});

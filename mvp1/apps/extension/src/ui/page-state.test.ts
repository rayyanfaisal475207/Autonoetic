import { describe, expect, it } from 'vitest';
import type { PageDecisionView } from '../messaging/protocol';
import { decisionReason, PAGE_STATE_LABELS, pageState } from './page-state';

const d = (extra: Partial<PageDecisionView>): PageDecisionView => ({
  supported: true,
  level: 'metadata_only',
  reason: 'default',
  capped: false,
  ...extra,
});

describe('pageState', () => {
  it('covers every state the spec names', () => {
    expect(Object.keys(PAGE_STATE_LABELS).sort()).toEqual(
      ['eligible', 'failed', 'metadata_only', 'not_collected', 'private', 'processed', 'queued'].sort(),
    );
  });

  it.each([
    ['off', d({}), undefined, 'not_collected'],
    ['paused', d({ level: 'full' }), undefined, 'not_collected'],
    ['on', null, undefined, 'not_collected'],
    ['on', d({ supported: false, level: 'private', reason: 'unsupported' }), undefined, 'not_collected'],
    ['on', d({ level: 'private', reason: 'starter_list' }), 'processed', 'private'],
    ['on', d({}), undefined, 'metadata_only'],
    ['on', d({ level: 'full' }), undefined, 'eligible'],
    ['on', d({ level: 'full' }), 'queued', 'queued'],
    ['on', d({ level: 'full' }), 'processed', 'processed'],
    ['on', d({ level: 'full' }), 'failed', 'failed'],
  ] as const)('%s + %o + %s -> %s', (collection, decision, processing, expected) => {
    expect(pageState({ collection, decision, ...(processing ? { processing } : {}) })).toBe(expected);
  });
});

describe('decisionReason', () => {
  it('explains each decision in words', () => {
    expect(decisionReason(d({}), 'off')).toBe('Collection is off.');
    expect(decisionReason(d({}), 'paused')).toBe('Collection is paused.');
    expect(decisionReason(d({ supported: false }), 'on')).toMatch(/never collected/);
    expect(decisionReason(d({ level: 'private', reason: 'starter_list', category: 'banking_payments' }), 'on')).toBe(
      'Private category: Banking and payments.',
    );
    expect(decisionReason(d({ level: 'private', reason: 'private_site_rule' }), 'on')).toBe('You marked this site private.');
    expect(decisionReason(d({ level: 'private', reason: 'private_page_rule' }), 'on')).toBe('You marked this page private.');
    expect(decisionReason(d({ reason: 'metadata_rule' }), 'on')).toBe('You chose metadata only here.');
    expect(decisionReason(d({ level: 'full', reason: 'full_rule' }), 'on')).toBe('You allowed full processing here.');
    expect(decisionReason(d({ reason: 'default', capped: true }), 'on')).toMatch(/sensitive address or PDF/);
    expect(decisionReason(d({}), 'on')).toBe('Your default setting.');
  });
});

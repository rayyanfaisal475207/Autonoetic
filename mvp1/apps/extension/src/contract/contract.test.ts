import { describe, expect, it } from 'vitest';
import {
  assertValid,
  check,
  ContractViolation,
  EXT_CONTRACT_VERSION,
  validators,
  type ContentEvent,
  type MetadataEvent,
} from './index';

const SHA = (c: string) => `sha256:${c.repeat(64)}`;
const EVENT_ID = '019ad2c4-6a00-7c3b-8f1e-2b4d6a8c0e11';

function metadataEvent(changes: Record<string, unknown> = {}): Record<string, unknown> {
  const event: MetadataEvent = {
    event_id: EVENT_ID,
    event_version: EXT_CONTRACT_VERSION,
    install_id: '3f2b8c1e-5d4a-4e6f-9a7b-1c2d3e4f5a6b',
    consent_epoch: '2026-12-01T10:00:00Z',
    observed_at: '2026-12-01T11:00:00Z',
    visit_session_id: '6c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f',
    privacy_level: 'full',
    privacy_rule_ref: { scope: 'site', rule_version: 12 },
    url_id: SHA('a'),
    normalized_url: 'https://arxiv.org/abs/2501.00001',
    domain: 'arxiv.org',
    title: 'Personal World Models',
    visit_count_in_session: 1,
    engagement_active_s: 312,
    is_revisit: true,
    importance: {
      score: 64,
      components: { G: 70, P: 55, I: 40, V: 30, E: 52, F: 0 },
      weights_version: 'extw_1',
    },
    content_version_id: SHA('b'),
    processing_state: 'queued_content',
    retry_count: 0,
  };
  return { ...event, ...changes };
}

describe('ext-contract validators', () => {
  it('speaks ext-contract 1.0.0', () => {
    expect(EXT_CONTRACT_VERSION).toBe('1.0.0');
  });

  it('accepts a valid metadata event', () => {
    expect(check(validators.validateMetadataEvent, metadataEvent())).toEqual({
      ok: true,
      value: metadataEvent(),
    });
  });

  it.each([
    ['private is never a wire privacy level', { privacy_level: 'private' }],
    ['metadata events never carry page text', { readable_text: 'leaked page text' }],
    ['no password field exists', { password: 'x' }],
    ['date-times need a time zone', { observed_at: '2026-12-01T11:00:00' }],
    ['url_id is sha256:<hex>', { url_id: 'deadbeef' }],
    ['event_id is a UUID', { event_id: 'not-a-uuid' }],
    ['engagement is capped at 1800 s', { engagement_active_s: 1801 }],
    ['scores stay within 0-100', { importance: { score: 101, components: { G: 0, P: 0, I: 0, V: 0, E: 0, F: 0 }, weights_version: 'extw_1' } }],
  ])('rejects: %s', (_reason, changes) => {
    const result = check(validators.validateMetadataEvent, metadataEvent(changes));
    expect(result.ok).toBe(false);
  });

  it('names the offending unknown field', () => {
    const result = check(validators.validateMetadataEvent, metadataEvent({ cookie: 'a=b' }));
    expect(result.ok).toBe(false);
    expect(!result.ok && result.errors.join(' ')).toMatch(/"cookie"/);
  });

  it('accepts content only with privacy level full', () => {
    const content: ContentEvent = {
      event_id: '019ad2c4-6a01-7c3b-8f1e-2b4d6a8c0e12',
      event_version: EXT_CONTRACT_VERSION,
      install_id: '3f2b8c1e-5d4a-4e6f-9a7b-1c2d3e4f5a6b',
      metadata_event_id: EVENT_ID,
      observed_at: '2026-12-01T11:00:00Z',
      privacy_level: 'full',
      url_id: SHA('a'),
      content_version_id: SHA('b'),
      readable_text: 'Readable article text.',
      truncated: false,
      extraction_method: 'readability@0.6.0',
      language: 'en',
    };
    expect(check(validators.validateContentEvent, content).ok).toBe(true);
    expect(
      check(validators.validateContentEvent, { ...content, privacy_level: 'metadata_only' }).ok,
    ).toBe(false);
  });

  it('limits batches to 50 events', () => {
    const events = Array.from({ length: 51 }, () => metadataEvent());
    expect(check(validators.validateBatchRequest, { events: events.slice(0, 50) }).ok).toBe(true);
    expect(check(validators.validateBatchRequest, { events }).ok).toBe(false);
    expect(check(validators.validateBatchRequest, { events: [] }).ok).toBe(false);
  });

  it('only allows the two approved token grants', () => {
    const refresh = {
      grant_type: 'refresh_token',
      refresh_token: 'r'.repeat(32),
      install_id: '3f2b8c1e-5d4a-4e6f-9a7b-1c2d3e4f5a6b',
    };
    expect(check(validators.validateTokenRequest, refresh).ok).toBe(true);
    expect(
      check(validators.validateTokenRequest, { grant_type: 'password', username: 'a', password: 'b' }).ok,
    ).toBe(false);
  });

  it('assertValid returns the typed value or throws ContractViolation', () => {
    expect(assertValid(validators.validateMetadataEvent, metadataEvent(), 'MetadataEvent').domain).toBe(
      'arxiv.org',
    );
    expect(() =>
      assertValid(validators.validateMetadataEvent, metadataEvent({ privacy_level: 'private' }), 'MetadataEvent'),
    ).toThrow(ContractViolation);
  });
});

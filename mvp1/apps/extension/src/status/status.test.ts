import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { deriveFailures, type StatusInput } from './failures';

const OK: StatusInput = {
  updateRequired: false,
  signedIn: true,
  lastSignOut: null,
  lastAttemptError: null,
  queue: { pending: 0, failed: 0 },
  droppedForCap: 0,
  processingFailed: 0,
  deletionsFailed: 0,
  permissionMissing: [],
  server: null,
};

const kinds = (input: Partial<StatusInput>) => deriveFailures({ ...OK, ...input }).map((f) => [f.kind, f.action]);

describe('failures (M25)', () => {
  it('nothing to show when all is well, or when the user simply has not signed in yet', () => {
    expect(deriveFailures(OK)).toEqual([]);
    expect(deriveFailures({ ...OK, signedIn: false })).toEqual([]);
    expect(deriveFailures({ ...OK, signedIn: false, lastSignOut: 'user' })).toEqual([]);
  });

  it('gives each failure its message and safe action', () => {
    expect(kinds({ updateRequired: true })).toEqual([['update_required', 'update']]);
    expect(kinds({ signedIn: false, lastSignOut: 'device_revoked' })).toEqual([['device_revoked', 'sign_in']]);
    expect(kinds({ signedIn: false, lastSignOut: 'consent_withdrawn' })).toEqual([['consent_withdrawn', 'sign_in']]);
    expect(kinds({ signedIn: false, lastSignOut: 'expired' })).toEqual([['session_expired', 'sign_in']]);
    expect(kinds({ queue: { pending: 0, failed: 3 } })).toEqual([['queue_failed', 'retry']]);
    expect(kinds({ lastAttemptError: { code: 'network_error', at: 1 }, queue: { pending: 4, failed: 0 } })).toEqual([['offline', 'retry']]);
    expect(kinds({ lastAttemptError: { code: 'service_unavailable', at: 1 } })).toEqual([['offline', 'retry']]);
    expect(kinds({ lastAttemptError: { code: 'server_error', at: 1 } })).toEqual([['server_error', 'retry']]);
    expect(kinds({ lastAttemptError: { code: 'rate_limited', at: 1 } })).toEqual([['rate_limited', 'retry']]);
    expect(kinds({ lastAttemptError: { code: 'tombstoned', at: 1 } })).toEqual([['send_failed', 'retry']]);
    expect(kinds({ lastDropped: { code: 'validation_failed', count: 2 } })).toEqual([['items_rejected', 'none']]);
    expect(kinds({ permissionMissing: ['https://example.com/*'] })).toEqual([['permission_missing', 'grant_permission']]);
    expect(kinds({ deletionsFailed: 1 })).toEqual([['deletion_failed', 'retry']]);
    expect(kinds({ deletionsIncomplete: 1 })).toEqual([['deletion_incomplete', 'none']]);
    expect(kinds({ droppedForCap: 12 })).toEqual([['queue_dropped', 'none']]);
    expect(kinds({ server: { rejected_last_24h: 2 } })).toEqual([['server_rejected', 'none']]);
    expect(kinds({ processingFailed: 1 })).toEqual([['processing_failed', 'none']]);
    expect(kinds({ server: { content_failed: 1 } })).toEqual([['server_processing_failed', 'none']]);
  });

  it('says counts in words and keeps the permission origins to ask for', () => {
    const [offline] = deriveFailures({ ...OK, lastAttemptError: { code: 'network_error', at: 1 }, queue: { pending: 4, failed: 0 } });
    expect(offline?.message).toMatch(/^4 items are waiting on this device/);
    const [perm] = deriveFailures({ ...OK, permissionMissing: ['https://example.com/*'] });
    expect(perm?.origins).toEqual(['https://example.com/*']);
  });

  it('puts the most severe first, for the single popup banner', () => {
    const all = deriveFailures({ ...OK, updateRequired: true, processingFailed: 2, queue: { pending: 1, failed: 1 }, lastAttemptError: { code: 'network_error', at: 1 } });
    expect(all.map((f) => f.kind)).toEqual(['update_required', 'queue_failed', 'offline', 'processing_failed']);
  });

  it('property: no failure ever suggests broadening collection, and actions are only the safe four', () => {
    const input = fc.record({
      updateRequired: fc.boolean(),
      signedIn: fc.boolean(),
      lastSignOut: fc.constantFrom(null, 'user' as const, 'expired' as const, 'device_revoked' as const, 'consent_withdrawn' as const, 'disconnect' as const),
      lastAttemptError: fc.option(fc.record({ code: fc.constantFrom('network_error', 'server_error', 'rate_limited', 'unavailable', 'validation_failed', 'x'), at: fc.nat() }), { nil: null }),
      queue: fc.record({ pending: fc.nat(100), failed: fc.nat(100) }),
      droppedForCap: fc.nat(100),
      processingFailed: fc.nat(100),
      deletionsFailed: fc.nat(5),
      permissionMissing: fc.array(fc.constant('https://example.com/*'), { maxLength: 2 }),
      server: fc.option(fc.record({ rejected_last_24h: fc.nat(10), content_failed: fc.nat(10) }), { nil: null }),
    });
    fc.assert(
      fc.property(input, (i) =>
        deriveFailures(i).every(
          (f) =>
            ['retry', 'sign_in', 'grant_permission', 'update', 'none'].includes(f.action) &&
            !/turn off privacy|allow all|disable pause|enable full processing everywhere|make .* public/i.test(`${f.title} ${f.message}`),
        ),
      ),
    );
  });
});

import { createHash } from 'node:crypto';
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { contentDecision, contentVersionId, normalizeReadableText } from './content-version';
import { UUID_V7, uuidv7, uuidv7Time } from './event-id';

const T0 = new Date('2026-12-01T10:00:00Z').getTime();

describe('uuidv7', () => {
  it('has the RFC 9562 layout and encodes the time', () => {
    const id = uuidv7(T0, new Uint8Array(10).fill(0xff));
    expect(id).toMatch(UUID_V7);
    expect(uuidv7Time(id)).toBe(T0);
    expect(uuidv7(0, new Uint8Array(10))).toBe('00000000-0000-7000-8000-000000000000');
  });

  it('property: valid for any time and bytes, and ordered by time', () => {
    const bytes = fc.uint8Array({ minLength: 10, maxLength: 10 });
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 2 ** 47 }), fc.integer({ min: 1, max: 10_000 }), bytes, bytes, (at, gap, a, b) => {
        const first = uuidv7(at, a);
        const second = uuidv7(at + gap, b);
        return UUID_V7.test(first) && uuidv7Time(first) === at && first < second;
      }),
    );
  });

  it('rejects bad input', () => {
    expect(() => uuidv7(-1, new Uint8Array(10))).toThrow(RangeError);
    expect(() => uuidv7(1.5, new Uint8Array(10))).toThrow(RangeError);
    expect(() => uuidv7(T0, new Uint8Array(9))).toThrow(RangeError);
  });
});

describe('content version', () => {
  it('normalizes whitespace and Unicode, so cosmetic changes are not new versions', () => {
    expect(normalizeReadableText('  Hello   world \r\n\r\n\r\n\tNext   line  ')).toBe('Hello world\n\nNext line');
    expect(normalizeReadableText('Café')).toBe('Café');
  });

  it('is the sha256 of the UTF-8 text, as the backend computes it', async () => {
    const text = normalizeReadableText('Knowledge graphs — für alle');
    expect(await contentVersionId(text)).toBe(`sha256:${createHash('sha256').update(text, 'utf8').digest('hex')}`);
  });

  it('unchanged content is not re-sent; changed content gets a new version; deleted content never returns', async () => {
    const v1 = await contentVersionId(normalizeReadableText('First   version'));
    const same = await contentVersionId(normalizeReadableText('First version\n'));
    const v2 = await contentVersionId(normalizeReadableText('Second version'));
    expect(contentDecision(null, v1, false)).toBe('send');
    expect(contentDecision(v1, same, false)).toBe('unchanged');
    expect(contentDecision(v1, v2, false)).toBe('send');
    expect(contentDecision(null, v2, true)).toBe('tombstoned');
  });
});

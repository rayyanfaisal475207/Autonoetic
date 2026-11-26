import { readFileSync } from 'node:fs';
import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { MAX_URL_LENGTH, normalizePercentEncoding, normalizeUrl, urlId } from './normalize';

type GoldenCase = [string, string | null, string, string?];
const golden = JSON.parse(readFileSync(new URL('../../../tests/golden/urls.json', import.meta.url), 'utf8')) as {
  cases: GoldenCase[];
};

describe('norm_v1 golden table', () => {
  it('has at least 150 cases', () => {
    expect(golden.cases.length).toBeGreaterThanOrEqual(150);
  });

  it.each(golden.cases)('%s', (input, expected, pageClass, domain) => {
    const page = normalizeUrl(input);
    expect(page.pageClass).toBe(pageClass);
    if (expected === null) {
      expect(page.supported).toBe(false);
      return;
    }
    expect(page.supported).toBe(true);
    if (!page.supported) return;
    expect(page.normalizedUrl).toBe(expected);
    if (domain !== undefined) expect(page.registrableDomain).toBe(domain);
    expect(page.privacyCap).toBe(pageClass === 'normal' ? null : 'metadata_only');
  });
});

describe('normalizeUrl', () => {
  it('drops the query of an over-long URL, and gives up when even the path is too long', () => {
    const longQuery = `https://example.com/a?q=${'x'.repeat(MAX_URL_LENGTH)}`;
    const page = normalizeUrl(longQuery);
    expect(page.supported && page.normalizedUrl).toBe('https://example.com/a');
    const longPath = `https://example.com/${'p'.repeat(MAX_URL_LENGTH)}`;
    expect(normalizeUrl(longPath)).toMatchObject({ supported: false, reason: 'URL too long' });
  });

  it('never keeps a sensitive parameter value in the URL', () => {
    const names = fc.constantFrom('token', 'access_token', 'auth', 'session', 'code', 'state', 'api_key', 'secret', 'sig');
    fc.assert(
      fc.property(names, fc.stringMatching(/^[A-Za-z0-9]{8,24}$/), (name, value) => {
        const page = normalizeUrl(`https://example.com/cb?${name}=SECRET${value}&q=1`);
        return page.supported && page.pageClass === 'sensitive_url' && !page.normalizedUrl.includes(value);
      }),
    );
  });

  it('is idempotent: normalizing a normalized URL gives the same URL', () => {
    const segment = fc.stringMatching(/^[A-Za-z0-9._~%-]{0,12}$/);
    const param = fc.tuple(fc.stringMatching(/^[a-z]{1,6}$/), fc.stringMatching(/^[A-Za-z0-9%+]{0,8}$/));
    const url = fc
      .record({
        scheme: fc.constantFrom('http', 'https'),
        host: fc.constantFrom('example.com', 'WWW.Example.com', 'a.b.co.uk', 'localhost:3000', 'user:pw@site.org'),
        path: fc.array(segment, { maxLength: 4 }),
        trailing: fc.boolean(),
        params: fc.array(param, { maxLength: 4 }),
        hash: fc.constantFrom('', '#frag', '#/route', '#!/r?x=1'),
      })
      .map(
        (p) =>
          `${p.scheme}://${p.host}/${p.path.join('/')}${p.trailing ? '/' : ''}` +
          (p.params.length ? `?${p.params.map(([k, v]) => `${k}=${v}`).join('&')}` : '') +
          p.hash,
      );
    fc.assert(
      fc.property(url, (raw) => {
        const once = normalizeUrl(raw);
        if (!once.supported) return true;
        const twice = normalizeUrl(once.normalizedUrl);
        if (!twice.supported || twice.normalizedUrl !== once.normalizedUrl) return false;
        // The class is stable too, except that a sensitive URL has its evidence removed: its
        // reduced form reads as "normal". That is why the class is always taken from the raw URL.
        return twice.pageClass === once.pageClass || (once.pageClass === 'sensitive_url' && twice.pageClass === 'normal');
      }),
      { numRuns: 2000 },
    );
  });

  it('percent-encoding normalization is idempotent on any string (regression: "%%32D")', () => {
    expect(normalizePercentEncoding('%%32D')).toBe('%252D');
    expect(normalizePercentEncoding(normalizePercentEncoding('%%32D'))).toBe('%252D');
    fc.assert(
      fc.property(fc.stringMatching(/^[%0-9a-fA-Fxz~-]{0,16}$/), (raw) => {
        const once = normalizePercentEncoding(raw);
        return normalizePercentEncoding(once) === once;
      }),
      { numRuns: 2000 },
    );
  });

  it('never throws on arbitrary input', () => {
    fc.assert(
      fc.property(fc.string(), (raw) => {
        normalizeUrl(raw);
        return true;
      }),
    );
  });
});

describe('urlId', () => {
  it('is the sha256 of the normalized URL in the contract format', async () => {
    // sha256("https://example.com/") computed independently (sha256sum).
    expect(await urlId('https://example.com/')).toBe(
      'sha256:0f115db062b7c0dd030b16878c99dea5c354b49dc37b38eb8846179c7783e9d7',
    );
    expect(await urlId('https://example.com/a')).toMatch(/^sha256:[0-9a-f]{64}$/);
    expect(await urlId('https://example.com/a')).not.toBe(await urlId('https://example.com/b'));
  });
});

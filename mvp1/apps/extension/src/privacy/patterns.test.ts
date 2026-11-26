import { describe, expect, it } from 'vitest';
import { pagePattern, sitePattern } from './patterns';

describe('sitePattern', () => {
  it.each([
    ['example.com', 'example.com'],
    ['  Docs.Example.COM ', 'docs.example.com'],
    ['https://www.example.com/some/page?x=1', 'www.example.com'],
    ['user.github.io', 'user.github.io'],
    ['localhost', 'localhost'],
    ['192.168.1.10', '192.168.1.10'],
    ['bücher.de', 'xn--bcher-kva.de'],
  ])('%s -> %s', (input, expected) => {
    expect(sitePattern(input)).toEqual({ ok: true, pattern: expected });
  });

  it.each(['', 'co.uk', 'com', 'not a site', 'github.io'])('refuses %j', (input) => {
    expect(sitePattern(input).ok).toBe(false);
  });
});

describe('pagePattern', () => {
  it('normalizes the address (norm_v1)', () => {
    expect(pagePattern('https://Example.com/a/?utm_source=x&b=2#frag')).toEqual({ ok: true, pattern: 'https://example.com/a?b=2' });
  });

  it.each(['example.com/a', 'chrome://settings', 'file:///C:/x', ''])('refuses %j', (input) => {
    expect(pagePattern(input).ok).toBe(false);
  });
});

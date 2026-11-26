import fc from 'fast-check';
import { describe, expect, it } from 'vitest';
import { normalizeUrl } from '../normalize';
import { atLeastAsRestrictive, decide, siteMatches, type PrivacyInputs, type PrivacyLevel, type PrivacyRule } from './engine';
import { STARTER_CATEGORIES } from './starter-list';

const base: PrivacyInputs = {
  paused: false,
  rules: [],
  ruleVersion: 4,
  defaultMode: 'metadata_only',
  starterCategories: [...STARTER_CATEGORIES],
  starterExemptions: [],
};

let n = 0;
function rule(scope: 'site' | 'page', pattern: string, level: PrivacyLevel): PrivacyRule {
  return { id: `r${(n += 1)}`, scope, pattern, level, origin: 'user', author: 'extension', updatedAt: 0 };
}

const ARTICLE = 'https://docs.example.com/guide/rag';
const page = (url = ARTICLE) => normalizeUrl(url);
const level = (inputs: Partial<PrivacyInputs>, url = ARTICLE) => decide(page(url), { ...base, ...inputs });

describe('precedence (extension spec §7.1)', () => {
  it('0. unsupported pages are private, whatever the rules say', () => {
    const d = level({ rules: [rule('site', 'example.com', 'full')], defaultMode: 'full' }, 'chrome://settings');
    expect(d).toMatchObject({ level: 'private', reason: 'unsupported' });
  });

  it('1. pause beats everything', () => {
    const d = level({ paused: true, rules: [rule('page', ARTICLE, 'full'), rule('site', 'example.com', 'full')], defaultMode: 'full' });
    expect(d).toMatchObject({ level: 'private', reason: 'paused', ruleRef: { scope: 'default', rule_version: 4 } });
  });

  it('2. a private page rule beats site rules', () => {
    const d = level({ rules: [rule('site', 'example.com', 'full'), rule('page', ARTICLE, 'private')] });
    expect(d).toMatchObject({ level: 'private', reason: 'private_page_rule', ruleRef: { scope: 'page' } });
  });

  it('3. a private site rule beats metadata and full page rules', () => {
    const d = level({ rules: [rule('page', ARTICLE, 'full'), rule('page', ARTICLE, 'metadata_only'), rule('site', 'example.com', 'private')] });
    expect(d).toMatchObject({ level: 'private', reason: 'private_site_rule', ruleRef: { scope: 'site' } });
  });

  it('3. the starter list is private unless the site is exempted', () => {
    expect(level({ rules: [rule('site', 'bank.test', 'full')] }, 'http://bank.test/')).toMatchObject({
      level: 'private',
      reason: 'starter_list',
      category: 'banking_payments',
    });
    expect(level({ starterExemptions: ['bank.test'] }, 'http://bank.test/')).toMatchObject({ level: 'metadata_only', reason: 'default' });
    expect(level({ starterCategories: [] }, 'http://bank.test/')).toMatchObject({ reason: 'default' });
  });

  it('4. a metadata-only rule (page or site) beats full rules', () => {
    expect(level({ rules: [rule('page', ARTICLE, 'full'), rule('site', 'example.com', 'metadata_only')], defaultMode: 'full' })).toMatchObject({
      level: 'metadata_only',
      reason: 'metadata_rule',
      ruleRef: { scope: 'site' },
    });
    expect(level({ rules: [rule('site', 'example.com', 'full'), rule('page', ARTICLE, 'metadata_only')] })).toMatchObject({
      level: 'metadata_only',
      ruleRef: { scope: 'page' },
    });
  });

  it('5. a full rule beats the default', () => {
    expect(level({ rules: [rule('site', 'example.com', 'full')] })).toMatchObject({ level: 'full', reason: 'full_rule' });
    expect(level({ rules: [rule('page', ARTICLE, 'full')] })).toMatchObject({ level: 'full', ruleRef: { scope: 'page' } });
  });

  it('6. otherwise the default mode applies', () => {
    expect(level({})).toMatchObject({ level: 'metadata_only', reason: 'default', ruleRef: { scope: 'default' } });
    expect(level({ defaultMode: 'full' })).toMatchObject({ level: 'full', reason: 'default' });
  });

  it('caps sensitive URLs and PDFs at metadata-only', () => {
    const rules = [rule('site', 'example.com', 'full')];
    expect(level({ rules }, 'https://docs.example.com/cb?token=abc')).toMatchObject({ level: 'metadata_only', capped: true });
    expect(level({ rules }, 'https://docs.example.com/paper.pdf')).toMatchObject({ level: 'metadata_only', capped: true });
    expect(level({ defaultMode: 'full' }, 'https://docs.example.com/cb?session=1')).toMatchObject({ level: 'metadata_only', capped: true });
  });

  it.each<[string, PrivacyLevel | 'none', PrivacyLevel | 'none', PrivacyLevel]>([
    // [description, page rule, site rule, expected], default metadata_only
    ['none/none', 'none', 'none', 'metadata_only'],
    ['page private / site full', 'private', 'full', 'private'],
    ['page private / site metadata', 'private', 'metadata_only', 'private'],
    ['page private / site private', 'private', 'private', 'private'],
    ['page metadata / site private', 'metadata_only', 'private', 'private'],
    ['page metadata / site full', 'metadata_only', 'full', 'metadata_only'],
    ['page metadata / none', 'metadata_only', 'none', 'metadata_only'],
    ['page full / site private', 'full', 'private', 'private'],
    ['page full / site metadata', 'full', 'metadata_only', 'metadata_only'],
    ['page full / site full', 'full', 'full', 'full'],
    ['page full / none', 'full', 'none', 'full'],
    ['none / site private', 'none', 'private', 'private'],
    ['none / site metadata', 'none', 'metadata_only', 'metadata_only'],
    ['none / site full', 'none', 'full', 'full'],
  ])('%s -> %s', (_name, pageLevel, siteLevel, expected) => {
    const rules = [
      ...(pageLevel === 'none' ? [] : [rule('page', ARTICLE, pageLevel)]),
      ...(siteLevel === 'none' ? [] : [rule('site', 'example.com', siteLevel)]),
    ];
    expect(level({ rules }).level).toBe(expected);
  });
});

describe('site matching', () => {
  it('matches the host and its subdomains only', () => {
    expect(siteMatches('docs.example.com', 'example.com')).toBe(true);
    expect(siteMatches('example.com', 'example.com')).toBe(true);
    expect(siteMatches('notexample.com', 'example.com')).toBe(false);
    expect(siteMatches('example.com.evil.org', 'example.com')).toBe(false);
    expect(siteMatches('a.b.example.co.uk', 'example.co.uk')).toBe(true);
    expect(siteMatches('other.github.io', 'user.github.io')).toBe(false);
  });

  it('the most specific site rule decides at the same step', () => {
    const d = level({ rules: [rule('site', 'example.com', 'metadata_only'), rule('site', 'docs.example.com', 'metadata_only')] });
    expect(d.ruleId).toBeDefined();
    const specific = level({ rules: [rule('site', 'docs.example.com', 'full'), rule('site', 'example.com', 'full')] });
    expect(specific.level).toBe('full');
  });
});

describe('safety properties', () => {
  const levelArb = fc.constantFrom<PrivacyLevel>('private', 'metadata_only', 'full');
  const ruleArb = fc.record({
    scope: fc.constantFrom<'site' | 'page'>('site', 'page'),
    pattern: fc.constantFrom('example.com', 'docs.example.com', ARTICLE, 'https://docs.example.com/other', 'other.org'),
    level: levelArb,
  });
  const inputsArb = fc.record({
    rules: fc.array(ruleArb, { maxLength: 6 }).map((rs) => rs.map((r) => rule(r.scope, r.pattern, r.level))),
    defaultMode: fc.constantFrom<'metadata_only' | 'full'>('metadata_only', 'full'),
  });
  const urlArb = fc.constantFrom(ARTICLE, 'https://docs.example.com/other', 'https://example.com/', 'https://other.org/x', 'https://docs.example.com/cb?token=1');

  it('adding a private or metadata-only rule never loosens a decision', () => {
    fc.assert(
      fc.property(inputsArb, ruleArb.filter((r) => r.level !== 'full'), urlArb, (inputs, extra, url) => {
        const before = decide(normalizeUrl(url), { ...base, ...inputs });
        const after = decide(normalizeUrl(url), { ...base, ...inputs, rules: [...inputs.rules, rule(extra.scope, extra.pattern, extra.level)] });
        return atLeastAsRestrictive(after.level, before.level);
      }),
      { numRuns: 1000 },
    );
  });

  it('a full rule can only change a decision that came from the default', () => {
    fc.assert(
      fc.property(inputsArb, ruleArb.map((r) => ({ ...r, level: 'full' as const })), urlArb, (inputs, extra, url) => {
        const before = decide(normalizeUrl(url), { ...base, ...inputs });
        const after = decide(normalizeUrl(url), { ...base, ...inputs, rules: [...inputs.rules, rule(extra.scope, extra.pattern, 'full')] });
        return after.level === before.level || before.reason === 'default';
      }),
      { numRuns: 1000 },
    );
  });

  it('pause and unsupported pages are always private', () => {
    fc.assert(
      fc.property(inputsArb, urlArb, (inputs, url) => decide(normalizeUrl(url), { ...base, ...inputs, paused: true }).level === 'private'),
    );
    fc.assert(
      fc.property(inputsArb, fc.constantFrom('chrome://x', 'file:///a', 'about:blank'), (inputs, url) =>
        decide(normalizeUrl(url), { ...base, ...inputs }).level === 'private',
      ),
    );
  });

  it('a capped page is never full', () => {
    fc.assert(
      fc.property(inputsArb, (inputs) => decide(normalizeUrl('https://docs.example.com/cb?token=1'), { ...base, ...inputs }).level !== 'full'),
    );
  });
});

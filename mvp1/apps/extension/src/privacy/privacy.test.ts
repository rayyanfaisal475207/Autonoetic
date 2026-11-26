import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ConsentService } from '../consent/service';
import { FakeClock } from '../core/clock';
import type { Candidate } from '../observe/observer';
import { closeDb } from '../storage';
import { PrivacyGate, type GatedCandidate } from './gate';
import { getRules, removeRule, setDefaultMode, setRule, setStarterExemption } from './rules-store';

let clock: FakeClock;
let consent: ConsentService;
let passed: GatedCandidate[];
let gate: PrivacyGate;

async function enabled(mode: 'metadata_only' | 'full' = 'metadata_only') {
  await consent.signedIn();
  await consent.apply({ type: 'begin_review' });
  await consent.enable({ mode, starterCategories: ['banking_payments', 'webmail', 'sign_in', 'local_network'] });
}

const nav = (url: string): Candidate => ({ kind: 'navigation', at: clock.now(), tabId: 1, windowId: 1, url, title: 'T' });

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  consent = new ConsentService({ clock, hasFullAccess: async () => true });
  passed = [];
  gate = new PrivacyGate(consent, (g) => {
    passed.push(g);
  });
});

describe('PrivacyGate', () => {
  it('stops private pages, passing on only a URL-less "tab left its page" marker', async () => {
    await enabled();
    await gate.sink(nav('http://bank.test/accounts'));
    await gate.sink(nav('http://site.test:8791/login.html'));
    await gate.sink(nav('chrome://settings'));
    expect(passed).toHaveLength(3);
    for (const g of passed) {
      expect(g).toEqual({ candidate: { kind: 'navigation', at: clock.now(), tabId: 1, windowId: 1 }, blocked: true });
    }
    expect(JSON.stringify(passed)).not.toMatch(/bank|login|chrome:/);
    passed.length = 0;
    await gate.sink({ kind: 'title', at: clock.now(), tabId: 1, windowId: 1, url: 'http://bank.test/', title: 'Secret' });
    expect(passed).toEqual([]); // title changes on private pages pass nothing at all
    await gate.sink(nav('http://site.test:8791/article.html'));
    expect(passed).toHaveLength(1);
    expect(passed[0]?.decision).toMatchObject({ level: 'metadata_only', reason: 'default' });
    expect(passed[0]?.page?.normalizedUrl).toBe('http://site.test:8791/article.html');
  });

  it('passes URL-less candidates (activation, focus, idle) for engagement', async () => {
    await enabled();
    await gate.sink({ kind: 'activated', at: clock.now(), tabId: 1, windowId: 1 });
    expect(passed).toEqual([{ candidate: { kind: 'activated', at: clock.now(), tabId: 1, windowId: 1 } }]);
  });

  it('applies rule changes and pause to the very next event', async () => {
    await enabled();
    const url = 'http://site.test:8791/article.html';
    expect((await gate.decideUrl(url)).decision.level).toBe('metadata_only');
    await setRule({ scope: 'site', pattern: 'site.test', level: 'private' }, clock);
    expect((await gate.decideUrl(url)).decision).toMatchObject({ level: 'private', reason: 'private_site_rule' });
    await gate.sink(nav(url));
    expect(passed).toEqual([{ candidate: { kind: 'navigation', at: clock.now(), tabId: 1, windowId: 1 }, blocked: true }]);
    passed.length = 0;
    const { rules } = await getRules();
    await removeRule(rules[0]!.id);
    expect((await gate.decideUrl(url)).decision.level).toBe('metadata_only');
    await consent.apply({ type: 'pause' });
    expect((await gate.decideUrl(url)).decision).toMatchObject({ level: 'private', reason: 'paused' });
  });

  it('uses the onboarding mode as default until the user changes it', async () => {
    await enabled('full');
    const url = 'https://arxiv.org/abs/2501.00001';
    expect((await gate.decideUrl(url)).decision).toMatchObject({ level: 'full', reason: 'default' });
    await setDefaultMode('metadata_only');
    expect((await gate.decideUrl(url)).decision.level).toBe('metadata_only');
  });

  it('honours starter exemptions and the categories chosen at onboarding', async () => {
    await enabled();
    expect((await gate.decideUrl('http://bank.test/')).decision.reason).toBe('starter_list');
    await setStarterExemption('bank.test', true);
    expect((await gate.decideUrl('http://bank.test/')).decision.reason).toBe('default');
    // "health" was not chosen at onboarding.
    expect((await gate.decideUrl('https://www.webmd.com/a')).decision.reason).toBe('default');
  });

  it('counts decisions by level and reason only', async () => {
    await enabled();
    await gate.sink(nav('http://bank.test/secret-account-9876'));
    await gate.sink(nav('http://site.test:8791/article.html'));
    const stats = gate.stats();
    expect(stats).toEqual({ 'private:starter_list': 1, 'metadata_only:default': 1 });
    expect(JSON.stringify(stats)).not.toMatch(/secret|bank\.test|article/);
  });
});

describe('rules store', () => {
  it('versions every change and keeps one rule per scope and pattern', async () => {
    let rules = await setRule({ scope: 'site', pattern: 'Example.COM', level: 'private' }, clock, () => 'r1');
    expect(rules).toMatchObject({ ruleVersion: 1, rules: [{ id: 'r1', pattern: 'example.com', level: 'private', origin: 'user', author: 'extension' }] });
    rules = await setRule({ scope: 'site', pattern: 'example.com', level: 'full' }, clock, () => 'r2');
    expect(rules.ruleVersion).toBe(2);
    expect(rules.rules).toEqual([expect.objectContaining({ id: 'r2', level: 'full' })]);
    rules = await setRule({ scope: 'page', pattern: 'https://example.com/A', level: 'private' }, clock, () => 'r3');
    expect(rules.rules.map((r) => r.pattern)).toEqual(['example.com', 'https://example.com/A']);
    rules = await removeRule('r2');
    expect(rules).toMatchObject({ ruleVersion: 4, rules: [{ id: 'r3' }] });
  });

  it('toggles starter exemptions without duplicates', async () => {
    await setStarterExemption('Bank.test', true);
    await setStarterExemption('bank.test', true);
    expect((await getRules()).starterExemptions).toEqual(['bank.test']);
    await setStarterExemption('bank.test', false);
    expect((await getRules()).starterExemptions).toEqual([]);
  });
});

import { IDBFactory } from 'fake-indexeddb';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import type { ApiRequest, ApiResponse } from '../api/http';
import type { SignOutReason } from '../auth';
import { ConsentService } from '../consent/service';
import { FakeClock } from '../core/clock';
import type { PrivacyLevel, PrivacyRule } from '../core/privacy/engine';
import { PrivacyGate } from '../privacy/gate';
import { getRules, resolvePending, setRule } from '../privacy/rules-store';
import { closeDb, getDb, local } from '../storage';
import { planMerge, shareableRules, type RemoteRule } from './remote-rules';
import { SyncService } from './service';

const at = new Date('2026-12-01T10:00:00Z').getTime();
let n = 0;
const uuid = () => `00000000-0000-4000-8000-${String((n += 1)).padStart(12, '0')}`;
const localRule = (scope: 'site' | 'page', pattern: string, level: PrivacyLevel, author: 'extension' | 'web_app' = 'extension'): PrivacyRule => ({
  id: uuid(),
  scope,
  pattern,
  level,
  origin: 'user',
  author,
  updatedAt: at,
});
const remote = (scope: 'site' | 'page', pattern: string, level: PrivacyLevel): RemoteRule => ({
  rule_id: uuid(),
  scope,
  pattern_normalized: pattern,
  level,
  origin: 'user',
  author: 'web_app',
  updated_at: '2026-12-01T09:00:00Z',
});

describe('planMerge (INV-6)', () => {
  const now = (levels: Record<string, PrivacyLevel>) => async (url: string) => levels[url] ?? 'metadata_only';

  it('applies remote rules that tighten privacy', async () => {
    const plan = await planMerge([], [remote('site', 'news.example', 'private')], now({}), now({}), at);
    expect(plan.apply.map((r) => [r.pattern, r.level, r.author])).toEqual([['news.example', 'private', 'web_app']]);
    expect(plan.pending).toEqual([]);
  });

  it('holds remote rules that would loosen privacy', async () => {
    const plan = await planMerge([], [remote('site', 'news.example', 'full')], now({}), now({}), at);
    expect(plan.apply).toEqual([]);
    expect(plan.pending).toEqual([expect.objectContaining({ type: 'add', currentLevel: 'metadata_only' })]);
  });

  it('never lets a remote rule replace a stricter local one automatically', async () => {
    const mine = localRule('site', 'news.example', 'private');
    const plan = await planMerge([mine], [remote('site', 'news.example', 'metadata_only')], now({ 'https://news.example/': 'private' }), now({}), at);
    expect(plan.apply).toEqual([]);
    expect(plan.pending).toHaveLength(1);
  });

  it('tightens an existing local full rule', async () => {
    const mine = localRule('site', 'news.example', 'full');
    const plan = await planMerge([mine], [remote('site', 'news.example', 'metadata_only')], now({ 'https://news.example/': 'full' }), now({}), at);
    expect(plan.apply).toHaveLength(1);
  });

  it('holds the removal of a strict web-app rule, but drops a removed permissive one', async () => {
    const strict = localRule('site', 'a.example', 'private', 'web_app');
    const loose = localRule('site', 'b.example', 'full', 'web_app');
    const levelsNow = now({ 'https://a.example/': 'private', 'https://b.example/': 'full' });
    const levelsWithout = async () => 'metadata_only' as const;
    const plan = await planMerge([strict, loose], [], levelsNow, levelsWithout, at);
    expect(plan.remove).toEqual([loose.id]);
    expect(plan.pending).toEqual([expect.objectContaining({ type: 'remove', rule: strict })]);
  });

  it('ignores rules that did not change, and the extension’s own rules', async () => {
    const mine = localRule('site', 'c.example', 'private');
    const plan = await planMerge([mine], [{ ...remote('site', 'c.example', 'private') }], now({}), now({}), at);
    expect(plan).toEqual({ apply: [], remove: [], pending: [] });
  });
});

describe('shareableRules', () => {
  it('never shares private page rules (their pattern is a private address)', () => {
    const rules = [localRule('page', 'https://x.example/secret', 'private'), localRule('page', 'https://x.example/a', 'metadata_only'), localRule('site', 'bank.example', 'private')];
    expect(shareableRules(rules).map((r) => r.pattern)).toEqual(['https://x.example/a', 'bank.example']);
  });
});

describe('SyncService', () => {
  let clock: FakeClock;
  let consent: ConsentService;
  let calls: { method: string; path: string; body: unknown }[];
  let commands: unknown[];
  let signOut: ReturnType<typeof vi.fn<(reason?: SignOutReason) => Promise<void>>>;
  let sync: SyncService;

  beforeEach(async () => {
    fakeBrowser.reset();
    await closeDb();
    globalThis.indexedDB = new IDBFactory();
    clock = new FakeClock(at);
    consent = new ConsentService({ clock, hasFullAccess: async () => false });
    await consent.signedIn();
    await consent.apply({ type: 'begin_review' });
    await consent.enable({ mode: 'metadata_only', starterCategories: [] });
    calls = [];
    commands = [];
    signOut = vi.fn<(reason?: SignOutReason) => Promise<void>>(async () => undefined);
    const authorized = async <T,>(request: Omit<ApiRequest<T>, 'accessToken'>): Promise<ApiResponse<T>> => {
      calls.push({ method: request.method, path: request.path, body: request.body });
      const data = request.path === '/ext/v1/commands' ? { commands } : request.path === '/ext/v1/config' ? { config_version: 'cfg_2', weights_version: 'extw_2' } : undefined;
      return { status: 200, data: data as T, headers: new Headers() };
    };
    sync = new SyncService({
      auth: { authorized, status: async () => ({ signedIn: true }), signOut },
      consent,
      gate: new PrivacyGate(consent),
      clock,
    });
  });

  const command = (type: string, extra: Record<string, unknown> = {}) => ({
    command_id: uuid(),
    type,
    issued_at: '2026-12-01T10:00:00Z',
    rules: null,
    choice: null,
    ...extra,
  });

  it('pushes rules with their version, without private page rules', async () => {
    await setRule({ scope: 'page', pattern: 'https://x.example/secret', level: 'private' }, clock, uuid);
    await setRule({ scope: 'site', pattern: 'news.example', level: 'metadata_only' }, clock, uuid);
    await sync.pushRules();
    const put = calls.find((c) => c.method === 'PUT');
    expect(put?.path).toBe('/ext/v1/privacy-rules');
    const body = put?.body as { rule_version: number; rules: { pattern_normalized: string }[] };
    expect(body.rule_version).toBe(2);
    expect(body.rules.map((r) => r.pattern_normalized)).toEqual(['news.example']);
    expect(JSON.stringify(body)).not.toContain('secret');
  });

  it('stores the central config, and reports a new config version once', async () => {
    const changed: string[] = [];
    const watching = new SyncService({
      ...(sync as unknown as { deps: ConstructorParameters<typeof SyncService>[0] }).deps,
      onConfigChanged: async (config) => void changed.push(config.config_version),
    });
    await watching.fetchConfig();
    expect((await local.get('config'))?.configVersion).toBe('cfg_2');
    await watching.fetchConfig(); // same version: no change reported
    expect(changed).toEqual(['cfg_2']);
  });

  it('applies a command once and acknowledges every delivery', async () => {
    const pause = command('pause_collection');
    commands = [pause];
    expect(await sync.pollCommands()).toEqual(['pause_collection']);
    expect((await consent.get()).state).toBe('paused');
    await consent.apply({ type: 'resume' });
    expect(await sync.pollCommands()).toEqual([]); // repeated delivery: not applied again
    expect((await consent.get()).state).toBe('enabled');
    const acks = calls.filter((c) => c.path.endsWith('/ack'));
    expect(acks).toHaveLength(2);
    expect(acks[0]?.body).toEqual({ command_id: pause.command_id, status: 'applied' });
  });

  it('purges the queue on purge_queue', async () => {
    const db = await getDb();
    await db.put('queue', { event_id: 'e1', kind: 'metadata', payload: {}, privacy_level: 'metadata_only', url_id: null, page_url: null, created_at: at, expires_at: at + 1, attempts: 0, next_attempt_at: at, batch_id: null, state: 'pending', last_error: null });
    commands = [command('purge_queue')];
    await sync.pollCommands();
    expect(await db.count('queue')).toBe(0);
  });

  it('merges update_rules: tightening applied, loosening held for the user', async () => {
    commands = [
      command('update_rules', {
        rules: {
          rule_version: 9,
          rules: [remote('site', 'tight.example', 'private'), remote('site', 'loose.example', 'full')],
        },
      }),
    ];
    await sync.pollCommands();
    const rules = await getRules();
    expect(rules.rules.map((r) => [r.pattern, r.level])).toEqual([['tight.example', 'private']]);
    expect(rules.pending?.map((p) => [p.type, p.rule.pattern])).toEqual([['add', 'loose.example']]);
    await resolvePending(rules.pending![0]!.id, true, clock);
    expect((await getRules()).rules.map((r) => r.pattern).sort()).toEqual(['loose.example', 'tight.example']);
  });

  it('revoke and disconnect stop collection and sign out', async () => {
    commands = [command('revoke')];
    await sync.pollCommands();
    expect(signOut).toHaveBeenCalledWith('device_revoked');
    commands = [command('disconnect', { choice: 'stop_and_exclude' })];
    await sync.pollCommands();
    expect((await consent.get()).state).toBe('stopped');
    expect(signOut).toHaveBeenLastCalledWith('disconnect');
    expect(calls.filter((c) => c.path.endsWith('/ack'))).toEqual([]); // credentials are gone
  });

  it('acknowledges a command it could not apply as rejected, and does not retry it', async () => {
    vi.spyOn(consent, 'apply').mockRejectedValueOnce(new Error('storage unavailable'));
    const pause = command('pause_collection');
    commands = [pause];
    expect(await sync.pollCommands()).toEqual([]);
    expect(calls.find((c) => c.path.endsWith('/ack'))?.body).toEqual({
      command_id: pause.command_id,
      status: 'rejected',
      detail: 'storage unavailable',
    });
  });
});

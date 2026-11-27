import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { AlarmRegistry } from '../alarms';
import { FakeClock } from '../core/clock';
import { closeDb, local, session } from '../storage';
import { MESSAGE_KIND } from '../messaging/protocol';
import { fakeAuthBackend } from '../auth/testing';
import { buildHandlers, createServices, startBackground, type BackgroundDeps } from './main';

const ID = 'jbmbojfpioapmohcmcncpefdggpmknnf';

function deps(): BackgroundDeps {
  const clock = new FakeClock('2026-12-01T10:00:00Z');
  const backend = fakeAuthBackend(clock);
  return {
    extensionId: ID,
    extensionOrigin: `chrome-extension://${ID}/`,
    version: '0.1.0',
    apiOrigin: 'http://127.0.0.1:8790',
    webAppOrigin: 'http://localhost:3000',
    fetch: async (input, init) =>
      input.includes('/ext/v1/compat')
        ? Response.json({ supported: true, min_contract: '1.0.0', max_contract: '1.0.0', deprecation: null, config_version: 'cfg_1' })
        : backend.fetch(input, init),
    identity: {
      redirectUrl: (path) => `https://${ID}.chromiumapp.org/${path}`,
      launchWebAuthFlow: (url) => backend.authorize(url),
    },
    hasFullAccess: async () => false,
    openPage: vi.fn(async () => undefined),
    attentionSnapshot: async () => ({ focusedWindowId: 1, activeTabId: 1, idle: 'active' }),
    hasOriginAccess: async () => false,
    injectExtractor: vi.fn(async () => ({ ok: false })),
    testHooks: false,
    observerEvents: {
      onTabUpdated: () => () => undefined,
      onTabActivated: () => () => undefined,
      onTabRemoved: () => () => undefined,
      onFocusChanged: () => () => undefined,
      onIdleStateChanged: () => () => undefined,
      setIdleDetectionInterval: () => undefined,
    },
    tabUrl: async () => 'http://bank.test/',
    alarms: new AlarmRegistry(),
    clock,
    log: vi.fn(),
  };
}

describe('background', () => {
  beforeEach(async () => {
    fakeBrowser.reset();
    await closeDb();
    vi.spyOn(fakeBrowser.storage.session, 'setAccessLevel').mockResolvedValue(undefined);
  });

  it('prepares storage on start: an install ID is created once and kept', async () => {
    const startup = deps();
    const first = startBackground(startup);
    await first.ready;
    expect(startup.log).not.toHaveBeenCalled();
    expect(fakeBrowser.storage.session.setAccessLevel).toHaveBeenCalledWith({ accessLevel: 'TRUSTED_CONTEXTS' });
    const install = await local.get('install');
    expect(install?.installId).toMatch(/^[0-9a-f-]{36}$/);
    first.stop();
    await closeDb();
    const second = startBackground(deps());
    await second.ready;
    expect(await local.get('install')).toEqual(install);
    second.stop();
  });

  it('keeps starting when setting the session access level fails', async () => {
    vi.mocked(fakeBrowser.storage.session.setAccessLevel).mockRejectedValue(new Error('unsupported'));
    const startup = deps();
    const run = startBackground(startup);
    await run.ready;
    expect(startup.log).toHaveBeenCalledWith('restricting session storage failed', expect.any(Error));
    expect(await local.get('install')).toBeDefined();
    run.stop();
  });

  it('reports collection off and no account until sign-in', async () => {
    const d = deps();
    const handlers = buildHandlers(d, createServices(d));
    expect(await handlers['status/get']?.({}, {})).toEqual({
      collection: 'off',
      extensionVersion: '0.1.0',
      account: { signedIn: false },
      updateRequired: false,
    });
  });

  it('never returns a token to a UI page', async () => {
    const d = deps();
    const handlers = buildHandlers(d, createServices(d));
    const signedIn = await handlers['auth/signIn']?.({}, {});
    const status = await handlers['status/get']?.({}, {});
    const connection = await handlers['auth/connectionTest']?.({}, {});
    expect(connection).toEqual({ connected: true });
    const auth = await local.get('auth');
    const access = (await session.get('accessToken'))?.token;
    const shown = JSON.stringify([signedIn, status, connection]);
    expect(auth?.refreshToken && shown.includes(auth.refreshToken)).toBe(false);
    expect(access && shown.includes(access)).toBe(false);
    expect(status).toMatchObject({ account: { signedIn: true, accountEmail: 'test.user@example.org' } });
  });

  it('contacts nothing before sign-in, and checks compatibility right after it', async () => {
    const d = deps();
    const calls: string[] = [];
    const fetch = d.fetch;
    d.fetch = async (input, init) => {
      calls.push(input);
      return fetch(input, init);
    };
    const run = startBackground(d);
    await run.ready;
    await d.alarms.dispatch({ name: 'compat', scheduledTime: 0, persistAcrossSessions: false });
    expect(calls).toEqual([]);

    const handlers = buildHandlers(d, run.services, async () => {
      await d.alarms.dispatch({ name: 'compat', scheduledTime: 0, persistAcrossSessions: false });
    });
    await handlers['auth/signIn']?.({}, {});
    expect(calls.some((url) => url.includes('/ext/v1/compat?contract=1.0.0'))).toBe(true);
    expect((await local.get('compat'))?.supported).toBe(true);
    run.stop();
  });

  it('shows "update required" when the backend no longer supports this contract', async () => {
    const d = deps();
    await local.set('compat', { supported: false, minContract: '2.0.0', maxContract: '2.1.0', checkedAt: 0 });
    const status = await buildHandlers(d, createServices(d))['status/get']?.({}, {});
    expect(status).toMatchObject({ updateRequired: true });
  });

  it('purges the queue when the device is revoked', async () => {
    const d = deps();
    await createServices(d).auth.signOut('device_revoked');
    expect(d.log).toHaveBeenCalledWith(expect.stringContaining('purged 0 queued item(s)'));
  });

  it('attaches its listeners synchronously and detaches them on stop', () => {
    const addMessage = vi.spyOn(fakeBrowser.runtime.onMessage, 'addListener');
    const addAlarm = vi.spyOn(fakeBrowser.alarms.onAlarm, 'addListener');
    const { stop } = startBackground(deps());
    expect(addMessage).toHaveBeenCalledTimes(1);
    expect(addAlarm).toHaveBeenCalledTimes(1);
    expect(fakeBrowser.runtime.onMessage.hasListeners()).toBe(true);
    stop();
    expect(fakeBrowser.runtime.onMessage.hasListeners()).toBe(false);
  });

  it('registers the test hooks only when asked (local builds)', async () => {
    const ask = async (testHooks: boolean) => {
      const run = startBackground({ ...deps(), testHooks });
      const sendResponse = vi.fn();
      await fakeBrowser.runtime.onMessage.trigger(
        { kind: MESSAGE_KIND, type: 'test/heartbeat', payload: {} },
        { id: ID, url: `chrome-extension://${ID}/popup.html` },
        sendResponse,
      );
      await vi.waitFor(() => expect(sendResponse).toHaveBeenCalled());
      run.stop();
      return sendResponse.mock.calls[0]?.[0] as { ok: boolean; error?: { code: string } };
    };
    expect(await ask(false)).toMatchObject({ ok: false, error: { code: 'unknown_request' } });
    expect(await ask(true)).toEqual({ ok: true, result: {} });
  });

  it('refuses requests that do not come from an extension page', async () => {
    startBackground(deps());
    const sendResponse = vi.fn();
    await fakeBrowser.runtime.onMessage.trigger(
      { kind: MESSAGE_KIND, type: 'status/get', payload: {} },
      { id: ID, url: 'https://evil.example/' },
      sendResponse,
    );
    await vi.waitFor(() =>
      expect(sendResponse).toHaveBeenCalledWith({
        ok: false,
        error: { code: 'forbidden_sender', message: expect.any(String) },
      }),
    );
  });
});

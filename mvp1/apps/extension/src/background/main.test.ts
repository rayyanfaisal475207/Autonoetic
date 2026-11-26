import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { AlarmRegistry } from '../alarms';
import { FakeClock } from '../core/clock';
import { closeDb, local } from '../storage';
import { MESSAGE_KIND } from '../messaging/protocol';
import { buildHandlers, startBackground, type BackgroundDeps } from './main';

const ID = 'jbmbojfpioapmohcmcncpefdggpmknnf';

function deps(): BackgroundDeps {
  return {
    extensionId: ID,
    extensionOrigin: `chrome-extension://${ID}/`,
    version: '0.1.0',
    alarms: new AlarmRegistry(),
    clock: new FakeClock('2026-12-01T10:00:00Z'),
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

  it('reports collection off until consent exists', async () => {
    const handlers = buildHandlers(deps());
    expect(await handlers['status/get']?.({}, {})).toEqual({ collection: 'off', extensionVersion: '0.1.0' });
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

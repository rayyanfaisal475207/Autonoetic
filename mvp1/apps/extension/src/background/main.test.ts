import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { AlarmRegistry } from '../alarms';
import { MESSAGE_KIND } from '../messaging/protocol';
import { buildHandlers, startBackground, type BackgroundDeps } from './main';

const ID = 'jbmbojfpioapmohcmcncpefdggpmknnf';

function deps(): BackgroundDeps {
  return {
    extensionId: ID,
    extensionOrigin: `chrome-extension://${ID}/`,
    version: '0.1.0',
    alarms: new AlarmRegistry(),
    log: vi.fn(),
  };
}

describe('background', () => {
  beforeEach(() => fakeBrowser.reset());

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

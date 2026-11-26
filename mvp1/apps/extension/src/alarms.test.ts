import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { AlarmRegistry } from './alarms';

describe('AlarmRegistry', () => {
  beforeEach(() => {
    fakeBrowser.reset();
  });

  it('creates missing alarms once and keeps existing countdowns', async () => {
    const registry = new AlarmRegistry();
    registry.register('flush', { periodInMinutes: 1 }, () => undefined);
    registry.register('retention', { periodInMinutes: 24 * 60, delayInMinutes: 5 }, () => undefined);
    await registry.ensureScheduled();
    const flush = await fakeBrowser.alarms.get('flush');
    expect(flush?.periodInMinutes).toBe(1);
    expect((await fakeBrowser.alarms.get('retention'))?.periodInMinutes).toBe(24 * 60);

    const create = vi.spyOn(fakeBrowser.alarms, 'create');
    await registry.ensureScheduled();
    expect(create).not.toHaveBeenCalled();
  });

  it('re-creates an alarm whose period changed', async () => {
    await fakeBrowser.alarms.create('commands', { periodInMinutes: 5 });
    const registry = new AlarmRegistry();
    registry.register('commands', { periodInMinutes: 1 }, () => undefined);
    await registry.ensureScheduled();
    expect((await fakeBrowser.alarms.get('commands'))?.periodInMinutes).toBe(1);
  });

  it('dispatches firings to their handler and contains handler errors', async () => {
    const onError = vi.fn();
    const registry = new AlarmRegistry(undefined, onError);
    const flush = vi.fn();
    registry.register('flush', { periodInMinutes: 1 }, flush);
    registry.register('heartbeat', { periodInMinutes: 1 }, () => {
      throw new Error('boom');
    });
    const stop = registry.listen();
    await fakeBrowser.alarms.onAlarm.trigger({ name: 'flush', scheduledTime: 0, periodInMinutes: 1, persistAcrossSessions: false });
    await fakeBrowser.alarms.onAlarm.trigger({ name: 'heartbeat', scheduledTime: 0, periodInMinutes: 1, persistAcrossSessions: false });
    await fakeBrowser.alarms.onAlarm.trigger({ name: 'unknown', scheduledTime: 0, persistAcrossSessions: false });
    await vi.waitFor(() => expect(onError).toHaveBeenCalledWith('heartbeat', expect.any(Error)));
    expect(flush).toHaveBeenCalledTimes(1);
    stop();
  });

  it('enforces Chrome limits and unique names', () => {
    const registry = new AlarmRegistry();
    expect(() => registry.register('flush', { periodInMinutes: 0.1 }, () => undefined)).toThrow(/minimum/);
    registry.register('flush', { periodInMinutes: 1 }, () => undefined);
    expect(() => registry.register('flush', { periodInMinutes: 1 }, () => undefined)).toThrow(/already/);
  });
});

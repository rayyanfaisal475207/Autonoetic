/**
 * Thin adapters over the extension APIs (plan module M05).
 *
 * Only this folder (and the storage layer, M06) touches `browser.*` / `chrome.*`. Each adapter
 * exposes just the calls the extension uses, so the surface is easy to audit against the
 * approved permissions, and modules can be tested with WXT's fake browser or a stub.
 *
 * Listener helpers return an unsubscribe function.
 */
import { browser, type Browser } from 'wxt/browser';
import type { ScriptPublicPath } from 'wxt/utils/inject-script';

export type Unsubscribe = () => void;

function listen<A extends unknown[]>(
  event: { addListener(cb: (...args: A) => void): void; removeListener(cb: (...args: A) => void): void },
  callback: (...args: A) => void,
): Unsubscribe {
  event.addListener(callback);
  return () => event.removeListener(callback);
}

export type Tab = Browser.tabs.Tab;
export type TabChangeInfo = Browser.tabs.OnUpdatedInfo;
export type IdleState = 'active' | 'idle' | 'locked';
export type Alarm = Browser.alarms.Alarm;
export type MessageSender = Browser.runtime.MessageSender;

export const tabs = {
  get: (tabId: number): Promise<Tab> => browser.tabs.get(tabId),
  /** Open one of the extension's own pages (needs no permission). */
  open: (url: string): Promise<Tab> => browser.tabs.create({ url }),
  activeInWindow: async (windowId: number): Promise<Tab | undefined> =>
    (await browser.tabs.query({ active: true, windowId }))[0],
  onUpdated: (cb: (tabId: number, change: TabChangeInfo, tab: Tab) => void) =>
    listen(browser.tabs.onUpdated, cb),
  onActivated: (cb: (info: { tabId: number; windowId: number }) => void) =>
    listen(browser.tabs.onActivated, cb),
  onRemoved: (cb: (tabId: number, info: { windowId: number; isWindowClosing: boolean }) => void) =>
    listen(browser.tabs.onRemoved, cb),
};

export const windows = {
  WINDOW_ID_NONE: -1,
  lastFocused: async (): Promise<{ id?: number; focused: boolean; incognito: boolean } | undefined> => {
    try {
      return await browser.windows.getLastFocused();
    } catch {
      return undefined;
    }
  },
  onFocusChanged: (cb: (windowId: number) => void) => listen(browser.windows.onFocusChanged, cb),
};

export const idle = {
  setDetectionInterval: (seconds: number): void => browser.idle.setDetectionInterval(seconds),
  queryState: (seconds: number): Promise<IdleState> => browser.idle.queryState(seconds),
  onStateChanged: (cb: (state: IdleState) => void) => listen(browser.idle.onStateChanged, cb),
};

export const alarms = {
  get: (name: string): Promise<Alarm | undefined> => browser.alarms.get(name),
  create: (name: string, info: { periodInMinutes: number; delayInMinutes: number }): Promise<void> =>
    Promise.resolve(browser.alarms.create(name, info)),
  clear: async (name: string): Promise<boolean> => Boolean(await browser.alarms.clear(name)),
  clearAll: async (): Promise<boolean> => Boolean(await browser.alarms.clearAll()),
  onAlarm: (cb: (alarm: Alarm) => void) => listen(browser.alarms.onAlarm, cb),
};

export const scripting = {
  /**
   * Run one bundled extension file in the main frame of a tab (isolated world) and return its
   * completion value. Needs host access to the tab's origin.
   */
  executeFileInMainFrame: async (tabId: number, file: ScriptPublicPath): Promise<unknown> => {
    const [first] = await browser.scripting.executeScript({ target: { tabId, frameIds: [0] }, files: [file] });
    return first?.result;
  },
};

export const identity = {
  redirectUrl: (path: string): string => browser.identity.getRedirectURL(path),
  launchWebAuthFlow: (url: string, interactive: boolean): Promise<string | undefined> =>
    browser.identity.launchWebAuthFlow({ url, interactive }),
};

export const permissions = {
  hasOrigins: (origins: string[]): Promise<boolean> => browser.permissions.contains({ origins }),
  /** Must be called from a user gesture (a click in the popup or options page). */
  requestOrigins: (origins: string[]): Promise<boolean> => browser.permissions.request({ origins }),
  removeOrigins: (origins: string[]): Promise<boolean> => browser.permissions.remove({ origins }),
};

export const runtime = {
  id: (): string => browser.runtime.id,
  url: (path: string): string => (browser.runtime.getURL as (p: string) => string)(path),
  version: (): string => browser.runtime.getManifest().version,
  openOptionsPage: (): Promise<void> => browser.runtime.openOptionsPage(),
  onInstalled: (cb: (details: Browser.runtime.InstalledDetails) => void) =>
    listen(browser.runtime.onInstalled, cb),
  onStartup: (cb: () => void) => listen(browser.runtime.onStartup, cb),
};

/** Raw message API; use `src/messaging` instead of calling these directly. */
export const messages = {
  send: (message: unknown): Promise<unknown> => browser.runtime.sendMessage(message),
  onMessage: (
    cb: (message: unknown, sender: MessageSender, sendResponse: (response: unknown) => void) => boolean | undefined,
  ) => listen(browser.runtime.onMessage, cb as never),
};

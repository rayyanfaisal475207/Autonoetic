/**
 * Typed `chrome.storage.local` and `chrome.storage.session` (plan module M06).
 *
 * - local: durable settings and records (consent, rules, refresh token, config).
 * - session: per-browser-session working state (tab timers, the 15-minute access token).
 *   Its access level is TRUSTED_CONTEXTS (Chrome's default, set explicitly at startup), so
 *   scripts injected into web pages can never read it.
 */
import { browser } from 'wxt/browser';
import type { LocalSchema, SessionSchema } from './schema';

type Area = 'local' | 'session';

class TypedArea<S> {
  constructor(private readonly area: Area) {}

  private get api() {
    return browser.storage[this.area];
  }

  async get<K extends keyof S & string>(key: K): Promise<S[K] | undefined> {
    const result = (await this.api.get(key)) as Record<string, unknown>;
    return result[key] as S[K] | undefined;
  }

  async set<K extends keyof S & string>(key: K, value: S[K]): Promise<void> {
    await this.api.set({ [key]: value });
  }

  /** Read-modify-write one key. The worker is single-threaded, so this is not raced by itself. */
  async update<K extends keyof S & string>(key: K, change: (current: S[K] | undefined) => S[K]): Promise<S[K]> {
    const next = change(await this.get(key));
    await this.set(key, next);
    return next;
  }

  async remove<K extends keyof S & string>(...keys: K[]): Promise<void> {
    await this.api.remove(keys);
  }

  async clear(): Promise<void> {
    await this.api.clear();
  }
}

export const local = new TypedArea<LocalSchema>('local');
export const session = new TypedArea<SessionSchema>('session');

/**
 * Keep session storage away from web-page contexts (plan §9.3). TRUSTED_CONTEXTS is already
 * Chrome's default, so if setting it fails nothing is weakened: report it and carry on rather
 * than abort startup. Returns whether the call succeeded.
 */
export async function restrictSessionStorage(onError: (error: unknown) => void = () => undefined): Promise<boolean> {
  const area = browser.storage.session as { setAccessLevel?: (o: { accessLevel: string }) => Promise<void> };
  try {
    await area.setAccessLevel?.({ accessLevel: 'TRUSTED_CONTEXTS' });
    return true;
  } catch (error) {
    onError(error);
    return false;
  }
}

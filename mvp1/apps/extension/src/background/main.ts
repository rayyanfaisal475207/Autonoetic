/**
 * Service-worker composition root. Everything the worker does is wired here; the WXT
 * entrypoint only calls `startBackground()`.
 *
 * Listener registration is synchronous on purpose: Chrome only delivers the event that woke a
 * stopped MV3 worker to listeners attached in the worker's first turn.
 */
import { AlarmRegistry } from '../alarms';
import type { Clock } from '../core/clock';
import type { StatusView } from '../messaging/protocol';
import { createRouter, toMessageListener, type Handlers } from '../messaging/router';
import { messages, runtime } from '../platform/browser';
import { systemClock } from '../platform/clock';
import { ensureInstall, getDb, restrictSessionStorage } from '../storage';

export interface BackgroundDeps {
  extensionId: string;
  extensionOrigin: string;
  version: string;
  alarms: AlarmRegistry;
  clock: Clock;
  log: (message: string, error?: unknown) => void;
}

export function defaultDeps(): BackgroundDeps {
  return {
    extensionId: runtime.id(),
    extensionOrigin: runtime.url(''),
    version: runtime.version(),
    alarms: new AlarmRegistry(undefined, (name, error) =>
      console.error(`[autonoetic] alarm ${name} failed`, error),
    ),
    clock: systemClock,
    log: (message, error) => console.error(`[autonoetic] ${message}`, error),
  };
}

export function buildHandlers(deps: BackgroundDeps): Handlers {
  return {
    ping: () => ({ pong: true }),
    'status/get': (): StatusView => ({ collection: 'off', extensionVersion: deps.version }),
  };
}

/** Storage preparation that must finish before any module reads or writes local data. */
export async function prepareStorage(deps: Pick<BackgroundDeps, 'clock' | 'log'>): Promise<void> {
  await restrictSessionStorage((error) => deps.log('restricting session storage failed', error));
  await ensureInstall(deps.clock);
  await getDb();
}

export function startBackground(deps: BackgroundDeps = defaultDeps()): {
  ready: Promise<void>;
  stop: () => void;
} {
  const router = createRouter(buildHandlers(deps), {
    extensionId: deps.extensionId,
    extensionOrigin: deps.extensionOrigin,
    onError: (type, error) => deps.log(`request ${type} failed`, error),
  });
  const unsubscribers = [messages.onMessage(toMessageListener(router)), deps.alarms.listen()];
  const ready = (async () => {
    try {
      await prepareStorage(deps);
      await deps.alarms.ensureScheduled();
    } catch (error) {
      deps.log('startup failed', error);
    }
  })();
  return { ready, stop: () => unsubscribers.forEach((unsubscribe) => unsubscribe()) };
}

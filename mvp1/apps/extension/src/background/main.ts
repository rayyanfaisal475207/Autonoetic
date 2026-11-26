/**
 * Service-worker composition root. Everything the worker does is wired here; the WXT
 * entrypoint only calls `startBackground()`.
 *
 * Listener registration is synchronous on purpose: Chrome only delivers the event that woke a
 * stopped MV3 worker to listeners attached in the worker's first turn.
 */
import { AlarmRegistry } from '../alarms';
import type { StatusView } from '../messaging/protocol';
import { createRouter, toMessageListener, type Handlers } from '../messaging/router';
import { messages, runtime } from '../platform/browser';

export interface BackgroundDeps {
  extensionId: string;
  extensionOrigin: string;
  version: string;
  alarms: AlarmRegistry;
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
    log: (message, error) => console.error(`[autonoetic] ${message}`, error),
  };
}

export function buildHandlers(deps: BackgroundDeps): Handlers {
  return {
    ping: () => ({ pong: true }),
    'status/get': (): StatusView => ({ collection: 'off', extensionVersion: deps.version }),
  };
}

export function startBackground(deps: BackgroundDeps = defaultDeps()): { stop: () => void } {
  const router = createRouter(buildHandlers(deps), {
    extensionId: deps.extensionId,
    extensionOrigin: deps.extensionOrigin,
    onError: (type, error) => deps.log(`request ${type} failed`, error),
  });
  const unsubscribers = [messages.onMessage(toMessageListener(router)), deps.alarms.listen()];
  void deps.alarms.ensureScheduled().catch((error: unknown) => deps.log('scheduling alarms failed', error));
  return { stop: () => unsubscribers.forEach((unsubscribe) => unsubscribe()) };
}

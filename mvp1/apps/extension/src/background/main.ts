/**
 * Service-worker composition root. Everything the worker does is wired here; the WXT
 * entrypoint only calls `startBackground()`.
 *
 * Listener registration is synchronous on purpose: Chrome only delivers the event that woke a
 * stopped MV3 worker to listeners attached in the worker's first turn.
 */
import { AlarmRegistry } from '../alarms';
import type { FetchLike } from '../api/http';
import { AuthError, AuthService, checkCompat, COMPAT_PERIOD_MINUTES, type IdentityApi, type SignOutReason } from '../auth';
import { API_ORIGIN } from '../config/env';
import type { Clock } from '../core/clock';
import type { StatusView } from '../messaging/protocol';
import { createRouter, RequestError, toMessageListener, type Handlers } from '../messaging/router';
import { ConsentService, FULL_ACCESS_ORIGINS, type ConsentView } from '../consent/service';
import { InvalidTransition } from '../core/consent/machine';
import { STARTER_CATEGORIES, type StarterCategory } from '../core/privacy/starter-list';
import type { ConsentViewMessage } from '../messaging/protocol';
import { dropAll, Observer, type ObserverEvents } from '../observe/observer';
import { identity, idle, messages, permissions, runtime, tabs, windows } from '../platform/browser';
import { systemClock } from '../platform/clock';
import { ensureInstall, getDb, local, purgeWhere, restrictSessionStorage } from '../storage';

export interface BackgroundDeps {
  extensionId: string;
  extensionOrigin: string;
  version: string;
  apiOrigin: string;
  fetch: FetchLike;
  identity: IdentityApi;
  hasFullAccess: () => Promise<boolean>;
  openPage: (path: string) => Promise<void>;
  observerEvents: ObserverEvents;
  alarms: AlarmRegistry;
  clock: Clock;
  log: (message: string, error?: unknown) => void;
}

export function defaultDeps(): BackgroundDeps {
  return {
    extensionId: runtime.id(),
    extensionOrigin: runtime.url(''),
    version: runtime.version(),
    apiOrigin: API_ORIGIN,
    fetch: (input, init) => fetch(input, init),
    identity,
    hasFullAccess: () => permissions.hasOrigins(FULL_ACCESS_ORIGINS),
    openPage: async (path) => {
      await tabs.open(runtime.url(path));
    },
    observerEvents: {
      onTabUpdated: tabs.onUpdated,
      onTabActivated: tabs.onActivated,
      onTabRemoved: tabs.onRemoved,
      onFocusChanged: windows.onFocusChanged,
      onIdleStateChanged: idle.onStateChanged,
      setIdleDetectionInterval: idle.setDetectionInterval,
    },
    alarms: new AlarmRegistry(undefined, (name, error) =>
      console.error(`[autonoetic] alarm ${name} failed`, error),
    ),
    clock: systemClock,
    log: (message, error) => console.error(`[autonoetic] ${message}`, error),
  };
}

export interface Services {
  auth: AuthService;
  consent: ConsentService;
  observer: Observer;
}

async function installId(clock: Clock): Promise<string> {
  return (await ensureInstall(clock)).installId;
}

/** What happens when credentials go away (extension spec §21, main plan retry table). */
async function onSignedOut(reason: SignOutReason, deps: BackgroundDeps, consent: ConsentService): Promise<void> {
  // Whatever the reason, being signed out means collection is off.
  await consent.apply({ type: 'signed_out' });
  if (reason === 'device_revoked' || reason === 'consent_withdrawn' || reason === 'disconnect') {
    // Nothing queued may be sent for a device that is no longer authorized.
    const purged = await purgeWhere('queue', () => true);
    deps.log(`signed out (${reason}); purged ${purged} queued item(s)`);
  }
}

export function createServices(deps: BackgroundDeps): Services {
  const api = { origin: deps.apiOrigin, fetch: deps.fetch };
  const consent = new ConsentService({ clock: deps.clock, hasFullAccess: deps.hasFullAccess });
  const auth = new AuthService({
    api,
    clock: deps.clock,
    identity: deps.identity,
    extVersion: deps.version,
    installId: () => installId(deps.clock),
    onSignedOut: (reason) => onSignedOut(reason, deps, consent),
  });
  // Until the privacy gate exists (M12) every candidate is dropped: nothing is stored or sent.
  const observer = new Observer({
    events: deps.observerEvents,
    clock: deps.clock,
    isCollecting: async () => (await consent.get()).collecting,
    sink: dropAll,
    onError: (error) => deps.log('observer failed', error),
  });
  return { auth, consent, observer };
}

function asRequestError(error: unknown): never {
  if (error instanceof AuthError || error instanceof InvalidTransition) {
    throw new RequestError('bad_request', error.message);
  }
  throw error;
}

const COLLECTION: Record<ConsentView['state'], StatusView['collection']> = {
  installed_off: 'off',
  signed_in: 'off',
  reviewing: 'off',
  enabled: 'on',
  paused: 'paused',
  stopped: 'off',
};

function toMessage(view: ConsentView): ConsentViewMessage {
  const message: ConsentViewMessage = {
    state: view.state,
    collecting: view.collecting,
    starterCategories: view.starterCategories,
  };
  if (view.consentEpoch !== undefined) message.consentEpoch = view.consentEpoch;
  if (view.consentVersion !== undefined) message.consentVersion = view.consentVersion;
  if (view.startingMode !== undefined) message.startingMode = view.startingMode;
  return message;
}

function parseEnable(payload: unknown): { mode: 'metadata_only' | 'full'; starterCategories: StarterCategory[] } {
  const body = payload as { mode?: unknown; starterCategories?: unknown };
  if (body.mode !== 'metadata_only' && body.mode !== 'full') {
    throw new RequestError('bad_request', 'mode must be metadata_only or full');
  }
  if (
    !Array.isArray(body.starterCategories) ||
    !body.starterCategories.every((c) => (STARTER_CATEGORIES as readonly unknown[]).includes(c))
  ) {
    throw new RequestError('bad_request', 'unknown starter category');
  }
  return { mode: body.mode, starterCategories: body.starterCategories as StarterCategory[] };
}

export function buildHandlers(
  deps: BackgroundDeps,
  services: Services,
  afterSignIn: () => Promise<void> = async () => undefined,
): Handlers {
  return {
    ping: () => ({ pong: true }),
    'status/get': async (): Promise<StatusView> => ({
      collection: COLLECTION[(await services.consent.get()).state],
      extensionVersion: deps.version,
      account: await services.auth.status(),
      updateRequired: (await local.get('compat'))?.supported === false,
    }),
    'auth/signIn': async () => {
      const account = await services.auth.signIn().catch(asRequestError);
      await services.consent.signedIn();
      await afterSignIn();
      return account;
    },
    'auth/signOut': async () => {
      await services.auth.signOut('user');
      return { signedIn: false as const };
    },
    'auth/connectionTest': async () => {
      try {
        await services.auth.connectionTest();
        return { connected: true };
      } catch {
        return { connected: false };
      }
    },
    'consent/get': async () => toMessage(await services.consent.get()),
    'consent/beginReview': async () => toMessage(await services.consent.apply({ type: 'begin_review' }).catch(asRequestError)),
    'consent/leaveReview': async () => toMessage(await services.consent.apply({ type: 'leave_review' }).catch(asRequestError)),
    'consent/enable': async (payload) => {
      if (!(await services.auth.status()).signedIn) throw new RequestError('bad_request', 'sign in first');
      return toMessage(await services.consent.enable(parseEnable(payload)).catch(asRequestError));
    },
    'consent/pause': async () => toMessage(await services.consent.apply({ type: 'pause' }).catch(asRequestError)),
    'consent/resume': async () => toMessage(await services.consent.apply({ type: 'resume' }).catch(asRequestError)),
    'observer/stats': () => ({ ...services.observer.stats() }),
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
  services: Services;
  stop: () => void;
} {
  const services = createServices(deps);
  const api = { origin: deps.apiOrigin, fetch: deps.fetch };
  // Nothing is contacted before sign-in: a fresh install makes no network request at all.
  const compat = async (): Promise<void> => {
    if (!(await services.auth.status()).signedIn) return;
    try {
      await checkCompat(api, deps.clock, deps.version);
    } catch (error) {
      deps.log('compat check failed', error);
    }
  };
  deps.alarms.register('compat', { periodInMinutes: COMPAT_PERIOD_MINUTES, delayInMinutes: COMPAT_PERIOD_MINUTES }, compat);

  const router = createRouter(buildHandlers(deps, services, compat), {
    extensionId: deps.extensionId,
    extensionOrigin: deps.extensionOrigin,
    onError: (type, error) => deps.log(`request ${type} failed`, error),
  });
  const unsubscribers = [
    messages.onMessage(toMessageListener(router)),
    deps.alarms.listen(),
    services.observer.start(),
    // First install: open onboarding. Collection stays off until the user enables it.
    runtime.onInstalled((details) => {
      if (details.reason === 'install') {
        void deps.openPage('onboarding.html').catch((error: unknown) => deps.log('opening onboarding failed', error));
      }
    }),
  ];
  const ready = (async () => {
    try {
      await prepareStorage(deps);
      await deps.alarms.ensureScheduled();
      void compat();
    } catch (error) {
      deps.log('startup failed', error);
    }
  })();
  return { ready, services, stop: () => unsubscribers.forEach((unsubscribe) => unsubscribe()) };
}

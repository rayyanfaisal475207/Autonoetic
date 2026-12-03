/**
 * Service-worker composition root. Everything the worker does is wired here; the WXT
 * entrypoint only calls `startBackground()`.
 *
 * Listener registration is synchronous on purpose: Chrome only delivers the event that woke a
 * stopped MV3 worker to listeners attached in the worker's first turn.
 */
import { AlarmRegistry } from '../alarms';
import type { FetchLike } from '../api/http';
import {
  AuthError,
  AuthService,
  checkCompat,
  COMPAT_PERIOD_MINUTES,
  sendingAllowed,
  type IdentityApi,
  type SignOutReason,
} from '../auth';
import { API_ORIGIN, ENVIRONMENT, WEB_APP_ORIGIN } from '../config/env';
import { ReviewClient } from '../review/remote';
import { RETENTION_ALARM, RETENTION_PERIOD_MINUTES, runRetention } from '../retention/jobs';
import { DeletionService } from '../deletion/request';
import { CHOICE_SUMMARIES, DisconnectService } from '../deletion/disconnect';
import { previewPurge } from '../deletion/local-purge';
import { normalizeDomain, validTarget, type DeletionTarget } from '../deletion/scopes';
import type { Clock } from '../core/clock';
import type { StatusView } from '../messaging/protocol';
import { createRouter, RequestError, toMessageListener, type Handlers } from '../messaging/router';
import { ConsentService, FULL_ACCESS_ORIGINS, type ConsentView } from '../consent/service';
import { InvalidTransition } from '../core/consent/machine';
import { STARTER_CATEGORIES, type StarterCategory } from '../core/privacy/starter-list';
import type { ConsentViewMessage } from '../messaging/protocol';
import { Observer, type ObserverEvents } from '../observe/observer';
import { PrivacyGate } from '../privacy/gate';
import { latestSession, SessionTracker, tabLinks } from '../measure/sessions';
import { ImportanceScorer } from '../scoring/importance';
import { ContentExtractor } from '../extract/content';
import { FeedbackService } from '../feedback/service';
import { StatusService } from '../status/service';
import { queryActivity } from '../review/activity';
import { bandsFrom } from '../core/scoring/bands';
import { urlId } from '../core/normalize';
import { validators, type ActivityPage, type Config } from '../contract';
import { EngagementTracker, HEARTBEAT_ALARM } from '../measure/engagement';
import { EventBuilder } from '../measure/events';
import { SCORING_CONTEXT_ALARM, SCORING_CONTEXT_PERIOD_MINUTES, ScoringContextService } from '../scoring/context';
import type { Snapshot } from '../core/engagement/intervals';
import { IDLE_DETECTION_SECONDS } from '../observe/observer';
import { pagePattern, sitePattern } from '../privacy/patterns';
import { getRules, removeRule, resolvePending, setDefaultMode, setRule, setStarterExemption } from '../privacy/rules-store';
import { COMMANDS_PERIOD_MINUTES, CONFIG_PERIOD_MINUTES, SyncService } from '../sync/service';
import { queueSummary, retryFailed, Transport } from '../transport';
import type { PageDecisionView, RulesView } from '../messaging/protocol';
import { identity, idle, messages, permissions, runtime, scripting, tabs, windows } from '../platform/browser';
import { systemClock } from '../platform/clock';
import { ensureInstall, getDb, local, purgeWhere, restrictSessionStorage, session, updateActivity } from '../storage';

export interface BackgroundDeps {
  extensionId: string;
  extensionOrigin: string;
  version: string;
  apiOrigin: string;
  /** For links to the web app's memory and identity pages (D04 fallback). */
  webAppOrigin: string;
  fetch: FetchLike;
  identity: IdentityApi;
  hasFullAccess: () => Promise<boolean>;
  openPage: (path: string) => Promise<void>;
  observerEvents: ObserverEvents;
  /** URL of a tab, or of the active tab of the last focused window. Undefined if none. */
  tabUrl: (tabId?: number) => Promise<string | undefined>;
  /** Focused window, its active tab and the idle state, as the browser reports them now. */
  attentionSnapshot: () => Promise<Snapshot>;
  /** Host access granted for this page's origin (the optional permission, any port). */
  hasOriginAccess: (url: string) => Promise<boolean>;
  /** Run the bundled readable-text extractor in the main frame of a tab. */
  injectExtractor: (tabId: number) => Promise<unknown>;
  alarms: AlarmRegistry;
  clock: Clock;
  log: (message: string, error?: unknown) => void;
  /** Register the `test/*` hooks. Local builds only. */
  testHooks: boolean;
}

export function defaultDeps(): BackgroundDeps {
  return {
    extensionId: runtime.id(),
    extensionOrigin: runtime.url(''),
    version: runtime.version(),
    apiOrigin: API_ORIGIN,
    webAppOrigin: WEB_APP_ORIGIN,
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
    tabUrl: async (tabId) => {
      if (tabId !== undefined) return (await tabs.get(tabId)).url;
      const focused = await windows.lastFocused();
      if (focused?.id === undefined) return undefined;
      return (await tabs.activeInWindow(focused.id))?.url;
    },
    attentionSnapshot: async () => {
      const [focused, state] = await Promise.all([windows.lastFocused(), idle.queryState(IDLE_DETECTION_SECONDS)]);
      if (!focused?.focused || focused.incognito || focused.id === undefined) return { focusedWindowId: null, activeTabId: null, idle: state };
      const tab = await tabs.activeInWindow(focused.id);
      return { focusedWindowId: focused.id, activeTabId: tab?.id ?? null, idle: state };
    },
    hasOriginAccess: async (url) => {
      // The popup grants `<origin>/*` (with the port); a broader grant covers any port.
      const { origin, protocol, hostname } = new URL(url);
      return (await permissions.hasOrigins([`${origin}/*`])) || permissions.hasOrigins([`${protocol}//${hostname}/*`]);
    },
    injectExtractor: (tabId) => scripting.executeFileInMainFrame(tabId, '/extractor.js'),
    alarms: new AlarmRegistry(undefined, (name, error) =>
      console.error(`[autonoetic] alarm ${name} failed`, error),
    ),
    clock: systemClock,
    log: (message, error) => console.error(`[autonoetic] ${message}`, error),
    testHooks: ENVIRONMENT === 'local',
  };
}

export interface Services {
  auth: AuthService;
  consent: ConsentService;
  gate: PrivacyGate;
  observer: Observer;
  sessions: SessionTracker;
  engagement: EngagementTracker;
  events: EventBuilder;
  scoringContext: ScoringContextService;
  importance: ImportanceScorer;
  extractor: ContentExtractor;
  feedback: FeedbackService;
  status: StatusService;
  reviews: ReviewClient;
  deletion: DeletionService;
  disconnect: DisconnectService;
  transport: Transport;
  sync: SyncService;
}

/** Collection enabled or paused (events authorized before a pause may still be sent). */
const SENDING_STATES = new Set(['enabled', 'paused']);

async function installId(clock: Clock): Promise<string> {
  return (await ensureInstall(clock)).installId;
}

/** What happens when credentials go away (extension spec §21, main plan retry table). */
async function onSignedOut(reason: SignOutReason, deps: BackgroundDeps, consent: ConsentService): Promise<void> {
  // Whatever the reason, being signed out means collection is off.
  await consent.apply({ type: 'signed_out' });
  // The scoring context describes the user's goals: it does not outlive the session.
  await local.remove('scoringContext');
  await local.remove('serverStatus');
  // Remembered so the popup can say why (M25); cleared at the next sign-in.
  await local.set('lastSignOut', { reason, at: deps.clock.now() });
  if (reason === 'device_revoked' || reason === 'consent_withdrawn' || reason === 'disconnect') {
    // Nothing queued may be sent for a device that is no longer authorized.
    const purged = await purgeWhere('queue', () => true);
    deps.log(`signed out (${reason}); purged ${purged} queued item(s)`);
  }
}

export function createServices(deps: BackgroundDeps): Services {
  const api = { origin: deps.apiOrigin, fetch: deps.fetch };
  // Pausing, stopping or signing out closes the open engagement interval at once.
  const consent: ConsentService = new ConsentService({
    clock: deps.clock,
    hasFullAccess: deps.hasFullAccess,
    onChange: (view) => {
      void engagement.collecting(view.collecting);
      // Enabled again after a disconnect: that disconnect is history (a new consent epoch).
      if (view.state === 'enabled') void disconnect.clear();
    },
  });
  const auth = new AuthService({
    api,
    clock: deps.clock,
    identity: deps.identity,
    extVersion: deps.version,
    installId: () => installId(deps.clock),
    onSignedOut: (reason) => onSignedOut(reason, deps, consent),
  });
  // observer -> local privacy gate -> visit sessions (activity records) -> engagement and
  // metadata events (one per session, sent when its window closes).
  const engagement: EngagementTracker = new EngagementTracker({
    clock: deps.clock,
    snapshot: deps.attentionSnapshot,
    isCollecting: async () => (await consent.get()).collecting,
    isAllowed: (url) => allowedByRules(url),
    onError: (error) => deps.log('engagement failed', error),
    ...(deps.testHooks ? { idleOverride: () => session.get('testIdle') } : {}),
  });
  // Time already spent, and events authorized before a pause, are judged by the rules only.
  const allowedByRules = async (url: string): Promise<boolean> =>
    (await gate.decideUrl(url, { ignorePause: true })).decision.level !== 'private';
  const scoringContext = new ScoringContextService({ auth, clock: deps.clock });
  const importance = new ImportanceScorer({
    clock: deps.clock,
    context: () => scoringContext.get(),
    config: async () => ((await local.get('config'))?.value as Config | undefined) ?? null,
    paused: async () => (await consent.get()).state === 'paused',
  });
  const events = new EventBuilder({
    clock: deps.clock,
    consentEpoch: async () => (await consent.get()).consentEpoch,
    isAllowed: allowedByRules,
    importance: async (record) => (await importance.score(record))?.importance ?? null,
  });
  const extractor = new ContentExtractor({
    clock: deps.clock,
    collecting: async () => (await consent.get()).state === 'enabled',
    decide: async (url) => {
      const { page, decision } = await gate.decideUrl(url);
      return { level: decision.level, supported: page.supported, capped: decision.capped };
    },
    hasOriginAccess: deps.hasOriginAccess,
    tabUrl: (tabId) => deps.tabUrl(tabId),
    inject: deps.injectExtractor,
    config: async () => {
      const config = (await local.get('config'))?.value as Config | undefined;
      if (!config) return null;
      return {
        ...(config.bands ? { bands: config.bands } : {}),
        ...(config.limits?.max_readable_text_bytes ? { maxTextBytes: config.limits.max_readable_text_bytes } : {}),
      };
    },
    installId: () => installId(deps.clock),
    recommit: (record) => events.commit(record),
    log: deps.log,
  });
  const sessions = new SessionTracker({
    clock: deps.clock,
    next: async (update) => {
      await engagement.sessionSink(update);
      await events.sessionSink(update);
      // Not awaited: injection waits for the page to settle, and must not hold up other events.
      void extractor.consider(update.record).catch((error: unknown) => deps.log('extraction failed', error));
    },
    onOther: engagement.otherSink,
  });
  const gate: PrivacyGate = new PrivacyGate(consent, sessions.sink);
  const observer = new Observer({
    events: deps.observerEvents,
    clock: deps.clock,
    isCollecting: async () => (await consent.get()).collecting,
    sink: gate.sink,
    onError: (error) => deps.log('observer failed', error),
  });
  const deletion = new DeletionService({ clock: deps.clock, auth, log: deps.log });
  const disconnect: DisconnectService = new DisconnectService({
    clock: deps.clock,
    consent,
    signOut: () => auth.signOut('disconnect'),
    flush: () => transport.flush(),
    trackDeletion: (deletionId, requestedAt) => deletion.track(deletionId, requestedAt),
  });
  const transport = new Transport({
    auth,
    clock: deps.clock,
    random: Math.random,
    canSend: async () =>
      (await auth.status()).signedIn && SENDING_STATES.has((await consent.get()).state) && (await sendingAllowed()),
    canSendLifecycle: async () => (await auth.status()).signedIn && (await sendingAllowed()),
    onDisconnectAccepted: (requestId, result) => disconnect.accepted(requestId, result),
    currentLevel: async (pageUrl) => (await gate.decideUrl(pageUrl)).decision.level,
    onUpdateRequired: async () => {
      await local.update('compat', (c) => ({ minContract: '', maxContract: '', ...c, supported: false, checkedAt: deps.clock.now() }));
    },
    log: deps.log,
    onContentSent: async (item) => {
      const version = (item.payload as { content_version_id?: string }).content_version_id;
      if (!item.url_id || !version) return;
      for (const record of await (await getDb()).getAllFromIndex('activity', 'by_url', item.url_id)) {
        if (record.content_version_id !== version || record.processing_state !== 'queued') continue;
        await updateActivity([record.url_id, record.visit_session_id], (current) => ({ ...current, processing_state: 'processed' }));
      }
    },
    onDeletionAccepted: (requestId, status) => deletion.accepted(requestId, status),
    onMetadataMissing: async (item) => {
      const metadataId = (item.payload as { metadata_event_id?: string }).metadata_event_id;
      if (!item.url_id || !metadataId) return;
      const records = await (await getDb()).getAllFromIndex('activity', 'by_url', item.url_id);
      const record = records.find((r) => r.event_id === metadataId);
      if (record) await events.commit(record);
    },
  });
  const sync = new SyncService({
    auth,
    consent,
    gate,
    clock: deps.clock,
    log: deps.log,
    // New weights or bands may come with new goals: fetch the context again (304 if not).
    onDisconnectCommand: (choice) => disconnect.fromCommand(choice),
    onConfigChanged: async () => {
      await scoringContext.refresh().catch((error: unknown) => deps.log('fetching the scoring context failed', error));
    },
  });
  const feedback = new FeedbackService({
    clock: deps.clock,
    decide: async (url) => (await gate.decideUrl(url)).decision,
    hasOriginAccess: deps.hasOriginAccess,
    allowFullForPage: async (normalizedUrl) => {
      await setRule({ scope: 'page', pattern: normalizedUrl, level: 'full' }, deps.clock);
      void sync.pushRules().catch((error: unknown) => deps.log('pushing rules failed', error));
    },
    installId: () => installId(deps.clock),
    afterChange: async (record) => {
      await events.commit(record);
      void extractor.consider(record).catch((error: unknown) => deps.log('extraction failed', error));
    },
    deleteItem: (urlId) => deletion.delete({ scope: 'item', urlId }),
  });
  const status = new StatusService({
    clock: deps.clock,
    auth,
    log: deps.log,
    permissionMissing: async () => {
      const [rules, view] = await Promise.all([getRules(), consent.get()]);
      if (view.state !== 'enabled' && view.state !== 'paused') return [];
      const missing = new Set<string>();
      if ((rules.defaultMode ?? view.startingMode ?? 'metadata_only') === 'full' && !(await deps.hasFullAccess())) {
        FULL_ACCESS_ORIGINS.forEach((o) => missing.add(o));
      }
      for (const rule of rules.rules.filter((r) => r.level === 'full')) {
        if (rule.scope === 'page') {
          if (!(await deps.hasOriginAccess(rule.pattern))) missing.add(`${new URL(rule.pattern).origin}/*`);
        } else if (!(await deps.hasOriginAccess(`https://${rule.pattern}/`)) && !(await deps.hasOriginAccess(`http://${rule.pattern}/`))) {
          missing.add(`https://${rule.pattern}/*`);
          missing.add(`http://${rule.pattern}/*`);
        }
      }
      return [...missing];
    },
  });
  const reviews = new ReviewClient({ auth, clock: deps.clock, webAppOrigin: deps.webAppOrigin });
  return { auth, consent, gate, observer, sessions, engagement, events, scoringContext, importance, extractor, feedback, status, reviews, deletion, disconnect, transport, sync };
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

/** Push the rules to the backend in the background; failures are retried with the next change. */
function pushRules(services: Services, deps: BackgroundDeps): void {
  void services.sync.pushRules().catch((error: unknown) => deps.log('pushing rules failed', error));
}

/** A deletion target from a request, checked. */
function deletionTarget(payload: unknown): DeletionTarget {
  const p = payload as { scope?: unknown; urlId?: unknown; domain?: unknown; from?: unknown; to?: unknown };
  let target: DeletionTarget | null = null;
  if (p.scope === 'item' && typeof p.urlId === 'string') target = { scope: 'item', urlId: p.urlId };
  if (p.scope === 'site' && typeof p.domain === 'string') {
    const domain = normalizeDomain(p.domain);
    if (domain) target = { scope: 'site', domain };
  }
  if (p.scope === 'period' && typeof p.from === 'number' && typeof p.to === 'number') target = { scope: 'period', from: p.from, to: p.to };
  if (p.scope === 'all') target = { scope: 'all' };
  if (!target || !validTarget(target)) throw new RequestError('bad_request', 'not a valid deletion');
  return target;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The page feedback is about: a url_id (review screens) or the given / active tab. */
async function feedbackTarget(deps: BackgroundDeps, payload: unknown): Promise<{ url?: string; urlId?: string }> {
  const urlIdValue = (payload as { urlId?: unknown }).urlId;
  if (typeof urlIdValue === 'string') {
    if (!/^sha256:[0-9a-f]{64}$/.test(urlIdValue)) throw new RequestError('bad_request', 'urlId must be a sha256 id');
    return { urlId: urlIdValue };
  }
  const url = await deps.tabUrl(tabIdOf(payload));
  return url === undefined ? {} : { url };
}

function tabIdOf(payload: unknown): number | undefined {
  const tabId = (payload as { tabId?: unknown }).tabId;
  return typeof tabId === 'number' && Number.isInteger(tabId) ? tabId : undefined;
}

const LEVELS = ['private', 'metadata_only', 'full'] as const;

function parseSetRule(payload: unknown): {
  scope: 'site' | 'page';
  level: (typeof LEVELS)[number];
  pattern?: string;
} {
  const body = payload as { scope?: unknown; level?: unknown; pattern?: unknown };
  if (body.scope !== 'site' && body.scope !== 'page') throw new RequestError('bad_request', 'scope must be site or page');
  if (!LEVELS.includes(body.level as never)) throw new RequestError('bad_request', 'unknown privacy level');
  if (body.pattern !== undefined && (typeof body.pattern !== 'string' || body.pattern.length < 1 || body.pattern.length > 2048)) {
    throw new RequestError('bad_request', 'pattern must be a non-empty string');
  }
  const parsed: { scope: 'site' | 'page'; level: (typeof LEVELS)[number]; pattern?: string } = {
    scope: body.scope,
    level: body.level as (typeof LEVELS)[number],
  };
  if (typeof body.pattern === 'string') parsed.pattern = body.pattern;
  return parsed;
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
      await local.remove('lastSignOut');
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
    'privacy/currentPage': async (payload) => {
      const url = await deps.tabUrl(tabIdOf(payload));
      if (url === undefined) return { supported: false, level: 'private', reason: 'unsupported', capped: false };
      const { page, decision } = await services.gate.decideUrl(url);
      const view: PageDecisionView = {
        supported: page.supported,
        level: decision.level,
        reason: decision.reason,
        capped: decision.capped,
      };
      if (page.supported) {
        view.host = page.host;
        view.origin = new URL(page.normalizedUrl).origin;
        view.site = page.registrableDomain;
      }
      if (decision.category) view.category = decision.category;
      if (decision.ruleId) view.ruleId = decision.ruleId;
      return view;
    },
    'feedback/save': async (payload) => ({
      outcome: await services.feedback.save(await feedbackTarget(deps, payload), { allowFull: (payload as { allowFull?: unknown }).allowFull === true }),
    }),
    'feedback/ignore': async (payload) => ({ outcome: await services.feedback.ignore(await feedbackTarget(deps, payload)) }),
    'feedback/delete': async (payload) => ({ outcome: await services.feedback.remove(await feedbackTarget(deps, payload)) }),
    'status/failures': () => services.status.view(),
    'disconnect/status': async () => ({ disconnect: await services.disconnect.current(), choices: CHOICE_SUMMARIES }),
    'disconnect/run': async (payload) => {
      const choice = (payload as { choice?: unknown }).choice;
      if (choice !== 'stop_collection' && choice !== 'stop_and_exclude' && choice !== 'stop_and_delete') {
        throw new RequestError('bad_request', 'unknown disconnect choice');
      }
      if (!(await services.auth.status()).signedIn) throw new RequestError('bad_request', 'not connected');
      return { disconnect: await services.disconnect.disconnect(choice) };
    },
    'deletion/preview': async (payload) => previewPurge(deletionTarget(payload)),
    'deletion/run': async (payload) => {
      const target = deletionTarget(payload);
      const result = await services.deletion.delete(target);
      // Deleting and blocking are separate: the user ticked "Also stop collecting this site".
      if (target.scope === 'site' && (payload as { alsoBlock?: unknown }).alsoBlock === true) {
        await setRule({ scope: 'site', pattern: target.domain, level: 'private' }, deps.clock);
        pushRules(services, deps);
      }
      return { sessions: result.sessions, pages: result.pages };
    },
    'deletion/list': async () => {
      await services.deletion.poll().catch(() => 0);
      return { deletions: await services.deletion.list() };
    },
    'deletion/retry': async (payload) => {
      const requestId = (payload as { requestId?: unknown }).requestId;
      if (typeof requestId !== 'string') throw new RequestError('bad_request', 'requestId is required');
      const retried = await services.deletion.retry(requestId);
      if (!retried) throw new RequestError('bad_request', 'only a partially failed deletion can be retried');
      await services.transport.flush().catch((error: unknown) => deps.log('flush failed', error));
      return { requestId: retried };
    },
    'memory/list': async (payload) => {
      const tier = (payload as { tier?: unknown }).tier;
      if (tier !== undefined && !['temporary', 'possible_interest', 'durable'].includes(tier as string)) throw new RequestError('bad_request', 'unknown tier');
      return services.reviews.memory(tier as 'temporary' | 'possible_interest' | 'durable' | undefined);
    },
    'memory/act': async (payload) => {
      const { memoryId, action, correctedLabel } = payload as { memoryId?: unknown; action?: unknown; correctedLabel?: unknown };
      if (typeof memoryId !== 'string' || !UUID.test(memoryId)) throw new RequestError('bad_request', 'memoryId must be a UUID');
      if (!['save', 'ignore', 'delete', 'correct'].includes(action as string)) throw new RequestError('bad_request', 'unknown action');
      if (correctedLabel !== undefined && typeof correctedLabel !== 'string') throw new RequestError('bad_request', 'correctedLabel must be text');
      try {
        return await services.reviews.memoryAction(memoryId, action as 'save' | 'ignore' | 'delete' | 'correct', correctedLabel as string | undefined);
      } catch (error) {
        if (error instanceof RangeError) throw new RequestError('bad_request', error.message);
        throw error;
      }
    },
    'identity/list': () => services.reviews.identityReviews(),
    'identity/decide': async (payload) => {
      const { reviewId, decision } = payload as { reviewId?: unknown; decision?: unknown };
      if (typeof reviewId !== 'string' || !UUID.test(reviewId)) throw new RequestError('bad_request', 'reviewId must be a UUID');
      if (!['same', 'different', 'not_sure'].includes(decision as string)) throw new RequestError('bad_request', 'unknown decision');
      return services.reviews.identityDecision(reviewId, decision as 'same' | 'different' | 'not_sure');
    },
    'activity/list': async (payload) => {
      const q = payload as { site?: unknown; from?: unknown; to?: unknown; offset?: unknown; limit?: unknown };
      const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined);
      const query = {
        ...(typeof q.site === 'string' ? { site: q.site.slice(0, 253) } : {}),
        ...(num(q.from) !== undefined ? { from: num(q.from)! } : {}),
        ...(num(q.to) !== undefined ? { to: num(q.to)! } : {}),
        ...(num(q.offset) !== undefined ? { offset: num(q.offset)! } : {}),
        ...(num(q.limit) !== undefined ? { limit: num(q.limit)! } : {}),
      };
      const config = (await local.get('config'))?.value as Config | undefined;
      return queryActivity(await (await getDb()).getAll('activity'), query, bandsFrom(config?.bands));
    },
    'activity/server': async () => {
      // The account's view of the same items (D07), when signed in and online. Counts and states only.
      if (!(await services.auth.status()).signedIn) return { available: false, items: [] };
      try {
        const { data } = await services.auth.authorized({ method: 'GET', path: '/ext/v1/activity?limit=100', validate: validators.validateActivityPage });
        const items = (data as ActivityPage).items.map((i) => ({ urlId: i.url_id, processingState: i.processing_state, deletionState: i.deletion_state }));
        return { available: true, items };
      } catch {
        return { available: false, items: [] };
      }
    },
    'scoring/explain': async (payload) => {
      // Why a page has its score, for the review screens. Nothing for private pages.
      const ids = payload as { urlId?: unknown; visitSessionId?: unknown };
      if (typeof ids.urlId === 'string' && typeof ids.visitSessionId === 'string') {
        const record = await (await getDb()).get('activity', [ids.urlId, ids.visitSessionId]);
        return { explanation: record ? await services.importance.explain(record) : null };
      }
      const url = await deps.tabUrl(tabIdOf(payload));
      if (url === undefined) return { explanation: null };
      const { page, decision } = await services.gate.decideUrl(url);
      if (!page.supported || decision.level === 'private') return { explanation: null };
      const record = await latestSession(await urlId(page.normalizedUrl));
      return { explanation: record ? await services.importance.explain(record) : null };
    },
    'privacy/setRule': async (payload) => {
      const { scope, level, pattern } = parseSetRule(payload);
      let target: string | undefined;
      if (pattern !== undefined) {
        const parsed = scope === 'site' ? sitePattern(pattern) : pagePattern(pattern);
        if (!parsed.ok) throw new RequestError('bad_request', parsed.error);
        target = parsed.pattern;
      }
      if (target === undefined) {
        const url = await deps.tabUrl(tabIdOf(payload));
        const page = url === undefined ? undefined : (await services.gate.decideUrl(url)).page;
        if (!page?.supported) throw new RequestError('bad_request', 'this page cannot have rules');
        target = scope === 'site' ? page.registrableDomain : page.normalizedUrl;
      }
      const rules = await setRule({ scope, pattern: target, level }, deps.clock);
      pushRules(services, deps);
      const created = rules.rules.find((r) => r.scope === scope && r.pattern === (scope === 'site' ? target.toLowerCase() : target));
      return { ruleVersion: rules.ruleVersion, ruleId: created?.id ?? '' };
    },
    'privacy/exemptStarter': async (payload) => {
      const body = payload as { exempt?: unknown; pattern?: unknown };
      if (typeof body.exempt !== 'boolean') throw new RequestError('bad_request', 'exempt must be true or false');
      let target: string | undefined;
      if (typeof body.pattern === 'string' && body.pattern.length > 0) {
        const parsed = sitePattern(body.pattern);
        if (!parsed.ok) throw new RequestError('bad_request', parsed.error);
        target = parsed.pattern;
      }
      if (target === undefined) {
        const url = await deps.tabUrl(tabIdOf(payload));
        const page = url === undefined ? undefined : (await services.gate.decideUrl(url)).page;
        if (!page?.supported) throw new RequestError('bad_request', 'this page cannot be exempted');
        target = page.registrableDomain;
      }
      return { ruleVersion: (await setStarterExemption(target, body.exempt)).ruleVersion };
    },
    'privacy/setDefaultMode': async (payload) => {
      const mode = (payload as { mode?: unknown }).mode;
      if (mode !== 'metadata_only' && mode !== 'full') throw new RequestError('bad_request', 'mode must be metadata_only or full');
      if (mode === 'full' && !(await deps.hasFullAccess())) {
        throw new RequestError('bad_request', 'Page access was not granted, so the default stays Metadata only.');
      }
      return { ruleVersion: (await setDefaultMode(mode)).ruleVersion };
    },
    'consent/setStarterCategories': async (payload) => {
      const categories = (payload as { starterCategories?: unknown }).starterCategories;
      if (!Array.isArray(categories) || !categories.every((c) => (STARTER_CATEGORIES as readonly unknown[]).includes(c))) {
        throw new RequestError('bad_request', 'unknown starter category');
      }
      return toMessage(await services.consent.setStarterCategories(categories as StarterCategory[]));
    },
    'privacy/removeRule': async (payload) => {
      const id = (payload as { ruleId?: unknown }).ruleId;
      if (typeof id !== 'string' || id === '') throw new RequestError('bad_request', 'ruleId is required');
      const rules = await removeRule(id);
      pushRules(services, deps);
      return { ruleVersion: rules.ruleVersion };
    },
    'privacy/listRules': async (): Promise<RulesView> => {
      const rules = await getRules();
      const view: RulesView = {
        ruleVersion: rules.ruleVersion,
        starterExemptions: rules.starterExemptions,
        rules: rules.rules.map(({ id, scope, pattern, level, origin, author }) => ({ id, scope, pattern, level, origin, author })),
        pending: (rules.pending ?? []).map((p) => ({
          id: p.id,
          type: p.type,
          scope: p.rule.scope,
          pattern: p.rule.pattern,
          level: p.rule.level,
          currentLevel: p.currentLevel,
        })),
      };
      if (rules.defaultMode) view.defaultMode = rules.defaultMode;
      return view;
    },
    'privacy/stats': () => services.gate.stats(),
    'privacy/resolvePending': async (payload) => {
      const body = payload as { id?: unknown; accept?: unknown };
      if (typeof body.id !== 'string' || typeof body.accept !== 'boolean') {
        throw new RequestError('bad_request', 'id and accept are required');
      }
      const rules = await resolvePending(body.id, body.accept, deps.clock);
      if (body.accept) pushRules(services, deps);
      return { ruleVersion: rules.ruleVersion };
    },
    'transport/status': async () => {
      const [queue, transport] = await Promise.all([queueSummary(), local.get('transport')]);
      return {
        pending: queue.pending,
        failed: queue.failed,
        droppedForCap: transport?.droppedForCap ?? 0,
        lastSuccessAt: transport?.lastSuccessAt ?? null,
        lastErrorCode: transport?.lastErrorCode ?? null,
        failures: transport?.failures ?? {},
      };
    },
    'transport/retry': async () => {
      const retried = await retryFailed(deps.clock);
      // Awaited, so whoever asked sees the result of the retry (M25 "Retry now").
      await services.transport.flush().catch((error: unknown) => deps.log('flush failed', error));
      return { retried };
    },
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
  const flush = async (): Promise<void> => {
    try {
      // Bring waiting session events up to date (engagement, visits, score) before anything
      // leaves, and extract pages that became eligible while open.
      await services.events.checkpoint();
      await services.extractor.considerOpenTabs();
      await services.transport.flush();
      await services.deletion.poll();
    } catch (error) {
      deps.log('flush failed', error);
    }
  };
  deps.alarms.register('flush', { periodInMinutes: 1 }, flush);
  const retention = async (): Promise<void> => {
    try {
      await runRetention(deps.clock);
    } catch (error) {
      deps.log('retention failed', error);
    }
  };
  deps.alarms.register(RETENTION_ALARM, { periodInMinutes: RETENTION_PERIOD_MINUTES, delayInMinutes: RETENTION_PERIOD_MINUTES }, retention);
  deps.alarms.register(HEARTBEAT_ALARM, { periodInMinutes: 1 }, async () => {
    try {
      await services.engagement.heartbeat();
    } catch (error) {
      deps.log('engagement heartbeat failed', error);
    }
  });
  const pollCommands = async (): Promise<void> => {
    try {
      await services.sync.pollCommands();
    } catch (error) {
      deps.log('polling commands failed', error);
    }
  };
  const fetchConfig = async (): Promise<void> => {
    try {
      await services.sync.fetchConfig();
    } catch (error) {
      deps.log('fetching config failed', error);
    }
  };
  deps.alarms.register('commands', { periodInMinutes: COMMANDS_PERIOD_MINUTES }, pollCommands);
  deps.alarms.register('config', { periodInMinutes: CONFIG_PERIOD_MINUTES, delayInMinutes: CONFIG_PERIOD_MINUTES }, fetchConfig);
  const refreshScoringContext = async (): Promise<void> => {
    try {
      await services.scoringContext.refresh();
    } catch (error) {
      deps.log('fetching the scoring context failed', error);
    }
  };
  deps.alarms.register(
    SCORING_CONTEXT_ALARM,
    { periodInMinutes: SCORING_CONTEXT_PERIOD_MINUTES, delayInMinutes: SCORING_CONTEXT_PERIOD_MINUTES },
    refreshScoringContext,
  );
  const afterSignIn = async (): Promise<void> => {
    await compat();
    await fetchConfig();
    await refreshScoringContext();
    pushRules(services, deps);
  };

  const handlers = buildHandlers(deps, services, afterSignIn);
  // `ENVIRONMENT` is a build-time constant: in staging and pilot builds this whole block is
  // removed from the bundle, not just skipped.
  if (ENVIRONMENT === 'local' && deps.testHooks) {
    handlers['test/idle'] = async ({ state }) => {
      await session.set('testIdle', state);
      await services.engagement.apply({ type: 'idle', at: deps.clock.now(), state });
      return {};
    };
    handlers['test/heartbeat'] = async () => {
      await services.engagement.heartbeat();
      return {};
    };
    handlers['test/extractNow'] = async () => ({ outcomes: await services.extractor.considerOpenTabs() });
    // Performance checks (M29): time the extractor on the open tabs without keeping anything.
    handlers['test/measureExtraction'] = async ({ runs }) => {
      const durations: number[] = [];
      for (const tab of Object.keys(await tabLinks())) {
        for (let i = 0; i < Math.min(50, Math.max(1, runs)); i += 1) {
          const result = (await deps.injectExtractor(Number(tab))) as { durationMs?: number };
          if (typeof result.durationMs === 'number') durations.push(result.durationMs);
        }
      }
      return { durations };
    };
    // Storage checks (M29): synthetic sessions spread over `days`, sized like real ones.
    handlers['test/seedActivity'] = async ({ count, days }) => {
      const db = await getDb();
      const now = deps.clock.now();
      const n = Math.min(20_000, Math.max(0, count));
      const tx = db.transaction('activity', 'readwrite');
      for (let i = 0; i < n; i += 1) {
        const at = now - Math.floor((i / Math.max(1, n)) * days * 24 * 60 * 60 * 1000);
        const hex = i.toString(16).padStart(8, '0');
        await tx.store.put({
          url_id: `sha256:${hex.repeat(8)}`,
          visit_session_id: `00000000-0000-4000-8000-${hex.padStart(12, '0')}`,
          event_id: `0190a000-0000-7000-8000-${hex.padStart(12, '0')}`,
          domain: `site${i % 300}.example.com`,
          normalized_url: `https://site${i % 300}.example.com/articles/${hex}/a-reasonably-long-readable-slug-for-this-page`,
          title: `A typical page title for synthetic item number ${i} about some topic`,
          first_observed_at: at,
          last_observed_at: at + 120_000,
          visit_count: 1,
          visit_times: [at],
          engagement_active_s: 95,
          is_revisit: i % 5 === 0,
          privacy_level: 'metadata_only',
          privacy_rule: { scope: 'default', rule_version: 3 },
          importance: { score: 22, components: { G: 33, P: 0, I: 0, V: 25, E: 5, F: 0 }, weights_version: 'spec-v1' },
          content_version_id: null,
          processing_state: 'metadata_only',
          deletion_state: 'active',
          suppressed: false,
        });
      }
      await tx.done;
      return { inserted: n };
    };
    handlers['test/releaseEvents'] = async () => {
      // Make waiting session events (and their content) due now instead of when their 30-minute
      // window closes. Content still waits for its metadata event to be accepted. One transaction,
      // so a flush running meanwhile (the one-minute alarm) sees either none or all of them due.
      const db = await getDb();
      const now = deps.clock.now();
      const tx = db.transaction('queue', 'readwrite');
      let released = 0;
      for (const item of await tx.store.getAll()) {
        if ((item.kind !== 'metadata' && item.kind !== 'content') || item.attempts > 0 || item.next_attempt_at <= now) continue;
        await tx.store.put({ ...item, next_attempt_at: now });
        released += 1;
      }
      await tx.done;
      return { released };
    };
  }
  const statusGet = handlers['status/get'];
  // Opening the popup also flushes the queue (M10) and picks up commands (M15).
  handlers['status/get'] = async (payload, sender) => {
    void flush();
    void pollCommands();
    return statusGet!(payload, sender);
  };
  const router = createRouter(handlers, {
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
      // At every start too: a browser closed for days must not keep expired data.
      await retention();
      await deps.alarms.ensureScheduled();
      void compat();
      void fetchConfig().then(refreshScoringContext);
    } catch (error) {
      deps.log('startup failed', error);
    }
  })();
  return { ready, services, stop: () => unsubscribers.forEach((unsubscribe) => unsubscribe()) };
}

/**
 * Typed UI <-> service-worker protocol (plan module M05).
 *
 * UI pages (popup, options, onboarding) ask the service worker for everything; they never call
 * the API, never read tokens and never touch storage directly. Each module adds its requests
 * to `RequestMap`.
 */

/** What the UI may show about collection and the account. Never contains a token. */
export interface StatusView {
  collection: 'off' | 'on' | 'paused';
  extensionVersion: string;
  account: { signedIn: boolean; accountEmail?: string };
  /** The backend no longer supports this extension's contract version. */
  updateRequired: boolean;
}

type Empty = Record<string, never>;

export type CollectionStateView = 'installed_off' | 'signed_in' | 'reviewing' | 'enabled' | 'paused' | 'stopped';
export type StartingModeView = 'metadata_only' | 'full';

/** Consent as the UI sees it. */
export interface ConsentViewMessage {
  state: CollectionStateView;
  collecting: boolean;
  consentEpoch?: number;
  consentVersion?: string;
  startingMode?: StartingModeView;
  starterCategories: string[];
}

export interface RequestMap {
  ping: { request: Empty; response: { pong: true } };
  'status/get': { request: Empty; response: StatusView };
  'auth/signIn': { request: Empty; response: { signedIn: boolean; accountEmail?: string } };
  'auth/signOut': { request: Empty; response: { signedIn: false } };
  'auth/connectionTest': { request: Empty; response: { connected: boolean } };
  'consent/get': { request: Empty; response: ConsentViewMessage };
  'consent/beginReview': { request: Empty; response: ConsentViewMessage };
  'consent/leaveReview': { request: Empty; response: ConsentViewMessage };
  'consent/enable': {
    request: { mode: StartingModeView; starterCategories: string[] };
    response: ConsentViewMessage;
  };
  'consent/pause': { request: Empty; response: ConsentViewMessage };
  'consent/resume': { request: Empty; response: ConsentViewMessage };
  /** Counts only, for diagnostics and tests; never a URL or title. */
  'observer/stats': { request: Empty; response: Record<string, number> };
  /** The privacy decision for the active tab (or a given tab, from an extension page). */
  'privacy/currentPage': { request: { tabId?: number }; response: PageDecisionView };
  'privacy/setRule': {
    request: { scope: 'site' | 'page'; level: 'private' | 'metadata_only' | 'full'; tabId?: number; pattern?: string };
    response: { ruleVersion: number; ruleId: string };
  };
  'privacy/removeRule': { request: { ruleId: string }; response: { ruleVersion: number } };
  'privacy/setDefaultMode': { request: { mode: 'metadata_only' | 'full' }; response: { ruleVersion: number } };
  'consent/setStarterCategories': { request: { starterCategories: string[] }; response: ConsentViewMessage };
  /** Exempt (or stop exempting) the current page's site from the starter private list. */
  'privacy/exemptStarter': { request: { exempt: boolean; tabId?: number; pattern?: string }; response: { ruleVersion: number } };
  'privacy/listRules': { request: Empty; response: RulesView };
  /** Counts by level and reason only; never a URL. */
  'privacy/stats': { request: Empty; response: Record<string, number> };
  'privacy/resolvePending': { request: { id: string; accept: boolean }; response: { ruleVersion: number } };
  /**
   * Save, Ignore or Delete the current page (or a tab, or a url_id from the review screens).
   * Save on a metadata-only page needs `allowFull` after the popup obtained host access.
   */
  'feedback/save': {
    request: { tabId?: number; urlId?: string; allowFull?: boolean };
    response: { outcome: 'saved' | 'already_saved' | 'needs_full' | 'private' | 'blocked_by_rule' | 'not_collected' };
  };
  'feedback/ignore': { request: { tabId?: number; urlId?: string }; response: { outcome: 'ignored' | 'already_ignored' | 'not_collected' } };
  'feedback/delete': { request: { tabId?: number; urlId?: string }; response: { outcome: 'deleted' | 'not_collected' } };
  /** Why the current page (a tab, or a listed session) has its importance score; null for private pages. */
  'scoring/explain': { request: { tabId?: number; urlId?: string; visitSessionId?: string }; response: { explanation: ExplanationView | null } };
  /** Activity review (M23): the sessions kept on this device, newest first. */
  'activity/list': {
    request: { site?: string; from?: number; to?: number; offset?: number; limit?: number };
    response: { rows: ActivityRowView[]; total: number; nextOffset: number | null };
  };
  /** The account's view of the same items, when signed in and online (D07). */
  'activity/server': {
    request: Empty;
    response: { available: boolean; items: { urlId: string; processingState: string; deletionState: string }[] };
  };
  /** Disconnect (M27): the three choices explained, and the flow (local first, then the account). */
  'disconnect/status': {
    request: Empty;
    response: { disconnect: DisconnectView | null; choices: Record<DisconnectChoiceView, { title: string; keeps: string; removes: string }> };
  };
  'disconnect/run': { request: { choice: DisconnectChoiceView }; response: { disconnect: DisconnectView } };
  /** Scoped deletion (M26): what would go, do it (locally at once, then the backend), and its status. */
  'deletion/preview': { request: DeletionTargetView; response: { sessions: number; pages: number } };
  'deletion/run': { request: DeletionTargetView & { alsoBlock?: boolean }; response: { sessions: number; pages: number } };
  'deletion/list': { request: Empty; response: { deletions: DeletionEntryView[] } };
  'deletion/retry': { request: { requestId: string }; response: { requestId: string } };
  /** Memory review (M24): the account's memories with evidence; actions apply exactly once. */
  'memory/list': { request: { tier?: 'temporary' | 'possible_interest' | 'durable' }; response: { available: true; items: MemoryItemView[] } | ReviewUnavailable };
  'memory/act': {
    request: { memoryId: string; action: 'save' | 'ignore' | 'delete' | 'correct'; correctedLabel?: string };
    response: { ok: true } | ReviewUnavailable;
  };
  /** Identity review (M24): possibly the same person, to confirm or reject. */
  'identity/list': { request: Empty; response: { available: true; reviews: IdentityReviewView[] } | ReviewUnavailable };
  'identity/decide': { request: { reviewId: string; decision: 'same' | 'different' | 'not_sure' }; response: { ok: true } | ReviewUnavailable };
  /** Every current failure, most severe first, with its safe action (M25). Counts only. */
  'status/failures': { request: Empty; response: FailuresView };
  'transport/status': { request: Empty; response: TransportStatusView };
  'transport/retry': { request: Empty; response: { retried: number } };
  /**
   * Test hooks, registered only in local builds (the E2E and development build; never staging
   * or pilot): simulate chrome.idle, fire the heartbeat now instead of waiting a minute, and
   * release waiting session events.
   */
  'test/idle': { request: { state: 'active' | 'idle' | 'locked' }; response: Empty };
  'test/heartbeat': { request: Empty; response: Empty };
  /** Make waiting session events and their content due now (instead of when their window closes). */
  'test/releaseEvents': { request: Empty; response: { released: number } };
  /** Consider every open session for extraction now. */
  'test/extractNow': { request: Empty; response: { outcomes: string[] } };
  /** Time the extractor on the open tabs (nothing is kept). */
  'test/measureExtraction': { request: { runs: number }; response: { durations: number[] } };
  /** Insert synthetic sessions spread over `days` (storage checks). */
  'test/seedActivity': { request: { count: number; days: number }; response: { inserted: number } };
}

export type DisconnectChoiceView = 'stop_collection' | 'stop_and_exclude' | 'stop_and_delete';

export interface DisconnectView {
  choice: DisconnectChoiceView;
  requestId: string | null;
  requestedAt: number;
  retainedDataPolicy: 'usable' | 'excluded' | 'delete_requested' | 'deleted' | null;
  deletionId: string | null;
  done: boolean;
}

export type DeletionTargetView =
  | { scope: 'item'; urlId: string }
  | { scope: 'site'; domain: string }
  | { scope: 'period'; from: number; to: number }
  | { scope: 'all' };

export interface DeletionEntryView {
  requestId: string;
  target: DeletionTargetView;
  label: string;
  requestedAt: number;
  state: 'queued' | 'in_progress' | 'completed' | 'partially_failed';
  deletionId: string | null;
  completedAt: number | null;
  failedStores: string[];
}

/** The backend does not serve the review (yet), or cannot be reached: link to the web app. */
export interface ReviewUnavailable {
  available: false;
  reason: 'signed_out' | 'not_supported' | 'offline';
  fallbackUrl: string;
}

export interface MemoryItemView {
  memory_id: string;
  tier: 'temporary' | 'possible_interest' | 'durable';
  label: string;
  confidence: number;
  correction_state: 'none' | 'corrected' | 'disputed';
  saved: boolean;
  evidence: { url_id: string; title?: string | null; observed_at: string }[];
  updated_at: string;
}

export interface IdentityReviewView {
  review_id: string;
  confidence: number;
  created_at: string;
  candidates: { candidate_id: string; display_name: string; context: string; source: string }[];
}

export interface FailureView {
  kind: string;
  severity: number;
  title: string;
  message: string;
  action: 'retry' | 'sign_in' | 'grant_permission' | 'update' | 'none';
  origins?: string[];
}

export interface FailuresView {
  failures: FailureView[];
  queue: { pending: number; failed: number };
  lastSuccessAt: number | null;
  server: {
    server_time: string;
    last_success_at?: string | null;
    accepted_last_24h?: number;
    rejected_last_24h?: number;
    content_processing?: number;
    content_failed?: number;
    open_deletions?: number;
  } | null;
}

export interface ActivityRowView {
  urlId: string;
  visitSessionId: string;
  domain: string;
  url: string | null;
  title: string | null;
  firstObservedAt: number;
  lastObservedAt: number;
  visitCount: number;
  engagementSeconds: number;
  isRevisit: boolean;
  privacyLevel: 'metadata_only' | 'full';
  privacyRule: { scope: 'site' | 'page' | 'default'; ruleVersion: number; ruleId: string | null };
  score: number | null;
  band: 'low' | 'medium' | 'important' | 'very_important' | null;
  components: Record<string, number> | null;
  processingState: 'metadata_only' | 'eligible' | 'queued' | 'processed' | 'failed';
  deletionState: 'active' | 'delete_requested' | 'deleted';
  saved: boolean;
  ignored: boolean;
}

export interface ExplanationView {
  score: number;
  band: 'low' | 'medium' | 'important' | 'very_important';
  headline: string;
  reasons: string[];
}

export interface TransportStatusView {
  pending: number;
  failed: number;
  droppedForCap: number;
  lastSuccessAt: number | null;
  lastErrorCode: string | null;
  failures: Record<string, number>;
}

export interface PageDecisionView {
  supported: boolean;
  host?: string;
  /** "https://example.com" for the current page, so the popup can ask for that one origin. */
  origin?: string;
  /** The site a site rule would cover (registrable domain). */
  site?: string;
  level: 'private' | 'metadata_only' | 'full';
  reason: string;
  category?: string;
  capped: boolean;
  ruleId?: string;
}

export interface RulesView {
  ruleVersion: number;
  defaultMode?: 'metadata_only' | 'full';
  starterExemptions: string[];
  rules: { id: string; scope: 'site' | 'page'; pattern: string; level: 'private' | 'metadata_only' | 'full'; origin: string; author: string }[];
  /** Web-app changes that would loosen privacy, waiting for the user. */
  pending: {
    id: string;
    type: 'add' | 'remove';
    scope: 'site' | 'page';
    pattern: string;
    level: 'private' | 'metadata_only' | 'full';
    currentLevel: 'private' | 'metadata_only' | 'full';
  }[];
}

export type RequestType = keyof RequestMap;
export type RequestOf<T extends RequestType> = RequestMap[T]['request'];
export type ResponseOf<T extends RequestType> = RequestMap[T]['response'];

export const MESSAGE_KIND = 'autonoetic/request';

export interface RequestEnvelope<T extends RequestType = RequestType> {
  kind: typeof MESSAGE_KIND;
  type: T;
  payload: RequestOf<T>;
}

export type ErrorCode = 'forbidden_sender' | 'unknown_request' | 'bad_request' | 'internal_error';

export type ResponseEnvelope<R = unknown> =
  | { ok: true; result: R }
  | { ok: false; error: { code: ErrorCode; message: string } };

export function isRequestEnvelope(value: unknown): value is RequestEnvelope {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Partial<RequestEnvelope>;
  return (
    candidate.kind === MESSAGE_KIND &&
    typeof candidate.type === 'string' &&
    typeof candidate.payload === 'object' &&
    candidate.payload !== null
  );
}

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

/**
 * Typed UI <-> service-worker protocol (plan module M05).
 *
 * UI pages (popup, options, onboarding) ask the service worker for everything; they never call
 * the API, never read tokens and never touch storage directly. Each module adds its requests
 * to `RequestMap`.
 */

/** What the UI may show about collection. Later modules extend it. */
export interface StatusView {
  collection: 'off' | 'on' | 'paused';
  extensionVersion: string;
}

export interface RequestMap {
  ping: { request: Record<string, never>; response: { pong: true } };
  'status/get': { request: Record<string, never>; response: StatusView };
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

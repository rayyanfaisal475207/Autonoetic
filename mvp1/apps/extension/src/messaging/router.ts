/**
 * Service-worker side of the message protocol (plan module M05; security checklist §9.6).
 *
 * Only the extension's own pages may send requests: the sender must carry this extension's ID
 * and an URL on this extension's origin. Web pages cannot reach the router at all (there is no
 * `externally_connectable`), and an injected script runs with the page's URL, so it is refused
 * too. Handler errors are reported by code, never with a stack trace or internal detail.
 */
import {
  isRequestEnvelope,
  type ErrorCode,
  type RequestMap,
  type RequestOf,
  type RequestType,
  type ResponseEnvelope,
  type ResponseOf,
} from './protocol';

export interface Sender {
  id?: string;
  url?: string;
}

export type Handlers = {
  [T in RequestType]?: (payload: RequestOf<T>, sender: Sender) => Promise<ResponseOf<T>> | ResponseOf<T>;
};

export class RequestError extends Error {
  constructor(
    readonly code: Exclude<ErrorCode, 'forbidden_sender' | 'unknown_request'>,
    message: string,
  ) {
    super(message);
    this.name = 'RequestError';
  }
}

export interface RouterOptions {
  extensionId: string;
  /** e.g. "chrome-extension://<id>/" */
  extensionOrigin: string;
  onError?: (type: string, error: unknown) => void;
}

function failure(code: ErrorCode, message: string): ResponseEnvelope<never> {
  return { ok: false, error: { code, message } };
}

/** True when the sender is one of this extension's own pages. */
export function isTrustedSender(sender: Sender, options: RouterOptions): boolean {
  return (
    sender.id === options.extensionId &&
    typeof sender.url === 'string' &&
    sender.url.startsWith(options.extensionOrigin)
  );
}

/**
 * Build the router. It returns `undefined` for messages that are not protocol requests, so other
 * listeners can ignore them; otherwise a promise of the response envelope.
 */
export function createRouter(handlers: Handlers, options: RouterOptions) {
  return (message: unknown, sender: Sender): Promise<ResponseEnvelope> | undefined => {
    if (!isRequestEnvelope(message)) return undefined;
    if (!isTrustedSender(sender, options)) {
      return Promise.resolve(failure('forbidden_sender', 'requests are accepted only from extension pages'));
    }
    if (!Object.prototype.hasOwnProperty.call(handlers, message.type)) {
      return Promise.resolve(failure('unknown_request', `unknown request "${message.type}"`));
    }
    const handler = handlers[message.type] as
      | ((payload: unknown, sender: Sender) => Promise<unknown> | unknown)
      | undefined;
    if (!handler) {
      return Promise.resolve(failure('unknown_request', `unknown request "${message.type}"`));
    }
    return (async (): Promise<ResponseEnvelope> => {
      try {
        return { ok: true, result: await handler(message.payload, sender) };
      } catch (error) {
        options.onError?.(message.type, error);
        if (error instanceof RequestError) return failure(error.code, error.message);
        return failure('internal_error', 'the request failed');
      }
    })();
  };
}

export type Router = ReturnType<typeof createRouter>;

/** Adapt a router to `runtime.onMessage` (sendResponse + `return true` keeps the channel open). */
export function toMessageListener(router: Router) {
  return (message: unknown, sender: Sender, sendResponse: (response: unknown) => void): boolean => {
    const pending = router(message, sender);
    if (!pending) return false;
    void pending.then(sendResponse);
    return true;
  };
}

export type { RequestMap };

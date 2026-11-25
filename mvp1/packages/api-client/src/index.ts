/**
 * Typed Autonoetic API client.
 *
 * - Paths and bodies are typed from the OpenAPI document (`schema.d.ts`, generated).
 * - Cookies are sent: the web app proxies `/api` to the API on the same origin.
 * - Every mutating request carries an `Idempotency-Key` (C01), unless the caller set one,
 *   e.g. to reuse the key across retries of the same user action.
 * - Problem responses (RFC 9457) become `ApiError` with the stable `code`.
 */
import createClient, { type Middleware } from "openapi-fetch";

import type { paths } from "./schema";

export type { components, operations, paths } from "./schema";

/** RFC 9457 problem document, as returned by every API error. */
export interface Problem {
  type?: string;
  title?: string;
  status: number;
  code: string;
  detail?: string | null;
  retryable?: boolean;
  retry_after_s?: number | null;
  instance?: string | null;
  trace_id?: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem;

  constructor(status: number, problem: Problem) {
    super(problem.detail ?? problem.title ?? problem.code);
    this.name = "ApiError";
    this.status = status;
    this.problem = problem;
  }

  get code(): string {
    return this.problem.code;
  }
}

/** A network failure (offline, DNS, refused) as opposed to an API answer. */
export class NetworkError extends Error {
  constructor(cause: unknown) {
    super("The network request failed", { cause });
    this.name = "NetworkError";
  }
}

function isProblem(body: unknown): body is Problem {
  return (
    typeof body === "object" &&
    body !== null &&
    typeof (body as { code?: unknown }).code === "string"
  );
}

export function toApiError(status: number, body: unknown): ApiError {
  if (isProblem(body)) return new ApiError(status, { ...body, status });
  return new ApiError(status, { status, code: status >= 500 ? "internal_error" : "unknown" });
}

const MUTATING = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export function idempotencyMiddleware(newKey: () => string = () => crypto.randomUUID()): Middleware {
  return {
    onRequest({ request }) {
      if (MUTATING.has(request.method.toUpperCase()) && !request.headers.has("Idempotency-Key")) {
        request.headers.set("Idempotency-Key", newKey());
      }
      return request;
    },
  };
}

export interface ApiClientOptions {
  /** Origin of the API. Empty (default): same origin, through the web app's `/api` proxy. */
  baseUrl?: string;
  fetch?: typeof globalThis.fetch;
  newIdempotencyKey?: () => string;
}

export function createApiClient(options: ApiClientOptions = {}) {
  const client = createClient<paths>({
    baseUrl: options.baseUrl ?? "",
    credentials: "include",
    ...(options.fetch ? { fetch: options.fetch } : {}),
  });
  client.use(idempotencyMiddleware(options.newIdempotencyKey));
  return client;
}

export type ApiClient = ReturnType<typeof createApiClient>;

interface FetchResult<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/** Await an openapi-fetch call: the data on success, `ApiError` or `NetworkError` otherwise. */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
  let result: FetchResult<T>;
  try {
    result = await call;
  } catch (cause) {
    throw new NetworkError(cause);
  }
  if (!result.response.ok || result.error !== undefined) {
    throw toApiError(result.response.status, result.error);
  }
  return result.data as T;
}

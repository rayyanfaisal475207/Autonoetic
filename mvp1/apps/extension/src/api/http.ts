/**
 * The one place that talks HTTP to /ext/v1 (plan modules M07 and M10).
 *
 * Every response body is checked against ext-contract before it is trusted, and every error
 * becomes an `ApiProblem` with the backend's stable code (RFC 9457 problem+json), so callers
 * branch on codes, never on message text. Network failures are `network_error` (status 0).
 */
import type { ValidateFunction } from 'ajv';
import { check } from '../contract';

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export class ApiProblem extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly retryable: boolean,
    readonly retryAfterS: number | null = null,
    detail?: string,
  ) {
    super(detail ? `${status} ${code}: ${detail}` : `${status} ${code}`);
    this.name = 'ApiProblem';
  }
}

export interface ApiDeps {
  /** e.g. "http://127.0.0.1:8790" (no trailing slash) */
  origin: string;
  fetch: FetchLike;
}

export interface ApiRequest<T> {
  method: 'GET' | 'POST' | 'PUT';
  path: string;
  body?: unknown;
  accessToken?: string;
  idempotencyKey?: string;
  headers?: Record<string, string>;
  /** Validator for a JSON success body. Omit for 204 / bodiless answers. */
  validate?: ValidateFunction<T>;
}

export interface ApiResponse<T> {
  status: number;
  data: T | undefined;
  headers: Headers;
}

const RETRYABLE = new Set([408, 429, 500, 502, 503, 504]);

async function problemFrom(response: Response): Promise<ApiProblem> {
  let body: Record<string, unknown> = {};
  try {
    body = (await response.json()) as Record<string, unknown>;
  } catch {
    // not JSON: keep the status only
  }
  const code = typeof body.code === 'string' ? body.code : `http_${response.status}`;
  const retryable = typeof body.retryable === 'boolean' ? body.retryable : RETRYABLE.has(response.status);
  const header = Number(response.headers.get('retry-after'));
  const retryAfter =
    typeof body.retry_after_s === 'number' ? body.retry_after_s : Number.isFinite(header) && header > 0 ? header : null;
  const detail = typeof body.detail === 'string' ? body.detail : undefined;
  return new ApiProblem(response.status, code, retryable, retryAfter, detail);
}

export async function callApi<T>(deps: ApiDeps, request: ApiRequest<T>): Promise<ApiResponse<T>> {
  const headers: Record<string, string> = { accept: 'application/json', ...request.headers };
  if (request.body !== undefined) headers['content-type'] = 'application/json';
  if (request.accessToken) headers.authorization = `Bearer ${request.accessToken}`;
  if (request.idempotencyKey) headers['idempotency-key'] = request.idempotencyKey;

  let response: Response;
  try {
    response = await deps.fetch(`${deps.origin}${request.path}`, {
      method: request.method,
      headers,
      body: request.body === undefined ? null : JSON.stringify(request.body),
      credentials: 'omit',
      cache: 'no-store',
      redirect: 'error',
    });
  } catch {
    throw new ApiProblem(0, 'network_error', true);
  }

  if (!response.ok && response.status !== 304) throw await problemFrom(response);
  if (response.status === 204 || response.status === 304 || !request.validate) {
    return { status: response.status, data: undefined, headers: response.headers };
  }
  let json: unknown;
  try {
    json = await response.json();
  } catch {
    throw new ApiProblem(response.status, 'invalid_response', false, null, 'the body is not JSON');
  }
  const result = check(request.validate, json);
  if (!result.ok) {
    throw new ApiProblem(response.status, 'invalid_response', false, null, result.errors.slice(0, 3).join('; '));
  }
  return { status: response.status, data: result.value, headers: response.headers };
}

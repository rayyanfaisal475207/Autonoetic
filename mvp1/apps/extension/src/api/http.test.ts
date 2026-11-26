import { describe, expect, it } from 'vitest';
import { validators } from '../contract';
import { ApiProblem, callApi } from './http';

const origin = 'http://127.0.0.1:8790';
const respond = (response: Response) => ({ origin, fetch: async () => response });

const problem = (status: number, body: Record<string, unknown>, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/problem+json', ...headers } });

describe('callApi', () => {
  it('validates JSON success bodies against the contract', async () => {
    const compat = { supported: true, min_contract: '1.0.0', max_contract: '1.0.0', deprecation: null, config_version: 'cfg_1' };
    const ok = await callApi(respond(Response.json(compat)), { method: 'GET', path: '/x', validate: validators.validateCompat });
    expect(ok.data).toEqual(compat);
    await expect(
      callApi(respond(Response.json({ ...compat, supported: 'yes' })), {
        method: 'GET',
        path: '/x',
        validate: validators.validateCompat,
      }),
    ).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('turns problem+json into ApiProblem with code, retryability and Retry-After', async () => {
    const error = await callApi(
      respond(problem(429, { code: 'rate_limited', retryable: true, retry_after_s: 45 }, { 'retry-after': '45' })),
      { method: 'POST', path: '/x', body: {} },
    ).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({ status: 429, code: 'rate_limited', retryable: true, retryAfterS: 45 });

    const revoked = await callApi(respond(problem(403, { code: 'device_revoked', retryable: false })), {
      method: 'GET',
      path: '/x',
    }).catch((e: unknown) => e);
    expect(revoked).toMatchObject({ status: 403, code: 'device_revoked', retryable: false });
  });

  it('falls back to the status when the error body is not JSON', async () => {
    const error = await callApi(respond(new Response('gateway down', { status: 502 })), { method: 'GET', path: '/x' }).catch(
      (e: unknown) => e,
    );
    expect(error).toMatchObject({ status: 502, code: 'http_502', retryable: true });
  });

  it('reports network failures as retryable network_error', async () => {
    const error = await callApi({ origin, fetch: () => Promise.reject(new TypeError('Failed to fetch')) }, { method: 'GET', path: '/x' }).catch(
      (e: unknown) => e,
    );
    expect(error).toMatchObject({ status: 0, code: 'network_error', retryable: true });
  });

  it('sends the bearer token and Idempotency-Key, never cookies', async () => {
    let seen: RequestInit | undefined;
    await callApi(
      {
        origin,
        fetch: async (_url, init) => {
          seen = init;
          return new Response(null, { status: 204 });
        },
      },
      { method: 'POST', path: '/x', body: { a: 1 }, accessToken: 'tok', idempotencyKey: 'key-1' },
    );
    const headers = seen?.headers as Record<string, string>;
    expect(headers.authorization).toBe('Bearer tok');
    expect(headers['idempotency-key']).toBe('key-1');
    expect(seen?.credentials).toBe('omit');
    expect(seen?.redirect).toBe('error');
  });
});

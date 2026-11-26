/**
 * An in-memory stand-in for the /ext/v1 auth endpoints, for unit tests of the extension's auth
 * code. It mirrors the mock backend's rules (PKCE S256, single-use codes, rotating refresh tokens
 * with family revocation on reuse). The Python mock remains the reference for E2E tests.
 */
import type { Clock } from '../core/clock';
import { challengeFor } from './pkce';

interface Family {
  refresh: string;
  rotated: Set<string>;
  access: string;
  accessExpiresAt: number;
  revoked: boolean;
}

export interface FakeAuthBackend {
  fetch: (input: string, init?: RequestInit) => Promise<Response>;
  /** Answer the authorize step like the identity flow would: returns the redirect URL. */
  authorize(url: string): Promise<string>;
  calls: { path: string; body: unknown }[];
  revokeDevice(): void;
  families: Family[];
  failNext(status: number, code: string): void;
}

let counter = 0;
const token = (prefix: string) => `${prefix}-${(counter += 1).toString(36)}-${'x'.repeat(24)}`;

function json(status: number, body: unknown, problem = false): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': problem ? 'application/problem+json' : 'application/json' },
  });
}

const problem = (status: number, code: string) =>
  json(status, { type: `urn:autonoetic:problem:${code}`, title: 'x', status, code, retryable: status >= 500 }, true);

export function fakeAuthBackend(clock: Clock, origin = 'http://127.0.0.1:8790'): FakeAuthBackend {
  const codes = new Map<string, { challenge: string; redirect: string; used: boolean }>();
  const families: Family[] = [];
  const calls: { path: string; body: unknown }[] = [];
  let deviceRevoked = false;
  let forced: { status: number; code: string } | undefined;

  const issue = (family?: Family): Family => {
    const f = family ?? { refresh: '', rotated: new Set<string>(), access: '', accessExpiresAt: 0, revoked: false };
    if (family) f.rotated.add(f.refresh);
    f.refresh = token('refresh');
    f.access = token('access');
    f.accessExpiresAt = clock.now() + 900_000;
    if (!family) families.push(f);
    return f;
  };

  const tokenResponse = (f: Family) => ({
    access_token: f.access,
    token_type: 'Bearer',
    expires_in: 900,
    refresh_token: f.refresh,
    refresh_expires_in: 2_592_000,
    device_id: '7c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f',
    account_email: 'test.user@example.org',
  });

  return {
    calls,
    families,
    revokeDevice: () => {
      deviceRevoked = true;
    },
    failNext: (status, code) => {
      forced = { status, code };
    },
    async authorize(url: string) {
      const params = new URL(url).searchParams;
      const code = token('code');
      codes.set(code, {
        challenge: params.get('code_challenge') ?? '',
        redirect: params.get('redirect_uri') ?? '',
        used: false,
      });
      return `${params.get('redirect_uri')}?code=${code}&state=${params.get('state')}`;
    },
    async fetch(input: string, init?: RequestInit) {
      const path = input.replace(origin, '');
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : undefined;
      calls.push({ path, body });
      if (forced) {
        const f = forced;
        forced = undefined;
        return problem(f.status, f.code);
      }
      if (path === '/ext/v1/oauth/token' && body?.grant_type === 'authorization_code') {
        const entry = codes.get(String(body.code));
        const ok =
          entry &&
          !entry.used &&
          entry.redirect === body.redirect_uri &&
          entry.challenge === (await challengeFor(String(body.code_verifier)));
        if (!ok) return problem(400, 'validation_failed');
        entry.used = true;
        return json(200, tokenResponse(issue()));
      }
      if (path === '/ext/v1/oauth/token' && body?.grant_type === 'refresh_token') {
        const current = families.find((f) => f.refresh === body.refresh_token);
        const reused = families.find((f) => f.rotated.has(String(body.refresh_token)));
        if (reused) {
          reused.revoked = true;
          return problem(401, 'unauthenticated');
        }
        if (!current || current.revoked) return problem(401, 'unauthenticated');
        return json(200, tokenResponse(issue(current)));
      }
      if (path === '/ext/v1/oauth/revoke') {
        const f = families.find((x) => x.refresh === body?.refresh_token || x.rotated.has(String(body?.refresh_token)));
        if (f) f.revoked = true;
        return json(204, null);
      }
      const auth = new Headers(init?.headers).get('authorization')?.replace('Bearer ', '');
      const family = families.find((f) => f.access === auth && !f.revoked && f.accessExpiresAt > clock.now());
      if (!family) return problem(401, 'unauthenticated');
      if (deviceRevoked) return problem(403, 'device_revoked');
      if (path === '/ext/v1/devices/register-check') {
        return json(200, {
          device_id: '7c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f',
          status: 'active',
          server_time: new Date(clock.now()).toISOString(),
        });
      }
      return problem(404, 'not_found');
    },
  };
}

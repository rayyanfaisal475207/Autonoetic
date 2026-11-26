import { beforeEach, describe, expect, it } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ApiProblem } from '../api/http';
import { FakeClock, MINUTE } from '../core/clock';
import { closeDb, local, session } from '../storage';
import { AuthError, AuthService, type SignOutReason } from './service';
import { challengeFor, createState, createVerifier } from './pkce';
import { fakeAuthBackend, type FakeAuthBackend } from './testing';

const ORIGIN = 'http://127.0.0.1:8790';
const REDIRECT = 'https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/cb';
const INSTALL = '3f2b8c1e-5d4a-4e6f-9a7b-1c2d3e4f5a6b';

let clock: FakeClock;
let backend: FakeAuthBackend;
let signedOut: SignOutReason[];

function service(launch?: (url: string) => Promise<string | undefined>): AuthService {
  return new AuthService({
    api: { origin: ORIGIN, fetch: (input, init) => backend.fetch(input, init) },
    clock,
    identity: {
      redirectUrl: (path) => `https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/${path}`,
      launchWebAuthFlow: launch ?? ((url) => backend.authorize(url)),
    },
    extVersion: '0.1.0',
    installId: async () => INSTALL,
    onSignedOut: (reason) => {
      signedOut.push(reason);
    },
  });
}

beforeEach(async () => {
  fakeBrowser.reset();
  await closeDb();
  clock = new FakeClock('2026-12-01T10:00:00Z');
  backend = fakeAuthBackend(clock, ORIGIN);
  signedOut = [];
});

describe('PKCE', () => {
  it('matches the RFC 7636 appendix B test vector', async () => {
    // Also confirmed independently with Node: createHash('sha256').update(v).digest('base64url').
    expect(await challengeFor('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk')).toBe(
      'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
    );
  });

  it('creates 43-character base64url verifiers and unique states', () => {
    const verifiers = new Set(Array.from({ length: 50 }, createVerifier));
    expect(verifiers.size).toBe(50);
    for (const v of verifiers) expect(v).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(createState()).not.toBe(createState());
  });
});

describe('sign-in', () => {
  it('stores the refresh token locally, the access token per session, and shows the account', async () => {
    const auth = service();
    expect(await auth.signIn()).toEqual({ signedIn: true, accountEmail: 'test.user@example.org' });
    const stored = await local.get('auth');
    expect(stored?.refreshToken).toMatch(/^refresh-/);
    expect((await session.get('accessToken'))?.token).toMatch(/^access-/);
    const tokenCall = backend.calls.find((c) => c.path === '/ext/v1/oauth/token')?.body as Record<string, string>;
    expect(tokenCall).toMatchObject({
      grant_type: 'authorization_code',
      redirect_uri: REDIRECT,
      install_id: INSTALL,
      contract_version: '1.0.0',
    });
    expect(tokenCall).not.toHaveProperty('user_id');
    expect(tokenCall).not.toHaveProperty('tenant_id');
  });

  it('refuses a response whose state does not match', async () => {
    const auth = service(async (url) => (await backend.authorize(url)).replace(/state=[^&]+/, 'state=forged'));
    await expect(auth.signIn()).rejects.toMatchObject({ code: 'state_mismatch' });
    expect(await local.get('auth')).toBeUndefined();
    expect(backend.calls.filter((c) => c.path === '/ext/v1/oauth/token')).toEqual([]);
  });

  it.each([
    ['the user closes the window', async () => Promise.reject(new Error('The user did not approve access.'))],
    ['no URL comes back', async () => undefined],
    ['the redirect goes elsewhere', async () => 'https://evil.example/cb?code=x&state=y'],
  ])('reports a cancelled flow when %s', async (_name, launch) => {
    await expect(service(launch as never).signIn()).rejects.toMatchObject({ code: 'flow_cancelled' });
  });

  it('reports a denied sign-in', async () => {
    const auth = service(async (url) => `${REDIRECT}?error=access_denied&state=${new URL(url).searchParams.get('state')}`);
    await expect(auth.signIn()).rejects.toMatchObject({ code: 'denied' });
  });
});

describe('tokens', () => {
  it('reuses a fresh access token and refreshes it shortly before expiry', async () => {
    const auth = service();
    await auth.signIn();
    const first = await auth.accessToken();
    clock.advance(13 * MINUTE);
    expect(await auth.accessToken()).toBe(first);
    clock.advance(1.5 * MINUTE); // inside the 60 s skew
    const second = await auth.accessToken();
    expect(second).not.toBe(first);
    expect(backend.families[0]?.rotated.size).toBe(1);
  });

  it('shares one refresh between concurrent callers (no accidental reuse)', async () => {
    const auth = service();
    await auth.signIn();
    clock.advance(16 * MINUTE);
    const tokens = await Promise.all([auth.accessToken(), auth.accessToken(), auth.accessToken()]);
    expect(new Set(tokens).size).toBe(1);
    expect(backend.calls.filter((c) => (c.body as { grant_type?: string })?.grant_type === 'refresh_token')).toHaveLength(1);
    expect(backend.families[0]?.revoked).toBe(false);
  });

  it('signs out when the refresh token was reused elsewhere', async () => {
    const auth = service();
    await auth.signIn();
    const stolen = (await local.get('auth'))!.refreshToken;
    clock.advance(16 * MINUTE);
    await auth.accessToken(); // rotates; `stolen` is now an old token
    await local.update('auth', (a) => ({ ...a!, refreshToken: stolen }));
    await session.remove('accessToken');
    await expect(auth.accessToken()).rejects.toMatchObject({ code: 'signed_out' });
    expect(await local.get('auth')).toBeUndefined();
    expect(signedOut).toEqual(['expired']);
  });
});

describe('authorized calls', () => {
  it('refreshes and retries once on 401', async () => {
    const auth = service();
    await auth.signIn();
    backend.failNext(401, 'unauthenticated');
    await expect(auth.connectionTest()).resolves.toMatchObject({ status: 'active' });
    expect(backend.calls.filter((c) => c.path === '/ext/v1/devices/register-check')).toHaveLength(2);
  });

  it('signs out and reports the reason when the device is revoked', async () => {
    const auth = service();
    await auth.signIn();
    backend.revokeDevice();
    await expect(auth.connectionTest()).rejects.toMatchObject({ status: 403, code: 'device_revoked' });
    expect(await local.get('auth')).toBeUndefined();
    expect(await session.get('accessToken')).toBeUndefined();
    expect(signedOut).toEqual(['device_revoked']);
  });

  it('keeps credentials on network or server errors', async () => {
    const auth = service();
    await auth.signIn();
    backend.failNext(503, 'service_unavailable');
    await expect(auth.connectionTest()).rejects.toBeInstanceOf(ApiProblem);
    expect(await local.get('auth')).toBeDefined();
    expect(signedOut).toEqual([]);
  });
});

describe('sign-out', () => {
  it('revokes the token family and forgets everything locally', async () => {
    const auth = service();
    await auth.signIn();
    await auth.signOut();
    expect(backend.families[0]?.revoked).toBe(true);
    expect(await local.get('auth')).toBeUndefined();
    expect(await auth.status()).toEqual({ signedIn: false });
    expect(signedOut).toEqual(['user']);
  });

  it('still forgets local credentials when the backend cannot be reached', async () => {
    const auth = service();
    await auth.signIn();
    const offline = new AuthService({
      api: { origin: ORIGIN, fetch: () => Promise.reject(new TypeError('Failed to fetch')) },
      clock,
      identity: { redirectUrl: () => REDIRECT, launchWebAuthFlow: async () => undefined },
      extVersion: '0.1.0',
      installId: async () => INSTALL,
    });
    await offline.signOut();
    expect(await local.get('auth')).toBeUndefined();
  });

  it('an AuthError is a plain, typed error', () => {
    expect(new AuthError('signed_out', 'x')).toBeInstanceOf(Error);
  });
});

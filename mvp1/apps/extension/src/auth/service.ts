/**
 * Sign-in, tokens and sign-out (plan module M07; extension spec §5 step 2, §20, §22).
 *
 * - Sign-in: PKCE (S256) authorization-code flow through chrome.identity.launchWebAuthFlow.
 *   The `state` returned with the code must match the one sent, or the attempt is refused.
 * - The access token (15 min) lives only in chrome.storage.session; the rotating refresh token
 *   in chrome.storage.local. Neither is ever returned to a UI page.
 * - Refresh is single-flight: concurrent callers share one refresh, because two refreshes with
 *   the same token would look like token theft and make the backend revoke the whole family.
 * - A 401 refreshes once and retries once. A failed refresh, a revoked device (403
 *   device_revoked) or withdrawn consent (403 consent_withdrawn) signs the extension out.
 * - The user and tenant are never sent by the extension: the backend derives them from the token.
 */
import { assertValid, EXT_CONTRACT_VERSION, validators, type RegisterCheckResponse, type TokenResponse } from '../contract';
import { ApiProblem, callApi, type ApiDeps, type ApiRequest, type ApiResponse } from '../api/http';
import type { Clock } from '../core/clock';
import { local, session } from '../storage';
import { challengeFor, createState, createVerifier } from './pkce';

export const CLIENT_ID = 'autonoetic-extension';
export const REDIRECT_PATH = 'cb';
/** Refresh this long before the access token expires. */
const EXPIRY_SKEW_MS = 60_000;

export type SignOutReason = 'user' | 'expired' | 'device_revoked' | 'consent_withdrawn' | 'disconnect';

export type AuthErrorCode = 'flow_cancelled' | 'state_mismatch' | 'no_code' | 'denied' | 'signed_out';

export class AuthError extends Error {
  constructor(
    readonly code: AuthErrorCode,
    message: string,
  ) {
    super(message);
    this.name = 'AuthError';
  }
}

export interface IdentityApi {
  redirectUrl(path: string): string;
  launchWebAuthFlow(url: string, interactive: boolean): Promise<string | undefined>;
}

export interface AuthDeps {
  api: ApiDeps;
  clock: Clock;
  identity: IdentityApi;
  extVersion: string;
  installId: () => Promise<string>;
  /** Called after local credentials are cleared (stop collection, purge the queue, ...). */
  onSignedOut?: (reason: SignOutReason) => Promise<void> | void;
}

export interface AccountView {
  signedIn: boolean;
  accountEmail?: string;
}

export class AuthService {
  private refreshing: Promise<string> | undefined;

  constructor(private readonly deps: AuthDeps) {}

  async status(): Promise<AccountView> {
    const auth = await local.get('auth');
    return auth ? { signedIn: true, accountEmail: auth.accountEmail } : { signedIn: false };
  }

  /** Run the sign-in flow. Resolves to the account shown to the user to confirm it is theirs. */
  async signIn(): Promise<AccountView> {
    const verifier = createVerifier();
    const state = createState();
    const redirectUri = this.deps.identity.redirectUrl(REDIRECT_PATH);
    const authorize = new URL(`${this.deps.api.origin}/ext/v1/oauth/authorize`);
    authorize.search = new URLSearchParams({
      response_type: 'code',
      client_id: CLIENT_ID,
      redirect_uri: redirectUri,
      code_challenge: await challengeFor(verifier),
      code_challenge_method: 'S256',
      state,
    }).toString();

    let responseUrl: string | undefined;
    try {
      responseUrl = await this.deps.identity.launchWebAuthFlow(authorize.toString(), true);
    } catch {
      throw new AuthError('flow_cancelled', 'sign-in was cancelled or could not open');
    }
    if (!responseUrl || !responseUrl.startsWith(redirectUri)) {
      throw new AuthError('flow_cancelled', 'sign-in did not return to the extension');
    }
    const returned = new URL(responseUrl).searchParams;
    if (returned.get('state') !== state) {
      throw new AuthError('state_mismatch', 'the sign-in response does not belong to this attempt');
    }
    if (returned.get('error')) throw new AuthError('denied', 'sign-in was refused');
    const code = returned.get('code');
    if (!code) throw new AuthError('no_code', 'sign-in returned no authorization code');

    const body = assertValid(
      validators.validateTokenRequest,
      {
        grant_type: 'authorization_code',
        code,
        code_verifier: verifier,
        redirect_uri: redirectUri,
        install_id: await this.deps.installId(),
        ext_version: this.deps.extVersion,
        contract_version: EXT_CONTRACT_VERSION,
      },
      'TokenRequest',
    );
    const { data } = await callApi(this.deps.api, {
      method: 'POST',
      path: '/ext/v1/oauth/token',
      body,
      validate: validators.validateTokenResponse,
    });
    await this.store(data as TokenResponse);
    return this.status();
  }

  /** A valid access token, refreshing it (once, shared) when it is about to expire. */
  async accessToken(): Promise<string> {
    const current = await session.get('accessToken');
    if (current && current.expiresAt - EXPIRY_SKEW_MS > this.deps.clock.now()) return current.token;
    return this.refresh();
  }

  private refresh(): Promise<string> {
    this.refreshing ??= this.doRefresh().finally(() => {
      this.refreshing = undefined;
    });
    return this.refreshing;
  }

  private async doRefresh(): Promise<string> {
    const auth = await local.get('auth');
    if (!auth) throw new AuthError('signed_out', 'not signed in');
    const body = assertValid(
      validators.validateTokenRequest,
      { grant_type: 'refresh_token', refresh_token: auth.refreshToken, install_id: await this.deps.installId() },
      'TokenRequest',
    );
    try {
      const { data } = await callApi(this.deps.api, {
        method: 'POST',
        path: '/ext/v1/oauth/token',
        body,
        validate: validators.validateTokenResponse,
      });
      const tokens = data as TokenResponse;
      await this.store(tokens);
      return tokens.access_token;
    } catch (error) {
      if (error instanceof ApiProblem && error.status === 401) {
        await this.clear('expired');
        throw new AuthError('signed_out', 'the session ended; sign in again');
      }
      throw error;
    }
  }

  private async store(tokens: TokenResponse): Promise<void> {
    await local.set('auth', {
      refreshToken: tokens.refresh_token,
      deviceId: tokens.device_id,
      accountEmail: tokens.account_email,
    });
    await session.set('accessToken', {
      token: tokens.access_token,
      expiresAt: this.deps.clock.now() + tokens.expires_in * 1000,
    });
  }

  /**
   * Call an authenticated endpoint. Refreshes and retries once on 401; signs out on a revoked
   * device or withdrawn consent. Other problems are rethrown for the caller to classify.
   */
  async authorized<T>(request: Omit<ApiRequest<T>, 'accessToken'>): Promise<ApiResponse<T>> {
    try {
      return await callApi(this.deps.api, { ...request, accessToken: await this.accessToken() });
    } catch (error) {
      if (!(error instanceof ApiProblem)) throw error;
      if (error.status === 401) {
        await session.remove('accessToken');
        try {
          return await callApi(this.deps.api, { ...request, accessToken: await this.refresh() });
        } catch (retryError) {
          if (retryError instanceof ApiProblem && retryError.status === 401) {
            await this.clear('expired');
            throw new AuthError('signed_out', 'the session ended; sign in again');
          }
          await this.handleRevocation(retryError);
          throw retryError;
        }
      }
      await this.handleRevocation(error);
      throw error;
    }
  }

  private async handleRevocation(error: unknown): Promise<void> {
    if (!(error instanceof ApiProblem) || error.status !== 403) return;
    if (error.code === 'device_revoked') await this.clear('device_revoked');
    if (error.code === 'consent_withdrawn') await this.clear('consent_withdrawn');
  }

  /** The onboarding connection test (extension spec §5 step 6). */
  async connectionTest(): Promise<RegisterCheckResponse> {
    const { data } = await this.authorized({
      method: 'POST',
      path: '/ext/v1/devices/register-check',
      body: {},
      validate: validators.validateRegisterCheckResponse,
    });
    return data as RegisterCheckResponse;
  }

  /** Sign out: revoke the token family on the backend (best effort), then forget it locally. */
  async signOut(reason: SignOutReason = 'user'): Promise<void> {
    const auth = await local.get('auth');
    if (auth) {
      try {
        await callApi(this.deps.api, {
          method: 'POST',
          path: '/ext/v1/oauth/revoke',
          body: assertValid(
            validators.validateRevokeRequest,
            { refresh_token: auth.refreshToken, install_id: await this.deps.installId() },
            'RevokeRequest',
          ),
        });
      } catch {
        // Offline or already revoked: local credentials are cleared regardless.
      }
    }
    await this.clear(reason);
  }

  private async clear(reason: SignOutReason): Promise<void> {
    this.refreshing = undefined;
    await local.remove('auth');
    await session.remove('accessToken');
    await this.deps.onSignedOut?.(reason);
  }
}

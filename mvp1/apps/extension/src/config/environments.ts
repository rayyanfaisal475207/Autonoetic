/**
 * Build environments and the Autonoetic API origin for each one.
 *
 * The API origin is the only per-environment value in the bundle. It must never hold a secret.
 * This module is pure so that both `wxt.config.ts` (Node, at build time) and tests can use it.
 *
 * WXT build modes map to environments:
 *
 *   development (wxt dev server) -> local
 *   production  (plain wxt build) -> local
 *   staging     (--mode staging)  -> staging
 *   pilot       (--mode pilot)    -> pilot
 *
 *   local   -> the local mock backend (mvp1/tools/mock-ext-backend) unless overridden
 *   staging -> must be supplied through AUTONOETIC_API_ORIGIN (https)
 *   pilot   -> must be supplied through AUTONOETIC_API_ORIGIN (https)
 */

export const ENVIRONMENTS = ['local', 'staging', 'pilot'] as const;
export type Environment = (typeof ENVIRONMENTS)[number];

const MODE_TO_ENVIRONMENT: Readonly<Record<string, Environment>> = {
  development: 'local',
  production: 'local',
  staging: 'staging',
  pilot: 'pilot',
};

/** Default origin of the mock extension backend (plan M03). */
export const DEFAULT_LOCAL_API_ORIGIN = 'http://127.0.0.1:8790';

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]']);

/** Map a WXT build mode to an environment. Unknown modes are an error, never a silent default. */
export function environmentForMode(mode: string): Environment {
  const environment = MODE_TO_ENVIRONMENT[mode];
  if (environment === undefined) {
    throw new Error(
      `Unknown build mode ${JSON.stringify(mode)}; expected one of ${Object.keys(MODE_TO_ENVIRONMENT).join(', ')}`,
    );
  }
  return environment;
}

/**
 * Validate an API origin for an environment and return it in canonical `scheme://host[:port]` form.
 *
 * - It must be an origin only: no path, query, fragment or credentials.
 * - Staging and pilot must use https.
 * - Local may use http only on a loopback host.
 */
export function validateApiOrigin(environment: Environment, value: string): string {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error(`API origin for ${environment} is not a valid URL: ${JSON.stringify(value)}`);
  }
  if (url.username !== '' || url.password !== '') {
    throw new Error(`API origin for ${environment} must not contain credentials`);
  }
  if ((url.pathname !== '/' && url.pathname !== '') || url.search !== '' || url.hash !== '') {
    throw new Error(`API origin for ${environment} must be an origin only (no path, query or fragment)`);
  }
  if (url.protocol === 'https:') {
    return url.origin;
  }
  if (url.protocol === 'http:' && environment === 'local' && LOOPBACK_HOSTS.has(url.hostname)) {
    return url.origin;
  }
  throw new Error(
    environment === 'local'
      ? `API origin for local builds must be https, or http on a loopback host; got ${url.origin}`
      : `API origin for ${environment} must use https; got ${url.origin}`,
  );
}

/**
 * Resolve the API origin for a WXT build mode. `override` is the AUTONOETIC_API_ORIGIN environment
 * variable.
 */
export function resolveApiOrigin(mode: string, override: string | undefined): string {
  const environment = environmentForMode(mode);
  const value = override?.trim();
  if (value) {
    return validateApiOrigin(environment, value);
  }
  if (environment === 'local') {
    return DEFAULT_LOCAL_API_ORIGIN;
  }
  throw new Error(
    `AUTONOETIC_API_ORIGIN must be set (https origin) to build the ${environment} extension`,
  );
}

/** Default origin of the web app in local development (its memory and identity pages). */
export const DEFAULT_LOCAL_WEB_APP_ORIGIN = 'http://localhost:3000';

/**
 * Resolve the web app origin, used only for links to its memory and identity pages when the
 * backend does not serve those reviews yet (D04 fallback). `override` is the
 * AUTONOETIC_WEB_APP_ORIGIN environment variable. Without it, local builds use the local web app
 * and other builds assume the web app is served from the API origin.
 */
export function resolveWebAppOrigin(mode: string, override: string | undefined, apiOrigin: string): string {
  const environment = environmentForMode(mode);
  const value = override?.trim();
  if (value) return validateApiOrigin(environment, value);
  return environment === 'local' ? DEFAULT_LOCAL_WEB_APP_ORIGIN : apiOrigin;
}

/**
 * Chrome host-permission match pattern for an origin. Match patterns do not carry a port, and a
 * pattern without a port matches every port on that host.
 */
export function hostPermissionFor(origin: string): string {
  const url = new URL(origin);
  return `${url.protocol}//${url.hostname}/*`;
}

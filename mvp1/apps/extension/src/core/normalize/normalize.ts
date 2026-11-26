/**
 * URL normalization rule set `norm_v1` and page classification (plan module M11).
 *
 * Goal: one stable identity per page (`url_id`) without merging pages that really differ, and
 * without carrying secrets in URLs. The rules, applied in order:
 *
 *  1. Only http and https are supported. Everything else (chrome:, chrome-extension:, about:,
 *     file:, view-source:, data:, blob:, devtools:, ...) and the Chrome Web Store are
 *     "unsupported", which the privacy gate treats as private.
 *  2. Scheme and host lower-case, hosts in punycode, default ports dropped (WHATWG URL).
 *  3. User info (user:pass@) removed.
 *  4. Fragment removed, except SPA routes starting "#/" or "#!/".
 *  5. Tracking parameters removed: utm_*, gclid, fbclid, msclkid, mc_cid, mc_eid, igshid, ref_src.
 *  6. Sensitive parameters (names containing token, auth, session, code, state, password,
 *     passwd, key, secret, signature or sig), in the query or in an SPA route: the page becomes
 *     "sensitive_url", is capped at metadata-only, and its URL is cut to origin + path.
 *  7. Remaining parameters sorted by name (stable for repeats); percent-encodings of unreserved
 *     characters decoded and other percent-encodings upper-cased.
 *  8. Trailing slashes removed, except the root path.
 *  9. "www." is kept (it can be a different site); site rules match the registrable domain.
 * 10. A URL longer than 2048 characters loses its query; if still too long it is unsupported.
 *
 * Always classify from the raw tab URL. A sensitive URL's reduced form no longer shows why it was
 * sensitive (normalizing it again gives "normal"), so a stored normalized URL must never be used
 * to decide a page's class or privacy cap.
 *
 * Changing any rule changes page identities: bump NORMALIZATION_VERSION and keep the golden table
 * (tests/golden/urls.json) in step.
 */
import { getDomain } from 'tldts';

export const NORMALIZATION_VERSION = 'norm_v1';
export const MAX_URL_LENGTH = 2048;

const TRACKING_PARAMS = new Set(['gclid', 'fbclid', 'msclkid', 'mc_cid', 'mc_eid', 'igshid', 'ref_src']);
const SENSITIVE_PARTS = ['token', 'auth', 'session', 'code', 'state', 'password', 'passwd', 'key', 'secret', 'signature', 'sig'];
const WEB_STORE_HOSTS = new Set(['chromewebstore.google.com']);

export type PageClass = 'normal' | 'pdf_viewer' | 'sensitive_url' | 'unsupported';

export type NormalizedPage =
  | { supported: false; pageClass: 'unsupported'; reason: string }
  | {
      supported: true;
      pageClass: Exclude<PageClass, 'unsupported'>;
      normalizedUrl: string;
      host: string;
      /** Site rules match this (and its subdomains). For IPs and localhost it is the host. */
      registrableDomain: string;
      /** The strictest level this page may have, whatever the rules say; null = no cap. */
      privacyCap: 'metadata_only' | null;
    };

const UNRESERVED = /[A-Za-z0-9\-._~]/;

/**
 * Decode percent-encoded unreserved characters; upper-case the hex of every other one; and encode
 * a "%" that does not start a valid escape as "%25" (RFC 3986). The last rule keeps the function
 * idempotent: without it, "%%32D" would decode to "%2D" and then, on a second pass, to "-".
 */
export function normalizePercentEncoding(value: string): string {
  return value.replace(/%([0-9a-fA-F]{2})|%/g, (_match, hex: string | undefined) => {
    if (hex === undefined) return '%25';
    const char = String.fromCharCode(parseInt(hex, 16));
    return UNRESERVED.test(char) ? char : `%${hex.toUpperCase()}`;
  });
}

function decodeName(raw: string): string {
  try {
    return decodeURIComponent(raw.replace(/\+/g, ' ')).toLowerCase();
  } catch {
    return raw.toLowerCase();
  }
}

export function isTrackingParam(name: string): boolean {
  return name.startsWith('utm_') || TRACKING_PARAMS.has(name);
}

export function isSensitiveParam(name: string): boolean {
  return SENSITIVE_PARTS.some((part) => name.includes(part));
}

interface Param {
  raw: string;
  name: string;
}

function parseQuery(query: string): Param[] {
  return query
    .split('&')
    .filter((piece) => piece !== '')
    .map((piece) => {
      const raw = normalizePercentEncoding(piece);
      const eq = raw.indexOf('=');
      return { raw, name: decodeName(eq === -1 ? raw : raw.slice(0, eq)) };
    });
}

function registrableDomainOf(host: string): string {
  // IPs, IPv6 literals and single-label hosts such as localhost have no registrable domain.
  return getDomain(host, { allowPrivateDomains: true }) ?? host;
}

function isWebStore(url: URL): boolean {
  if (WEB_STORE_HOSTS.has(url.hostname)) return true;
  return url.hostname === 'chrome.google.com' && url.pathname.startsWith('/webstore');
}

function stripTrailingSlashes(path: string): string {
  const stripped = path.replace(/\/+$/, '');
  return stripped === '' ? '/' : stripped;
}

/** Apply norm_v1 to a raw tab URL. Never throws. */
export function normalizeUrl(raw: string): NormalizedPage {
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return { supported: false, pageClass: 'unsupported', reason: 'not a valid URL' };
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    return { supported: false, pageClass: 'unsupported', reason: `scheme ${url.protocol}` };
  }
  if (url.hostname === '') {
    return { supported: false, pageClass: 'unsupported', reason: 'no host' };
  }
  if (isWebStore(url)) {
    return { supported: false, pageClass: 'unsupported', reason: 'Chrome Web Store' };
  }

  const origin = `${url.protocol}//${url.host}`; // drops user info; keeps a non-default port
  const path = stripTrailingSlashes(normalizePercentEncoding(url.pathname));

  // SPA routes in the fragment are page identity; any other fragment is not.
  const hash = url.hash;
  const route = hash.startsWith('#/') || hash.startsWith('#!/') ? normalizePercentEncoding(hash) : '';
  const routeQuery = route.includes('?') ? route.slice(route.indexOf('?') + 1) : '';

  const params = parseQuery(url.search.slice(1));
  const sensitive =
    params.some((p) => isSensitiveParam(p.name)) || parseQuery(routeQuery).some((p) => isSensitiveParam(p.name));

  const pdf = /\.pdf$/i.test(url.pathname);
  const host = url.hostname;
  const registrableDomain = registrableDomainOf(host);

  if (sensitive) {
    const reduced = `${origin}${path}`;
    if (reduced.length > MAX_URL_LENGTH) {
      return { supported: false, pageClass: 'unsupported', reason: 'URL too long' };
    }
    return {
      supported: true,
      pageClass: 'sensitive_url',
      normalizedUrl: reduced,
      host,
      registrableDomain,
      privacyCap: 'metadata_only',
    };
  }

  const kept = params
    .filter((p) => !isTrackingParam(p.name))
    .map((p, index) => ({ ...p, index }))
    .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : a.index - b.index));
  const query = kept.length > 0 ? `?${kept.map((p) => p.raw).join('&')}` : '';

  let normalizedUrl = `${origin}${path}${query}${route}`;
  if (normalizedUrl.length > MAX_URL_LENGTH) normalizedUrl = `${origin}${path}`;
  if (normalizedUrl.length > MAX_URL_LENGTH) {
    return { supported: false, pageClass: 'unsupported', reason: 'URL too long' };
  }
  return {
    supported: true,
    pageClass: pdf ? 'pdf_viewer' : 'normal',
    normalizedUrl,
    host,
    registrableDomain,
    privacyCap: pdf ? 'metadata_only' : null,
  };
}

/** `sha256:<hex>` of the normalized URL. Never call it for a private or unsupported page. */
export async function urlId(normalizedUrl: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(normalizedUrl));
  const hex = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
  return `sha256:${hex}`;
}

/**
 * Turning what a user types in settings into rule patterns (plan module M14).
 *
 * - Site: "example.com", "docs.example.com" or any URL on the site -> its host, lower-case
 *   (subdomains are covered by the rule). A bare public suffix such as "co.uk" is refused.
 * - Page: an http(s) URL -> its norm_v1 normalized form (so tracking parameters are ignored).
 */
import { getDomain } from 'tldts';
import { normalizeUrl } from '../core/normalize';

export type PatternResult = { ok: true; pattern: string } | { ok: false; error: string };

export function sitePattern(input: string): PatternResult {
  const value = input.trim();
  if (value === '') return { ok: false, error: 'Enter a site, for example example.com.' };
  let host: string;
  try {
    host = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? value : `https://${value}`).hostname.toLowerCase();
  } catch {
    return { ok: false, error: 'That is not a valid site name.' };
  }
  if (!host.includes('.') && host !== 'localhost') return { ok: false, error: 'That is not a valid site name.' };
  const isIp = /^\d+\.\d+\.\d+\.\d+$/.test(host) || host.startsWith('[');
  if (!isIp && host !== 'localhost' && getDomain(host, { allowPrivateDomains: true }) === null) {
    return { ok: false, error: 'Enter a whole site name, not just an ending like co.uk.' };
  }
  return { ok: true, pattern: host };
}

export function pagePattern(input: string): PatternResult {
  const page = normalizeUrl(input.trim());
  if (!page.supported) return { ok: false, error: 'Enter a full web address starting with https:// or http://.' };
  return { ok: true, pattern: page.normalizedUrl };
}

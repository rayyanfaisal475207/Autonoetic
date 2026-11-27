/**
 * Deletion scopes (plan module M26; extension spec §17). Pure.
 *
 *   item    one page (url_id)
 *   site    a site and its subdomains (domain)
 *   period  every session that overlaps [from, to]
 *   all     everything
 */
import type { DeletionRequest } from '../contract';
import { toIso } from '../core/clock';
import type { ActivityRecord } from '../storage';

export type DeletionTarget =
  | { scope: 'item'; urlId: string }
  | { scope: 'site'; domain: string }
  | { scope: 'period'; from: number; to: number }
  | { scope: 'all' };

const HOST = /^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$/;

/** "https://Docs.Example.com/x" or "docs.example.com" → "docs.example.com"; null if not a host. */
export function normalizeDomain(input: string): string | null {
  let value = input.trim().toLowerCase();
  if (!value) return null;
  try {
    if (value.includes('://')) value = new URL(value).hostname;
  } catch {
    return null;
  }
  value = value.replace(/\/.*$/, '').replace(/:\d+$/, '').replace(/\.$/, '');
  return HOST.test(value) ? value : null;
}

export function matches(record: ActivityRecord, target: DeletionTarget): boolean {
  switch (target.scope) {
    case 'item':
      return record.url_id === target.urlId;
    case 'site':
      return record.domain === target.domain || record.domain.endsWith(`.${target.domain}`);
    case 'period':
      return record.first_observed_at <= target.to && record.last_observed_at >= target.from;
    case 'all':
      return true;
  }
}

/** The contract's request for a target. Each scope carries only its own fields. */
export function requestFor(target: DeletionTarget, requestId: string, now: number, contentVersionId?: string): DeletionRequest {
  const base = { request_id: requestId, requested_at: toIso(now), scope: target.scope };
  switch (target.scope) {
    case 'item':
      return { ...base, url_id: target.urlId, ...(contentVersionId ? { content_version_id: contentVersionId } : {}) };
    case 'site':
      return { ...base, domain: target.domain };
    case 'period':
      return { ...base, period_start: toIso(target.from), period_end: toIso(target.to) };
    case 'all':
      return base;
  }
}

/** A short label for the deletion list. Never a URL. */
export function describeTarget(target: DeletionTarget): string {
  switch (target.scope) {
    case 'item':
      return 'One page';
    case 'site':
      return `Everything from ${target.domain}`;
    case 'period':
      return `Everything from ${new Date(target.from).toLocaleDateString()} to ${new Date(target.to).toLocaleDateString()}`;
    case 'all':
      return 'Everything';
  }
}

export function validTarget(target: DeletionTarget): boolean {
  switch (target.scope) {
    case 'item':
      return /^sha256:[0-9a-f]{64}$/.test(target.urlId);
    case 'site':
      return normalizeDomain(target.domain) === target.domain;
    case 'period':
      return Number.isFinite(target.from) && Number.isFinite(target.to) && target.from < target.to;
    case 'all':
      return true;
  }
}

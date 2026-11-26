/**
 * Privacy rule engine: the local hard gate (plan module M12; extension spec §7, §7.1;
 * invariants INV-2, INV-6).
 *
 * For every page it decides private / metadata_only / full before anything is scored, stored or
 * sent. Precedence, the first step that applies wins (extension spec §7.1):
 *
 *   0. The page is unsupported (chrome:, file:, the Web Store, ...)  -> private
 *   1. Collection is paused                                           -> private
 *   2. An explicit private PAGE rule                                  -> private
 *   3. An explicit private SITE rule, or a starter-list category      -> private
 *   4. An explicit page or site METADATA-ONLY rule                    -> metadata_only
 *   5. An explicit page or site FULL rule                             -> full
 *   6. The user's default mode for unmatched sites
 *
 * Then the page's own cap applies: sensitive URLs and PDFs are never above metadata_only.
 * At one step the more restrictive rule wins, which the order above already guarantees.
 * Relevance, scores and the backend never take part: nothing here can be loosened by them.
 */
import type { NormalizedPage } from '../normalize';
import { matchStarterList, type StarterCategory } from './starter-list';

export type PrivacyLevel = 'private' | 'metadata_only' | 'full';
export type RuleScope = 'site' | 'page';

export interface PrivacyRule {
  id: string;
  scope: RuleScope;
  /** Site rules: a host or registrable domain (matches it and its subdomains). Page rules: a normalized URL. */
  pattern: string;
  level: PrivacyLevel;
  origin: 'user' | 'sensitive_default';
  author: 'extension' | 'web_app';
  updatedAt: number;
}

export interface PrivacyInputs {
  paused: boolean;
  rules: readonly PrivacyRule[];
  ruleVersion: number;
  defaultMode: 'metadata_only' | 'full';
  starterCategories: readonly StarterCategory[];
  /** Sites the user exempted from the starter list (host or registrable domain). */
  starterExemptions: readonly string[];
}

export type DecisionReason =
  | 'unsupported'
  | 'paused'
  | 'private_page_rule'
  | 'private_site_rule'
  | 'starter_list'
  | 'metadata_rule'
  | 'full_rule'
  | 'default';

export interface Decision {
  level: PrivacyLevel;
  reason: DecisionReason;
  /** Contract `privacy_rule_ref`: which kind of rule decided, and the rule-set version. */
  ruleRef: { scope: 'site' | 'page' | 'default'; rule_version: number };
  ruleId?: string;
  category?: StarterCategory;
  /** True when a full decision was lowered by the page's cap (sensitive URL, PDF). */
  capped: boolean;
}

const RANK: Record<PrivacyLevel, number> = { full: 0, metadata_only: 1, private: 2 };

/** True if `a` is at least as restrictive as `b`. */
export function atLeastAsRestrictive(a: PrivacyLevel, b: PrivacyLevel): boolean {
  return RANK[a] >= RANK[b];
}

export function siteMatches(host: string, pattern: string): boolean {
  const h = host.toLowerCase();
  const p = pattern.toLowerCase();
  return h === p || h.endsWith(`.${p}`);
}

function matching(rules: readonly PrivacyRule[], page: Extract<NormalizedPage, { supported: true }>) {
  return {
    page: rules.filter((r) => r.scope === 'page' && r.pattern === page.normalizedUrl),
    site: rules.filter((r) => r.scope === 'site' && siteMatches(page.host, r.pattern)),
  };
}

function decided(
  level: PrivacyLevel,
  reason: DecisionReason,
  scope: 'site' | 'page' | 'default',
  inputs: PrivacyInputs,
  extra: Partial<Decision> = {},
): Decision {
  return { level, reason, ruleRef: { scope, rule_version: inputs.ruleVersion }, capped: false, ...extra };
}

function applyCap(decision: Decision, page: Extract<NormalizedPage, { supported: true }>): Decision {
  if (page.privacyCap && decision.level === 'full') {
    return { ...decision, level: page.privacyCap, capped: true };
  }
  return decision;
}

/** Most specific first: a page rule before a site rule, then the longer (more specific) site. */
function bySpecificity(a: PrivacyRule, b: PrivacyRule): number {
  if (a.scope !== b.scope) return a.scope === 'page' ? -1 : 1;
  return b.pattern.length - a.pattern.length;
}

export function decide(page: NormalizedPage, inputs: PrivacyInputs): Decision {
  if (!page.supported) return decided('private', 'unsupported', 'default', inputs);
  if (inputs.paused) return decided('private', 'paused', 'default', inputs);

  const { page: pageRules, site: siteRules } = matching(inputs.rules, page);

  const privatePage = pageRules.find((r) => r.level === 'private');
  if (privatePage) return decided('private', 'private_page_rule', 'page', inputs, { ruleId: privatePage.id });

  const privateSite = siteRules.filter((r) => r.level === 'private').sort(bySpecificity)[0];
  if (privateSite) return decided('private', 'private_site_rule', 'site', inputs, { ruleId: privateSite.id });

  const exempt = inputs.starterExemptions.some((pattern) => siteMatches(page.host, pattern));
  const path = new URL(page.normalizedUrl).pathname;
  const category = exempt ? null : matchStarterList({ host: page.host, path }, inputs.starterCategories);
  if (category) return decided('private', 'starter_list', 'site', inputs, { category });

  const metadata = [...pageRules, ...siteRules].filter((r) => r.level === 'metadata_only').sort(bySpecificity)[0];
  if (metadata) return decided('metadata_only', 'metadata_rule', metadata.scope, inputs, { ruleId: metadata.id });

  const full = [...pageRules, ...siteRules].filter((r) => r.level === 'full').sort(bySpecificity)[0];
  if (full) return applyCap(decided('full', 'full_rule', full.scope, inputs, { ruleId: full.id }), page);

  return applyCap(decided(inputs.defaultMode, 'default', 'default', inputs), page);
}

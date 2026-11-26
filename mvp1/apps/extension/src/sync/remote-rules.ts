/**
 * Merging privacy rules that arrive from the web app (plan module M15; INV-6; main plan
 * "Configuration and rule synchronization": the more restrictive rule wins until the user decides).
 *
 * A remote change is applied automatically only if it makes the affected page or site at least as
 * restrictive as it is now. Anything that would loosen privacy, adding a more permissive rule or
 * removing a stricter one, is held as a pending change for the user to confirm in settings.
 */
import { atLeastAsRestrictive, type PrivacyLevel, type PrivacyRule } from '../core/privacy/engine';

export interface RemoteRule {
  rule_id: string;
  scope: 'site' | 'page';
  pattern_normalized: string;
  level: PrivacyLevel;
  origin: 'user' | 'sensitive_default';
  author: 'extension' | 'web_app';
  updated_at: string;
}

export type PendingChange =
  | { id: string; type: 'add'; rule: PrivacyRule; currentLevel: PrivacyLevel }
  | { id: string; type: 'remove'; rule: PrivacyRule; currentLevel: PrivacyLevel };

export interface MergePlan {
  apply: PrivacyRule[];
  remove: string[];
  pending: PendingChange[];
}

/** URL whose decision represents a rule's pattern, to compare levels. */
export function exampleUrlFor(scope: 'site' | 'page', pattern: string): string {
  return scope === 'page' ? pattern : `https://${pattern}/`;
}

export function toLocalRule(remote: RemoteRule, at: number): PrivacyRule {
  return {
    id: remote.rule_id,
    scope: remote.scope,
    pattern: remote.scope === 'site' ? remote.pattern_normalized.toLowerCase() : remote.pattern_normalized,
    level: remote.level,
    origin: remote.origin,
    author: 'web_app',
    updatedAt: Number.isFinite(Date.parse(remote.updated_at)) ? Date.parse(remote.updated_at) : at,
  };
}

/**
 * Plan the merge of a remote rule set into the local one.
 * `levelNow(url)` is the privacy level a URL gets with the current local rules.
 * `levelWithout(url, ruleId)` is the level it would get if that local rule were removed.
 */
export async function planMerge(
  local: readonly PrivacyRule[],
  remote: readonly RemoteRule[],
  levelNow: (url: string) => Promise<PrivacyLevel>,
  levelWithout: (url: string, ruleId: string) => Promise<PrivacyLevel>,
  at: number,
): Promise<MergePlan> {
  const plan: MergePlan = { apply: [], remove: [], pending: [] };
  const key = (scope: string, pattern: string) => `${scope}|${pattern}`;
  const localByKey = new Map(local.map((r) => [key(r.scope, r.pattern), r]));
  const remoteKeys = new Set<string>();

  for (const incoming of remote) {
    const rule = toLocalRule(incoming, at);
    remoteKeys.add(key(rule.scope, rule.pattern));
    const existing = localByKey.get(key(rule.scope, rule.pattern));
    if (existing && existing.level === rule.level) continue;
    const current = await levelNow(exampleUrlFor(rule.scope, rule.pattern));
    if (atLeastAsRestrictive(rule.level, current) && (!existing || atLeastAsRestrictive(rule.level, existing.level))) {
      plan.apply.push(rule);
    } else {
      plan.pending.push({ id: `add:${rule.id}`, type: 'add', rule, currentLevel: current });
    }
  }

  // A rule the web app wrote earlier and has since deleted: removing it may loosen privacy.
  for (const rule of local) {
    if (rule.author !== 'web_app' || remoteKeys.has(key(rule.scope, rule.pattern))) continue;
    const url = exampleUrlFor(rule.scope, rule.pattern);
    const after = await levelWithout(url, rule.id);
    const now = await levelNow(url);
    if (atLeastAsRestrictive(after, now)) plan.remove.push(rule.id);
    else plan.pending.push({ id: `remove:${rule.id}`, type: 'remove', rule, currentLevel: now });
  }
  return plan;
}

/** Rules sent to the backend: everything except private page rules, whose pattern is the exact
 * address of a page the user marked private (INV-2: nothing about a private page is sent). */
export function shareableRules(rules: readonly PrivacyRule[]): PrivacyRule[] {
  return rules.filter((r) => !(r.scope === 'page' && r.level === 'private'));
}

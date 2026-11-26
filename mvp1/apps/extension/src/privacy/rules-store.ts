/**
 * The user's privacy rules (plan module M12). Every change increments `ruleVersion`, which every
 * event carries as `privacy_rule_ref.rule_version`. One rule per (scope, pattern): setting a rule
 * for the same page or site replaces the old one.
 */
import type { Clock } from '../core/clock';
import type { PrivacyLevel, PrivacyRule, RuleScope } from '../core/privacy/engine';
import { local, type PendingRuleChange, type RulesRecord } from '../storage';

export const EMPTY_RULES: RulesRecord = { ruleVersion: 0, rules: [], starterExemptions: [] };

export async function getRules(): Promise<RulesRecord> {
  const stored = await local.get('rules');
  return stored ? { ...EMPTY_RULES, ...stored } : { ...EMPTY_RULES };
}

async function change(update: (current: RulesRecord) => RulesRecord): Promise<RulesRecord> {
  const current = await getRules();
  const next = { ...update(current), ruleVersion: current.ruleVersion + 1 };
  await local.set('rules', next);
  return next;
}

export interface NewRule {
  scope: RuleScope;
  pattern: string;
  level: PrivacyLevel;
  origin?: PrivacyRule['origin'];
  author?: PrivacyRule['author'];
}

export function setRule(rule: NewRule, clock: Clock, newId: () => string = () => crypto.randomUUID()): Promise<RulesRecord> {
  const pattern = rule.scope === 'site' ? rule.pattern.toLowerCase() : rule.pattern;
  return change((current) => ({
    ...current,
    rules: [
      ...current.rules.filter((r) => !(r.scope === rule.scope && r.pattern === pattern)),
      {
        id: newId(),
        scope: rule.scope,
        pattern,
        level: rule.level,
        origin: rule.origin ?? 'user',
        author: rule.author ?? 'extension',
        updatedAt: clock.now(),
      },
    ],
  }));
}

export function removeRule(id: string): Promise<RulesRecord> {
  return change((current) => ({ ...current, rules: current.rules.filter((r) => r.id !== id) }));
}

export function setDefaultMode(mode: 'metadata_only' | 'full'): Promise<RulesRecord> {
  return change((current) => ({ ...current, defaultMode: mode }));
}

export function setStarterExemption(pattern: string, exempt: boolean): Promise<RulesRecord> {
  const host = pattern.toLowerCase();
  return change((current) => ({
    ...current,
    starterExemptions: exempt
      ? [...new Set([...current.starterExemptions, host])]
      : current.starterExemptions.filter((p) => p !== host),
  }));
}

/** Apply a merge from the web app in one change: rules to set, rule IDs to remove, and the
 * pending (loosening) changes that now wait for the user. */
export function applyRemoteMerge(
  apply: readonly PrivacyRule[],
  remove: readonly string[],
  pending: readonly PendingRuleChange[],
): Promise<RulesRecord> {
  return change((current) => {
    const key = (r: PrivacyRule) => `${r.scope}|${r.pattern}`;
    const incoming = new Set(apply.map(key));
    const rules = [
      ...current.rules.filter((r) => !remove.includes(r.id) && !incoming.has(key(r))),
      ...apply,
    ];
    return { ...current, rules, pending: [...pending] };
  });
}

/** Accept or reject one pending change from the web app. */
export function resolvePending(id: string, accept: boolean, clock: Clock): Promise<RulesRecord> {
  return change((current) => {
    const pending = current.pending ?? [];
    const item = pending.find((p) => p.id === id);
    const rest = pending.filter((p) => p.id !== id);
    if (!item || !accept) return { ...current, pending: rest };
    if (item.type === 'remove') {
      return { ...current, pending: rest, rules: current.rules.filter((r) => r.id !== item.rule.id) };
    }
    const key = `${item.rule.scope}|${item.rule.pattern}`;
    return {
      ...current,
      pending: rest,
      rules: [...current.rules.filter((r) => `${r.scope}|${r.pattern}` !== key), { ...item.rule, updatedAt: clock.now() }],
    };
  });
}

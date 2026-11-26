/**
 * Privacy settings (plan module M14; extension spec §7.2, §19 "Privacy settings").
 *
 * Default mode, rules by level with removal, adding a rule for a site or page, the starter
 * categories (turning one off needs a second click to confirm) and sites exempted from them.
 * Every change goes through the worker and applies to open tabs at once.
 */
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { MessageError, request } from '../../src/messaging/client';
import type { ConsentViewMessage, RulesView } from '../../src/messaging/protocol';
import { STARTER_CATEGORIES, STARTER_CATEGORY_LABELS, type StarterCategory } from '../../src/core/privacy/starter-list';
import { permissions } from '../../src/platform/browser';

type Level = 'private' | 'metadata_only' | 'full';

const LEVEL_TITLES: Record<Level, string> = {
  private: 'Private: never collected',
  metadata_only: 'Metadata only',
  full: 'Full processing',
};

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';
const FULL_ACCESS = ['https://*/*', 'http://*/*'];

function originPatternFor(scope: 'site' | 'page', pattern: string): string | null {
  try {
    if (scope === 'page') return `${new URL(pattern).origin}/*`;
    return `*://${pattern.replace(/^\*\./, '')}/*`;
  } catch {
    return null;
  }
}

export default function PrivacySettings() {
  const [rules, setRules] = useState<RulesView | null>(null);
  const [consent, setConsent] = useState<ConsentViewMessage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [scope, setScope] = useState<'site' | 'page'>('site');
  const [level, setLevel] = useState<Level>('private');
  const [pattern, setPattern] = useState('');
  const [confirming, setConfirming] = useState<StarterCategory | null>(null);

  const load = useCallback(async () => {
    const [r, c] = await Promise.all([request('privacy/listRules', {}), request('consent/get', {})]);
    setRules(r);
    setConsent(c);
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([request('privacy/listRules', {}), request('consent/get', {})])
      .then(([r, c]) => {
        if (!active) return;
        setRules(r);
        setConsent(c);
      })
      .catch(() => active && setError('The extension is starting. Reload this page in a moment.'));
    return () => {
      active = false;
    };
  }, []);

  const run = async (action: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await action();
      if (done) setMessage(done);
    } catch (failure) {
      setError(failure instanceof MessageError ? failure.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
      await load().catch(() => undefined);
    }
  };

  const defaultMode = rules?.defaultMode ?? consent?.startingMode ?? 'metadata_only';

  const changeDefault = (mode: 'metadata_only' | 'full') => {
    const asked = mode === 'full' ? permissions.requestOrigins(FULL_ACCESS) : Promise.resolve(true);
    void run(async () => {
      if (!(await asked.catch(() => false))) throw new MessageError('bad_request', 'Page access was not granted, so the default stays Metadata only.');
      await request('privacy/setDefaultMode', { mode });
    }, 'Default mode saved.');
  };

  const addRule = (event: FormEvent) => {
    event.preventDefault();
    const origin = level === 'full' ? originPatternFor(scope, pattern.trim()) : null;
    const asked = origin ? permissions.requestOrigins([origin]) : Promise.resolve(true);
    void run(async () => {
      if (!(await asked.catch(() => false))) throw new MessageError('bad_request', 'Page access was not granted, so no rule was added.');
      await request('privacy/setRule', { scope, level, pattern });
      setPattern('');
    }, 'Rule saved.');
  };

  const categories = (consent?.starterCategories ?? []) as StarterCategory[];
  const toggleCategory = (category: StarterCategory) => {
    if (categories.includes(category) && confirming !== category) {
      setConfirming(category);
      return;
    }
    setConfirming(null);
    const next = categories.includes(category) ? categories.filter((c) => c !== category) : [...categories, category];
    void run(() => request('consent/setStarterCategories', { starterCategories: next }), 'Private categories saved.');
  };

  const pending = rules?.pending ?? [];
  const levelName = (l: Level) => (l === 'private' ? 'private' : l === 'metadata_only' ? 'metadata only' : 'full processing');

  return (
    <div className="space-y-8">
      {pending.length > 0 && (
        <section aria-labelledby="pending" className="rounded-md border border-amber-400 bg-amber-50 p-4" data-testid="pending-changes">
          <h2 id="pending" className="text-lg font-semibold">
            Changes from the web app that need your OK
          </h2>
          <p className="mt-1 text-slate-700">These would make collection less private, so they are not applied until you agree.</p>
          <ul className="mt-2 space-y-2">
            {pending.map((change) => (
              <li key={change.id} className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {change.type === 'add' ? 'Set' : 'Remove the rule for'} <span className="font-mono">{change.pattern}</span>
                  {change.type === 'add' ? ` to ${levelName(change.level)}` : ` (${levelName(change.level)})`}. Now: {levelName(change.currentLevel)}.
                </span>
                <span className="flex gap-2">
                  <button type="button" className={button} disabled={busy} onClick={() => void run(() => request('privacy/resolvePending', { id: change.id, accept: true }), 'Change applied.')}>
                    Apply<span className="sr-only"> change for {change.pattern}</span>
                  </button>
                  <button type="button" className={button} disabled={busy} onClick={() => void run(() => request('privacy/resolvePending', { id: change.id, accept: false }), 'Change rejected.')}>
                    Keep my setting<span className="sr-only"> for {change.pattern}</span>
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="default-mode">
        <h2 id="default-mode" className="text-lg font-semibold">
          Default for other sites
        </h2>
        <p className="mt-1 text-slate-600">Applies to sites without a rule of their own. Private categories and your rules always come first.</p>
        <fieldset className="mt-2 space-y-2">
          <legend className="sr-only">Default mode</legend>
          {(['metadata_only', 'full'] as const).map((mode) => (
            <label key={mode} className="flex items-center gap-2">
              <input type="radio" name="default-mode" checked={defaultMode === mode} disabled={busy} onChange={() => changeDefault(mode)} />
              {mode === 'metadata_only' ? 'Metadata only (recommended)' : 'Full processing (needs page access)'}
            </label>
          ))}
        </fieldset>
      </section>

      <section aria-labelledby="your-rules">
        <h2 id="your-rules" className="text-lg font-semibold">
          Your rules
        </h2>
        {(['private', 'metadata_only', 'full'] as const).map((group) => {
          const list = rules?.rules.filter((r) => r.level === group) ?? [];
          return (
            <div key={group} className="mt-3">
              <h3 className="font-medium">{LEVEL_TITLES[group]}</h3>
              {list.length === 0 ? (
                <p className="text-slate-500">None.</p>
              ) : (
                <ul className="mt-1 divide-y divide-slate-200 rounded border border-slate-200" data-testid={`rules-${group}`}>
                  {list.map((rule) => (
                    <li key={rule.id} className="flex items-center justify-between gap-3 px-3 py-2">
                      <span>
                        <span className="font-mono">{rule.pattern}</span>{' '}
                        <span className="text-slate-500">
                          ({rule.scope === 'site' ? 'site' : 'page'}
                          {rule.author === 'web_app' ? ', from the web app' : ''})
                        </span>
                      </span>
                      <button type="button" className={button} disabled={busy} onClick={() => void run(() => request('privacy/removeRule', { ruleId: rule.id }), 'Rule removed.')}>
                        Remove<span className="sr-only"> rule for {rule.pattern}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}

        <form className="mt-4 flex flex-wrap items-end gap-2" onSubmit={addRule} aria-label="Add a rule">
          <label className="flex flex-col">
            <span>Applies to</span>
            <select className="rounded border border-slate-300 px-2 py-1" value={scope} onChange={(e) => setScope(e.target.value as 'site' | 'page')}>
              <option value="site">A whole site</option>
              <option value="page">One page</option>
            </select>
          </label>
          <label className="flex min-w-64 flex-1 flex-col">
            <span>{scope === 'site' ? 'Site, for example example.com' : 'Page address'}</span>
            <input
              className="rounded border border-slate-300 px-2 py-1"
              value={pattern}
              onChange={(e) => setPattern(e.target.value)}
              placeholder={scope === 'site' ? 'example.com' : 'https://example.com/page'}
              required
            />
          </label>
          <label className="flex flex-col">
            <span>Level</span>
            <select className="rounded border border-slate-300 px-2 py-1" value={level} onChange={(e) => setLevel(e.target.value as Level)}>
              <option value="private">Private</option>
              <option value="metadata_only">Metadata only</option>
              <option value="full">Full processing</option>
            </select>
          </label>
          <button type="submit" className={button} disabled={busy}>
            Add rule
          </button>
        </form>
      </section>

      <section aria-labelledby="private-categories">
        <h2 id="private-categories" className="text-lg font-semibold">
          Private categories
        </h2>
        <p className="mt-1 text-slate-600">Sites of these kinds are never collected.</p>
        <ul className="mt-2 space-y-2" data-testid="settings-categories">
          {STARTER_CATEGORIES.map((category) => {
            const on = categories.includes(category);
            return (
              <li key={category} className="flex items-center justify-between gap-3">
                <span>{STARTER_CATEGORY_LABELS[category]}</span>
                <span className="flex items-center gap-2">
                  <span className="text-slate-600">{on ? 'Private' : 'Not private'}</span>
                  <button type="button" className={button} disabled={busy} onClick={() => toggleCategory(category)}>
                    {on ? (confirming === category ? 'Confirm: stop treating as private' : 'Turn off') : 'Turn on'}
                    <span className="sr-only"> {STARTER_CATEGORY_LABELS[category]}</span>
                  </button>
                </span>
              </li>
            );
          })}
        </ul>

        <h3 className="mt-4 font-medium">Allowed anyway</h3>
        {rules && rules.starterExemptions.length > 0 ? (
          <ul className="mt-1 divide-y divide-slate-200 rounded border border-slate-200" data-testid="exemptions">
            {rules.starterExemptions.map((site) => (
              <li key={site} className="flex items-center justify-between px-3 py-2">
                <span className="font-mono">{site}</span>
                <button
                  type="button"
                  className={button}
                  disabled={busy}
                  onClick={() => void run(() => request('privacy/exemptStarter', { exempt: false, pattern: site }), 'Site is private again.')}
                >
                  Make private again<span className="sr-only"> {site}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-slate-500">None.</p>
        )}
      </section>

      <div aria-live="polite">
        {message && <p className="text-emerald-800">{message}</p>}
        {error && (
          <p className="text-red-800" role="alert">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}

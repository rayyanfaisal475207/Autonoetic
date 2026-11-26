/**
 * Popup (plan module M13; extension spec §7.2, §19).
 *
 * Collection status and Pause/Resume, the account, and the current page: its state in words
 * (never by colour alone), why it has that state, and quick actions. Every action goes through
 * the worker; the popup holds no state of its own beyond what it shows.
 *
 * "Allow full processing here" asks Chrome for access to this one site only, inside the click
 * (Chrome grants permissions only from a user gesture); if declined, no rule is created.
 *
 * Save, Ignore and Delete (M22) act on the page. Save on a page that is metadata-only by default
 * first asks for full processing of this page, the same way; declining saves and sends nothing.
 * Delete asks to confirm, then removes everything about the page at once.
 *
 * Opened as a tab with ?tabId=N (tests, or an extension page), it describes that tab instead
 * of the active one.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../src/messaging/client';
import type { FailureView, PageDecisionView, StatusView } from '../../src/messaging/protocol';
import { ACTION_LABELS, runFailureAction } from '../../src/ui/failure-actions';
import { permissions, runtime, tabs } from '../../src/platform/browser';
import { decisionReason, PAGE_STATE_LABELS, pageState } from '../../src/ui/page-state';

const LABELS: Record<StatusView['collection'], string> = {
  off: 'Collection off',
  on: 'Collection on',
  paused: 'Collection paused',
};

function tabIdFromLocation(): number | undefined {
  const value = Number(new URLSearchParams(location.search).get('tabId'));
  return Number.isInteger(value) && value > 0 ? value : undefined;
}

const SAVE_MESSAGES: Record<'saved' | 'already_saved' | 'needs_full' | 'private' | 'blocked_by_rule' | 'not_collected', string> = {
  saved: 'Saved. This page counts as important and may be processed.',
  already_saved: 'Already saved.',
  needs_full: 'Page access is needed to save this page with its text.',
  private: 'This page is private, so nothing was saved.',
  blocked_by_rule: 'Your rule keeps this site metadata only. Change it to save this page.',
  not_collected: 'Nothing was collected on this page yet.',
};

const button =
  'rounded border border-slate-300 px-2 py-1 text-left hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';

export default function App() {
  const [status, setStatus] = useState<StatusView | null>(null);
  const [decision, setDecision] = useState<PageDecisionView | null>(null);
  const [failure, setFailure] = useState<FailureView | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tabId = tabIdFromLocation();
  const target = tabId === undefined ? {} : { tabId };

  const load = useCallback(async () => {
    const [s, d, f] = await Promise.all([request('status/get', {}), request('privacy/currentPage', target), request('status/failures', {})]);
    setStatus(s);
    setDecision(d);
    setFailure(f.failures[0] ?? null);
    setUnreachable(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tabId]);

  useEffect(() => {
    let active = true;
    Promise.all([request('status/get', {}), request('privacy/currentPage', target), request('status/failures', {})])
      .then(([s, d, f]) => {
        if (!active) return;
        setStatus(s);
        setDecision(d);
        setFailure(f.failures[0] ?? null);
      })
      .catch(() => active && setUnreachable(true));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tabId]);

  const run = async (action: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const said = await action();
      if (typeof said === 'string') setMessage(said);
      else if (done) setMessage(done);
    } catch (failure) {
      setError(failure instanceof MessageError ? failure.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
      await load().catch(() => setUnreachable(true));
    }
  };

  const setRule = (scope: 'site' | 'page', level: 'private' | 'metadata_only' | 'full', done: string) =>
    run(() => request('privacy/setRule', { scope, level, ...target }), done);

  const allowFull = () => {
    // Ask for this one site's access synchronously inside the click, before any await.
    const origin = decision?.origin;
    const asked = origin ? permissions.requestOrigins([`${origin}/*`]) : Promise.resolve(false);
    void run(async () => {
      if (!(await asked.catch(() => false))) throw new MessageError('bad_request', 'Page access was not granted, so nothing changed.');
      await request('privacy/setRule', { scope: 'site', level: 'full', ...target });
    }, 'Full processing is allowed on this site.');
  };

  const [confirmDelete, setConfirmDelete] = useState(false);

  const save = () => {
    const needsAccess = decision?.level === 'metadata_only' && decision.reason === 'default' && !decision.capped;
    // Inside the click, before any await: Chrome grants permissions only from a user gesture.
    const asked = needsAccess && decision.origin ? permissions.requestOrigins([`${decision.origin}/*`]) : Promise.resolve(true);
    void run(async () => {
      if (!(await asked.catch(() => false))) throw new MessageError('bad_request', 'Page access was not granted, so nothing was saved or sent.');
      const { outcome } = await request('feedback/save', { ...target, allowFull: needsAccess });
      return SAVE_MESSAGES[outcome];
    });
  };

  const ignore = () =>
    void run(async () => {
      const { outcome } = await request('feedback/ignore', target);
      return outcome === 'not_collected' ? 'Nothing was collected on this page yet.' : 'Ignored. This page will not be processed or promoted.';
    });

  const remove = () =>
    void run(async () => {
      setConfirmDelete(false);
      const { outcome } = await request('feedback/delete', target);
      return outcome === 'deleted' ? 'Deleted. Everything about this page was removed and it will not be collected again.' : 'Nothing was collected on this page.';
    });

  const collection = status?.collection ?? 'off';
  const account = status?.account;
  const state = pageState({ collection, decision });
  const reason = decisionReason(decision, collection);
  const canAct = collection !== 'off' && decision?.supported === true;
  const userRule = decision?.ruleId !== undefined && decision.reason !== 'starter_list';

  return (
    <main className="w-80 p-4 font-sans text-sm text-slate-900">
      <header className="flex items-center justify-between gap-2">
        <h1 className="text-base font-semibold">Autonoetic</h1>
        {collection === 'on' && (
          <button type="button" className={button} disabled={busy} onClick={() => void run(() => request('consent/pause', {}), 'Collection paused.')}>
            Pause
          </button>
        )}
        {collection === 'paused' && (
          <button type="button" className={button} disabled={busy} onClick={() => void run(() => request('consent/resume', {}), 'Collection resumed.')}>
            Resume
          </button>
        )}
      </header>

      <p
        className="mt-3 flex items-center gap-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2"
        role="status"
        data-testid="collection-status"
        data-ready={status ? 'true' : 'false'}
      >
        <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-slate-400" />
        <span>{LABELS[collection]}</span>
      </p>

      {failure && (
        <div className="mt-3 rounded-md border border-amber-400 bg-amber-50 px-3 py-2 text-amber-900" role="alert" data-testid="failure-banner" data-kind={failure.kind}>
          <p className="font-semibold">{failure.title}</p>
          <p className="mt-1">{failure.message}</p>
          {failure.action !== 'none' && (
            <button type="button" className={`${button} mt-2 bg-white`} disabled={busy} onClick={() => void run(() => runFailureAction(failure))}>
              {ACTION_LABELS[failure.action]}
            </button>
          )}
        </div>
      )}

      <section className="mt-3 rounded-md border border-slate-200 p-3" aria-labelledby="this-page">
        <h2 id="this-page" className="font-semibold">
          This page{decision?.host ? `: ${decision.host}` : ''}
        </h2>
        <p className="mt-1" data-testid="page-state" data-state={state}>
          {PAGE_STATE_LABELS[state]}
        </p>
        <p className="mt-1 text-slate-600" data-testid="page-reason">
          {reason}
        </p>

        {canAct && (
          <div className="mt-2 flex flex-col gap-1" role="group" aria-label="Privacy for this page">
            {decision?.level !== 'private' && (
              <>
                <button type="button" className={button} disabled={busy} onClick={() => void setRule('site', 'private', 'This site is now private.')}>
                  Don’t collect this site
                </button>
                <button type="button" className={button} disabled={busy} onClick={() => void setRule('page', 'private', 'This page is now private.')}>
                  Don’t collect this page
                </button>
              </>
            )}
            {decision?.level === 'full' && (
              <button type="button" className={button} disabled={busy} onClick={() => void setRule('site', 'metadata_only', 'Metadata only on this site.')}>
                Metadata only here
              </button>
            )}
            {decision?.level === 'metadata_only' && !decision.capped && (
              <button type="button" className={button} disabled={busy} onClick={allowFull}>
                Allow full processing here
              </button>
            )}
            {decision?.reason === 'starter_list' && (
              <button
                type="button"
                className={button}
                disabled={busy}
                onClick={() => void run(() => request('privacy/exemptStarter', { exempt: true, ...target }), 'This site is no longer private by default.')}
              >
                Allow this site anyway
              </button>
            )}
            {userRule && (
              <button
                type="button"
                className={button}
                disabled={busy}
                onClick={() => void run(() => request('privacy/removeRule', { ruleId: decision!.ruleId! }), 'Your rule for this page was removed.')}
              >
                Undo my rule here
              </button>
            )}
          </div>
        )}

        {canAct && decision?.level !== 'private' && (
          <div className="mt-2 flex flex-wrap gap-1" role="group" aria-label="Feedback on this page">
            <button type="button" className={button} disabled={busy} onClick={save}>
              Save
            </button>
            <button type="button" className={button} disabled={busy} onClick={ignore}>
              Ignore
            </button>
            {confirmDelete ? (
              <>
                <button type="button" className={`${button} border-red-400 text-red-800`} disabled={busy} onClick={remove}>
                  Yes, delete everything about this page
                </button>
                <button type="button" className={button} disabled={busy} onClick={() => setConfirmDelete(false)}>
                  Cancel
                </button>
              </>
            ) : (
              <button type="button" className={button} disabled={busy} onClick={() => setConfirmDelete(true)}>
                Delete…
              </button>
            )}
          </div>
        )}
      </section>

      <section className="mt-3" aria-label="Account">
        {account?.signedIn ? (
          <div className="flex items-center justify-between gap-2">
            <p>
              Signed in as <strong data-testid="account-email">{account.accountEmail}</strong>
            </p>
            <button type="button" className={button} onClick={() => void run(() => request('auth/signOut', {}))} disabled={busy}>
              Sign out
            </button>
          </div>
        ) : (
          <div>
            <p className="text-slate-600">Nothing is collected until you sign in and enable collection.</p>
            <button
              type="button"
              className="mt-2 rounded bg-slate-900 px-3 py-1.5 text-white hover:bg-slate-700 focus-visible:outline-2 disabled:opacity-60"
              onClick={() => void run(() => request('auth/signIn', {}))}
              disabled={busy || !status}
            >
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </div>
        )}
        {account?.signedIn && collection === 'off' && (
          <button type="button" className={`${button} mt-2`} onClick={() => void tabs.open(runtime.url('onboarding.html'))}>
            Finish setting up collection
          </button>
        )}
      </section>

      <div aria-live="polite">
        {message && <p className="mt-2 text-emerald-800">{message}</p>}
        {error && (
          <p className="mt-2 text-red-800" role="alert">
            {error}
          </p>
        )}
      </div>
      {unreachable && (
        <p className="mt-2 text-amber-800" role="alert">
          The extension is starting. Close and reopen this window to refresh.
        </p>
      )}
      <footer className="mt-3 flex items-center justify-between text-xs text-slate-500">
        <button type="button" className="underline hover:text-slate-900" onClick={() => void runtime.openOptionsPage()}>
          Settings
        </button>
        {status && <span>Version {status.extensionVersion}</span>}
      </footer>
    </main>
  );
}

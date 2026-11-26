/**
 * Popup. States the collection status in words (never by colour alone), the connected account
 * so the user can confirm it is theirs (extension spec §5 step 2), and sign-in / sign-out.
 * The full popup (pause, page state, quick rules) arrives in M13.
 *
 * Fail closed: until the worker answers, and if it never does, the popup says collection is off.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../src/messaging/client';
import type { StatusView } from '../../src/messaging/protocol';

const LABELS: Record<StatusView['collection'], string> = {
  off: 'Collection off',
  on: 'Collection on',
  paused: 'Collection paused',
};

export default function App() {
  const [status, setStatus] = useState<StatusView | null>(null);
  const [unreachable, setUnreachable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await request('status/get', {}));
      setUnreachable(false);
    } catch {
      setUnreachable(true);
    }
  }, []);

  useEffect(() => {
    let active = true;
    request('status/get', {})
      .then((view) => active && setStatus(view))
      .catch(() => active && setUnreachable(true));
    return () => {
      active = false;
    };
  }, []);

  const run = async (action: 'auth/signIn' | 'auth/signOut') => {
    setBusy(true);
    setError(null);
    try {
      await request(action, {});
    } catch (failure) {
      setError(failure instanceof MessageError ? failure.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
      await refresh();
    }
  };

  const collection = status?.collection ?? 'off';
  const account = status?.account;
  return (
    <main className="w-80 p-4 font-sans text-slate-900">
      <h1 className="text-base font-semibold">Autonoetic</h1>
      <p
        className="mt-3 flex items-center gap-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2"
        role="status"
        data-testid="collection-status"
        data-ready={status ? 'true' : 'false'}
      >
        <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-slate-400" />
        <span>{LABELS[collection]}</span>
      </p>

      {status?.updateRequired && (
        <p className="mt-3 rounded-md border border-amber-400 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="alert">
          Update required: this version can no longer send data. Nothing is being sent.
        </p>
      )}

      <section className="mt-3 text-sm" aria-label="Account">
        {account?.signedIn ? (
          <div className="flex items-center justify-between gap-2">
            <p>
              Signed in as <strong data-testid="account-email">{account.accountEmail}</strong>
            </p>
            <button
              type="button"
              className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2"
              onClick={() => void run('auth/signOut')}
              disabled={busy}
            >
              Sign out
            </button>
          </div>
        ) : (
          <div>
            <p className="text-slate-600">Nothing is collected until you sign in and enable collection.</p>
            <button
              type="button"
              className="mt-2 rounded bg-slate-900 px-3 py-1.5 text-white hover:bg-slate-700 focus-visible:outline-2 disabled:opacity-60"
              onClick={() => void run('auth/signIn')}
              disabled={busy || !status}
            >
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </div>
        )}
      </section>

      {error && (
        <p className="mt-2 text-sm text-red-800" role="alert">
          {error}
        </p>
      )}
      {unreachable && (
        <p className="mt-2 text-sm text-amber-800" role="alert">
          The extension is starting. Close and reopen this window to refresh.
        </p>
      )}
      {status && <p className="mt-3 text-xs text-slate-500">Version {status.extensionVersion}</p>}
    </main>
  );
}

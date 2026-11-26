/**
 * Status tab (plan module M25): every current failure with its message and safe action, the
 * local queue, and the backend's counts-only status. Never shows URLs, titles or text.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../../src/messaging/client';
import type { FailuresView } from '../../../src/messaging/protocol';
import { ACTION_LABELS, runFailureAction } from '../../../src/ui/failure-actions';

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';

const when = (ms: number | null | undefined) => (ms ? new Date(ms).toLocaleString() : 'never');

export default function StatusTab() {
  const [view, setView] = useState<FailuresView | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => setView(await request('status/failures', {})), []);

  useEffect(() => {
    let active = true;
    request('status/failures', {})
      .then((v) => active && setView(v))
      .catch(() => active && setNote('The extension did not answer. Reload this page.'));
    return () => {
      active = false;
    };
  }, []);

  const act = (failure: FailuresView['failures'][number]) => {
    const running = runFailureAction(failure); // inside the click: may ask Chrome for access
    setBusy(true);
    void running
      .then((said) => setNote(said || null))
      .catch((error: unknown) => setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.'))
      .finally(() => {
        setBusy(false);
        void load();
      });
  };

  if (!view) return <p>{note ?? 'Loading…'}</p>;
  const server = view.server;
  return (
    <section aria-labelledby="status-heading">
      <h2 id="status-heading" className="text-lg font-semibold">
        Status
      </h2>
      {note && (
        <p className="mt-2" role="status">
          {note}
        </p>
      )}
      {view.failures.length === 0 ? (
        <p className="mt-2" data-testid="no-failures">
          Everything is working. Nothing needs your attention.
        </p>
      ) : (
        <ul className="mt-2 flex flex-col gap-2" aria-label="Problems">
          {view.failures.map((f) => (
            <li key={f.kind} className="rounded-md border border-amber-400 bg-amber-50 p-3" data-testid="failure" data-kind={f.kind}>
              <p className="font-semibold">{f.title}</p>
              <p className="mt-1">{f.message}</p>
              {f.action !== 'none' && (
                <button type="button" className={`${button} mt-2 bg-white`} disabled={busy} onClick={() => act(f)}>
                  {ACTION_LABELS[f.action]}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      <h3 className="mt-6 font-semibold">On this device</h3>
      <dl className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1">
        <dt>Waiting to be sent</dt>
        <dd data-testid="queue-pending">{view.queue.pending}</dd>
        <dt>Could not be sent</dt>
        <dd data-testid="queue-failed">{view.queue.failed}</dd>
        <dt>Last sent</dt>
        <dd>{when(view.lastSuccessAt)}</dd>
      </dl>

      <h3 className="mt-6 font-semibold">In your account</h3>
      {server ? (
        <dl className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1" data-testid="server-status">
          <dt>Accepted in the last 24 hours</dt>
          <dd>{server.accepted_last_24h ?? 0}</dd>
          <dt>Rejected in the last 24 hours</dt>
          <dd>{server.rejected_last_24h ?? 0}</dd>
          <dt>Pages being processed</dt>
          <dd>{server.content_processing ?? 0}</dd>
          <dt>Pages that failed processing</dt>
          <dd>{server.content_failed ?? 0}</dd>
          <dt>Deletions in progress</dt>
          <dd>{server.open_deletions ?? 0}</dd>
        </dl>
      ) : (
        <p className="mt-1">Not available while signed out or offline.</p>
      )}
    </section>
  );
}

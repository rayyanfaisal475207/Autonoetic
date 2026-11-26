/**
 * Popup (M00 placeholder, wired to the worker in M05). It states the collection status in
 * words, never by colour alone. The full popup (pause, page state, quick rules) arrives in M13.
 *
 * Fail closed: until the worker answers, and if it never does, the popup says collection is off.
 */
import { useEffect, useState } from 'react';
import { request } from '../../src/messaging/client';
import type { StatusView } from '../../src/messaging/protocol';

const LABELS: Record<StatusView['collection'], string> = {
  off: 'Collection off',
  on: 'Collection on',
  paused: 'Collection paused',
};

export default function App() {
  const [status, setStatus] = useState<StatusView | null>(null);
  const [unreachable, setUnreachable] = useState(false);

  useEffect(() => {
    let active = true;
    request('status/get', {})
      .then((view) => active && setStatus(view))
      .catch(() => active && setUnreachable(true));
    return () => {
      active = false;
    };
  }, []);

  const collection = status?.collection ?? 'off';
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
      <p className="mt-3 text-sm text-slate-600">
        Nothing is collected until you sign in and enable collection.
      </p>
      {unreachable && (
        <p className="mt-2 text-sm text-amber-800" role="alert">
          The extension is starting. Close and reopen this window to refresh.
        </p>
      )}
      {status && <p className="mt-3 text-xs text-slate-500">Version {status.extensionVersion}</p>}
    </main>
  );
}

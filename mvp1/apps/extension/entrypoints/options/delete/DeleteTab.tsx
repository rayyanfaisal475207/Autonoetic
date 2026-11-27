/**
 * Scoped deletion (plan module M26; extension spec §17): a site, a period or everything, each
 * explained before it happens. Data goes from this browser at once, then from your account; the
 * list below shows each deletion until your account reports it completed. Single pages are deleted
 * from the Activity tab or the popup.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../../src/messaging/client';
import type { DeletionEntryView, DeletionTargetView } from '../../../src/messaging/protocol';

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';
const danger = `${button} border-red-400 text-red-800`;

const STATE: Record<DeletionEntryView['state'], string> = {
  queued: 'Removed from this browser; waiting to reach your account',
  in_progress: 'Removed from this browser; being removed from your account',
  completed: 'Completed: removed everywhere',
  partially_failed: 'Partly failed: some data is still in your account',
};

function dayStart(value: string): number {
  return new Date(`${value}T00:00:00`).getTime();
}

function dayEnd(value: string): number {
  return new Date(`${value}T23:59:59.999`).getTime();
}

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('#', String(n)));

export default function DeleteTab() {
  const [domain, setDomain] = useState('');
  const [alsoBlock, setAlsoBlock] = useState(false);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [pending, setPending] = useState<{ target: DeletionTargetView; summary: string } | null>(null);
  const [deletions, setDeletions] = useState<DeletionEntryView[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => setDeletions((await request('deletion/list', {})).deletions), []);

  useEffect(() => {
    let active = true;
    request('deletion/list', {})
      .then((r) => active && setDeletions(r.deletions))
      .catch(() => active && setNote('The extension did not answer. Reload this page.'));
    return () => {
      active = false;
    };
  }, []);

  const ask = async (target: DeletionTargetView, what: string) => {
    setNote(null);
    try {
      const { sessions, pages } = await request('deletion/preview', target);
      const local = sessions === 0 ? 'Nothing is stored on this browser for it.' : `${plural(pages, 'One page', '# pages')} (${plural(sessions, 'one visit', '# visits')}) will be removed from this browser at once.`;
      setPending({ target, summary: `${what}: ${local} It is then removed from your account, and these pages will not be collected again.` });
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That is not something that can be deleted.');
    }
  };

  const confirm = async () => {
    if (!pending) return;
    setBusy(true);
    try {
      const { sessions } = await request('deletion/run', { ...pending.target, ...(pending.target.scope === 'site' && alsoBlock ? { alsoBlock: true } : {}) });
      setNote(
        `Deleted ${plural(sessions, 'one visit', '# visits')} from this browser.${pending.target.scope === 'site' && alsoBlock ? ' This site will not be collected any more.' : ''}`,
      );
      setPending(null);
      await load();
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const retry = async (entry: DeletionEntryView) => {
    setBusy(true);
    try {
      await request('deletion/retry', { requestId: entry.requestId });
      setNote('Asked your account to finish the deletion again.');
      await load();
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="delete-heading">
      <h2 id="delete-heading" className="text-lg font-semibold">
        Delete
      </h2>
      <p className="mt-1 text-slate-600">Delete a whole site, a period or everything. To delete one page, use the Activity tab or the popup.</p>

      {note && (
        <p className="mt-3" role="status">
          {note}
        </p>
      )}

      {pending && (
        <div className="mt-3 rounded-md border border-red-300 bg-red-50 p-3" role="alertdialog" aria-labelledby="confirm-text">
          <p id="confirm-text" data-testid="delete-summary">
            {pending.summary}
          </p>
          <div className="mt-2 flex gap-2">
            <button type="button" className={danger} disabled={busy} onClick={() => void confirm()}>
              Delete
            </button>
            <button type="button" className={button} onClick={() => setPending(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}

      <form
        className="mt-4 rounded-md border border-slate-200 p-3"
        aria-labelledby="site-heading"
        onSubmit={(e) => {
          e.preventDefault();
          void ask({ scope: 'site', domain }, `Everything from ${domain}`);
        }}
      >
        <h3 id="site-heading" className="font-semibold">
          A site
        </h3>
        <label className="mt-2 flex flex-col">
          Site
          <input className="rounded border border-slate-300 px-2 py-1" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="example.com" />
        </label>
        <label className="mt-2 flex items-center gap-2">
          <input type="checkbox" checked={alsoBlock} onChange={(e) => setAlsoBlock(e.target.checked)} />
          Also stop collecting this site
        </label>
        <button type="submit" className={`${button} mt-2`} disabled={!domain.trim()}>
          Delete this site…
        </button>
      </form>

      <form
        className="mt-3 rounded-md border border-slate-200 p-3"
        aria-labelledby="period-heading"
        onSubmit={(e) => {
          e.preventDefault();
          void ask({ scope: 'period', from: dayStart(from), to: dayEnd(to) }, `Everything from ${from} to ${to}`);
        }}
      >
        <h3 id="period-heading" className="font-semibold">
          A period
        </h3>
        <div className="mt-2 flex flex-wrap gap-3">
          <label className="flex flex-col">
            From
            <input type="date" className="rounded border border-slate-300 px-2 py-1" value={from} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="flex flex-col">
            To
            <input type="date" className="rounded border border-slate-300 px-2 py-1" value={to} onChange={(e) => setTo(e.target.value)} />
          </label>
        </div>
        <button type="submit" className={`${button} mt-2`} disabled={!from || !to || from > to}>
          Delete this period…
        </button>
      </form>

      <div className="mt-3 rounded-md border border-slate-200 p-3">
        <h3 className="font-semibold">Everything</h3>
        <p className="mt-1">Everything Autonoetic collected from this browser, here and in your account. Your settings stay.</p>
        <button type="button" className={`${button} mt-2`} onClick={() => void ask({ scope: 'all' }, 'Everything')}>
          Delete everything…
        </button>
      </div>

      <h3 className="mt-6 font-semibold">Your deletions</h3>
      {!deletions ? (
        <p>Loading…</p>
      ) : deletions.length === 0 ? (
        <p data-testid="deletions-empty">None yet.</p>
      ) : (
        <ul className="mt-1 flex flex-col gap-2" aria-label="Deletions">
          {deletions.map((d) => (
            <li key={d.requestId} className="rounded border border-slate-200 p-2" data-testid="deletion" data-state={d.state}>
              <p className="font-medium">{d.label}</p>
              <p>
                {new Date(d.requestedAt).toLocaleString()} · <span data-testid="deletion-state">{STATE[d.state]}</span>
              </p>
              {d.state === 'partially_failed' && (
                <button type="button" className={`${button} mt-1`} disabled={busy} onClick={() => void retry(d)}>
                  Retry
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

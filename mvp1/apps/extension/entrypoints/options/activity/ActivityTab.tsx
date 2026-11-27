/**
 * Activity review: what was collected and why (plan module M23; D07, D24).
 *
 * Every session kept on this device, newest first, with everything the extension holds about it:
 * when, the site and page, its privacy level and the rule that set it, its score with components
 * and the reasons, its processing state, and the account's view of it when online. Each item can
 * be deleted. Private pages never appear: nothing about them is stored. Works offline.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../../src/messaging/client';
import type { ActivityRowView, ExplanationView } from '../../../src/messaging/protocol';

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';
const PAGE = 25;

const LEVEL: Record<ActivityRowView['privacyLevel'], string> = { metadata_only: 'Metadata only', full: 'Full processing' };
const RULE: Record<ActivityRowView['privacyRule']['scope'], string> = { default: 'your default', site: 'a site rule', page: 'a page rule' };
const PROCESSING: Record<ActivityRowView['processingState'], string> = {
  metadata_only: 'Metadata only (no text)',
  eligible: 'Text not read',
  queued: 'Text waiting to be sent',
  processed: 'Text sent',
  failed: 'Text could not be read',
};
const BAND: Record<NonNullable<ActivityRowView['band']>, string> = {
  low: 'Low',
  medium: 'Medium',
  important: 'Important',
  very_important: 'Very important',
};

function startOfDay(value: string): number | undefined {
  return value ? new Date(`${value}T00:00:00`).getTime() : undefined;
}

function endOfDay(value: string): number | undefined {
  return value ? new Date(`${value}T23:59:59.999`).getTime() : undefined;
}

type ServerView = { available: boolean; byUrl: Map<string, { processingState: string; deletionState: string }> };

export default function ActivityTab() {
  const [site, setSite] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<{ rows: ActivityRowView[]; total: number; nextOffset: number | null } | null>(null);
  const [server, setServer] = useState<ServerView | null>(null);
  const [why, setWhy] = useState<Record<string, ExplanationView | null>>({});
  const [confirm, setConfirm] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const query = useCallback(() => {
    const fromMs = startOfDay(from);
    const toMs = endOfDay(to);
    return { ...(site ? { site } : {}), ...(fromMs !== undefined ? { from: fromMs } : {}), ...(toMs !== undefined ? { to: toMs } : {}), offset, limit: PAGE };
  }, [site, from, to, offset]);

  const reload = useCallback(async () => setResult(await request('activity/list', query())), [query]);

  useEffect(() => {
    let active = true;
    request('activity/list', query())
      .then((r) => active && setResult(r))
      .catch(() => active && setNote('The extension did not answer. Reload this page.'));
    return () => {
      active = false;
    };
  }, [query]);

  useEffect(() => {
    let active = true;
    request('activity/server', {})
      .then((r) => active && setServer({ available: r.available, byUrl: new Map(r.items.map((i) => [i.urlId, i])) }))
      .catch(() => active && setServer({ available: false, byUrl: new Map() }));
    return () => {
      active = false;
    };
  }, []);

  const key = (row: ActivityRowView) => `${row.urlId}/${row.visitSessionId}`;

  const explain = async (row: ActivityRowView) => {
    const k = key(row);
    if (k in why) {
      setWhy((current) => {
        const next = { ...current };
        delete next[k];
        return next;
      });
      return;
    }
    const { explanation } = await request('scoring/explain', { urlId: row.urlId, visitSessionId: row.visitSessionId });
    setWhy((current) => ({ ...current, [k]: explanation }));
  };

  const remove = async (row: ActivityRowView) => {
    setBusy(true);
    setConfirm(null);
    try {
      await request('feedback/delete', { urlId: row.urlId });
      setNote(`Deleted everything about ${row.url ?? row.domain}. It will not be collected again.`);
      await reload();
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const filtering = Boolean(site || from || to);

  return (
    <section aria-labelledby="activity-heading">
      <h2 id="activity-heading" className="text-lg font-semibold">
        Activity
      </h2>
      <p className="mt-1 text-slate-600">Everything collected on this device, and why. Private pages are never collected, so they never appear here.</p>

      <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => e.preventDefault()} aria-label="Filter activity">
        <label className="flex flex-col">
          Site
          <input
            className="rounded border border-slate-300 px-2 py-1"
            value={site}
            placeholder="example.com"
            onChange={(e) => {
              setSite(e.target.value);
              setOffset(0);
            }}
          />
        </label>
        <label className="flex flex-col">
          From
          <input
            type="date"
            className="rounded border border-slate-300 px-2 py-1"
            value={from}
            onChange={(e) => {
              setFrom(e.target.value);
              setOffset(0);
            }}
          />
        </label>
        <label className="flex flex-col">
          To
          <input
            type="date"
            className="rounded border border-slate-300 px-2 py-1"
            value={to}
            onChange={(e) => {
              setTo(e.target.value);
              setOffset(0);
            }}
          />
        </label>
      </form>

      {note && (
        <p className="mt-3" role="status">
          {note}
        </p>
      )}
      {server && !server.available && (
        <p className="mt-3 text-slate-600" data-testid="server-unavailable">
          Your account’s view is not available right now (offline or signed out). Showing what is on this device.
        </p>
      )}

      {!result ? (
        <p className="mt-3">Loading…</p>
      ) : result.rows.length === 0 ? (
        <p className="mt-3" data-testid="activity-empty">
          {filtering ? 'Nothing collected matches these filters.' : 'Nothing collected yet.'}
        </p>
      ) : (
        <>
          <p className="mt-3 text-slate-600" data-testid="activity-total">
            {result.total} {result.total === 1 ? 'item' : 'items'}
          </p>
          <ul className="mt-2 flex flex-col gap-2" aria-label="Collected items">
            {result.rows.map((row) => {
              const k = key(row);
              const account = server?.byUrl.get(row.urlId);
              const explanation = why[k];
              return (
                <li key={k} className="rounded-md border border-slate-200 p-3" data-testid="activity-row" data-url={row.url ?? ''}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <p className="font-semibold">{row.title ?? row.url ?? row.domain}</p>
                    <time className="text-slate-600" dateTime={new Date(row.lastObservedAt).toISOString()}>
                      {new Date(row.lastObservedAt).toLocaleString()}
                    </time>
                  </div>
                  <p className="break-all text-slate-700">{row.url ?? row.domain}</p>
                  <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1">
                    <dt>Privacy</dt>
                    <dd data-testid="row-privacy">
                      {LEVEL[row.privacyLevel]}, set by {RULE[row.privacyRule.scope]} (rules version {row.privacyRule.ruleVersion})
                    </dd>
                    <dt>Score</dt>
                    <dd data-testid="row-score">
                      {row.score === null || row.band === null ? 'Not scored yet' : `${row.score}/100 · ${BAND[row.band]}`}
                      {row.components
                        ? ` (G ${row.components.G}, P ${row.components.P}, I ${row.components.I}, V ${row.components.V}, E ${row.components.E}, F ${row.components.F})`
                        : ''}
                    </dd>
                    <dt>Visits in this session</dt>
                    <dd>
                      {row.visitCount}
                      {row.isRevisit ? ' (a return visit)' : ''}
                    </dd>
                    <dt>Active reading</dt>
                    <dd>{row.engagementSeconds >= 60 ? `${Math.round(row.engagementSeconds / 60)} min` : `${row.engagementSeconds} s`}</dd>
                    <dt>Processing</dt>
                    <dd>{PROCESSING[row.processingState]}</dd>
                    <dt>Your feedback</dt>
                    <dd>{row.saved ? 'Saved' : row.ignored ? 'Ignored' : 'None'}</dd>
                    <dt>In your account</dt>
                    <dd data-testid="row-account">
                      {account
                        ? `${account.processingState.replaceAll('_', ' ')}, ${account.deletionState.replaceAll('_', ' ')}`
                        : server?.available
                          ? 'Not sent yet'
                          : 'Unknown (offline)'}
                    </dd>
                  </dl>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <button type="button" className={button} aria-expanded={k in why} onClick={() => void explain(row)}>
                      Why this score?
                    </button>
                    {confirm === k ? (
                      <>
                        <button type="button" className={`${button} border-red-400 text-red-800`} disabled={busy} onClick={() => void remove(row)}>
                          Yes, delete everything about this page
                        </button>
                        <button type="button" className={button} onClick={() => setConfirm(null)}>
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button type="button" className={button} disabled={busy} onClick={() => setConfirm(k)}>
                        Delete…
                      </button>
                    )}
                  </div>
                  {k in why && (
                    <div className="mt-2 rounded bg-slate-50 p-2" data-testid="row-why">
                      {explanation ? (
                        <>
                          <p className="font-semibold">{explanation.headline}</p>
                          <ul className="list-disc pl-5">
                            {explanation.reasons.map((reason) => (
                              <li key={reason}>{reason}</li>
                            ))}
                          </ul>
                        </>
                      ) : (
                        <p>No score for this item (it is ignored, or collection is paused).</p>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <nav className="mt-3 flex gap-2" aria-label="Pages">
            <button type="button" className={button} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              Newer
            </button>
            <button type="button" className={button} disabled={result.nextOffset === null} onClick={() => setOffset(result.nextOffset ?? offset)}>
              Older
            </button>
          </nav>
        </>
      )}
    </section>
  );
}

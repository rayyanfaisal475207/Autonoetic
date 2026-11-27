/**
 * Memory review (plan module M24; extension spec §19; D04): what Autonoetic remembers about you,
 * with the evidence for each memory, how confident it is, and whether you corrected it. Save,
 * Correct, Ignore and Delete each apply exactly once. If the backend does not serve this review
 * yet, a link to the web app's memory page is shown instead.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../../src/messaging/client';
import type { MemoryItemView, ReviewUnavailable } from '../../../src/messaging/protocol';

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';

type Tier = MemoryItemView['tier'];
const TIERS: { id: Tier | 'all'; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'temporary', label: 'Temporary' },
  { id: 'possible_interest', label: 'Possible interests' },
  { id: 'durable', label: 'Lasting' },
];
const TIER_LABEL: Record<Tier, string> = { temporary: 'Temporary', possible_interest: 'Possible interest', durable: 'Lasting' };
const CORRECTION: Record<MemoryItemView['correction_state'], string> = { none: 'Not corrected', corrected: 'Corrected by you', disputed: 'Disputed' };

export function Unavailable({ view, page }: { view: ReviewUnavailable; page: string }) {
  const why =
    view.reason === 'signed_out'
      ? 'Sign in to see this.'
      : view.reason === 'offline'
        ? 'Your account cannot be reached right now.'
        : 'This review is not available in the extension yet.';
  return (
    <p className="mt-3" data-testid="review-fallback">
      {why}{' '}
      <a className="underline" href={view.fallbackUrl} target="_blank" rel="noreferrer">
        Open {page} in the Autonoetic web app
      </a>
    </p>
  );
}

export default function MemoryTab() {
  const [tier, setTier] = useState<Tier | 'all'>('all');
  const [view, setView] = useState<{ available: true; items: MemoryItemView[] } | ReviewUnavailable | null>(null);
  const [editing, setEditing] = useState<{ id: string; label: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => setView(await request('memory/list', tier === 'all' ? {} : { tier })), [tier]);

  useEffect(() => {
    let active = true;
    request('memory/list', tier === 'all' ? {} : { tier })
      .then((v) => active && setView(v))
      .catch(() => active && setNote('The extension did not answer. Reload this page.'));
    return () => {
      active = false;
    };
  }, [tier]);

  const act = async (item: MemoryItemView, action: 'save' | 'ignore' | 'delete' | 'correct', correctedLabel?: string) => {
    setBusy(item.memory_id);
    setNote(null);
    try {
      const result = await request('memory/act', { memoryId: item.memory_id, action, ...(correctedLabel ? { correctedLabel } : {}) });
      if ('available' in result) setView(result);
      else {
        setNote(
          action === 'save'
            ? `Saved “${item.label}”: it will be kept.`
            : action === 'correct'
              ? 'Correction saved.'
              : action === 'ignore'
                ? `Ignored “${item.label}”.`
                : `Deleted “${item.label}”.`,
        );
        setEditing(null);
        await load();
      }
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <section aria-labelledby="memory-heading">
      <h2 id="memory-heading" className="text-lg font-semibold">
        Memory
      </h2>
      <p className="mt-1 text-slate-600">What Autonoetic remembers from your activity, and the evidence for it.</p>
      <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Show">
        {TIERS.map((t) => (
          <button key={t.id} type="button" className={button} aria-pressed={tier === t.id} onClick={() => setTier(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {note && (
        <p className="mt-3" role="status">
          {note}
        </p>
      )}
      {!view ? (
        <p className="mt-3">Loading…</p>
      ) : !view.available ? (
        <Unavailable view={view} page="your memory" />
      ) : view.items.length === 0 ? (
        <p className="mt-3" data-testid="memory-empty">
          Nothing remembered here yet.
        </p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2" aria-label="Memories">
          {view.items.map((item) => (
            <li key={item.memory_id} className="rounded-md border border-slate-200 p-3" data-testid="memory-item" data-id={item.memory_id}>
              <p className="font-semibold">{item.label}</p>
              <dl className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1">
                <dt>Kind</dt>
                <dd>
                  {TIER_LABEL[item.tier]}
                  {item.saved ? ', saved by you' : ''}
                </dd>
                <dt>Confidence</dt>
                <dd>{Math.round(item.confidence * 100)}%</dd>
                <dt>Correction</dt>
                <dd>{CORRECTION[item.correction_state]}</dd>
              </dl>
              <p className="mt-2 font-medium">Evidence</p>
              <ul className="list-disc pl-5">
                {item.evidence.map((e) => (
                  <li key={`${e.url_id}-${e.observed_at}`}>
                    {e.title ?? 'A page you visited'} · {new Date(e.observed_at).toLocaleDateString()}
                  </li>
                ))}
              </ul>
              {editing?.id === item.memory_id ? (
                <form
                  className="mt-2 flex flex-wrap gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void act(item, 'correct', editing.label);
                  }}
                >
                  <label className="flex flex-col">
                    Corrected text
                    <input className="rounded border border-slate-300 px-2 py-1" value={editing.label} maxLength={200} onChange={(e) => setEditing({ id: item.memory_id, label: e.target.value })} />
                  </label>
                  <button type="submit" className={button} disabled={busy !== null || !editing.label.trim()}>
                    Save correction
                  </button>
                  <button type="button" className={button} onClick={() => setEditing(null)}>
                    Cancel
                  </button>
                </form>
              ) : (
                <div className="mt-2 flex flex-wrap gap-2">
                  {!item.saved && (
                    <button type="button" className={button} disabled={busy !== null} onClick={() => void act(item, 'save')}>
                      Save
                    </button>
                  )}
                  <button type="button" className={button} disabled={busy !== null} onClick={() => setEditing({ id: item.memory_id, label: item.label })}>
                    Correct
                  </button>
                  <button type="button" className={button} disabled={busy !== null} onClick={() => void act(item, 'ignore')}>
                    Ignore
                  </button>
                  <button type="button" className={button} disabled={busy !== null} onClick={() => void act(item, 'delete')}>
                    Delete
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

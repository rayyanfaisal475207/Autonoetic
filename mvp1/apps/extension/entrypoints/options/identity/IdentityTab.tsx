/**
 * Identity review (plan module M24; extension spec §13, §19; D11): people Autonoetic is not sure
 * about, with where each was seen and in what context. Same person / Different people / Not sure
 * each apply exactly once; "Not sure" never merges anyone and is not asked again. If the backend
 * does not serve this review yet, a link to the web app's page is shown instead.
 */
import { useCallback, useEffect, useState } from 'react';
import { MessageError, request } from '../../../src/messaging/client';
import type { IdentityReviewView, ReviewUnavailable } from '../../../src/messaging/protocol';
import { Unavailable } from '../memory/MemoryTab';

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';

const DONE: Record<'same' | 'different' | 'not_sure', string> = {
  same: 'Marked as the same person.',
  different: 'Marked as different people.',
  not_sure: 'Left as they are. You will not be asked about them again.',
};

export default function IdentityTab() {
  const [view, setView] = useState<{ available: true; reviews: IdentityReviewView[] } | ReviewUnavailable | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => setView(await request('identity/list', {})), []);

  useEffect(() => {
    let active = true;
    request('identity/list', {})
      .then((v) => active && setView(v))
      .catch(() => active && setNote('The extension did not answer. Reload this page.'));
    return () => {
      active = false;
    };
  }, []);

  const decide = async (review: IdentityReviewView, decision: 'same' | 'different' | 'not_sure') => {
    setBusy(true);
    setNote(null);
    try {
      const result = await request('identity/decide', { reviewId: review.review_id, decision });
      if ('available' in result) setView(result);
      else {
        setNote(DONE[decision]);
        await load();
      }
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="identity-heading">
      <h2 id="identity-heading" className="text-lg font-semibold">
        People
      </h2>
      <p className="mt-1 text-slate-600">People Autonoetic is not sure about. Nothing is merged unless you say they are the same person.</p>
      {note && (
        <p className="mt-3" role="status">
          {note}
        </p>
      )}
      {!view ? (
        <p className="mt-3">Loading…</p>
      ) : !view.available ? (
        <Unavailable view={view} page="people" />
      ) : view.reviews.length === 0 ? (
        <p className="mt-3" data-testid="identity-empty">
          Nothing to review.
        </p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2" aria-label="People to review">
          {view.reviews.map((review) => (
            <li key={review.review_id} className="rounded-md border border-slate-200 p-3" data-testid="identity-review">
              <p className="font-semibold">Are these the same person?</p>
              <ul className="mt-1 list-disc pl-5">
                {review.candidates.map((c) => (
                  <li key={c.candidate_id}>
                    <strong>{c.display_name}</strong> — {c.context} (from {c.source})
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-slate-600">Autonoetic’s guess: {Math.round(review.confidence * 100)}% likely the same.</p>
              <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label="Your answer">
                <button type="button" className={button} disabled={busy} onClick={() => void decide(review, 'same')}>
                  Same person
                </button>
                <button type="button" className={button} disabled={busy} onClick={() => void decide(review, 'different')}>
                  Different people
                </button>
                <button type="button" className={button} disabled={busy} onClick={() => void decide(review, 'not_sure')}>
                  Not sure
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

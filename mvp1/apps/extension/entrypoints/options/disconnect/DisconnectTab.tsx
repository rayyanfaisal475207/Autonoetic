/**
 * Disconnect (plan module M27; extension spec §17; D05): the three choices, each explained before
 * it happens. This browser stops at once; the account is told as soon as it can be reached; then
 * the extension signs out. Collecting again later starts over through onboarding.
 */
import { useEffect, useState } from 'react';
import { MessageError, request } from '../../../src/messaging/client';
import type { DisconnectChoiceView, DisconnectView } from '../../../src/messaging/protocol';
import { runtime, tabs } from '../../../src/platform/browser';

const button = 'rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 focus-visible:outline-2 disabled:opacity-60';
const ORDER: DisconnectChoiceView[] = ['stop_collection', 'stop_and_exclude', 'stop_and_delete'];

type Choices = Record<DisconnectChoiceView, { title: string; keeps: string; removes: string }>;

export default function DisconnectTab() {
  const [choices, setChoices] = useState<Choices | null>(null);
  const [current, setCurrent] = useState<DisconnectView | null>(null);
  const [signedIn, setSignedIn] = useState(false);
  const [choice, setChoice] = useState<DisconnectChoiceView>('stop_collection');
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([request('disconnect/status', {}), request('status/get', {})])
      .then(([d, s]) => {
        if (!active) return;
        setChoices(d.choices);
        setCurrent(d.disconnect);
        setSignedIn(s.account.signedIn);
      })
      .catch(() => active && setNote('The extension did not answer. Reload this page.'));
    return () => {
      active = false;
    };
  }, []);

  const run = async () => {
    setBusy(true);
    setConfirming(false);
    try {
      const { disconnect } = await request('disconnect/run', { choice });
      setCurrent(disconnect);
      setSignedIn(!disconnect.done);
      setNote(disconnect.done ? 'Disconnected. This browser no longer collects anything.' : 'This browser stopped collecting. Your account will be told as soon as it can be reached.');
    } catch (error) {
      setNote(error instanceof MessageError ? error.message : 'That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  if (!choices) return <p>{note ?? 'Loading…'}</p>;

  return (
    <section aria-labelledby="disconnect-heading">
      <h2 id="disconnect-heading" className="text-lg font-semibold">
        Disconnect
      </h2>
      {note && (
        <p className="mt-2" role="status">
          {note}
        </p>
      )}

      {current && (
        <div className="mt-3 rounded-md border border-slate-300 bg-slate-50 p-3" data-testid="disconnect-state" data-done={current.done ? 'true' : 'false'}>
          <p className="font-semibold">{current.done ? 'Disconnected' : 'Disconnecting'}</p>
          <p className="mt-1">
            You chose “{choices[current.choice].title}” on {new Date(current.requestedAt).toLocaleString()}.
          </p>
          {current.done && (
            <button type="button" className={`${button} mt-2 bg-white`} onClick={() => void tabs.open(runtime.url('onboarding.html'))}>
              Start collecting again…
            </button>
          )}
        </div>
      )}

      {signedIn ? (
        <form
          className="mt-3"
          onSubmit={(e) => {
            e.preventDefault();
            setConfirming(true);
          }}
        >
          <fieldset className="flex flex-col gap-2">
            <legend className="font-medium">What should happen to what was already collected?</legend>
            {ORDER.map((id) => (
              <label key={id} className="flex gap-2 rounded-md border border-slate-200 p-3">
                <input type="radio" name="choice" value={id} checked={choice === id} onChange={() => setChoice(id)} />
                <span>
                  <span className="font-semibold">
                    {choices[id].title}
                    {id === 'stop_collection' ? ' (recommended)' : ''}
                  </span>
                  <span className="block">{choices[id].keeps}</span>
                  <span className="block text-slate-600">{choices[id].removes}</span>
                </span>
              </label>
            ))}
          </fieldset>
          {confirming ? (
            <div className="mt-3 rounded-md border border-red-300 bg-red-50 p-3" role="alertdialog" aria-labelledby="disconnect-confirm">
              <p id="disconnect-confirm">
                {choices[choice].title}: {choices[choice].removes}
              </p>
              <div className="mt-2 flex gap-2">
                <button type="button" className={`${button} border-red-400 text-red-800`} disabled={busy} onClick={() => void run()}>
                  Disconnect
                </button>
                <button type="button" className={button} onClick={() => setConfirming(false)}>
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <button type="submit" className={`${button} mt-3`}>
              Disconnect…
            </button>
          )}
        </form>
      ) : (
        !current && <p className="mt-3">This browser is not connected to an Autonoetic account.</p>
      )}
    </section>
  );
}

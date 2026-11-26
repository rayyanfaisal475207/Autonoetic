/**
 * Onboarding (plan module M08; extension spec §5 steps 1-7; decisions D02, D17).
 *
 * Collection is off until the user presses Enable on the last step. "Metadata only" is
 * preselected. Choosing "Full processing" asks Chrome for page access inside the click (Chrome only
 * grants permissions from a user gesture); if the user declines, the extension stays metadata-only
 * and says so. The worker re-checks the permission and never trusts this page's word for it.
 */
import { useEffect, useState, type ReactNode } from 'react';
import { MessageError, request } from '../../src/messaging/client';
import type { ConsentViewMessage, StatusView } from '../../src/messaging/protocol';
import { STARTER_CATEGORIES, STARTER_CATEGORY_LABELS, type StarterCategory } from '../../src/core/privacy/starter-list';
import { permissions } from '../../src/platform/browser';

const FULL_ACCESS = ['https://*/*', 'http://*/*'];

type Step = 'welcome' | 'sign-in' | 'collected' | 'mode' | 'private' | 'enable' | 'done';

const NEVER_COLLECTED = [
  'Passwords, form fields and anything you type',
  'Cookies, sign-in tokens and payment details',
  'Your browsing history from before you enable collection',
  'Incognito windows',
  'Pages you mark private, and the private site categories below',
];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-6" aria-labelledby={`h-${title}`}>
      <h2 id={`h-${title}`} className="text-lg font-semibold">
        {title}
      </h2>
      <div className="mt-2 space-y-2 text-slate-700">{children}</div>
    </section>
  );
}

function Next({ onClick, label = 'Continue', disabled = false }: { onClick: () => void; label?: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="mt-6 rounded bg-slate-900 px-4 py-2 text-white hover:bg-slate-700 focus-visible:outline-2 disabled:opacity-60"
    >
      {label}
    </button>
  );
}

export default function App() {
  const [step, setStep] = useState<Step>('welcome');
  const [status, setStatus] = useState<StatusView | null>(null);
  const [consent, setConsent] = useState<ConsentViewMessage | null>(null);
  const [mode, setMode] = useState<'metadata_only' | 'full'>('metadata_only');
  const [categories, setCategories] = useState<StarterCategory[]>([...STARTER_CATEGORIES]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [connected, setConnected] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([request('status/get', {}), request('consent/get', {})])
      .then(([s, c]) => {
        if (!active) return;
        setStatus(s);
        setConsent(c);
        if (c.state === 'enabled' || c.state === 'paused') setStep('done');
      })
      .catch(() => active && setError('The extension is starting. Reload this page in a moment.'));
    return () => {
      active = false;
    };
  }, []);

  const signedIn = status?.account.signedIn === true;

  const guard = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof MessageError ? failure.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const signIn = () =>
    guard(async () => {
      await request('auth/signIn', {});
      setStatus(await request('status/get', {}));
    });

  const beginReview = () =>
    guard(async () => {
      setConsent(await request('consent/beginReview', {}));
      setStep('mode');
    });

  const notNow = () =>
    guard(async () => {
      setConsent(await request('consent/leaveReview', {}));
      setStep('welcome');
    });

  const enable = () => {
    // Ask for page access first, synchronously inside the click, before any await.
    const asked = mode === 'full' ? permissions.requestOrigins(FULL_ACCESS) : Promise.resolve(false);
    void guard(async () => {
      const granted = mode === 'full' ? await asked.catch(() => false) : false;
      const chosen = mode === 'full' && granted ? 'full' : 'metadata_only';
      if (mode === 'full' && !granted) setNote('Page access was not granted, so collection uses Metadata only.');
      const result = await request('consent/enable', { mode: chosen, starterCategories: categories });
      setConsent(result);
      setStep('done');
      setConnected((await request('auth/connectionTest', {})).connected);
    });
  };

  const toggle = (category: StarterCategory) =>
    setCategories((current) => (current.includes(category) ? current.filter((c) => c !== category) : [...current, category]));

  return (
    <main className="mx-auto max-w-2xl p-8 font-sans text-slate-900">
      <h1 className="text-2xl font-semibold">Set up Autonoetic</h1>
      <p className="mt-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2" role="status" data-testid="onboarding-collection">
        {consent?.collecting ? 'Collection on' : 'Collection off'}
      </p>

      {step === 'welcome' && (
        <Section title="Collection is off">
          <p>
            Autonoetic can remember what you read on the web so your assistant knows your projects. It collects nothing until
            you finish these steps and choose to enable it.
          </p>
          <Next onClick={() => setStep('sign-in')} label="Start" />
        </Section>
      )}

      {step === 'sign-in' && (
        <Section title="Sign in">
          {signedIn ? (
            <p>
              Signed in as <strong data-testid="onboarding-account">{status?.account.accountEmail}</strong>. Check that this is
              your account.
            </p>
          ) : (
            <p>Sign in to the Autonoetic account this browser should be connected to.</p>
          )}
          {signedIn ? (
            <Next onClick={() => setStep('collected')} />
          ) : (
            <Next onClick={() => void signIn()} label={busy ? 'Signing in…' : 'Sign in'} disabled={busy} />
          )}
        </Section>
      )}

      {step === 'collected' && (
        <Section title="What may be collected">
          <p>
            For pages you allow: the page address, its title, the site, when you visited and how long you actively read it. Page
            text is read only for pages you allow full processing on, and only when a page matters to your goals or you press
            Save.
          </p>
          <h3 className="mt-4 font-semibold">Never collected</h3>
          <ul className="list-disc pl-6" data-testid="never-collected">
            {NEVER_COLLECTED.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <Next onClick={() => void beginReview()} disabled={busy} />
        </Section>
      )}

      {step === 'mode' && (
        <Section title="How much may be collected">
          <fieldset className="space-y-3">
            <legend className="sr-only">Starting mode</legend>
            <label className="flex gap-3">
              <input type="radio" name="mode" value="metadata_only" checked={mode === 'metadata_only'} onChange={() => setMode('metadata_only')} />
              <span>
                <strong>Metadata only (recommended)</strong>: addresses, titles and time spent. Page text is never sent.
              </span>
            </label>
            <label className="flex gap-3">
              <input type="radio" name="mode" value="full" checked={mode === 'full'} onChange={() => setMode('full')} />
              <span>
                <strong>Full processing</strong>: also the readable text of important pages. Chrome will ask you to allow page
                access.
              </span>
            </label>
          </fieldset>
          <p className="text-sm">Private pages are never collected in either mode. You can change this later in Settings.</p>
          <Next onClick={() => setStep('private')} />
        </Section>
      )}

      {step === 'private' && (
        <Section title="Private sites">
          <p>These kinds of sites are private from the start: nothing about them is collected. Untick a category to allow it.</p>
          <ul className="space-y-2" data-testid="starter-categories">
            {STARTER_CATEGORIES.map((category) => (
              <li key={category}>
                <label className="flex gap-3">
                  <input type="checkbox" checked={categories.includes(category)} onChange={() => toggle(category)} />
                  <span>{STARTER_CATEGORY_LABELS[category]}</span>
                </label>
              </li>
            ))}
          </ul>
          <Next onClick={() => setStep('enable')} />
        </Section>
      )}

      {step === 'enable' && (
        <Section title="Enable collection">
          <p>
            Collection starts now and covers only what happens from this moment. Mode: <strong>{mode === 'full' ? 'Full processing' : 'Metadata only'}</strong>.
            Private categories: {categories.length} of {STARTER_CATEGORIES.length}.
          </p>
          <div className="flex gap-3">
            <Next onClick={enable} label={busy ? 'Enabling…' : 'Enable collection'} disabled={busy} />
            <button type="button" className="mt-6 rounded border border-slate-300 px-4 py-2 hover:bg-slate-100" onClick={() => void notNow()} disabled={busy}>
              Not now
            </button>
          </div>
        </Section>
      )}

      {step === 'done' && (
        <Section title="You are set up">
          <p data-testid="onboarding-mode">
            Collecting with <strong>{consent?.startingMode === 'full' ? 'Full processing' : 'Metadata only'}</strong>. Pause any time
            from the toolbar button.
          </p>
          {note && <p className="text-amber-800">{note}</p>}
          <p data-testid="connection-test">
            {connected === null ? 'Checking the connection…' : connected ? 'Connected to Autonoetic.' : 'Could not reach Autonoetic. Activity is kept and sent later.'}
          </p>
        </Section>
      )}

      {error && (
        <p className="mt-4 text-red-800" role="alert">
          {error}
        </p>
      )}
    </main>
  );
}

/**
 * Popup placeholder for M00. It states the collection status in words (never by colour alone).
 * The real popup (status, pause, current page state, quick rules) arrives in M13.
 */
export default function App() {
  return (
    <main className="w-80 p-4 font-sans text-slate-900">
      <h1 className="text-base font-semibold">Autonoetic</h1>
      <p
        className="mt-3 flex items-center gap-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2"
        role="status"
        data-testid="collection-status"
      >
        <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full bg-slate-400" />
        <span>Collection off</span>
      </p>
      <p className="mt-3 text-sm text-slate-600">
        Nothing is collected until you sign in and enable collection.
      </p>
    </main>
  );
}

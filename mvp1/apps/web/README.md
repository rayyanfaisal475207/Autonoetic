# apps/web

The Autonoetic MVP 1 web app (implementation plan C01). It uses:
- Next.js App Router with TypeScript;
- Tailwind CSS v4 with shadcn/ui components (`src/components/ui`);
- TanStack Query;
- the generated client in [`packages/api-client`](../../packages/api-client).

Screens follow the [MVP 1 wireframes](../../docs/web/wireframes.md).

## Run it

```sh
# from mvp1/
npm install                      # npm workspace: this app + the API client
npm run dev --workspace @autonoetic/web   # http://localhost:3000, proxies /api to :8000
```

The API must be running, for example with `docker compose ... --profile foundation up`. The Compose `foundation` profile also starts this app on port 3000.

The browser only talks to the web origin. `/api/*` is rewritten to `AUTONOETIC_API_ORIGIN` (default `http://127.0.0.1:8000`), so the session cookie is first-party. The Google OAuth callback also comes back through `/api`.

## Checks (all run in CI, job `web`)

| Command | What |
|---|---|
| `npm run lint` | ESLint (`eslint-config-next`: core web vitals, TypeScript, jsx-a11y) |
| `npm run typecheck` | `tsc --noEmit` (strict, `noUncheckedIndexedAccess`) |
| `npm test` | Vitest and Testing Library component tests (jsdom) |
| `npm run build` | Production build (standalone output for the Docker image) |
| `npm run e2e` | Playwright on the production build. The API is mocked in the browser, and axe checks WCAG 2.2 AA. Run `npx playwright install chromium` once. |

## Conventions

- **Permissions are displayed, never decided, here.** Eligibility, consent state and who the user is always come from the API.
- **Every panel has a visible state:**
  - `<Pending>` says what is still happening after 10 s;
  - `<PanelError>` explains the error with a retry button;
  - the offline banner appears when the network drops.
- **Mutations** carry an `Idempotency-Key`; the client adds one.
- **No durable storage in the browser.** The query cache is cleared on sign-out, and evidence excerpts are fetched on demand.
- **Accessibility:**
  - "Skip to content" is the first focusable element;
  - every input has a label;
  - live regions are used for status changes.

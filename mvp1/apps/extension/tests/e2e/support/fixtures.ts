/**
 * Playwright fixtures for the extension (plan module M04).
 *
 * Every test gets a fresh Chromium profile with the unpacked build loaded, a reset mock
 * backend and helpers. Build first: `npm run test:e2e` runs `npm run build` before the suite.
 *
 * Helpers that drive extension features (enableCollection, setRule, pause, advanceIdle) are
 * added here by the modules that build those features (M08, M12, M17).
 */
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test as base, chromium, expect, type BrowserContext, type CDPSession, type Page, type Worker } from '@playwright/test';
import { MOCK_ORIGIN, SITE_PORT, startMockBackend, startSite } from './servers';

const EXTENSION_DIR = resolve(fileURLToPath(new URL('../../..', import.meta.url)));
const BUILD_DIR = join(EXTENSION_DIR, '.output', 'chrome-mv3');
const DEV_KEY = JSON.parse(readFileSync(join(EXTENSION_DIR, 'config', 'dev-extension-key.json'), 'utf8')) as {
  extensionId: string;
};
export const EXTENSION_ID = DEV_KEY.extensionId;

const SITE_ROOT = resolve(EXTENSION_DIR, '../../tools/ext-test-site');
export const CANARIES = JSON.parse(readFileSync(join(SITE_ROOT, 'canaries.json'), 'utf8')) as Record<
  string,
  Record<string, string> | string
>;

/** Every canary string, flattened. */
export function allCanaries(): string[] {
  return Object.entries(CANARIES)
    .filter(([key]) => key !== '$comment')
    .flatMap(([, value]) => (typeof value === 'string' ? [value] : Object.values(value)));
}

/** The canaries of the given test pages only (for example the private ones). */
export function canariesFor(...pages: string[]): string[] {
  return pages.flatMap((key) => {
    const value = CANARIES[key];
    if (value === undefined) throw new Error(`no canaries for ${key}`);
    return typeof value === 'string' ? [value] : Object.values(value);
  });
}

export function siteUrl(host: 'site.test' | 'bank.test' | 'mail.test' | 'localhost', path = '/'): string {
  return `http://${host}:${SITE_PORT}${path}`;
}

export interface RecordedRequest {
  method: string;
  path: string;
  query: string;
  headers: Record<string, string>;
  body: unknown;
  status: number | null;
}

export interface MockInspection {
  requests: RecordedRequest[];
  audit: { type: string }[];
  [key: string]: unknown;
}

export class MockBackend {
  async reset(): Promise<void> {
    await this.post('/_/reset');
  }

  async inspect(): Promise<MockInspection> {
    const response = await fetch(`${MOCK_ORIGIN}/_/inspect`);
    return (await response.json()) as MockInspection;
  }

  /** Every /ext/v1 request the extension has sent since the last reset. */
  async sent(): Promise<RecordedRequest[]> {
    return (await this.inspect()).requests;
  }

  async queueFault(fault: string, options: { endpoint?: string; times?: number; retry_after_s?: number } = {}): Promise<void> {
    await this.post('/_/scenario', { fault, ...options });
  }

  async setState(state: Record<string, unknown>): Promise<void> {
    await this.post('/_/state', state);
  }

  async queueCommand(command: Record<string, unknown>): Promise<string> {
    const response = await this.post('/_/commands', command);
    return ((await response.json()) as { command_id: string }).command_id;
  }

  private async post(path: string, body?: unknown): Promise<Response> {
    const response = await fetch(`${MOCK_ORIGIN}${path}`, {
      method: 'POST',
      headers: body === undefined ? {} : { 'content-type': 'application/json' },
      body: body === undefined ? null : JSON.stringify(body),
    });
    if (!response.ok) {
      throw new Error(`mock ${path} answered ${response.status}: ${await response.text()}`);
    }
    return response;
  }
}

export class ExtensionHandle {
  constructor(
    readonly context: BrowserContext,
    readonly id: string,
  ) {}

  url(path: string): string {
    return `chrome-extension://${this.id}/${path}`;
  }

  async serviceWorker(): Promise<Worker> {
    const existing = this.context.serviceWorkers().find((w) => w.url().startsWith(this.url('')));
    return existing ?? this.context.waitForEvent('serviceworker', { timeout: 15_000 });
  }

  async openPopup(): Promise<Page> {
    const page = await this.context.newPage();
    await page.goto(this.url('popup.html'));
    return page;
  }

  /** Dump every IndexedDB database of the extension origin: { db: { store: records[] } }. */
  async readIndexedDb(): Promise<Record<string, Record<string, unknown[]>>> {
    const page = await this.context.newPage();
    await page.goto(this.url('popup.html'));
    const dump = await page.evaluate(async () => {
      const result: Record<string, Record<string, unknown[]>> = {};
      for (const info of await indexedDB.databases()) {
        if (!info.name) continue;
        const db = await new Promise<IDBDatabase>((ok, fail) => {
          const request = indexedDB.open(info.name as string);
          request.onsuccess = () => ok(request.result);
          request.onerror = () => fail(request.error);
        });
        const stores: Record<string, unknown[]> = {};
        for (const name of Array.from(db.objectStoreNames)) {
          stores[name] = await new Promise<unknown[]>((ok, fail) => {
            const request = db.transaction(name).objectStore(name).getAll();
            request.onsuccess = () => ok(request.result);
            request.onerror = () => fail(request.error);
          });
        }
        db.close();
        result[info.name] = stores;
      }
      return result;
    });
    await page.close();
    return dump;
  }

  /** Read chrome.storage (local and session) through an extension page. */
  async readStorage(): Promise<{ local: Record<string, unknown>; session: Record<string, unknown> }> {
    const page = await this.context.newPage();
    await page.goto(this.url('popup.html'));
    const storage = await page.evaluate(async () => {
      type Area = { get(keys: null): Promise<Record<string, unknown>> };
      const { storage: areas } = (globalThis as unknown as { chrome: { storage: { local: Area; session: Area } } })
        .chrome;
      return { local: await areas.local.get(null), session: await areas.session.get(null) };
    });
    await page.close();
    return storage;
  }

  /** Send a protocol request from an extension page (a trusted sender), as the UI would. */
  async request<T = unknown>(type: string, payload: Record<string, unknown> = {}): Promise<T> {
    const page = await this.context.newPage();
    await page.goto(this.url('popup.html'));
    const response = (await page.evaluate(
      ([t, p]) =>
        (globalThis as unknown as { chrome: { runtime: { sendMessage(m: unknown): Promise<unknown> } } }).chrome.runtime.sendMessage({
          kind: 'autonoetic/request',
          type: t,
          payload: p,
        }),
      [type, payload] as const,
    )) as { ok: boolean; result?: T; error?: { code: string; message: string } };
    await page.close();
    if (!response.ok) throw new Error(`${type} failed: ${response.error?.code} ${response.error?.message}`);
    return response.result as T;
  }

  /**
   * Sign in and enable collection the way a user does (onboarding through the worker), with all
   * starter categories on. `full` is accepted only if page access was granted, otherwise the
   * worker falls back to metadata-only.
   */
  async enableCollection(mode: 'metadata_only' | 'full' = 'metadata_only'): Promise<void> {
    const status = await this.request<{ account: { signedIn: boolean } }>('status/get');
    if (!status.account.signedIn) await this.request('auth/signIn');
    await this.request('consent/beginReview');
    await this.request('consent/enable', {
      mode,
      starterCategories: ['banking_payments', 'health', 'government_id', 'webmail', 'sign_in', 'local_network'],
    });
  }

  private control: Promise<Page> | undefined;

  /**
   * One extension page, opened once and kept, for requests that must not disturb engagement:
   * `request()` opens a tab per call, which moves the user's attention. Call it before the
   * scenario starts, so opening it is not part of what is measured.
   */
  openControlPage(): Promise<Page> {
    this.control ??= (async () => {
      const page = await this.context.newPage();
      await page.goto(this.url('popup.html'));
      return page;
    })();
    return this.control;
  }

  /** Like `request()`, but from the control page: no tab is opened, activated or closed. */
  async quietRequest<T = unknown>(type: string, payload: Record<string, unknown> = {}): Promise<T> {
    const page = await this.openControlPage();
    const response = (await page.evaluate(
      ([t, p]) =>
        (globalThis as unknown as { chrome: { runtime: { sendMessage(m: unknown): Promise<unknown> } } }).chrome.runtime.sendMessage({
          kind: 'autonoetic/request',
          type: t,
          payload: p,
        }),
      [type, payload] as const,
    )) as { ok: boolean; result?: T; error?: { code: string; message: string } };
    if (!response.ok) throw new Error(`${type} failed: ${response.error?.code} ${response.error?.message}`);
    return response.result as T;
  }

  /** Simulate chrome.idle (local builds only; see the `test/idle` hook). */
  async advanceIdle(state: 'active' | 'idle' | 'locked'): Promise<void> {
    await this.quietRequest('test/idle', { state });
  }

  /** Fire the engagement heartbeat now instead of waiting for the one-minute alarm. */
  async heartbeat(): Promise<void> {
    await this.quietRequest('test/heartbeat');
  }

  private cdp: Promise<CDPSession> | undefined;

  /**
   * One CDP session on one helper tab, opened once and never closed. Opening or closing tabs fires
   * tabs events that the observer listens to, and Chrome wakes the worker for them, so the
   * helpers below must not create tab events of their own.
   */
  private session(): Promise<CDPSession> {
    this.cdp ??= (async () => {
      const page = await this.context.newPage();
      await page.goto('about:blank');
      return this.context.newCDPSession(page);
    })();
    return this.cdp;
  }

  /** Ask Chrome (over CDP) which targets exist; the ground truth for the worker's state. */
  private async targets(): Promise<{ targetId: string; type: string; url: string }[]> {
    const cdp = await this.session();
    const { targetInfos } = (await cdp.send('Target.getTargets')) as {
      targetInfos: { targetId: string; type: string; url: string }[];
    };
    return targetInfos;
  }

  /** True while the extension's service worker is running. */
  async serviceWorkerRunning(): Promise<boolean> {
    return (await this.targets()).some((t) => t.type === 'service_worker' && t.url.startsWith(this.url('')));
  }

  /**
   * Stop the MV3 service worker, as Chrome does after ~30 s idle. Chrome starts it again on the
   * next extension event, including any tab event, because the observer listens to tabs.
   * (Playwright's own worker list notices the stop late, so this waits on Chrome's target list.)
   *
   * Extension pages that are still loading send startup requests that rightly wake the worker, so
   * let them settle first, and retry if a pending event revives the worker.
   */
  async killServiceWorker(): Promise<void> {
    const cdp = await this.session();
    for (const page of this.context.pages().filter((p) => p.url().startsWith(this.url('')))) {
      await page.waitForLoadState('load');
    }
    await new Promise((done) => setTimeout(done, 300));
    for (let attempt = 1; attempt <= 3; attempt += 1) {
      const target = (await this.targets()).find(
        (t) => t.type === 'service_worker' && t.url.startsWith(this.url('')),
      );
      if (!target) return;
      await cdp.send('Target.closeTarget', { targetId: target.targetId });
      try {
        await expect.poll(() => this.serviceWorkerRunning(), { timeout: 3_000 }).toBe(false);
        return;
      } catch (error) {
        if (attempt === 3) throw error;
      }
    }
  }
}

/** Assert that none of `canaries` occurs anywhere inside `haystack` (any JSON value). */
export function expectNoCanaries(haystack: unknown, canaries: readonly string[], where: string): void {
  const text = JSON.stringify(haystack);
  const leaked = canaries.filter((canary) => text.includes(canary));
  expect(leaked, `canary leak in ${where}`).toEqual([]);
}

interface WorkerFixtures {
  servers: void;
}

interface TestFixtures {
  /**
   * Load the extension with host access to the test-site origins (`http://*.test/*`) already
   * granted, as if the user had allowed full processing for those sites. Playwright cannot click
   * Chrome's permission prompt, so tests that need page access opt in with
   * `test.use({ pageAccess: true })`: a temporary copy of the build is loaded whose manifest also
   * lists that origin. The real manifest and `check:manifest` are untouched.
   */
  pageAccess: boolean;
  context: BrowserContext;
  extension: ExtensionHandle;
  mock: MockBackend;
}

/** A copy of the build with `http://*.test/*` granted. Same key, so the same extension ID. */
function buildWithPageAccess(): string {
  const dir = mkdtempSync(join(tmpdir(), 'autonoetic-e2e-build-'));
  cpSync(BUILD_DIR, dir, { recursive: true });
  const manifestPath = join(dir, 'manifest.json');
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8')) as { host_permissions?: string[] };
  manifest.host_permissions = [...(manifest.host_permissions ?? []), 'http://*.test/*'];
  writeFileSync(manifestPath, JSON.stringify(manifest));
  return dir;
}

export const test = base.extend<TestFixtures, WorkerFixtures>({
  servers: [
    async ({}, use) => {
      const mockServer = await startMockBackend();
      const site = await startSite();
      await use();
      await site.stop();
      await mockServer.stop();
    },
    { scope: 'worker', auto: true },
  ],

  // Reset before every test, even those that never look at the mock: the mock is shared by the
  // worker, and state left by one test (an undelivered command, a fault) must not reach the next.
  mock: [
    async ({}, use) => {
      const mock = new MockBackend();
      await mock.reset();
      await use(mock);
    },
    { auto: true },
  ],

  pageAccess: [false, { option: true }],

  context: async ({ pageAccess }, use) => {
    const profile = mkdtempSync(join(tmpdir(), 'autonoetic-e2e-'));
    const build = pageAccess ? buildWithPageAccess() : BUILD_DIR;
    const context = await chromium.launchPersistentContext(profile, {
      channel: 'chromium',
      headless: !process.env.HEADED,
      args: [
        `--disable-extensions-except=${build}`,
        `--load-extension=${build}`,
        '--host-resolver-rules=MAP *.test 127.0.0.1',
      ],
    });
    await use(context);
    await context.close();
    rmSync(profile, { recursive: true, force: true });
    if (build !== BUILD_DIR) rmSync(build, { recursive: true, force: true });
  },

  extension: async ({ context }, use) => {
    const handle = new ExtensionHandle(context, EXTENSION_ID);
    const worker = await handle.serviceWorker();
    expect(new URL(worker.url()).host, 'the build must use the pinned development ID').toBe(EXTENSION_ID);
    await use(handle);
  },
});

export { expect };

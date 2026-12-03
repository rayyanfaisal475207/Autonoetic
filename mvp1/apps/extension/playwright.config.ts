import { defineConfig } from '@playwright/test';

/**
 * End-to-end tests (plan module M04). Each test launches its own Chromium profile with the
 * unpacked build, so tests run one at a time against one mock backend and one test site.
 * Run with `npm run test:e2e` (builds first). Set HEADED=1 to watch.
 */
export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  retries: process.env.CI ? 1 : 0,
  // In CI, `github` turns each failing test into an annotation on the run page and in the email.
  reporter: process.env.CI ? [['list'], ['github'], ['html', { open: 'never' }]] : 'list',
  use: { trace: 'retain-on-failure' },
});

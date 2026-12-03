import { defineConfig } from '@playwright/test';

/**
 * Performance measurements and reliability drills (plan module M29). Same harness as the E2E
 * suite (tests/e2e/support), one test at a time. Run with `npm run test:perf` (builds first).
 * The numbers are printed and recorded in extension/evidence/.
 */
export default defineConfig({
  testDir: './tests/perf',
  fullyParallel: false,
  workers: 1,
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [['list'], ['github']] : 'list',
  use: { trace: 'retain-on-failure' },
});

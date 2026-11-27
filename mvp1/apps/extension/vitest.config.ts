import { defineConfig } from 'vitest/config';
import { WxtVitest } from 'wxt/testing/vitest-plugin';

// Run tests with `npm test` (scripts/run-vitest.mjs), not `npx vitest`, on Windows: the launcher
// fixes a drive-letter-case problem that otherwise makes every suite fail.
export default defineConfig({
  plugins: [WxtVitest()],
  // Build-time constants that wxt.config.ts injects into real builds.
  define: {
    __AUTONOETIC_API_ORIGIN__: JSON.stringify('http://127.0.0.1:8790'),
    __AUTONOETIC_ENVIRONMENT__: JSON.stringify('local'),
    __AUTONOETIC_WEB_APP_ORIGIN__: JSON.stringify('http://localhost:3000'),
  },
  test: {
    include: ['src/**/*.test.ts', 'tests/unit/**/*.test.ts'],
    restoreMocks: true,
    // In-memory IndexedDB for the storage layer's tests (plan M06).
    setupFiles: ['fake-indexeddb/auto'],
  },
});

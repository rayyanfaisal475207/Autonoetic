import { defineConfig } from 'vitest/config';
import { WxtVitest } from 'wxt/testing/vitest-plugin';

// Run tests with `npm test` (scripts/run-vitest.mjs), not `npx vitest`, on Windows: the launcher
// fixes a drive-letter-case problem that otherwise makes every suite fail.
export default defineConfig({
  plugins: [WxtVitest()],
  test: {
    include: ['src/**/*.test.ts', 'tests/unit/**/*.test.ts'],
    restoreMocks: true,
    // In-memory IndexedDB for the storage layer's tests (plan M06).
    setupFiles: ['fake-indexeddb/auto'],
  },
});

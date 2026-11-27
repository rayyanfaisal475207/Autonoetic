import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: ['.output/**', '.wxt/**', 'node_modules/**', 'coverage/**', 'src/contract/*.gen.*'],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: {
      globals: { ...globals.browser },
    },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // Code must never evaluate strings: MV3 forbids it and pages are untrusted (plan §9).
      'no-eval': 'error',
      'no-implied-eval': 'error',
      'no-new-func': 'error',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
  {
    // Only the platform adapters (and, from M06, the storage layer) may touch the extension
    // APIs. WXT auto-imports `browser`, so the global itself is restricted, not just imports.
    files: ['src/**/*.{ts,tsx}', 'entrypoints/**/*.{ts,tsx}'],
    ignores: ['src/platform/**', 'src/storage/**', '**/*.test.ts'],
    rules: {
      'no-restricted-globals': [
        'error',
        { name: 'chrome', message: 'Use the adapters in src/platform.' },
        { name: 'browser', message: 'Use the adapters in src/platform.' },
        { name: 'indexedDB', message: 'Use the storage layer in src/storage.' },
        { name: 'localStorage', message: 'Use the storage layer in src/storage.' },
        { name: 'sessionStorage', message: 'Use the storage layer in src/storage.' },
      ],
      'no-restricted-imports': [
        'error',
        {
          paths: [
            { name: 'wxt/browser', message: 'Use the adapters in src/platform.' },
            { name: 'idb', message: 'Use the storage layer in src/storage.' },
          ],
        },
      ],
    },
  },
  {
    // Pure core logic: injected time only, no extension APIs, no platform code (plan M05).
    files: ['src/core/**/*.ts'],
    ignores: ['**/*.test.ts'],
    rules: {
      'no-restricted-properties': [
        'error',
        { object: 'Date', property: 'now', message: 'Take a Clock; src/core never reads the wall clock.' },
        { object: 'performance', property: 'now', message: 'Take a Clock; src/core never reads the wall clock.' },
      ],
      'no-restricted-syntax': [
        'error',
        {
          selector: "NewExpression[callee.name='Date'][arguments.length=0]",
          message: 'Take a Clock; src/core never reads the wall clock.',
        },
      ],
      'no-restricted-globals': [
        'error',
        { name: 'chrome', message: 'src/core is pure: no extension APIs.' },
        { name: 'browser', message: 'src/core is pure: no extension APIs.' },
      ],
      'no-restricted-imports': [
        'error',
        {
          paths: [{ name: 'wxt/browser', message: 'src/core is pure: no extension APIs.' }],
          patterns: [{ group: ['**/platform/**', '**/storage/**'], message: 'src/core is pure.' }],
        },
      ],
    },
  },
  {
    // Playwright fixtures take an empty object pattern and call their callback `use`,
    // which the React hooks rule mistakes for the React 19 hook.
    files: ['tests/e2e/**/*.ts', 'tests/perf/**/*.ts'],
    languageOptions: { globals: { ...globals.node } },
    rules: { 'no-empty-pattern': 'off', 'react-hooks/rules-of-hooks': 'off' },
  },
  {
    files: ['scripts/**/*.mjs', '*.config.{js,ts}'],
    languageOptions: {
      globals: { ...globals.node },
    },
  },
);

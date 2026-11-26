/**
 * The architecture lint rules (plan module M05) catch what they promise to catch.
 */
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ESLint } from 'eslint';
import { beforeAll, describe, expect, it } from 'vitest';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const eslint = new ESLint({ cwd: ROOT });

async function rules(code: string, file: string): Promise<string[]> {
  const [result] = await eslint.lintText(code, { filePath: join(ROOT, file) });
  return (result?.messages ?? []).map((m) => m.ruleId ?? 'parse-error');
}

// The first lint loads the TypeScript parser and the whole config, which can take several
// seconds on a busy machine; do it once up front so each check runs against a warm linter.
beforeAll(async () => {
  await rules('export {};\n', 'src/core/warmup.ts');
}, 60_000);

describe('architecture lint rules', { timeout: 30_000 }, () => {
  it('ban reading the wall clock in src/core', async () => {
    expect(await rules('export const t = Date.now();\n', 'src/core/planted.ts')).toContain('no-restricted-properties');
    expect(await rules('export const d = new Date();\n', 'src/core/planted.ts')).toContain('no-restricted-syntax');
    expect(await rules('export const d = new Date(0);\n', 'src/core/planted.ts')).toEqual([]);
  });

  it('ban extension APIs and platform imports in src/core', async () => {
    expect(await rules('export const id = chrome.runtime.id;\n', 'src/core/planted.ts')).toContain('no-restricted-globals');
    expect(await rules("import { tabs } from '../platform/browser';\nexport { tabs };\n", 'src/core/planted.ts')).toContain(
      'no-restricted-imports',
    );
  });

  it('keep browser APIs inside src/platform', async () => {
    const code = 'export const id = browser.runtime.id;\n';
    expect(await rules(code, 'src/messaging/planted.ts')).toContain('no-restricted-globals');
    expect(await rules("import { browser } from 'wxt/browser';\nexport const b = browser;\n", 'src/feedback/planted.ts')).toContain(
      'no-restricted-imports',
    );
    expect(await rules("import { browser } from 'wxt/browser';\nexport const b = browser;\n", 'src/platform/planted.ts')).toEqual([]);
  });

  it('keep local data access inside src/storage', async () => {
    const idb = "import { openDB } from 'idb';\nexport { openDB };\n";
    expect(await rules("export const r = indexedDB.open('x');\n", 'src/feedback/planted.ts')).toContain(
      'no-restricted-globals',
    );
    expect(await rules(idb, 'src/transport/planted.ts')).toContain('no-restricted-imports');
    expect(await rules(idb, 'src/storage/planted.ts')).toEqual([]);
  });

  it('allow the wall clock outside src/core', async () => {
    expect(await rules('export const t = Date.now();\n', 'src/platform/planted.ts')).toEqual([]);
  });
});

#!/usr/bin/env node
/**
 * Start Vitest from the canonical path of this package.
 *
 * On Windows, a shell opened on "d:\..." (lower-case drive letter, which VS Code does) makes
 * Vitest load its runner twice under two spellings of the same path, and every suite fails with
 * "Cannot read properties of undefined (reading 'config')". Running from the real path
 * ("D:\...") avoids it. On other systems the path is unchanged.
 *
 * Usage: node scripts/run-vitest.mjs [vitest args...]
 */
import { spawnSync } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const packageDir = realpathSync.native(fileURLToPath(new URL('..', import.meta.url)));
const vitestBin = join(packageDir, 'node_modules', 'vitest', 'vitest.mjs');
const args = process.argv.slice(2);

const result = spawnSync(process.execPath, [vitestBin, ...(args.length ? args : ['run'])], {
  cwd: packageDir,
  stdio: 'inherit',
});
process.exit(result.status ?? 1);

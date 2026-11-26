#!/usr/bin/env node
/**
 * Fail if the built extension contains secrets, remote code or dynamic code evaluation.
 * Usage: node scripts/scan-bundle.mjs [build-dir]   (default .output/chrome-mv3)
 */
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { scanDirectory } from './lib/bundle-scan.mjs';

const root = resolve(fileURLToPath(new URL('..', import.meta.url)));
const buildDir = resolve(root, process.argv[2] ?? '.output/chrome-mv3');

if (!existsSync(buildDir)) {
  console.error(`scan-bundle: ${buildDir} not found. Run "npm run build" first.`);
  process.exit(1);
}

const { files, findings } = scanDirectory(buildDir);
if (files === 0) {
  console.error(`scan-bundle: no files found in ${buildDir}.`);
  process.exit(1);
}
if (findings.length > 0) {
  console.error(`scan-bundle: ${findings.length} forbidden pattern(s) in ${buildDir}:`);
  for (const f of findings) {
    console.error(`  - ${f.file}:${f.line} ${f.description} [${f.rule}]`);
  }
  process.exit(1);
}
console.log(`scan-bundle: ${files} file(s) in ${buildDir} are clean.`);

#!/usr/bin/env node
/**
 * Fail if the built manifest differs from the approved permission policy.
 * Usage: node scripts/check-manifest.mjs [build-dir]   (default .output/chrome-mv3)
 */
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkManifest } from './lib/manifest-policy.mjs';

const root = resolve(fileURLToPath(new URL('..', import.meta.url)));
const buildDir = resolve(root, process.argv[2] ?? '.output/chrome-mv3');
const manifestPath = join(buildDir, 'manifest.json');

if (!existsSync(manifestPath)) {
  console.error(`check-manifest: ${manifestPath} not found. Run "npm run build" first.`);
  process.exit(1);
}

const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const policy = JSON.parse(readFileSync(join(root, 'tests/manifest/approved-permissions.json'), 'utf8'));
const errors = checkManifest(manifest, policy);

if (errors.length > 0) {
  console.error(`check-manifest: ${manifestPath} does not match the approved permission set:`);
  for (const error of errors) {
    console.error(`  - ${error}`);
  }
  process.exit(1);
}
console.log(`check-manifest: ${manifestPath} matches the approved permission set.`);

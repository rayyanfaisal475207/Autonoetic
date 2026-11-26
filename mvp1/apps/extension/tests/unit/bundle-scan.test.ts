import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { scanDirectory, scanText } from '../../scripts/lib/bundle-scan.mjs';

// Fake secrets are assembled at runtime so that no literal secret pattern exists in the source
// (the repository's gitleaks scan would otherwise flag this test file).
const fake = {
  privateKey: ['-----BEGIN', 'PRIVATE KEY-----'].join(' '),
  googleKey: 'AI' + 'za' + 'B'.repeat(35),
  awsKey: 'AK' + 'IA' + 'ABCDEFGHIJKLMNOP',
  githubToken: 'gh' + 'p_' + 'a'.repeat(36),
  llmKey: 's' + 'k-' + 'x'.repeat(24),
};

const rules = (text: string) => scanText('bundle.js', text).map((f) => f.rule);

describe('scanText', () => {
  it('passes ordinary minified code', () => {
    expect(rules('const a=1;function f(){return a.evaluate?.("x")}export{f};')).toEqual([]);
    expect(rules('obj.eval(1); medieval(2);')).toEqual([]);
  });

  it('finds secrets', () => {
    expect(rules(`x="${fake.privateKey}"`)).toContain('private-key');
    expect(rules(`k="${fake.googleKey}"`)).toContain('google-api-key');
    expect(rules(`k="${fake.awsKey}"`)).toContain('aws-access-key');
    expect(rules(`t="${fake.githubToken}"`)).toContain('github-token');
    expect(rules(`t="${fake.llmKey}"`)).toContain('llm-api-key');
  });

  it('finds remote code and dynamic evaluation', () => {
    expect(rules('<script src="https://cdn.example.org/x.js"></script>')).toContain('remote-script-tag');
    expect(rules('import("https://cdn.example.org/x.js")')).toContain('remote-import');
    expect(rules('importScripts("//cdn.example.org/x.js")')).toContain('remote-import');
    expect(rules('eval(code)')).toContain('eval');
    expect(rules('const f=new Function("a","return a")')).toContain('new-function');
    expect(rules('setTimeout("alert(1)", 10)')).toContain('string-timer');
  });

  it('reports the line number', () => {
    expect(scanText('a.js', 'ok\nok\neval(x)')[0]?.line).toBe(3);
  });
});

describe('scanDirectory', () => {
  let dir: string | undefined;
  afterEach(() => {
    if (dir) rmSync(dir, { recursive: true, force: true });
  });

  it('walks nested folders and only scans text bundle files', () => {
    dir = mkdtempSync(join(tmpdir(), 'ext-scan-'));
    mkdirSync(join(dir, 'chunks'));
    writeFileSync(join(dir, 'manifest.json'), '{"name":"x"}');
    writeFileSync(join(dir, 'chunks', 'bad.js'), 'eval(x)');
    writeFileSync(join(dir, 'icon.png'), 'eval(x)');
    const result = scanDirectory(dir);
    expect(result.files).toBe(2);
    expect(result.findings).toHaveLength(1);
    expect(result.findings[0]?.file).toBe(join('chunks', 'bad.js'));
  });
});

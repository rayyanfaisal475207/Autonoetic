/**
 * Scan built extension files for things that must never ship (plan M00, §9.3):
 * secrets, remotely hosted code and dynamic code evaluation.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { extname, join, relative } from 'node:path';

/** @type {{ id: string, description: string, pattern: RegExp }[]} */
export const RULES = [
  { id: 'private-key', description: 'PEM private key', pattern: /-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----/ },
  { id: 'google-api-key', description: 'Google API key', pattern: /AIza[0-9A-Za-z_-]{35}/ },
  { id: 'aws-access-key', description: 'AWS access key ID', pattern: /\bAKIA[0-9A-Z]{16}\b/ },
  { id: 'github-token', description: 'GitHub token', pattern: /\bgh[pousr]_[A-Za-z0-9]{36,}\b/ },
  { id: 'slack-token', description: 'Slack token', pattern: /\bxox[abprs]-[A-Za-z0-9-]{10,}/ },
  { id: 'llm-api-key', description: 'LLM provider API key', pattern: /\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}/ },
  { id: 'jwt', description: 'embedded JWT', pattern: /\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/ },
  { id: 'remote-script-tag', description: 'remote <script src>', pattern: /<script[^>]+src=["']?(?:https?:)?\/\//i },
  { id: 'remote-import', description: 'remote import()/importScripts()', pattern: /\b(?:import|importScripts)\s*\(\s*["'`](?:https?:)?\/\//i },
  { id: 'eval', description: 'eval()', pattern: /(?<![.\w$])eval\s*\(/ },
  { id: 'new-function', description: 'new Function()', pattern: /\bnew\s+Function\s*\(/ },
  { id: 'string-timer', description: 'setTimeout/setInterval with a string', pattern: /\bset(?:Timeout|Interval)\s*\(\s*["'`]/ },
];

const SCANNED_EXTENSIONS = new Set(['.js', '.mjs', '.html', '.json', '.css', '.map', '.txt']);

/**
 * @param {string} fileName
 * @param {string} text
 * @returns {{ file: string, rule: string, description: string, line: number }[]}
 */
export function scanText(fileName, text) {
  const findings = [];
  for (const rule of RULES) {
    const flags = rule.pattern.flags.includes('g') ? rule.pattern.flags : `${rule.pattern.flags}g`;
    const regex = new RegExp(rule.pattern.source, flags);
    for (const match of text.matchAll(regex)) {
      const line = text.slice(0, match.index).split('\n').length;
      findings.push({ file: fileName, rule: rule.id, description: rule.description, line });
    }
  }
  return findings;
}

/** @param {string} dir @returns {string[]} */
function listFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? listFiles(path) : [path];
  });
}

/**
 * @param {string} dir the built extension directory
 * @returns {{ files: number, findings: ReturnType<typeof scanText> }}
 */
export function scanDirectory(dir) {
  const files = listFiles(dir).filter((path) => SCANNED_EXTENSIONS.has(extname(path)));
  const findings = files.flatMap((path) =>
    scanText(relative(dir, path), readFileSync(path, 'utf8')),
  );
  return { files: files.length, findings };
}

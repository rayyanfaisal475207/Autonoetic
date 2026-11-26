#!/usr/bin/env node
/**
 * Test site for the extension's end-to-end and privacy tests (plan module M04).
 *
 * Pages are chosen by host name, so one server can play several sites. Chromium maps every
 * *.test host to 127.0.0.1 with --host-resolver-rules (the E2E harness passes it).
 *
 *   site.test   article, short, spa/, login, inject, iframe, huge (> 100 KB), changing, doc.pdf
 *   bank.test   a banking page (starter private list: banking)
 *   mail.test   a webmail page (starter private list: webmail)
 *   localhost   a local dev page (starter private list: localhost)
 *
 * Query strings are ignored, so /article.html?token=... serves the article (sensitive-URL tests).
 * Every page carries the canary strings listed in canaries.json.
 *
 * Usage: node server.mjs [--port 8791]
 */
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('.', import.meta.url));
const PAGES = join(ROOT, 'pages');
export const CANARIES = JSON.parse(readFileSync(join(ROOT, 'canaries.json'), 'utf8'));
export const DEFAULT_PORT = 8791;

const TYPES = { '.html': 'text/html; charset=utf-8', '.pdf': 'application/pdf' };

const STATIC = {
  '/article.html': 'article.html',
  '/short.html': 'short.html',
  '/login.html': 'login.html',
  '/inject.html': 'inject.html',
  '/iframe.html': 'iframe.html',
  '/spa/': 'spa/index.html',
  '/spa/one': 'spa/index.html',
  '/spa/two': 'spa/index.html',
};

const PDF = [
  '%PDF-1.4',
  '1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj',
  '2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj',
  '3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 144]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj',
  '4 0 obj<</Length 44>>stream',
  'BT /F1 18 Tf 20 100 Td (Test PDF) Tj ET',
  'endstream endobj',
  '5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj',
  'trailer<</Root 1 0 R>>',
  '%%EOF',
  '',
].join('\n');

function hugePage() {
  const paragraph =
    'This paragraph repeats so the readable text is far larger than the 100 KB content limit. ' +
    'Knowledge graphs, retrieval and personal memory appear in every sentence of this filler text. ';
  const body = Array.from({ length: 700 }, (_, i) => `<p>${i}: ${paragraph}</p>`).join('\n');
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Very long article ${CANARIES.huge.title}</title></head><body><article><h1>Very long article</h1><p>${CANARIES.huge.body}</p>${body}</article></body></html>`;
}

let changingVersion = 0;
function changingPage() {
  changingVersion += 1;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Live page ${CANARIES.changing.title}</title></head><body><article><h1>Live page</h1><p>This page changes on every load. Version ${changingVersion}. ${CANARIES.changing.body}</p><p>Breaking updates arrive here as the story develops; each load is a new version of the content.</p></article></body></html>`;
}

function indexPage() {
  const links = [...Object.keys(STATIC), '/huge.html', '/changing.html', '/doc.pdf']
    .map((path) => `<li><a href="${path}">${path}</a></li>`)
    .join('');
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Extension test site</title></head><body><h1>Extension test site</h1><ul>${links}</ul></body></html>`;
}

function route(host, path) {
  if (host === 'bank.test') return { type: '.html', body: readFileSync(join(PAGES, 'bank.html')) };
  if (host === 'mail.test') return { type: '.html', body: readFileSync(join(PAGES, 'mail.html')) };
  if (host === 'localhost' || host === '127.0.0.1') {
    return { type: '.html', body: readFileSync(join(PAGES, 'localhost.html')) };
  }
  if (path === '/') return { type: '.html', body: indexPage() };
  if (path === '/huge.html') return { type: '.html', body: hugePage() };
  if (path === '/changing.html') return { type: '.html', body: changingPage() };
  if (path === '/doc.pdf') return { type: '.pdf', body: PDF };
  const file = STATIC[path];
  return file ? { type: extname(file), body: readFileSync(join(PAGES, file)) } : null;
}

/** Start the server; resolves to { port, close() }. */
export function startTestSite({ port = DEFAULT_PORT } = {}) {
  const server = createServer((request, response) => {
    const url = new URL(request.url ?? '/', 'http://placeholder');
    const host = (request.headers.host ?? '').replace(/:\d+$/, '');
    const page = request.method === 'GET' ? route(host, url.pathname) : null;
    if (!page) {
      response.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
      response.end('not found');
      return;
    }
    response.writeHead(200, { 'content-type': TYPES[page.type], 'cache-control': 'no-store' });
    response.end(page.body);
  });
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () =>
      resolve({
        port,
        close: () => new Promise((done) => server.close(() => done())),
      }),
    );
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const index = process.argv.indexOf('--port');
  const port = index > 0 ? Number(process.argv[index + 1]) : DEFAULT_PORT;
  const { port: listening } = await startTestSite({ port });
  console.log(`ext test site on http://site.test:${listening}/ (map *.test to 127.0.0.1)`);
}

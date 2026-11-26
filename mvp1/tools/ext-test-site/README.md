# tools/ext-test-site

Deterministic pages for the browser extension's end-to-end and privacy tests (extension plan module M04).

Every page carries unique **canary strings** in its title, body or form fields; the full list is in [`canaries.json`](canaries.json). The canary privacy suite browses these pages under each mode and rule, then checks two things:

- everything the mock backend received (`/_/inspect`);
- everything stored in the extension's IndexedDB.

A canary that appears where it is not allowed fails the build.

| Host | Pages | Used for |
|---|---|---|
| `site.test` | `article.html` (long readable article) | Full processing; relevance scoring |
| `site.test` | `short.html` | Low score |
| `site.test` | `spa/` (pushState routes) | SPA navigation |
| `site.test` | `login.html` (email, password, textarea and contenteditable with canaries) | Form fields are never read |
| `site.test` | `inject.html` (prompt-injection text) | Page text is untrusted data |
| `site.test` | `iframe.html` | Main frame only |
| `site.test` | `huge.html` (> 100 KB) | Content cap |
| `site.test` | `changing.html` (new version on every load) | Content-version changes |
| `site.test` | `doc.pdf` | PDF viewer pages |
| `bank.test` | any path | Starter private list: banking |
| `mail.test` | any path | Starter private list: webmail |
| `localhost` | any path | Starter private list: localhost |

**Query strings are ignored**, so `/article.html?token=CANARY-TOKEN-PARAM-1C2D` serves the article. The sensitive-URL tests use this.

## Run

From this folder:

```powershell
node server.mjs --port 8791
```

The E2E harness starts the server itself. It also launches Chromium with `--host-resolver-rules="MAP *.test 127.0.0.1"`, so `http://site.test:8791/` reaches this server.

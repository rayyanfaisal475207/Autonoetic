# autonoetic-worldgen

Seeded synthetic world generator (F4). See [datasets/README.md](../../datasets/README.md).

DS3 layout-hard parsing files (tables, two-column pages, running headers and footers) with gold transcripts: `python -m autonoetic_worldgen.layout <world dirs> --out datasets/ds3/layout-hard` (`autonoetic_worldgen/layout.py`; results in [docs/evidence/ds3.md](../../docs/evidence/ds3.md)).

Human audit worksheets and their score: `python -m autonoetic_worldgen audit-sheets <world dir>` and `audit-score <world dir>` (`autonoetic_worldgen/audit.py`; see [datasets/README.md](../../datasets/README.md#human-audit)).

DS2 gold coverage check (model-free; flags stated facts without a gold span, refuses the locked test partition): `python -m autonoetic_worldgen coverage <world dir>` (`autonoetic_worldgen/coverage.py`; rule and review in [docs/evidence/ds2-coverage.md](../../docs/evidence/ds2-coverage.md)).

## MVP 2 parts: Gmail and Drive (F12)

The MVP 2 renderers add a world's Gmail evidence (mvp2/README.md §5.2, §5.7); the Drive renderers follow. Deterministic, no model calls. Input is the MVP 1 specification plus a world's `spec/mvp2/` folder:

| File | Holds |
|---|---|
| `spec/mvp2/ledger.yaml` | the ledger extension: new statements of MVP 1 facts (email evidence for them), facts introduced only through email, and the commitments emails state |
| `spec/mvp2/email.yaml` | the mailbox: labels (which are selected), extra addresses (personal, role, newsletter), about 25 threads of about 80 messages typed by their §5.2 behaviour, and the mailbox events after Gmail is connected |

Templates use the MVP 1 placeholders, and a statement's source is `gmail:<thread>/<message>`. The MVP 1 build hashes only `spec/*.yaml`, and its manifest leaves out `gmail/`, `drive/` and `mvp2/`. So the MVP 1 package is byte-identical with or without the MVP 2 parts, whichever is built first.

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen check-google datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen build-google datasets/worlds/dev-02
```

```powershell
uv run --package autonoetic-worldgen python -m autonoetic_worldgen verify-google datasets/worlds/dev-02
```

`build-google` writes nothing when a check fails, and refuses the locked test partition before reading anything.

- `email_threads.py` builds every message from the ledger:
  - `Message-ID`, `In-Reply-To`, `References` and `Date` headers in the world's time zone;
  - Gmail-style quoting of the parent message;
  - signatures: an RFC 3676 `-- ` block, "Sent from my phone", or none;
  - forwards, which share the original's `origin_fingerprint`, so a forwarded statement never counts as independent corroboration;
  - Gmail labels, and arrival: in the mailbox at connection, or later as a timeline step.
- `gmail_render.py` writes what the mock Gmail loads (`gmail/profile.json`, `labels.json`, `messages/<id>.json` with `format=full`) and `gmail/history.jsonl`. Each history row is one `POST /_admin/changes` entry: `add`, `label_add`, `label_remove`, `delete` or `invalidate_history`. It also writes every message as `gmail/eml/<id>.eml`. The Gmail payload headers are the `.eml` file's own headers, so the two renders can't drift apart.
- `google_build.py` checks the §5.2 plan and writes the evidence:
  - `mvp2/ledger.jsonl`;
  - `mvp2/messages.jsonl`, one row per message;
  - `mvp2/evidence.jsonl`, gold → evidence: each fact and commitment span with its offsets in the email's new body text, its origin, and whether it is visible at connection;
  - `mvp2/injection.jsonl`, the planted email injections in the `datasets/injection` fixture vocabulary;
  - `mvp2/manifest.json`, with SHA-256 hashes.

Identifiers (Gmail message IDs, `Message-ID` tokens, MIME boundaries, signature styles) come from SHA-256 of the world's seed and the item's key. The same seed gives the same bytes.

Tests:
- `tests/test_gmail.py`:
  - the plans and the planted behaviours;
  - byte-identical rebuilds;
  - every message normalizes identically with `autonoetic.email.from_gmail` and `from_eml`, with the same chunks;
  - every ledger row resolves to its evidence;
  - the mock Gmail loads the output;
  - the checks catch planted mistakes.
- `tests/test_google_e2e.py` renders DEV-02 and runs the real Gmail connector's sync over HTTP against the mock through the whole mailbox timeline.

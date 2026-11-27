# Changelog — Autonoetic browser extension

## 1.0.0 — 2026-11-27

First version for controlled use (plan D25), built module by module (M00–M30) against `ext-contract 1.0.0`.

### Consent and account

- Collection stays off until the user signs in, reviews what is collected and enables it. Nothing is contacted before sign-in, and no browsing history is imported.
- Sign-in uses OAuth with PKCE. The access token stays in the worker; the refresh token is revoked on sign-out.
- Pause and Resume from the popup.

### Privacy

- A local privacy gate decides every page before anything is stored or sent: private, metadata only or full.
- Built-in private categories cover banking, health, government ID, webmail, sign-in pages and local network addresses.
- Site and page rules, and a default mode. Rules apply at once without a restart.
- Rules from the web app can only tighten privacy automatically. Anything that would loosen it waits for the user.
- Private pages leave no trace: no URL, title or hash is kept or sent.

### Measurement

- One visit session per page per 30 minutes. Refreshes don't inflate it; returns are counted as revisits.
- Active reading time counts only for the focused, active tab while the user is not idle, and is capped at 30 minutes per session.

### Events and delivery

- One metadata event per session, with an ID that stays the same through every retry. A worker stopped mid-send retries the same bytes, so nothing is counted twice.
- Delivery is bounded with backoff and a visible failure. A rule tightened while items wait removes them before sending.

### Importance

- A local importance score from goal, project and interest relevance (keywords), visits, engagement and Save, with weights and bands from central config.
- Every score comes with a plain-words explanation.

### Selective processing

- Readable text is extracted only from full-processing pages the user has given page access to, and only when they are important or saved.
- Text never comes from form fields or hidden content, and is capped at 100 KB.
- Text that hasn't changed, or was deleted, is never sent again.

### Feedback and review

- Save, Ignore and Delete from the popup.
- Settings tabs:
  - Activity: what was collected and why;
  - Memory: evidence, confidence and corrections;
  - People: "Not sure" never merges;
  - Delete;
  - Disconnect;
  - Status: every failure in words, with a safe action.

### Deletion and disconnect

- Delete one page, a site, a period or everything: locally at once, then in the account, with a status the user can follow until it completes.
- Disconnect offers three choices (stop only, stop and ignore, stop and delete), each explained first. Re-enabling starts over.
- Local retention removes activity after 30 days, diagnostics after 7, queued content after 24 hours, and tombstones after 2 years.

### Evidence

- Security review, performance and reliability drills: `extension/evidence/`.

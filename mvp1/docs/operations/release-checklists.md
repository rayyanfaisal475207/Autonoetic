# Release checklists

Two checks that need a person, done before each MVP release candidate is signed off. The results go in the MVP's readiness record in `docs/evidence/`. Automated checks (CI, the eval harness) are not repeated here.

## 1. Plain-language review (SRS QUAL-09)

Applies to every scope, consent and error text in the web app: connection and permission screens, consent and withdrawal, deletion, notifications settings, and every error message from `CHANGELOG-API.md`'s error codes as the web app words them.

A text passes when all of these hold:

1. It says what happens, in the user's terms: "We read the labels you pick", never "readonly scope granted".
2. It names the data it is about: which source, which items.
3. Scope and consent texts say what is **not** done as well as what is ("We never send email").
4. Error texts say what the user can do next: retry, reconnect, contact, or nothing needed.
5. Deletion texts say what is removed, what stays (for example audit entries), and whether it can be undone.
6. No internal names: no status codes, table names, job names or English-only abbreviations.
7. Sentences are short, mostly under 20 words, and use the active voice.
8. The text matches the product's behaviour. A claim the product doesn't enforce is a defect, not a wording problem.

Record each screen or error group as pass or fix, with the fixes made, in the readiness record.

## 2. Staging proofs

These run against the staging deployment with the team's synthetic Google test account. They prove what the local suites can't.

| Item | SRS | Proof to record |
|---|---|---|
| Delivery lag | PERF-05 | For 10 scheduled notifications: trigger time against delivery time. The target is a p95 within 5 minutes, and within 1 minute for time-critical ones |
| TLS in transit | SEC-05 | TLS 1.2 or later on every public endpoint, with no plain HTTP except a redirect. Record the test tool's output |
| Encryption at rest | SEC-05 | The disk or volume encryption setting for the database, object storage, the vector store and backups, from the host's console or configuration |
| Real-model interruptions | SAFE-09 | E20 from the real-model run once E21's claim extraction is fixed. The target is at most 15% unnecessary interruptions |
| Provider verification | REQ-4.2-20 | Each connector checklist's staging steps: [Gmail](../connectors/gmail-checklist.md), [Drive](../connectors/google-drive-checklist.md), [Calendar](../connectors/google-calendar-checklist.md) and its [expiry check](../connectors/google-calendar-expiry-check.md), [Contacts](../connectors/google-contacts-checklist.md), [Tasks](../connectors/google-tasks-checklist.md), and [GitHub](../connectors/github-checklist.md) |

Never record keys, tokens, tunnel addresses or real account names in a proof. Synthetic data only (ADR 004).

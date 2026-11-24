# Provider-verification checklist — <Provider / connector>

Copy this file to `docs/connectors/<provider>-checklist.md` for each connector and fill it in **before** the connector is called complete (implementation plan, *Provider-verification checklist*; Definition of Done → Connector). Re-verify before staging and before the pilot.

Quota numbers, token lifetimes, channel lifetimes, retry counts, polling intervals and historical windows go into versioned connector configuration, not code. The values written in the plan are initial assumptions until verified here.

| Field | Verified value | Source (doc URL or console screen) |
|---|---|---|
| Verification date (UTC) | | |
| Verified by | | |
| Application mode | Testing / internal / external (published). Registered-test-user limit: | |
| Requested scopes | Exact scope strings: | |
| Scope classification | Sensitive / restricted / non-sensitive, for each scope | |
| Least-privilege alternative considered | Narrower scope combination and why it is or isn't enough: | |
| Consent and verification | Consent screen, domain, publisher and security-assessment requirements; effect on the FYP route | |
| Token lifecycle | Access-token lifetime; refresh-token lifetime (including testing-mode expiry); rotation; revocation endpoint | |
| Reauthorization behaviour | What `invalid_grant` looks like; warning lead time configured (`refresh_expiry_hint`) | |
| Synchronization | Initial-sync parameters; incremental cursor; pagination; deletion signal; cursor-invalid signal (for example 410) | |
| Minimization window | Historical window and fields collected; fields dropped | |
| Push or poll | MVP 1: polling interval. Push: channel type, verification, renewal before expiry | |
| Webhook security | Signature / token / JWT verification, replay protection, endpoint validation | |
| Limits | Per-user and per-project quotas; rate-limit error shapes; `Retry-After` behaviour | |
| Retry policy | Classification of each error shape → `ErrorClass`; attempts (≤ 5) | |
| Data policy | Data classes collected; retention; model-provider exposure; synthetic/real eligibility | |
| Failure fallback | Mock fixtures, uploaded-evidence route or reduced capability that keeps the evaluated workflow working | |
| Evidence | Contract-suite run, fixture tests, staging proof with a synthetic test account, reviewer approval | |

## Decision

- [ ] Scopes approved (least privilege)
- [ ] Connector configuration updated with the verified values (commit: ______)
- [ ] Contract suite green against the mock provider for every fault scenario
- [ ] Staging proof recorded with a synthetic test account
- [ ] Disconnect × 3 choices and deletion verified

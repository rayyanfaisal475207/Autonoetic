# Findings, group D: non-functional, business and other requirements (76)

Reviewed on origin/main at 7c6b94e (#141 landed). Evidence is paths on main. Statuses: done, partial, missing, deviated, later.

## Performance

**Re-checked at `3c1b4a53` (2027-01-01, after R1–R7, #156, #158 and the M3-26 open items):** done 68 · partial 6 · deviated 1 (approved) · missing 0 · later 1. Each changed row says what closed it, followed by its earlier gap.

| ID | Status | Evidence on main | Gap or deviation | Approved? | Fix proposed | Size |
|---|---|---|---|---|---|---|
| PERF-01 | done | `docs/operations/latency-mvp1.md` (E26 `e26_api_ms_p95`), eval harness latency | Measured on dev hardware only | n/a | Remeasure on final hardware (PERF-13) | S |
| PERF-02 | done | latency-mvp1.md, retrieval p95 in eval reports | as PERF-01 | n/a | as PERF-01 | S |
| PERF-03 | deviated | eval reports; first-token target missed on the 4B tunnel set-up | Target re-accepted | yes: mvp3 decisions 2026-12-27 (PERF-03 re-accepted) | none | – |
| PERF-04 | done | E21 run: brief latency p95 13.0 s on VAL (target 30 s) | Simple-answer p95 on final hardware open | n/a | PERF-13 | S |
| PERF-05 | partial | Timing Engine + scheduler tests; E18 window share 0.875 | Delivery within 5 min / 1 min not measured end to end on staging | staging proofs deferred to user checklist (2026-12-31) | Add a delivery-lag metric to the scheduler and record it in the staging checklist | S |
| PERF-06 | done | `tests/integration/test_documents.py::test_upload_acknowledgement_latency` (p95 260 ms, `docs/evidence/mvp1-2.md`) | **Re-checked at `3c1b4a53`: #151 (recorded 100-page text test); OCR is MVP 4 (REQ-4.3-14).** Was: 100-page text processing in 2 min never measured; OCR part is MVP 4 (REQ-4.3-14) | no | A 100-page synthetic PDF processing-time test, recorded like the upload one | S |
| PERF-07 | done | connector sync timing in eval/connector tests | — | n/a | — | – |
| PERF-08 | done | `ingestion/inspect.py` MAX_UPLOAD_BYTES, page limits (REQ-4.3-03) | 5 GB per-user quota not checked here (group A covers REQ-4.3) | — | confirm with group A | – |
| PERF-10 | done | deletion blocks use (answers/retrieval tests on deleted items); reconciliation orphan metric + alert | **Re-checked at `3c1b4a53`: #148 (`test_deletion_latency`: blocked p95 485 ms, cleanup p95 1.46 s).** Was: No timing assertion: "blocks within 1 s" and "cleanup within 24 h, target 15 min" not measured | no | Record deletion-to-unusable latency and cleanup lag (E12 run already counts residue) | S |
| PERF-11 | done | MVP 2 reranker latency in eval reports | — | n/a | — | – |
| PERF-13 | later | latency recorded per operation (E26) | Recalibration on final hardware (TBD1) is a freeze-time step | SRS itself (TBD1) | At Configuration Freeze | – |

## Safety

| ID | Status | Evidence | Gap | Approved? | Fix | Size |
|---|---|---|---|---|---|---|
| SAFE-02 | done | separate need/suggestion/timing/delivery components (ADR 009), delivery gates tests | — | n/a | — | – |
| SAFE-03 | done | grounding/abstention (`answers/grounding.py`), E03 unsupported-claim rate | — | n/a | — | – |
| SAFE-05 | done | behaviour-v1 config neutral descriptions, M3-07 tests | — | n/a | — | – |
| SAFE-06 | done | email digest to account holder only (M3-26 runbook), no third-party contact path | — | n/a | — | – |
| SAFE-07 | done | `eval/tests/test_injection.py`, E29 suite, invariant 0 | DEV-only injection fix decision 2026-12-27 | yes | — | – |
| SAFE-09 | partial | budgets, same-topic limits, quiet hours (M3-13); E20 0 on VAL | Real-model E20 not measured (E21 path only) | no | Measure E20 in the real-model run when E21 is fixed | S |

## Security

| ID | Status | Evidence | Gap | Approved? | Fix | Size |
|---|---|---|---|---|---|---|
| SEC-01 | done | RLS in every migration, isolation suite (159 tests) | — | n/a | — | – |
| SEC-02 | done | isolation CI job; `test_isolation.py` information_schema guard (#136) | — | n/a | — | – |
| SEC-03 | done | 404-not-403 isolation tests | — | n/a | — | – |
| SEC-04 | done | `0001_roles.py`, `0002_foundation.py` (eval_ro synthetic-only, outbox_relay), ADR 002 | — | n/a | — | – |
| SEC-05 | partial | AES-GCM token encryption `connectors/sdk/crypto.py` | TLS 1.2+ in transit and at-rest encryption are deployment settings with no record | staging proofs deferred | Add TLS and at-rest items to the staging checklist and a short deployment note | S |
| SEC-06 | done | `secret-scan` job (gitleaks) in mvp1-ci.yml | — | n/a | — | – |
| SEC-07 | done | CSRF/headers tests | — | n/a | — | – |
| SEC-08 | done | rate-limit tests | — | n/a | — | – |
| SEC-09 | done | idempotency tests | — | n/a | — | – |
| SEC-10 | done | canary checks in `test_answers.py`, `test_injection.py`, real-model tests | — | n/a | — | – |
| SEC-11 | done | `audit_log` with `prev_hash`/`row_hash`, insert-only role | **Re-checked at `3c1b4a53`: #151 (`GET /audit-events`).** Was: No user-visible audit subset: no route in openapi.json | no | `GET /audit-events` (user's own, filtered to user-visible actions) plus a small Account screen list | M |
| SEC-14 | done | trivy images, osv-scanner + licence check in mvp1-ci.yml | — | n/a | — | – |
| SEC-16 | done | synthetic-only rule, tunnel to own model PC | **Re-checked at `3c1b4a53`: #149 (retention and training use recorded per model).** Was: Model registry records no provider retention/training terms | no | Add `retention` and `training_use` fields to `config/models/registry.yaml` and a check | S |
| SEC-18 | done | no end-to-end-encryption claim anywhere in apps or docs | — | n/a | — | – |

## Quality

| ID | Status | Evidence | Gap | Approved? | Fix | Size |
|---|---|---|---|---|---|---|
| QUAL-03 | done | structured-output repair tests and eval | — | n/a | — | – |
| QUAL-05 | partial | component scores in eval reports | E04 0.837 vs 0.85 target; claim F1 on the real model low (E21 cause) | E04 kept at 0.85 as target (2026-12-31); miss recorded | Claim-extraction fix (E21 cause) | L |
| QUAL-06 | done | config versions on outputs, deterministic ids, temp 0 | — | n/a | — | – |
| QUAL-07 | done | contract-drift + OpenAPI checks in CI, ADRs 001–009, forward-only migrations | — | n/a | — | – |
| QUAL-08 | done | stub model, recorded responses, mock providers, testcontainers | — | n/a | — | – |
| QUAL-09 | done | axe checks in Playwright e2e | **Re-checked at `3c1b4a53`: #156 (review and fixes), #158 (terms 1.1); the record is `plain-language-review.md`.** Was: Plain-language checklist review before release not recorded | no | Add the checklist to the M3-26 readiness record and review it | S |
| QUAL-10 | done | `infra/observability/alerts.yml` (+ tests), metrics catalogue, dashboards | — | n/a | — | – |
| QUAL-11 | done | Compose capability profiles (foundation … proactivity) | — | n/a | — | – |
| QUAL-12 | done | `contracts-py/autonoetic_contracts/compat.py` N/N-1 with tests | — | n/a | — | – |

## Business rules

| ID | Status | Evidence | Gap | Approved? | Fix | Size |
|---|---|---|---|---|---|---|
| BR-01 | partial | inspect, correct, disconnect, delete built | Export is MVP 4 (REQ-4.21-08) | SRS itself | none now | – |
| BR-02 | done | user-only goal/plan confirmation (M3-05/M3-08) | — | n/a | — | – |
| BR-03 | done | agents propose only; policy layer writes | — | n/a | — | – |
| BR-04 | done | `user_roles` (0016) evaluator only, no API grant | — | n/a | — | – |
| BR-05 | done | synthetic-only, ADR 004 | — | n/a | — | – |
| BR-06 | done | locked TEST worlds never opened; custodian rebuild decision (2026-12-26) | — | yes | — | – |
| BR-07 | done | decision records in mvp1/mvp2/mvp3 folders and memory-backed decision logs | — | n/a | — | – |
| BR-09 | done | synthetic people only | — | n/a | — | – |
| BR-11 | done | demo labelled; extension outside evaluated scope | — | n/a | — | – |
| BR-13 | done | contingency order applied in mvp2/mvp3 READMEs | — | n/a | — | – |

## Other

| ID | Status | Evidence | Gap | Approved? | Fix | Size |
|---|---|---|---|---|---|---|
| OTH-01..08 | done | stable ids, RLS, UTC + valid/recorded time, append-only versions, forward-only migrations with restore notes (`script.py.mako`), outbox, per-user/per-version indexes (ADR 007), durable scheduled notifications | — | n/a | — | – |
| OTH-09, 10 | done | English only; no Roman Urdu (decision 2026-12-26) | — | yes | — | – |
| OTH-11 | done | `language` columns on documents and chunks | — | n/a | — | – |
| OTH-12 | done | web `lib/*` formats in the user's time zone; date anchoring in grounding/extraction | — | n/a | — | – |
| OTH-13 | done | provenance and licence per world | **Re-checked at `3c1b4a53`: #146 (`datasets/LICENCES.md`, tested against the manifests).** Was: No single dataset licence register (version, licence snapshot, attribution) | no | `datasets/LICENCES.md` register, checked by a test against world manifests | S |
| OTH-14 | done | RPWC only in model selection (`registry.yaml`, datasets README) | — | n/a | — | – |
| OTH-15 | done | model choices recorded | **Re-checked at `3c1b4a53`: #149 (licence and licence review recorded per model).** Was: Per-model licence review not recorded in the registry | no | Add `licence` + review date to registry.yaml (with SEC-16) | S |
| OTH-16 | done | licence allow-list in CI (osv-scanner) | — | n/a | — | – |
| OTH-17 | done | External Testing route, test users (connector checklists) | — | n/a | — | – |
| OTH-20..22 | done | connector SDK used by all six connectors; shared contracts; one tree | — | n/a | — | – |
| OTH-24 | done | DEV-01..03, VAL-01..04, TEST worlds | — | n/a | — | – |
| OTH-25, 26 | done | whole-world partitions; TEST encrypted, custodian-held | — | n/a | — | – |
| OTH-27 | done | case categories across MVP 1–3 gold | — | n/a | — | – |
| OTH-28 | partial | double-annotation guide; summaries filled for dev-01, dev-02, val-01 only | MVP 2/3 human audit (dev-03, val-02..04, mvp2/mvp3 sheets) not completed | audit by Rayyan + Zarsham (2026-12-27) | Human task: fill and adjudicate the sheets; scores stay provisional until then | M (human) |
| OTH-29 | done | DVC manifests with generator version, seed, model | — | n/a | — | – |

## Gaps worth doing first

1. SEC-11 user-visible audit subset (M): the only missing product feature in this group.
2. PERF-06 and PERF-10 timing records (S): two small measured tests.
3. Registry fields for model licence and provider retention, plus a dataset licence register (S): SEC-16, OTH-13, OTH-15.
4. Staging checklist items: PERF-05 delivery lag, SEC-05 TLS and at-rest (S, user runs them).
5. QUAL-09 plain-language review in the readiness record (S).

## Needs the team

- OTH-28: the MVP 2/3 double-annotation audit is human work by Rayyan and Zarsham.
- QUAL-05 / E04 and E21 misses stay recorded as open unless the team accepts them.

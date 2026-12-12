# Evidence — MC2 CI scans, accessibility and scheduled evaluation

| Field | Value |
|---|---|
| Epic | MC2 — CI scans, accessibility and scheduled evaluation (mvp1/README.md §7, Phase 4) |
| Lanes | P, E |
| SRS | SEC-14, OTH-15, OTH-16, QUAL-09, REQ-4.23-06 |
| Status | **Done.** Dependency, image and licence scans run on every pull request; keyboard-only tests cover sign-in, upload, chat and the evidence inspector; the nightly and weekly evaluations run with a trend alert. Since 2026-12-07 every `mvp1-ci` job and `commit-policy` are required status checks on `main` (approved by the owner); `mvp1-ci` now reports on every pull request and skips its MVP 1 jobs when nothing under `mvp1/` changed, so pull requests elsewhere (MVP 2) are not blocked. |
| Recorded | 2026-12-07 |
| Final commit verified | `b355950` |

## What was delivered

| Commit | Module |
|---|---|
| `8255ac5` | **Dependency, image and licence scans** (SEC-14, OTH-15, OTH-16). New `security` job: OSV-Scanner over `uv.lock` and `package-lock.json` fails on any known vulnerability, and on any licence outside the allow-list in `security/README.md` (permissive licences only). The `docker-build` job scans the API and web images with Trivy and fails on HIGH or CRITICAL findings that have a fix. Waivers live in `security/osv-scanner.toml` and `security/trivyignore`, each with a reason and an expiry date at most 6 months ahead. Both actions are pinned to a commit SHA. |
| `40c6b3e` | **Keyboard-only end-to-end tests** (QUAL-09). `e2e/keyboard.spec.ts` drives sign-in (including a wrong password), upload and delete, and chat with the evidence inspector using Tab, Shift+Tab, Enter, Space and Escape only. Every Tab stop on the way must be visible, focus must stay inside the delete confirmation and the inspector, and Escape must return focus to the citation chip that opened it. |
| `17e8a14` | **Fix: accessibility findings.** The tests found two bugs. The hidden file input of the upload panel was a Tab stop with no visible focus; it now has `tabIndex={-1}` (the visible "Choose a file" button opens it). Tab could leave the evidence inspector; the inspector now keeps focus inside, wrapping from the last control to the first and back. |
| `4ef7e9e` | **Fix: vulnerable development dependencies.** The first scan found GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh and GHSA-w3gc-668g-rf8f in cross-spawn 7.0.6 and GHSA-3924-r96c-gp9w in minimatch 11.0.9 (both under eslint). Now cross-spawn 7.1.2 and minimatch 11.0.10. |
| `6a14e73` | **Fix: image findings.** Trivy found 7 fixed HIGH findings in the API image (CVE-2026-107494 and CVE-2026-124709 in openssl, CVE-2026-124851 in libzstd, all from the base image) and GHSA-4w2j-m93h-cj5j in quinn-proto inside the uv binary. The API image is now built in two stages, so uv and its download cache never reach the image that runs, and both images apply the security updates published since their base image. The web image also drops npm, npx, corepack and yarn, which the standalone server does not use. |
| `a255b90` | **Reviewed licence waivers.** Our own workspace packages are excluded from the licence check. Ten permissive packages with non-SPDX metadata get a corrected licence that is still checked against the allow-list (for example amqp, colorama and reportlab as BSD-3-Clause, pywin32 as PSF-2.0). Weak copyleft and data licences used unmodified are waived with a reason until 2027-06-01: psycopg (LGPL), sharp's libvips (LGPL), axe-core and lightningcss (MPL, test and build only), caniuse-lite (CC-BY, build only), certifi, pathspec and orjson (MPL). MIT-CMU (Pillow) and CNRI-Python (regex) are permissive and join the allow-list. |
| `b355950` | **Nightly and weekly evaluation** (REQ-4.23-06). `mvp1-nightly-eval` (01:30 UTC daily) replays the 30-case DEV-01 subset under A, B, B′ and C and reruns the cross-user isolation suite (E29). `mvp1-weekly-eval` (Sundays) covers every case of DEV-01, DEV-02 and VAL-01. Both call `mvp1-eval-run`: build the worlds, run them on the deterministic stub stack against a fresh database, record `eval_runs` rows, export them with the metrics (`results.json`), and compare each tracked metric with the last successful run on `main`. A drop, or a non-zero error, E12 residue or E13 count, fails the run (the alert); the job summary names each drop. A manual run with `rebaseline` accepts a reviewed, intended change. |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| TC-SEC-05: a planted vulnerable dependency and a disallowed licence fail CI | Throwaway branch `test/tc-sec-05-planted-findings` added lodash 4.17.20 to the web app and PyMuPDF (AGPL, OTH-16) to the backend; draft PR 20 ran [mvp1-ci run 47690120303](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/47690120303). Only `security` failed: four lodash advisories (GHSA-29mw-wpgm-hmr9, GHSA-35jh-r3h4-6jhm, GHSA-r5fr-rjxr-66jc, GHSA-xxjr-mmjv-4gpg) and the PyMuPDF licence (its metadata says "AGPL or commercial", reported as non-standard and refused because only allow-listed licences pass). PR closed and branch deleted. |
| The scans pass on the real dependency set | OSV-Scanner: 0 vulnerabilities, 0 licence violations (also run locally with the same action image). Trivy 0.77.0: 0 fixed HIGH or CRITICAL findings in either image (local and CI). Both images still start: the API imports its app, workers and bootstrap; the web image serves `server.js` with no package manager present. |
| Every Playwright spec still passes axe; keyboard-only flows complete without a mouse | Playwright **22 passed** on the production build (19 earlier specs with their axe checks, and the 3 keyboard-only flows) |
| The nightly and weekly workflows have each run once and written `eval_runs` rows | Nightly: [run 47691423933](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/47691423933) passed, 4 `eval_runs` rows (DEV-01, A, B, B′ and C, 30 case results each, partition `development`, status `succeeded`); E06 Recall@10 A 0.0, B 0.479, B′ 0.438, C 0.667; E08 grounded 1.0 wherever answered; E12 residue and E13 violations 0; the same numbers as the local run on Windows. Isolation suite (E29) 69 passed. No baseline yet (first run). Weekly: [run 47691423929](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/47691423929) passed in under 3 minutes, 12 `eval_runs` rows (DEV-01, DEV-02 and VAL-01 under A, B, B′ and C, 30 case results each, partitions `development` and `validation`); E06 Recall@10 under C 0.667, 0.792 and 0.917; E08 grounded 1.0; errors, E12 residue and E13 violations 0 everywhere; no metric differs from the local run. |
| The alert works | Locally against a doctored baseline (C recall 0.7667 instead of 0.6667) the run exits 1 and names `dev-01 · C · e06_recall_at_10`; against an identical baseline it exits 0, so two runs of the same code give the same numbers. 8 unit tests cover drops, rises in lower-is-better metrics, missing metrics, invariants without a baseline and ignored latency. |
| Tests | Web lint, type check and **63** unit tests; eval **22** unit and **4** integration (fixtures moved into the harness package); actionlint clean on the three evaluation workflows |

## Decisions and differences from the plan

- **The stub answers are scripted from the world's gold** (the same scripted model the harness integration test used). With the plain stub every answer abstains and E08 has nothing to measure. The numbers therefore measure the pipeline around the model (retrieval, sufficiency, grounding, citations, deletion and isolation), not a model; model quality is MVP 2 work.
- **E10 (forgetting-aware) is not in the nightly run.** Its scorer (`eval/forgetting.py`) is planned for MVP 2. E29 runs as the backend isolation suite in the same workflow.
- **`eval_runs` rows live in each run's own database and are exported.** CI has no lasting database; `results.json` holds the rows and metrics, is kept for 90 days, and is the next run's baseline. Latency and cost are reported but not compared, because runner timing varies.
- **Weak copyleft is waived per package, never allowed as a class.** Each waiver names how the package is used (unmodified library, or build and test only) and expires on 2027-06-01. GPL and AGPL stay refused, as TC-SEC-05 shows with PyMuPDF.
- **Licence corrections instead of waivers for permissive packages with non-standard metadata.** The corrected licence is still checked, so a corrected package that changed to a disallowed licence would need a new review. The corrections expire too.
- **Images ship no build tools.** Removing uv from the API image and npm from the web image cleared findings that no waiver could justify, and leaves less to patch.
- **The evaluation workflows also run on pull requests that change them** (the nightly one also when `mvp1/eval/` changes), so a change to the harness is checked before merge. Only runs on `main` become baselines.

## Still open

- Waivers expire on 2027-06-01; review them before then.
- **orjson vulnerabilities waived until 2027-02-12** (added 2026-12-12, for the other team member to review): PYSEC-2026-4403, -4404, -4405 and -4406 (GHSA-8w9h-qcf8-jg86, GHSA-gxwc-9pfr-x84p, GHSA-xx49-6mph-j9xm, GHSA-x24x-6cph-g679), published 2026-12-08 and 2026-12-10, affect every orjson release up to the latest (3.13.0); no fix exists. orjson is a transitive dependency of chromadb-client, which encodes our requests to our own Chroma server (including uploaded document text) and decodes its replies. Upgrade as soon as a fixed release ships; the short expiry makes CI check again.
- A failed scheduled run alerts by GitHub's workflow-failure notification and the job summary; MC6 adds the dashboard alert rule for a nightly drop.

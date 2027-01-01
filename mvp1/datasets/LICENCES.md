# Dataset licence register

Every dataset the project uses, with the terms it is used under (SRS OTH-13, OTH-14, OTH-29; MVP 1 plan F3). A dataset that isn't listed here is not used. `tools/world-generator/tests/test_licence_register.py` checks this table against `split-manifest.yaml`, each world's `spec/world.yaml` and the fixture files, so the register can't drift from the data.

Versions, provenance and generation details per build are in [CHANGELOG.md](CHANGELOG.md), each world's generated `manifest.json` (generator version, seed, commit) and `dvc.lock`.

## Register

| Dataset | Partition or use | Licence | Provenance | Generation | Attribution |
|---|---|---|---|---|---|
| dev-01 | development | CC0-1.0 | Hand-written specification, fictional persona; no third-party persona data | autonoetic-worldgen from the spec, fixed seed; no model at render time | none required |
| dev-02 | development | CC0-1.0 | as dev-01 | as dev-01 | none required |
| dev-03 | development | CC0-1.0 | as dev-01 | as dev-01 | none required |
| val-01 | validation | CC0-1.0 | as dev-01 | as dev-01 | none required |
| val-02 | validation | CC0-1.0 | as dev-01 | as dev-01 | none required |
| val-03 | validation | CC0-1.0 | as dev-01 | as dev-01 | none required |
| val-04 | validation | CC0-1.0 | as dev-01 | as dev-01 | none required |
| test-01..03 | locked test | custodian's record (implementers may not view these worlds, OTH-26) | Built 2026-12-14 under the supervisor's delegation; held by the custodian only (`README.md`, Locked test) | the world generator, on the model-host PC | custodian's record |
| injection-fixtures | MC7 / E29 prompt-injection suite | CC0-1.0 | Hand-written `injection/fixtures.yaml`; fictional names, `example.*` and `.invalid` domains | hand-written | none required |
| rpwc-v2 | model selection and development smoke fixture only, never validation, locked test or acceptance numbers (OTH-14) | CC0-1.0 | Team-authored fictional world and golden set (`../../model-eval/datasets/`, PREPARATION.md); computed values from a script | hand-written plus `generate_computed_sources.py` | none required |
| common-passwords-10k | password policy only: the common passwords registration refuses (REQ-4.1-02); never training, evaluation or product data | MIT (`config/accounts/common-passwords-LICENSE.txt`, Copyright (c) 2018 Daniel Miessler) | SecLists `Passwords/Common-Credentials/10k-most-common.txt`, fetched 2027-01-01 (sha256 `68782d6a…50fdcce`), bundled unchanged in `config/accounts/` | none: a published list | MIT notice kept with the file |
| matraix-personas | **not used** (decision E-05, 2026-12-03: hand-written CC0 seeds instead) | not recorded: must be recorded here before any use | — | — | — |

## Rules

- A new dataset gets a row here, with its licence snapshot, before it is used.
- A change of licence or use is a recorded decision (BR-07) and a CHANGELOG entry.
- Open model weights are recorded in `config/models/registry.yaml`, not here (OTH-15).

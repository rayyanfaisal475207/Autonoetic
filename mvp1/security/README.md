# Dependency, image and licence scanning

SRS SEC-14, OTH-15 and OTH-16 (MVP 1 Phase 4, MC2). Every pull request and every push to `main`
runs two checks in `.github/workflows/mvp1-ci.yml`:

| Check | Job | Tool | Fails on |
|---|---|---|---|
| Dependency vulnerabilities | `security` | OSV-Scanner over `uv.lock` and `package-lock.json` | any known vulnerability in a locked package |
| Licences | `security` | OSV-Scanner licence allow-list (same run) | any package whose licence is not on the allow-list |
| Image vulnerabilities | `docker-build` | Trivy over the API and web images | HIGH or CRITICAL findings that have a fixed version |

Both actions are pinned to a commit SHA, not a tag: a moved tag cannot change what CI runs.

## Licence policy

**Allowed** (permissive, no conditions on our own code): MIT, MIT-0, Apache-2.0, BSD-2-Clause,
BSD-3-Clause, ISC, 0BSD, Python-2.0, PSF-2.0, Unlicense, CC0-1.0, Zlib, BlueOak-1.0.0, MIT-CMU (HPND-style,
used by Pillow), CNRI-Python (old Python licence, part of `regex`).

**Fail unless reviewed and waived per package:** everything else, including weak copyleft
(LGPL, MPL), data licences (CC-BY) and unknown or missing licences.

**Never:** strong copyleft for code we ship (GPL, AGPL). PyMuPDF (AGPL) stays out of the
dependency set (OTH-16); the parser uses pypdf (BSD-3-Clause).

## Waivers

A finding that cannot be fixed now is waived in a reviewed file, never by turning a check off:

- vulnerabilities and licences: `security/osv-scanner.toml`;
- image findings: `security/trivyignore`.

Each waiver states **why** (the vulnerable code is not reachable, no fixed version exists yet,
the licence is acceptable for how we use the package) and **expires** within 6 months. A
waiver is added in its own commit, reviewed by the other team member, and listed in the epic's
evidence. When it expires, CI fails again until it is fixed or reviewed again.

## Fixing a finding

1. Upgrade the package: `uv lock --upgrade-package <name>` or `npm update <name>`; for an
   image, move the base image to a patched tag.
2. Regenerate `requirements.txt` (`uv export --frozen --all-packages --no-hashes --format
   requirements-txt -o requirements.txt`) and run the tests.
3. If no fix exists, add a waiver as above.

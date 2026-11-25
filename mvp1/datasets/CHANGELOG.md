# Changelog — Autonoetic synthetic datasets

Semantic versions (`datasets-mvp1-vMAJOR.MINOR.PATCH`). A correction to a frozen world is a new
version with an entry here; files are never replaced silently.

## Unreleased

- Split manifest 1.0.0: eight worlds assigned to their partitions (DEV-01, DEV-02, VAL-01 for MVP 1; DEV-03, VAL-02 for MVP 2–3; TEST-01 to TEST-03 custodian-only).
- DEV-01 specification and first generation (generator 0.1.0). Not yet audited, so not yet tagged `datasets-mvp1-v0.1.0`.
- DEV-02 (project manager, Europe/London, crosses the 29 March DST change) and VAL-01 (graduate researcher and TA, Asia/Karachi) specifications and first generation (generator 0.1.0). Not yet audited.
- Generator check: a datetime's UTC offset must match the world's time zone on that date.

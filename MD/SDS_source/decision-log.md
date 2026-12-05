# SDS review decisions — 5 December 2026

Decisions taken by the team (Muhammad Rayyan Faisal) while closing the SDS v0.9 open issues. These feed SDS v1.0.

| ID | Issue | Decision | Effect on the SDS |
|---|---|---|---|
| OI-01 | No SRS with requirement IDs | SRS is being written by the team and will be provided | SDS keeps provisional FR/NFR IDs; re-map traceability when the SRS arrives |
| OI-02 | Team size | Two members | Zarsham Waleed: data, memory, integrations, platform, extension (lanes P, D, X). Muhammad Rayyan Faisal: reasoning, models, planning, proactivity, UX (lanes M, E/I) |
| OI-03 | Mid-defense claim | Keep Gate 4 as in the specification | MVP 2 (primary workflow) must be complete by mid-defense; MVS at mid-defense = MVP 1 + MVP 2 |
| OI-04 | Dates | Week numbers only (W1 to W26) | Roadmap uses proposal weeks: Phase 0 W1–2, MVP 1 W3–7, MVP 2 W8–12, MVP 3 W13–17, MVP 4 W18–21, MVP 5 W22–26 |
| OI-05 | Model, language, API | Current model choices, English only | Qwen3.5-4B champion, Qwen3.5-9B fallback; hosted APIs on synthetic data only (ADR 004); Roman Urdu (E32) dropped |
| OI-06 | Object storage | Filesystem now, S3-compatible adapter later if the pilot host needs it | ADR 003 stands; MinIO not used |
| OI-07 | Embedder | Keep qwen3-embedding:0.6b; bge-m3 comparison decides at MVP 2 start | Re-embed job if it changes |
| OI-08 | Sign-in | Add Google Sign-In in MVP 2 | C03 Google Sign-In planned for MVP 2 alongside Drive and Gmail |
| OI-09 | MVP 1 sign-off | Sign with recorded deviation | Claim F1 0.586 (< 0.75) and DEV-01 c022 recorded as accepted deviations with a fix plan in MVP 2 |
| OI-10 | Hosting | Laptop GPU for dev and demo + small staging VM (D-13) | Pilot host decided in MVP 4 |
| OI-11 | Retention durations | Keep provisional | Freeze before the pilot |
| OI-12 | Extension vs core spec conflicts | Keep open | Resolve before MVP 4 |
| OI-14 | Code under mvp1/ | Keep the folder | Explained in the SDS |
| OI-15 | Locked TEST custodian | Keep as is, disclose | Limitation disclosed in the SDS and the final evaluation report |
| OI-16 | Ethics | Apply for NUST/SEECS ethics determination before the pilot | Pilot blocked until approved |
| OI-17 | Neo4j | Optional, capability-flag triggered, PostgreSQL recursive-query fallback | Matches the specification |
| OI-18 | Document ID and approvers | AUT-SDS-001; advisor and co-advisor approve; classification Internal | Cover and document control |
| OI-19 | Security gaps (rate limiting, Origin/CSRF check, dependency scan) | Build in MVP 2 | Marked Planned MVP 2 |

Still open (actions, not decisions): mvp2/README refresh for D-07 and Gate 1 (OI-13); Google Calendar 7-day expiry check after 2026-12-06 19:13 UTC (OI-20); MVP 2 decisions D-10 to D-16.

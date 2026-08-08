# Changelog

Dated log of every scope, MoSCoW-tier, or dependency decision made after the initial draft. One or two lines per entry — the point is a fast paper trail, not prose.

---

**2026-08-08** — Restructured the single-file "Final FYP Document" into this modular `docs/` folder (one file per topic, one file per MVP), following the pattern in [README.md](README.md). Reason: keeps the master doc from becoming an unreadable monolith as MVPs get filled in over the next 8 months, and turns "Section X" text references into real relative links that break visibly (rather than silently) if something moves. A dedicated `08-team-roles.md` was deliberately **not** created — team/task ownership is tracked natively in GitHub (issue assignees, `CODEOWNERS`, Projects board) instead of a static file that can drift out of date.

**2026-08-08** — MoSCoW tier changes in `03-moscow.md` (now `02-moscow.md`, see renumbering entry below):
- Image/screenshot understanding (MVP 4): Should Have → **Must Have**.
- Cold-Start Bootstrapping via Guided Onboarding Interview (MVP 3): Should Have → **Must Have**.
- Grounded Interview Mode (MVP 3): Should Have → **Could Have**.

Reason: Cold-Start Onboarding directly mitigates the cold-start weakness the project already admits to, making it more load-bearing than the general-purpose Interview Mode feature it was previously bundled with. Reworded the dependency between the two so the Must-Have onboarding flow builds the baseline guided-Q&A infrastructure, and the now-optional Interview Mode extends it — not the reverse (the original wording had the Must Have feature depending on the now-optional one). Propagated this change through `05-mvp-roadmap/mvp3.md` (heading, objective, feature ordering, evaluation criteria) and the roadmap summary table in `README.md`.

**2026-08-08** — Project name clarified as **Autonoetic** (not "Personal AI World Model" — that phrase describes the underlying technique, a world-model-style architecture, not the project's name). Updated `README.md`, `01-problem-solution.md` (§1.2, §1.7 naming note), and `03-architecture-pipeline.md` (repo root folder name in the tree diagram) accordingly.

**2026-08-08** — Removed `02-research-grounding.md` and the `06-mvp-research/` folder entirely from `docs/`. Research tracking will be handled a different way, outside this folder, per team decision — not yet defined where. All cross-references to those files across `01-problem-solution.md`, `04-mvp-roadmap/mvp1.md` and `mvp5.md` were removed (not redirected, since there's no replacement target yet).

**2026-08-08** — Renumbered the remaining files to close the gaps left by the two removals above: `03-moscow.md` → `02-moscow.md`, `04-architecture-pipeline.md` → `03-architecture-pipeline.md`, `05-mvp-roadmap/` → `04-mvp-roadmap/`, `07-data-ethics.md` → `05-data-ethics.md`, `08-risks.md` → `06-risks.md`. Internal section numbers (e.g. "3.1 Must Have") were renumbered to match each file's new number (e.g. "2.1 Must Have"), and every cross-reference across every file was updated to match. Added `resources/` as a folder **inside** `docs/` (placeholder only, not yet populated) — a change from the earlier plan of a top-level `resources/` folder alongside `docs/`.

**2026-08-08** — Verified the "Autonoetic" naming pass is complete: grepped every file case-insensitively for "Personal AI World Model" — the only remaining hit is the historical changelog entry above (correct to keep, it's describing what was true when written). Every other "World Model" occurrence left in `docs/` refers to a component/feature name (e.g. "Unified Personal World Model" fusion layer, the "World Model" row in the architecture table) rather than the project's name, which is the intended distinction.

**2026-08-08** — Removed `05-data-ethics.md` entirely from `docs/` (team decision). Renumbered `06-risks.md` → `05-risks.md` to close the resulting gap; internal section numbers "6.1"/"6.2" → "5.1"/"5.2"; updated the two inbound links to it (`02-moscow.md`, `04-mvp-roadmap/mvp4.md`) and the `README.md` index accordingly. Verified with a full grep sweep — no dangling references left.

# Autonoetic — Documentation

This `docs/` folder is the single, consolidated source of truth for the **Autonoetic** FYP — a personal AI assistant that uses a world-model-style architecture (a self-updating, queryable model of the user) as its underlying technique. It supersedes all earlier drafts (Blueprint, Proposal, Summary, and FINAL PROJECT SCOPE documents) and reflects the team's finalized problem statement, objectives, MoSCoW prioritization, MVP roadmap, technology stack, risk register, and data-ethics approach. Every feature discussed and approved by the team is folded into the global MoSCoW ([02-moscow.md](02-moscow.md)) and the per-MVP roadmap ([04-mvp-roadmap/](04-mvp-roadmap/)). Anything not listed as in-scope should be treated as excluded from the current plan (see [01-problem-solution.md](01-problem-solution.md#18-out-of-scope-for-the-current-timeline) and [02-moscow.md](02-moscow.md#24-out-of-scope-for-the-current-timeline) for what is out of scope and why).

**Field:** Artificial Intelligence / Computer Science &nbsp;|&nbsp; **Type:** Research-Oriented FYP &nbsp;|&nbsp; **Delivery Window:** 8 months (build) + 2 months (evaluation & documentation)

## Index

| File | What's in it |
|---|---|
| [01-problem-solution.md](01-problem-solution.md) | Problem statement, proposed solution, why now, objectives, target users, research contribution & novelty, naming note, out-of-scope items |
| [02-moscow.md](02-moscow.md) | Global MoSCoW prioritization — **the single source of truth** for whether a feature is committed to the project and at what priority |
| [03-architecture-pipeline.md](03-architecture-pipeline.md) | Layered architecture, pipeline diagram, repository/folder structure, technology stack |
| [04-mvp-roadmap/](04-mvp-roadmap/) | One file per MVP (`mvp1.md` … `mvp5.md`): objective, included features, at-risk/Could-Have items, evaluation criteria |
| [05-data-ethics.md](05-data-ethics.md) | Data ethics & consent approach |
| [06-risks.md](06-risks.md) | Project risk register — calendar/task automation risks and general project risks |
| [resources/](resources/) | Non-prose reference artifacts (spreadsheets, raw data). *(Not yet populated — placeholder only.)* |
| [CHANGELOG.md](CHANGELOG.md) | Dated log of every scope, MoSCoW-tier, or dependency decision made after the initial draft |

Research grounding/tracking is being handled outside this `docs/` structure for now (see [CHANGELOG.md](CHANGELOG.md) for when and why it was removed from here).

## Roadmap overview

Five MVPs, each independently demoable, each strictly building on the memory and reasoning infrastructure of the one before it. Roughly 1.5–2 months per MVP across an 8-month, 4-person delivery window, leaving the final 2 months for full-system evaluation and documentation. The full team-approved feature set is placed in the MVP where it best fits, with load rebalanced across MVP 4/5 to avoid overloading any single phase (see the load-balancing note in [04-mvp-roadmap/mvp5.md](04-mvp-roadmap/mvp5.md)).

| Month(s) | MVP | Primary Focus |
|---|---|---|
| 1–2 | [MVP 1 — Core Foundation](04-mvp-roadmap/mvp1.md) | Grounded memory, calendar awareness (read), one proactive suggestion |
| 3–4 | [MVP 2 — Functional Prototype](04-mvp-roadmap/mvp2.md) | Knowledge graph, explainability, feedback & confidence quality |
| 5–6 | [MVP 3 — Defendable FYP](04-mvp-roadmap/mvp3.md) | Goal planning & hygiene, 3-agent coordination, cold-start onboarding (grounded Interview Mode as stretch) |
| 7 | [MVP 4 — Advanced Research System](04-mvp-roadmap/mvp4.md) | Behavioral profile, image input, reflection, trust-gated calendar/task automation |
| 8 | [MVP 5 — Exceptional FYP](04-mvp-roadmap/mvp5.md) | Unified world model, causal evaluation, continuous learning, offline privacy mode |
| 9–10 | Evaluation & Documentation | Full-system evaluation against all cumulative metrics; final report and demo prep |

## How this documentation is maintained

- **`02-moscow.md` changes rarely** — only on a real team scope decision (a feature's tier or MVP placement actually changes). Every such change gets one line in `CHANGELOG.md`.
- **`04-mvp-roadmap/mvpN.md` files start vague for MVPs that are still far out**, and get filled in as that phase approaches — this is intentional (rolling-wave planning), not a gap.
- **Granular build details** (data models, prompt templates, exact API contracts, day-to-day decisions) do **not** belong in this folder — they live in per-MVP working notes / GitHub Issues, and only get promoted up into these files when they change scope, evaluation criteria, or a dependency between features.
- **Team roles and task ownership** are tracked natively in GitHub (issue assignees, `CODEOWNERS`, the Projects board) rather than as a static file here, so accountability can't silently drift out of date.

## Cross-reference note

Where a file below references another section (e.g. "see MVP 4"), that reference is a relative link. If a link ever 404s in preview, that's a signal the linked file was renamed/moved and the reference needs a quick fix — please don't leave it dangling.

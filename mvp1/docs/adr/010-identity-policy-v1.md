# 010 — Identity policy v1: provisional score, per-source bands and hard rules

| Field | Value |
|---|---|
| Status | Proposed (decision D-16; Rayyan to confirm with the overnight decisions below; calibrated on VAL in MVP2 9, frozen at MVP 5) |
| Date | 2026-12-13 |
| Deciders | rayyanfaisal475207, zarshamwaleed |
| Workstream | Data / Intelligence |
| Related | SRS REQ-4.8-01 to -07, REQ-4.8-12, REQ-4.12-14; TC-4.8-01 to -03, -05, -06; main plan *Identity resolution* steps 1-8; `mvp2/README.md` §2.2 D-16, §8 MVP2 1, §12; `config/identity/policy-v1.yaml`; `mvp2/evidence/identity-progress.md`; runbook `identity-unmerge-on-request.md` |

## Context

- MVP 2 sees the same people through calendar attendees, email headers (Gmail and `.eml`), Drive owners and names in text (documents, email bodies, Drive files). MVP 1 joined people by exact name only, which merges namesakes: on the DEV worlds' identity gold the name-exact baseline merges 18-33% of the different-person pairs (eval-harness progress, E04 baseline).
- The main plan sets the safety target: **the false-merge rate is the primary metric** (≤ 2%, provisional) because a wrong merge mixes two people's facts and is shown to the user, while a missed merge only leaves two entries the user can join.
- SRS REQ-4.8-03 fixes hard rules (role mailboxes never auto-merge, a display name alone never merges for header sources, an extracted name never auto-merges without an exact address) and REQ-4.8-05 a review queue whose items count toward the insight budget.
- The main plan gives a hand-set logistic score and a per-source band table, both provisional until calibrated on the VAL worlds' identity gold (MVP2 9) and frozen at MVP 5. D-16 proposes to adopt them as v1.

## Decision

1. **The v1 score** is the main plan's, unchanged:
   `score = sigmoid(3.0*email_exact + 1.5*[name_jw >= 0.92] + 1.0*context_overlap + 0.5*email_domain_match - 2.5*conflicting_attribute - 3.0*role_account - 1.0)`,
   Jaro-Winkler implemented in-house (no new dependency), context overlap within 60 days (same item, thread, recurring event or a shared co-participant other than the user and mailboxes).
2. **Per-source bands** are the main plan's table, in `config/identity/policy-v1.yaml`: Gmail/Calendar headers (and Drive owners and `.eml` headers, also provider metadata) auto-link on an exact non-role address and ask about name-only matches with context in 0.60-0.90; extracted names auto-link only on an exact address and ask at ≥ 0.70 with context; browser, contacts and GitHub/Jira rows are defined for later sources. Every candidate pair records `policy_version` (`identity-policy-v1`).
3. **Hard rules in code**, before any number: a shared mailbox is never paired with a person and the same mailbox address is the same mailbox; a name alone never merges for header sources; an extracted name never auto-merges without an exact address; candidates never cross users (RLS, isolation suite) and never include the user's own entity. Each rule has a named test.
4. **Merges are decisions, not rewrites.** Only the user merges ("Same person", or merge on the person page); the system only links a mention to the entity that already holds its exact address. A merge is an append-only `identity_decisions` row plus an `entity_redirects` row; reads follow redirects, unmerge deletes the redirect and restores every reference exactly (property test, 24 seeded sequences).
5. **One identity writer per user at a time**: resolution, merge, unmerge, review answers and person deletion take a per-user advisory lock first (`identity/lock.py`), so two workers never create the same new person twice.
6. **The overnight decisions** below are part of v1 as **proposed — Rayyan to confirm**; each records its evidence in `mvp2/evidence/identity-progress.md`:
   - an exact address from headers, invites or Drive owners counts as the identifier (links by exact match); `verified` is kept for stronger proof (the user's own addresses, a confirmation, an authoritative contact) and drives `conflicting_attribute`;
   - people named in documents go through the identity rules, not MVP 1's exact-name match;
   - deleting a person tombstones their addresses, not their names;
   - the policy file is YAML in its JSON-compatible flow style, parsed without a YAML library.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| Keep MVP 1's exact-name resolution | Merges namesakes: 18-33% false merges on DEV, against a ≤ 2% target; breaks REQ-4.8-03. |
| A learned (fitted) model now | No calibration data yet: VAL identity gold is for MVP2 9, and locked test is never used for tuning. The hand-set score is transparent and every pair keeps its features, so v2 can be fitted and compared on the same rows. |
| Auto-merge high-scoring name-only pairs from documents | Breaks REQ-4.8-03 ("never auto-merge without an exact email") and is where false merges come from (two Ali Khans in one course). |
| `rapidfuzz` for Jaro-Winkler | A new runtime dependency for one function; the in-house version is checked against reference values. |
| Require `verified` (not just exact) addresses to auto-link header mentions | Every header mention would become a review question; E04 on DEV shows exact-address links make all the system's merges and none of them is false. |

## Consequences

- **Safety holds, recall is low on the model-free run.** E04 on DEV-01..03 (model-free: connector headers plus scripted extraction; code `2ed6d3b`; `eval/reports/mvp2-e04-model-free/`): 0 false merges in every world (target ≤ 2%). Pairwise P / R / F1 are 1.000 / 0.242 / 0.390, 1.000 / 0.444 / 0.615 and 1.000 / 0.421 / 0.593 (target F1 ≥ 0.85, missed). The name-exact baseline merges 33.3%, 25.0% and 18.2% of different-person pairs. Every same-person pair that shares an exact address is merged. Most same-person pairs in the gold (25 of 33, 22 of 36, 25 of 38) have one side that is a name in text with no address, and v1 never merges those by design (REQ-4.8-03). At precision 1, the target needs recall ≥ 0.74, which would mean breaking that rule. The F1 target and the gold are not changed here: the team decides how to score asked pairs or where the target applies, and MVP2 9 calibrates on VAL with this run as the starting point.
- **Fragmentation and review load.** Because an extracted name links only by address, the same name in several documents makes several entities, and each pair with context becomes a review question: 381, 500 and 392 open questions on DEV-01..03 at the end of the replay. Review items count toward the insight budget (MVP 3), so v2 needs to ask once per name cluster instead of once per pair, or to let a user answer cover the whole cluster. Recorded as an open item, not changed in v1.
- **A shared exact address joins two people** (a family or project address): v1 has no way to split one entity's aliases; the runbook offers deletion or per-fact correction and records the case for v2.
- Every change to the weights or bands is a new `policy-v<N>.yaml` with its own `policy_version`, compared on the same gold; E04 runs record the version in `metrics.provenance`.
- **v1.1 (M3-22b, decided 2026-12-31).** The two name-only asks (a short name beside a known full name with context; a known full name from a header address new to that person) and one question per cluster changed the rules in code, not the weights or bands, so `policy-v1.yaml` keeps its name and its `policy_version` is now `identity-policy-v1.1`. Pairs and decisions written from then on record v1.1; rows written before keep `identity-policy-v1`, and an existing pair records v1.1 only when it is scored again. E04 reports name the version from the policy file.
- **v1.2 (M3-26, decided 2027-01-01).** A third name-only ask, again a question and never a merge: a full name (two words or more, none an initial, titles dropped) that is one of a known person's names, from any source with a review band, even without shared context. It is the same rule for every source and every world. The guard is that it is not asked when two people with that name are already known to be different (the user answered "different", or the system kept their pair apart on evidence); an open question between them is not knowing. On DEV-01..03 (model-free) E04 pairwise F1 goes from 0.731 / 0.857 / 0.899 (pooled 0.837) to 0.881 / 0.941 / 0.959 (pooled 0.930), precision 1.000 and 0 false merges before and after. The cost is asks: questions about two different people go from 11 to 19 of 73 gold different-person pairs, all of them two people sharing one full name, which no name rule can tell apart ([m3-26 report](../../eval/reports/m3-26-e04-same-full-name/README.md)).
- The two-member review of `0029_identity` and the merge/unmerge code (OI-11) is still required before Gate 4.

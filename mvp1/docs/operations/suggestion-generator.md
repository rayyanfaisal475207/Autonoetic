# Suggestion generator, ranker and delivery gates v1 (MVP3 M3-11)

The generator (C23) turns each detected need into 1 to 3 typed candidate suggestions. The ranker
scores them and picks the winner, and the delivery gates decide whether the winner may go on to
the Timing Engine (REQ-4.15-03 to -08). It runs between need detection (M3-10) and timing (M3-12)
in `suggestions/service.py`. Each stage writes its own record (REQ-4.15-17).

| Module | What it does |
|---|---|
| `suggestions/package.py` | Builds the need's **evidence package**: the short texts (slots) a candidate may state, each with the evidence IDs it comes from |
| `suggestions/generator.py` | Fills the need type's templates from the package (pure, no model) |
| `suggestions/ranker.py` | Scores the candidates, orders them, keeps the runner-up's losing factors, and gives the delivery band (pure) |
| `suggestions/gates.py` | The eight v1 gates, in order (`first_failure_v1`) |
| `config/proactive/suggestions-v1.yaml` | Templates, action-safety values, duplicate-risk values and per-type score inputs (versioned by content) |

## Switching it on

`AUTONOETIC_SUGGESTION_GENERATOR` is `v1` by default since the M3-26 release candidate (see
[pipeline-defaults.md](pipeline-defaults.md)): the generator, ranker and gates. `v0` keeps MVP 1's
single card per need, selectable to reproduce runs recorded with it. It works with either need detector and
either timing engine. The full proactive pipeline is `AUTONOETIC_NEED_DETECTOR=v1`,
`AUTONOETIC_SUGGESTION_GENERATOR=v1` and `AUTONOETIC_TIMING_ENGINE=v1`. Whoever completes the
pipeline switches the defaults (REQ-4.15-13).

## Candidates

- **Typed.** Each template has a candidate type (`prepare_brief`, `review_documents`,
  `schedule_session`, `confirm_deadline`, `follow_up_commitment`, `resolve_conflict`) and an
  action affordance (`none`, `open_brief`, `accept_plan`, `draft_calendar_event`, `draft_task`).
  The two drafts only open a draft until MVP 4: every draft body says nothing is added or
  changed until the user confirms it.
- **Evidence only.** A template's `title`, `body` and `why_now` use only `{slot}` placeholders.
  The configuration is refused if a field names no slot or a slot the template does not
  `require`. Each stored field lists the evidence IDs of the slots it was filled from, so the
  card's text never states anything its citations do not hold.
- **1 to 3 per need.** A template is used only when the package has every slot it requires. A
  need type with no fillable template gives no candidate. `catchup_due` is recorded only (a
  digest item, M3-14).
- **Insufficient evidence** (REQ-4.15-10). The package is insufficient when the need is
  uncertain, or when a slot the template states rests on uncertain, stale or superseded
  evidence. The candidate then uses the template's question form, its band is capped at
  `insight`, and the Timing Engine keeps it in the app. `contradiction_detected` is always a
  question.

## The score

`P = 0.25E + 0.15C + 0.20R + 0.15U + 0.10A + 0.075T + 0.075I` (REQ-4.15-06). For MVP 1's types
the need's own components are used. For the newer types, E and C come from Need Detector v1's
evidence and entity confidence, and R, U, A and I from the configuration. A template's `fit`
multiplies U and A, so two templates for one need can differ.

Every candidate row in `suggestion_candidates` stores all seven components, P, need confidence,
timing confidence (once timing has run), duplicate risk, action-safety confidence, the package
status, the delivery band, the top evidence behind each component, and the configuration
version. Ties go to the safer action, then to template order.

**Why-not.** The runner-up is stored with `status = runner_up`, `runner_up_of` naming the
winner, and `losing_factors`: the weighted component gaps it lost by, then `action_safety`. When
neither differs, it is `template_order`.

## Delivery bands (REQ-4.15-08)

These are shared with `timing-v1.yaml`, so the generator and the Timing Engine cannot disagree:

| P | Band |
|---|---|
| below 0.50 | `silent` |
| 0.50 to below 0.65 | `insight` |
| 0.65 to below 0.80 | `normal` |
| 0.80 and above | `high` |
| 0.80 and above, urgency ≥ 0.85, impact ≥ 0.75, opted in | `critical` |

A failed gate is always `silent`: no score overrides a gate.

## Gates, in order

The first failure stops the candidate. It is stored `suppressed` with that gate, a
`GATE_<name>` reason code, and a timing record `suppress` with the same reason.

| Gate | Fails when | `reason` in the API |
|---|---|---|
| `AUTH` | Suggestions are off, there is no consent, or a cited source (or an earlier value's source) is not allowed for suggestions | `authorization` |
| `FRESH` | Cited evidence is stale, the subject's entity is unresolved, or the due time has passed | `freshness` |
| `CONFLICT` | The sources disagree. `contradiction_detected` is exempt, because the disagreement is the need | `conflict` |
| `UNRESOLVED` | The item is no longer open: done, cancelled, or waiting for the user's decision | `unresolved` |
| `NOT_DUPLICATE` | The same state was already shown or accepted. Dismissed and snoozed cards are left to `NOT_BLOCKED` | `duplicate` |
| `NOT_BLOCKED` | The topic was dismissed ("Don't suggest this"), or a snooze holds it | `blocked` |
| `BUDGET` | The session or daily budget is used, or Minimal mode and it is not due within a day | `budget` |
| `REVALIDATE_AT_DELIVERY` | Only for an item that was scheduled (`schedule_at`) or re-entered after a snooze: its state changed, its need is gone, or its evidence is no longer allowed | `changed` |

**REVALIDATE_AT_DELIVERY.** When a `schedule_at` item comes due, the next pass checks it
before it is shown. If the need still holds with the same state, the winner is gated with
`REVALIDATE_AT_DELIVERY` too, and if it passes it is delivered with `REVALIDATED_AT_DELIVERY`.
If the need is gone or its state changed, a cancellation is recorded: a copy of the candidate
`suppressed` at this gate with `NEED_GONE` or `STATE_CHANGED`, and a `suppress` timing record.
The changed need then goes through the pipeline as a new item. A snoozed card that re-enters
timing (`scheduling/handlers.py`, `reenter_snoozed`) is checked the same way.

## Why, on every card

`SuggestionOut.why` is built from the stored components, on v0 cards too. It lists each
component's weight, value and contribution, most contributing first, with its top evidence (its
information type and markers). On v1 it also has need and timing confidence, duplicate risk,
action safety and the band. `why_not` is the runner-up's type, action, score, title and losing
factors, read from the stored row and never generated. The card shows the three largest
components under "Why this suggestion".

## Deletion and withdrawal

Deleting a cited item or withdrawing its permission withdraws the card (MVP 1 behaviour). It
also redacts every candidate citing the item: `fields`, `component_evidence` and
`source_item_ids` are cleared and `redacted_at` is set. `suggestion_residue` counts what is
left, which must be 0. This is the only update allowed on `suggestion_candidates`.

## Evaluation

`python -m autonoetic_eval.mvp3` runs the generator and ranker on gold upstream records
(`mvp3/product_suggestions.py`), so E19 is a product number. On DEV-01 the useful-suggestion
rate is 0.846 (11 of 13; QUAL-04 target 0.75). The two misses state a relative day
("tomorrow") where the gold expects the date, and a time without its year. The gates read the
user's tables and are tested on the database (`tests/integration/test_suggestion_generator.py`).

## Proposed values to confirm

- Action safety: `none` and `open_brief` 1.0, the drafts 0.9, `accept_plan` 0.8.
- Duplicate risk: same state 1.0, same topic in a week 0.5, same need type today 0.25.
- Per-type R, U, A and I for the M3-09 and M3-10 types, and each template's `fit`.

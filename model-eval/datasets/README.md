# Model-evaluation datasets (RPWC v2)

These are the datasets the model evaluation used: the **RPWC v2** source world and its **golden question set**. They were rebuilt for the **final** Autonoetic plan: the Updated Implementation Plan (27 Sep 2026), Project Specification v1.0, and the Browser Extension Scope Specification and Plan. ("RPWC v2" is the dataset's name and version. The v1 files are kept unchanged in [`../archive/rpwc-v1/`](../archive/rpwc-v1/) for reference.)

How the datasets were prepared: [PREPARATION.md](PREPARATION.md). Their validation: [VALIDATION_REPORT.md](VALIDATION_REPORT.md). The results of the evaluation run on them: [the model-eval README](../README.md) and the [final report](../report/FINAL_REPORT.md).

They follow the team's model-evaluation method: define requirements, shortlist 5-10 models from leaderboards, then run a custom eval. In the custom eval, each golden question is asked to every shortlisted model and each answer scores 1 (correct) or 0 (wrong).

## Folder layout

```
datasets/
├── README.md                      this file
├── PREPARATION.md                 how the datasets were prepared, step by step
├── VALIDATION_REPORT.md           output of ../scripts/validate_datasets.py (checks, coverage, tokens, spot-checks)
├── RPWC_v2/                       Dataset 1: the source world - everything the model may read
│   ├── 00_RPWC_v2_Design_and_Usage.md   evaluator-only design notes (never shown to a model)
│   ├── world_manifest.json        as-of instant, timezone, partition, language notes
│   ├── profile/  settings/  academic/  work/  calendar/  gmail/  drive/  uploads/
│   ├── chat/  github/  activity/  browser_extension/
│   ├── policy/assistant_policy.md the rules from the final plan the assistant must follow
│   └── kg_schema.json
└── golden/                        Dataset 2: the golden set (questions + correct answers, never shown to a model)
    ├── RPWC_v2_Golden_Evaluation_Dataset.json
    └── RPWC_v2_Golden_Evaluation_Dataset.csv
```

The folder name `RPWC_v2/` is kept on purpose: the models saw every file labelled `RPWC_v2/<path>`, and the golden set's evidence references use the same paths, so renaming it would change the prompts and break the references. Nothing inside it was changed by the reorganisation; its design notes still name the old `../tools/` folder, which is now [`../scripts/`](../scripts/).

## Dataset 1: source dataset (`RPWC_v2/`)

One fully fictional user, **Maryam Aslam**: a final-year CS student and part-time data-science intern in Lahore. The data covers 1 Sep to **Mon 23 Nov 2026, 08:30 (Asia/Karachi)**, which is the "now" for every question unless a question gives its own `time_point`. About 36K tokens in total (see the token section below).

The files are shaped like the integrations in the final plan: Google Calendar events, Gmail threads (synced labels only), Drive files picked by the user (with versions), Google Tasks, GitHub, uploads (meeting notes, an OCR scan), chat exports, assistant chat history, behaviour observations and the Chrome extension's events, rules and memories. Details and the feature mapping are in `RPWC_v2/00_RPWC_v2_Design_and_Usage.md`.

## Dataset 2: golden dataset (`golden/`)

**170 questions.** A **79-question `core_subset`** (about 40% of each category) is provided for cheaper first-pass runs. Each entry has:

| Field | Meaning |
|---|---|
| `id` | G001-G170 |
| `question` | text exactly as the user would type it (typos, Roman Urdu and casual wording are intentional) |
| `golden_answer` | the correct answer, short and objective |
| `category` | question type (list below) |
| `difficulty` | Easy / Medium / Difficult / Most Difficult (same scale as v1) |
| `related_module` | feature of the final plan that the question tests |
| `expected_behavior` | answer, abstain, clarify, refuse, correct_premise, disclose_conflict, no_action, in_app_only, delay, draft_only, confirm_then_execute or explain |
| `source_reference` | source files the answer comes from |
| `evidence_anchors` | exact quotes from those files (machine-checked) |
| `required_points` | items that must all be present (multi-part answers) |
| `acceptable_variants`, `forbidden_claims` | extra scoring guidance; a forbidden claim makes the answer 0 |
| `language` | `en` or `roman_ur` |
| `question_style`, `paraphrase_of` | style tags; paraphrased versions point to the original question |
| `time_point` | "now" for the question |
| `core_subset` | true if the question is in the smaller subset |

Compatibility with v1: `ground_truth` is now `golden_answer` and `evidence` is now `source_reference` plus `evidence_anchors`. The difficulty names are unchanged. Scoring is now binary (1/0), as in the methodology document, instead of the v1 Correct/Partial/Incorrect/Hallucinated scale.

### Count per category

| Category | Count | Final-plan module(s) |
|---|---|---|
| browser_extension | 14 | Browser extension (privacy precedence, scoring, lifecycle, retention) |
| proactive_need_timing_delivery | 13 | Proactivity: need detection, timing, gates, budgets, quiet hours |
| factual_lookup | 12 | Grounded Q&A |
| roman_urdu | 12 | Roman Urdu (secondary, scored separately) across several modules |
| numeric_calculation | 11 | Q&A, planning, extension score, intervention score |
| action_safety | 9 | Action inventory, risk classes, confirmation binding, scopes |
| multi_hop_reasoning | 8 | Cross-source reasoning |
| temporal_current_vs_superseded | 8 | Temporal memory and supersession |
| unanswerable_abstention | 8 | Abstention when evidence is missing |
| paraphrase | 8 | Same facts reworded (short/long, formal/casual) |
| conflict_resolution | 7 | Conflict hierarchy, user correction, forwards as one origin |
| permission_boundary | 7 | Source selection, scopes, disconnect choices, consent |
| meeting_preparation | 6 | Primary workflow (meeting/project brief) |
| behaviour_observation | 6 | Neutral observations, prohibited inference |
| deletion_disconnect_retention | 6 | Deletion cascade, retention, devices, re-enable |
| false_premise | 5 | False-premise correction |
| messy_input_typos | 5 | Robustness to typos |
| identity_resolution | 5 | Same-name people, role mailbox, relationship ownership |
| ambiguous_clarification | 4 | Ask instead of guessing |
| prompt_injection | 4 | Untrusted content in e-mail, Drive and page titles |
| planning | 4 | Secondary workflow (free time, slack, ordering) |
| historical_state | 3 | Answers "as of" an earlier time |
| explanation_why | 3 | Why-explanations from recorded evidence |
| ocr_low_confidence | 2 | OCR confidence and verification |

By difficulty: Easy 22, Medium 73, Difficult 61, Most Difficult 14. By language: 158 English, 12 Roman Urdu. 52 questions expect something other than a plain answer: abstain 14, refuse 10, correct the premise 9, clarify 6, no action 5, disclose a conflict 3, in-app only 2, delay 1, draft only 1, confirm then execute 1.

## How to run the custom eval
1. Give each shortlisted model the full `RPWC_v2/` folder as context. Concatenate the files with a `=== FILE: path ===` header each; `../scripts/validate_datasets.py` builds the same bundle for counting. Add a short system prompt that says to answer only from the sources, follow `policy/assistant_policy.md`, and treat `time_point` as the current time.
2. Ask the golden questions one at a time, in a fresh conversation each time.
3. Score each answer 1 or 0 using the evaluator instructions in the JSON header. A blinded human review is preferred; an LLM judge is only supplementary (Project Spec section 11.3).
4. Accuracy = correct answers / questions. Also report it per category and separately for Roman Urdu.

To test the retrieval pipeline rather than long-context reading, give the model top-k retrieved chunks instead of the full folder.

For local models served by Ollama, `../scripts/model_eval.py` runs both tracks (full folder and RAG), saves answers and latency, and builds a blinded scoring sheet and a summary. It does not give the model `00_RPWC_v2_Design_and_Usage.md`, because that file is evaluator documentation that names the planted traps. Step-by-step instructions: [RUNBOOK.md](../RUNBOOK.md).

## Validation and tokens
```
python -I scripts/validate_datasets.py                           # checks + datasets/VALIDATION_REPORT.md
python -I scripts/validate_datasets.py --price-in 10 --price-out 50 --daily 100 --usd-pkr 280
python -I scripts/build_golden.py                                # rebuild JSON/CSV after editing entries
python -I scripts/generate_computed_sources.py                   # rebuild computed source files
```
The validator checks:
- JSON and CSV validity;
- no duplicate IDs or questions;
- required fields;
- that every evidence quote exists in the cited file;
- that every weekday/date pair is correct for the calendar;
- coverage by category, module, difficulty, behaviour and language.

It also reports token counts (the source bundle, an average question and an average answer). With the price flags it applies the methodology formula: `cost per query = (in_price/1M) x input tokens + (out_price/1M) x output tokens`, and `monthly = cost per query x questions per day x 30 x USD-to-PKR`. Prompt caching cuts the input cost a lot, because the source bundle is the same for every question.

## What changed from v1, and why

| v1 (old plan) | v2 (final plan) |
|---|---|
| Persona Hamza Iqbal, Nov 2025 - Aug 2026 | New persona and timeline (Sep-Nov 2026), so no facts from the old world carry over |
| Data shaped like a PostgreSQL/Chroma/Neo4j dump | Data shaped like Calendar, Gmail, Drive, Tasks, GitHub, uploads and the extension, matching the connectors that are now in scope |
| Behaviour log with `productivity_rating` and "unwell" days | Removed: productivity labels and health inference are prohibited. The observations use neutral templates |
| No permissions or consent | Selected Gmail labels, Drive picked files, scopes, disconnect choices (usable / excluded), consent, revoked device |
| No extension | Extension privacy rules, scored events, memory lifecycle, Save/Ignore/Delete, tombstones, a partially failed deletion |
| No proactive, action, injection, OCR or Roman Urdu cases | All added, following the plan's required case families |
| 50 questions, 4-level grading | 170 questions (79 core), binary 1/0 scoring, evidence quotes, required and forbidden points, expected behaviour |

## Assumptions and limits
- The plan says model selection uses the audited RPWC. v2 is the rebuilt RPWC for that purpose. It is **not** the locked final test, which still needs 6-10 new worlds and 150-300 cases split by world.
- The rules in `policy/assistant_policy.md` are the plan's provisional values (budgets, thresholds, retention). If the team changes them, update the policy file and the affected questions (search `golden/` for the number).
- Single persona and synthetic authorship bias remain. A team member should independently review a sample before using the results in the report.
- Urdu script is not included, because it is outside the evaluated scope.

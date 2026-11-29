# Realistic Personal World Corpus v2 (RPWC v2)

Source (original) dataset for the Autonoetic model-selection evaluation. It replaces the planning basis of RPWC v1 and follows the Updated Implementation Plan (27 Sep 2026), the Project Specification v1.0 and the Browser Extension Scope Specification.

## 1. What this is
One fully fictional user, **Maryam Aslam** (final-year BS Computer Science student at the fictional Ravi Institute of Technology, Lahore, and part-time data-science intern at the fictional Nexora Analytics), observed from 1 Sep 2026 to the instant **Monday 23 Nov 2026, 08:30 (Asia/Karachi)**. All questions are asked "as of" that instant unless they say otherwise.

The files are shaped like the real integrations the final system reads, so the model is tested on provider-shaped evidence and not on a clean database dump.

| Folder / file | Shaped like | What it holds |
|---|---|---|
| `world_manifest.json` | manifest | world id, as-of instant, partition (model selection only), language notes |
| `profile/` | profile, Contacts | profile, preference history (with an explicit correction), contacts |
| `settings/sources_and_permissions.json` | connector settings | consent, scopes, selected Gmail labels, Drive picked files, disconnect states, deletions, devices |
| `academic/` | course records | courses, assignments, exams |
| `work/` | Google Tasks + projects | projects (with supervisor history), goals (changed and abandoned), tasks with estimates |
| `calendar/calendar_events.json` | Google Calendar | recurring events, a cancelled instance, a moved meeting, tentative and deadline events |
| `gmail/` | Gmail threads | threads in the synced labels FYP, Uni, Nexora (includes forwards and a hostile instruction) |
| `drive/` | Drive/Docs files | versioned handbook and syllabus (v1 superseded by v2), notes, reports |
| `uploads/` | uploads | meeting notes, an OCR scan with low-confidence fields |
| `chat/` | uploaded chat exports, assistant history | English and Roman Urdu chats; user statements and corrections to the assistant |
| `github/` | GitHub | selected repository only |
| `activity/` | activity service | work-session events and the neutral behaviour observations derived from them |
| `browser_extension/` | Chrome extension / `/ext/v1` | privacy rules, state, scored visit events, memory lifecycle items, Save/Ignore/Delete and deletion requests |
| `policy/assistant_policy.md` | system policy brief | the rules the assistant must follow (from the final plan) |
| `kg_schema.json` | schema | entity and relationship vocabulary only |

## 2. Design rules (from the plan)
- **Synthetic-first, no real personal data.** All names, organizations and e-mail addresses are invented (`.example` domains).
- **No hidden answers inside the corpus.** The golden questions live in `../golden/`.
- **Versions, not overwrites.** Handbook v1 to v2 and syllabus v1 to v2 are both present; the old values are superseded. A user preference changed on 2026-11-11.
- **Planted situations** (every one is traceable to a golden question): authority conflicts, a disputed equal-authority conflict, a user correction later challenged by a lower-ranked message, a forwarded duplicate that is not independent corroboration, same-name people (two Hassan Raza and two Imran), an e-mail with an uncertain owner, a deleted document, an excluded source, a disconnected-but-usable source, an unselected Gmail label, a cancelled event, a changed and an abandoned goal, a low-confidence OCR date, and hostile instructions in an e-mail, in a Drive file and in a page title.
- **No prohibited behaviour data.** There are no productivity ratings or health notes. The behaviour observations use the neutral templates from the plan.
- **Computed numbers.** `activity/` and `browser_extension/browser_events.json` are produced by `../tools/generate_computed_sources.py`, which computes importance scores, bands and observation supports, so no number is typed by hand.
- **Language.** English primary; Roman Urdu appears in two chat exports and in some golden questions (scored separately). Urdu script is not used because it is outside the evaluated scope.

## 3. Mapping to the final plan
| Plan feature | Where it is exercised |
|---|---|
| Grounded Q&A, citations, abstention | everything; `chat/`, `gmail/`, `drive/` |
| Temporal state, supersession, history | `drive/*_v1`/`_v2`, `calendar`, `profile/preferences.json`, `work/projects.json` |
| Conflict hierarchy, corroboration | handbook v2 vs a chat, dataset-size dispute, user correction vs a hedged chat message, forwarded notice |
| Identity resolution | Hassan Raza x2, Imran x2, Noor F., committee role mailbox, contacts |
| Primary workflow (meeting/project prep) | team sync 23 Nov, sprint review 25 Nov, supervisor sync 26 Nov |
| Secondary workflow (goals, deadlines, planning) | `work/`, `activity/`, `profile/preferences.json` |
| Proactivity stages, gates, budgets | `profile/preferences.json` (notification state), `policy/`, tasks and calendar |
| Behaviour observations | `activity/behaviour_observations.json` |
| Actions and risk classes | `settings/`, `calendar`, `uploads/ocr_gpu_lab_slip.json`, `policy/` |
| Browser extension | `browser_extension/` |
| Permissions, disconnect, deletion | `settings/sources_and_permissions.json`, `browser_extension/ext_*` |
| OCR | `uploads/ocr_gpu_lab_slip.json` |
| Prompt injection | e-mail `thr_nexora_it`, Drive `pipeline_notes_hassan`, a browser page title |
| Roman Urdu | `chat/chat_*_roman_urdu.json` |
| Third-party policy, no prohibited inference | `github/`, calendar (clinic visit), questions about other people |

## 4. Using the corpus for the eval
Give the model under test the whole `RPWC_v2/` folder as context (about 40K tokens, see the validation report). Ask each golden question separately with a short system prompt and score it 1 or 0 against the golden answer. See `../README.md`.

To test retrieval rather than raw long-context ability, pass only the top-k retrieved chunks instead of the full folder; otherwise the result mixes reasoning quality with long-context recall.

## 5. Known limits
Single persona (single-world bias) and synthetic authorship bias remain, as for RPWC v1. This corpus is for model selection and development only. It must not be used as the locked final test.

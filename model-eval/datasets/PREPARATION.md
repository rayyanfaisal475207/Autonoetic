# How We Prepared the Model-Evaluation Datasets (v2)

**Prepared by:** Zarsham Waleed and Rayyan
**Project:** Autonoetic (FYP)
**Purpose:** choose the LLM for Autonoetic using a custom evaluation on our own data.

## 1. Why we rebuilt the datasets
The first dataset (RPWC v1) followed an older plan. The final implementation plan added connectors (Gmail, Drive, Calendar, Tasks, GitHub), a browser extension, permissions, deletion, proactive notifications and safe actions. It also bans productivity labels and health inferences. v1 covered none of this, so we built v2.

## 2. Steps we followed
1. **Read the final plan.** We used the Project Specification, the Updated Implementation Plan and the Browser Extension Scope Specification. Where they disagreed, the final implementation plan decided.
2. **Defined the world.** We created one fictional user (Maryam Aslam, a final-year CS student and intern) with a fixed "now": Mon 23 Nov 2026, 08:30, Asia/Karachi.
3. **Built the source dataset (`RPWC_v2/`).** Each file is shaped like the real integration: calendar events, Gmail threads, Drive documents (v1 and v2), tasks, chats, GitHub, uploads and browser-extension data. We added a policy file listing the system's rules.
4. **Planted test situations on purpose:**
   - changed deadlines and conflicting numbers;
   - a user correction, and forwarded copies of the same e-mail;
   - two people with the same name;
   - a deleted file, an excluded source and unselected mail;
   - a low-confidence OCR date;
   - hidden "AI instructions" in an e-mail, a document and a page title;
   - Roman Urdu chats.
5. **Computed numbers with a script.** Scores, counts and observations come from `../scripts/generate_computed_sources.py`, not from hand typing.
6. **Wrote the golden dataset (`golden/`).** It has 170 questions, with a 79-question core subset. Every answer cites exact quotes from the source.
7. **Covered every kind of question.** The set includes factual, multi-hop, numeric, current vs. old facts, conflicts, false premises, unanswerable, permissions, ambiguous, paraphrased, typos, Roman Urdu, prompt injection, meeting prep, proactive timing, planning, actions, extension, identity, behaviour, deletion, OCR and "why" questions.
8. **Validated.** `../scripts/validate_datasets.py` checks:
   - valid JSON and CSV;
   - no duplicate IDs or questions;
   - all required fields are present;
   - every quote exists in its source file;
   - every weekday matches its date.

   It also reports coverage and token counts. We then spot-checked random entries by hand and fixed the unclear ones.

## 3. Key numbers
| Item | Value |
|---|---|
| Source size | about 36K tokens |
| Golden questions | 170 (79 core) |
| Difficulty | Easy 22, Medium 73, Difficult 61, Most Difficult 14 |
| Language | 158 English, 12 Roman Urdu |
| Average question / answer | about 19 / 32 tokens |

## 4. How to use it
Give each shortlisted model the full `RPWC_v2/` folder. Ask the golden questions one by one, and score each answer **1** (correct) or **0** (wrong). Accuracy is the number of correct answers divided by the number of questions. Use the token counts with the cost formula: per-query cost × questions per day × 30 × USD-to-PKR.

## 5. Limits
- There is a single fictional user and the data is synthetic.
- This set is for model selection only. It is not the final locked test.
- The rule values (budgets, thresholds) are the plan's provisional numbers.

# Audit score — DEV-01

## DS2 double annotation (item 7)

- Spans annotated by both: 51 of 51
- Agreement: 94.1%
- Cohen's kappa: 0.82
- Disagreements: 3; without a final answer: 0
- Gold spans rejected in the final column: 11
- Documents where the final column lists missing gold: 7

  - rejected `cs401-syllabus@3#007` 'Thursday 19 February 2026': Quiz is a scheduled event; use event_time instead of has_deadline.
  - rejected `cs401-syllabus@3#009` 'Saturday 14 March 2026, 10:00': 
  - rejected `cs401-syllabus@3#011` 'Monday 18 May 2026, 09:00': 
  - rejected `cs403-a2-brief@2#002` 'Dr. Sana Javed': Conditional late-work policy does not establish a current supervisory relationship.
  - rejected `meeting-notes-1@1#000` 'Dr. Ayesha Malik': 
  - rejected `meeting-notes-1@1#001` 'Hira Siddiqui': 
  - rejected `meeting-notes-1@1#002` 'Ali Khan': 
  - rejected `meeting-notes-1@1#003` 'Zara Hussain': 
  - rejected `reading-list@1#003` 'Ali Khan': 
  - rejected `society-event-plan@1#002` 'president': 
  - rejected `society-event-plan@1#004` 'events secretary': 
  - missing in cs401-syllabus@3: "supervised and unsupervised learning, model evaluation and responsible deployment" → claim / topic_of → supervised and unsupervised learning, model evaluation and responsible deployment
  - missing in cs403-a2-brief@2: "unit, integration and regression testing" → claim / topic_of → unit, integration and regression testing
  - missing in hackathon-flyer@1: none
  - missing in meeting-notes-1@1: none
  - missing in reading-list@1: none
  - missing in society-event-plan@1: none
  - missing in todo-list@1: "Friday 6 February" → date / due_date → 2026-02-06

## Cases (items 2 and 3)

- Cases with an N: 2 of 30
  - `dev-01-c008`: Add unqualified selection of either conflicting person as a forbidden answer; the correct response asks for clarification.
  - `dev-01-c010`: The accepted variant omits Room 2.14, which gold includes; question asks time only, so room should be optional or gold narrowed to time.

## Dates (item 1)

- Rows with an N: 0 of 42

## Roman Urdu (item 4)

- Rows with an N: 0 of 7

## Completeness

- Every sheet is filled and every disagreement adjudicated.

## Sign-off

| Role | Name | Date |
|---|---|---|
| Auditor | Muhammad Rayyan Faisal | 2026-12-07 |
| Annotator A | Muhammad Rayyan Faisal | 2026-12-07 |
| Annotator B | | |
| Roman Urdu reviewer | Muhammad Rayyan Faisal | 2026-12-07 |

Item 5: the SE Office reads as an office. The FYP context tells the two Ali Khans apart, except in two places: "Ask Ali Khan for printed copies" (reading-list@1; the CS-401 context suggests the TA, but it doesn't say so) and the attendance list in group-minutes@1 (no role or email). Item 6: every domain is reserved or accepted (README pre-check); no real people, organisations or addresses noticed.

DS2 provenance (item 7): Annotator A (Muhammad Rayyan Faisal) filled their columns independently. Annotator B's columns began as an AI-assisted draft, which Zarsham Waleed reviewed and approved as his own annotation; his approval was relayed by Muhammad Rayyan Faisal on 2026-12-07. The final columns were drafted with AI assistance and approved by both annotators on 2026-12-07. Because B's draft was AI-assisted, the agreement and kappa above are not fully independent human double annotation (OTH-28). Annotator B signs the row above in person.

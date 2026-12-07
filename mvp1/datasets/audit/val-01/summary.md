# Audit score — VAL-01

## DS2 double annotation (item 7)

- Spans annotated by both: 42 of 42
- Agreement: 88.1%
- Cohen's kappa: 0.39
- Disagreements: 5; without a final answer: 0
- Gold spans rejected in the final column: 7
- Documents where the final column lists missing gold: 9

  - rejected `cs201-outline@3#005` 'Wednesday 25 March 2026, 09:00': 
  - rejected `cs201-outline@3#006` 'Friday 5 June 2026, 09:00': 
  - rejected `cs201-outline@3#007` 'Wednesday 15:00-16:00': Recurring office-hours slot should use kind date with predicate event_time.
  - rejected `ethics-approval@1#002` 'Wednesday 30 September 2026': Approval expiry is a validity-end event rather than an explicit submission or renewal deadline; prefer event_time. Clarify expiry handling in the guide.
  - rejected `reading-group-notes@1#001` 'Friday 24 April': Camera-ready version is a deliverable explicitly stated as due; use due_date.
  - rejected `thesis-plan@3#006` 'Graduate Office': Graduate Office is an office, not a person.
  - rejected `travel-grant@2#000` 'Graduate Office': Graduate Office is an awarding office, not a person.
  - missing in cs201-outline@3: none
  - missing in ethics-approval@1: none
  - missing in reading-group-notes@1: none
  - missing in research-note-data@1: none
  - missing in research-note-model@1: none
  - missing in ta-brief-1@2: "linked-list and stack implementations" → claim / topic_of → linked-list and stack implementations
  - missing in ta-brief-2@1: none
  - missing in thesis-plan@3: "approved by the supervisor" → claim / project_status → approved by the supervisor
  - missing in travel-grant@2: none

## Cases (items 2 and 3)

- Cases with an N: 1 of 30
  - `val-01-c008`: Add unqualified selection of either conflicting person as a forbidden answer; the correct response asks for clarification.

## Dates (item 1)

- Rows with an N: 0 of 32

## Roman Urdu (item 4)

- Rows with an N: 0 of 6

## Completeness

- Every sheet is filled and every disagreement adjudicated.

## Sign-off

| Role | Name | Date |
|---|---|---|
| Auditor | Muhammad Rayyan Faisal | 2026-12-07 |
| Annotator A | Muhammad Rayyan Faisal | 2026-12-07 |
| Annotator B | | |
| Roman Urdu reviewer | Muhammad Rayyan Faisal | 2026-12-07 |

Item 5: the Graduate Office reads as an office. Hamza Siddiq is identified by the lab context in lab-notes-1 and lab-notes-3 (the lab mate), though the attendance lines give no role or email. Item 6: every domain is reserved or accepted (README pre-check); no real people, organisations or addresses noticed.

DS2 provenance (item 7): Annotator A (Muhammad Rayyan Faisal) filled their columns independently. Annotator B's columns began as an AI-assisted draft, which Zarsham Waleed reviewed and approved as his own annotation; his approval was relayed by Muhammad Rayyan Faisal on 2026-12-07. The final columns were drafted with AI assistance and approved by both annotators on 2026-12-07. Because B's draft was AI-assisted, the agreement and kappa above are not fully independent human double annotation (OTH-28). Annotator B signs the row above in person.

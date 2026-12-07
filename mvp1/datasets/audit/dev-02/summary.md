# Audit score — DEV-02

## DS2 double annotation (item 7)

- Spans annotated by both: 37 of 37
- Agreement: 94.6%
- Cohen's kappa: 0.80
- Disagreements: 2; without a final answer: 0
- Gold spans rejected in the final column: 7
- Documents where the final column lists missing gold: 8

  - rejected `expenses-policy@2#001` 'standard class': General travel policy wording is excluded under the rule.
  - rejected `expenses-policy@2#002` 'Finance Team': Finance Team is an office, not a person.
  - rejected `minutes-3@1#000` 'James Carter': 
  - rejected `minutes-3@1#001` 'Hannah Whitfield': 
  - rejected `minutes-3@1#002` 'Aisha Rahman': 
  - rejected `minutes-3@1#003` 'James Carter from Brightline': 
  - rejected `vendor-contract@1#004` 'Wednesday 1 July 2026': 
  - missing in expenses-policy@2: none
  - missing in hiring-note@1: "the first two weeks" → claim / topic_of → the first two weeks
  - missing in minutes-3@1: none
  - missing in offsite-invite@1: none
  - missing in release-checklist@1: none
  - missing in risk-register@1: none
  - missing in travel-itinerary@1: none
  - missing in vendor-contract@1: none

## Cases (items 2 and 3)

- Cases with an N: 2 of 30
  - `dev-02-c008`: Add unqualified selection of either conflicting person as a forbidden answer; the correct response asks for clarification.
  - `dev-02-c020`: £500 is true as the former limit and explicitly appears in gold; forbid £500 as the current limit, not the bare amount.

## Dates (item 1)

- Rows with an N: 0 of 37

## Roman Urdu (item 4)

- Rows with an N: 1 of 6
  - team-chat-note@1: - Aisha regression report Peer tak bhejegi

## Completeness

- Every sheet is filled and every disagreement adjudicated.

## Sign-off

| Role | Name | Date |
|---|---|---|
| Auditor | Muhammad Rayyan Faisal | 2026-12-07 |
| Annotator A | Muhammad Rayyan Faisal | 2026-12-07 |
| Annotator B | | |
| Roman Urdu reviewer | Muhammad Rayyan Faisal | 2026-12-07 |

Item 5: the Finance Team reads as a shared office. Which James Carter is meant is not explicit in the attendance lines of minutes-1, minutes-3 and minutes-4 (minutes-3 names the client-side lead separately), in "James will update the API contract" (minutes-4), or in "Assigned to James Carter" (work-order-14 v1 to v3); these need a role or email. Item 6: every domain is reserved or accepted (README pre-check); no real people, organisations or addresses noticed.

DS2 provenance (item 7): Annotator A (Muhammad Rayyan Faisal) filled their columns independently. Annotator B's columns began as an AI-assisted draft, which Zarsham Waleed reviewed and approved as his own annotation; his approval was relayed by Muhammad Rayyan Faisal on 2026-12-07. The final columns were drafted with AI assistance and approved by both annotators on 2026-12-07. Because B's draft was AI-assisted, the agreement and kappa above are not fully independent human double annotation (OTH-28). Annotator B signs the row above in person.

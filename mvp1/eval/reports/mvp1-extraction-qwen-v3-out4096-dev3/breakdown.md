### Missed claims (false negatives) by predicate

| Predicate | Gold | Found | Missed | Recall | Main reasons |
|---|---|---|---|---|---|
| `supervised_by` | 35 | 23 | 12 | 0.66 | entity only 12 |
| `topic_of` | 35 | 14 | 21 | 0.40 | not extracted 17, entity only 2, span boundary 2 |
| `works_on` | 20 | 8 | 12 | 0.40 | entity only 12 |
| `email_of` | 19 | 15 | 4 | 0.79 | not extracted 4 |
| `event_location` | 18 | 16 | 2 | 0.89 | not extracted 1, entity only 1 |
| `assessment_weight` | 14 | 14 | 0 | 1.00 |  |
| `project_status` | 9 | 5 | 4 | 0.56 | span boundary 3, not extracted 1 |
| `member_of` | 6 | 0 | 6 | 0.00 | entity only 6 |
| `event_time` | 4 | 4 | 0 | 1.00 |  |
| `project_title` | 2 | 0 | 2 | 0.00 | entity only 2 |
| `milestone_status` | 1 | 0 | 1 | 0.00 | not extracted 1 |

Reasons, all missed claims (64): entity only 35, not extracted 24, span boundary 5

### Missed claims by document kind

| Document kind | Missed |
|---|---|
| proposal | 10 |
| syllabus | 9 |
| work_order | 8 |
| project_plan | 5 |
| contract | 5 |
| meeting_notes | 4 |
| assignment_brief | 4 |
| policy | 4 |
| status_report | 3 |
| requirements | 2 |
| email_export | 2 |
| risk_register | 2 |
| reading_list | 1 |
| letter | 1 |
| event_plan | 1 |
| chat_summary | 1 |
| client_brief | 1 |
| meeting_minutes | 1 |

### False-positive claims

46 in all: wrong kind 21, not in gold 17, span boundary 8

| Reason | Predicted value span | Predicate | Document kind |
|---|---|---|---|
| not in gold | All changes to milestones need sign-off from both product owners. | topic_of | project_plan |
| not in gold | Brightline | supervised_by | meeting_minutes |
| not in gold | Hira Siddiqui | supervised_by | status_report |
| not in gold | UAT moved one week to absorb the design-freeze slip | project_status | project_plan |
| not in gold | all assessed work | topic_of | syllabus |
| not in gold | bias and variance, regularisation and cross-validation | topic_of | lecture_notes |
| not in gold | moved one week after the critical defects in UAT | milestone_status | project_plan |
| not in gold | moved one week to absorb the design-freeze slip | milestone_status | project_plan |
| not in gold | out of scope this year | topic_of | proposal |
| not in gold | rescheduled | milestone_status | syllabus |
| not in gold | rescheduled | milestone_status | syllabus |
| not in gold | revised | topic_of | syllabus |
| not in gold | test design, code review, static analysis and quality metrics | topic_of | syllabus |
| not in gold | test design, code review, static analysis and quality metrics | topic_of | syllabus |
| not in gold | tested in staging | project_status | checklist |
| not in gold | text reminders move to phase two, after the pilot. | topic_of | requirements |
| not in gold | the contract | works_on | personal_note |
| span boundary | Leith | event_location | requirements |
| span boundary | Two nights | topic_of | itinerary |
| span boundary | about 60% complete | project_status | status_report |
| span boundary | complete | project_status | status_report |
| span boundary | integration testing started late, so the group has asked for more freq | topic_of | status_report |
| span boundary | red | project_status | status_report |
| span boundary | the backend API | works_on | proposal |
| span boundary | £84,000, fixed price | project_status | client_brief |
| wrong kind | API integration tests | works_on | meeting_notes |
| wrong kind | Brightline portal rebuild | project_title | project_plan |
| wrong kind | Brightline portal rebuild | project_title | project_plan |
| wrong kind | CS-401 | course_code | notice |
| wrong kind | Dr. Sana Javed | supervised_by | assignment_brief |
| wrong kind | Dr. Sana Javed | supervised_by | assignment_brief |
| wrong kind | Edinburgh | event_location | personal_note |
| wrong kind | Hira Siddiqui | works_on | proposal |
| wrong kind | Jumma 20 March, shaam 5 baje tak mukammal hogi | event_time | chat_summary |
| wrong kind | Marcus | supervised_by | email_export |
| wrong kind | Peer | works_on | chat_summary |
| wrong kind | Seminar Room B | event_location | personal_note |
| wrong kind | The team will demo the billing flow at the next steering meeting. | project_status | meeting_minutes |
| wrong kind | Zara Hussain | works_on | proposal |
| wrong kind | backend | works_on | chat_summary |
| wrong kind | before 27 February | has_deadline | personal_note |
| wrong kind | before the notice date | has_deadline | email_export |
| wrong kind | one week before the event | topic_of | event_plan |
| wrong kind | slides | works_on | chat_summary |
| wrong kind | the week before | has_deadline | personal_note |
| wrong kind | update the API contract before UAT starts | works_on | meeting_minutes |

### Missed claims, each

| Predicate | Reason | Gold quote | Document kind |
|---|---|---|---|
| `email_of` | not extracted | felix.moreau@cloudforge.example.com | email_export |
| `email_of` | not extracted | finance@larkspur.example.com | policy |
| `email_of` | not extracted | finance@larkspur.example.com | policy |
| `email_of` | not extracted | se-office@example.edu | project_plan |
| `event_location` | not extracted | library | chat_summary |
| `event_location` | entity only | Meeting Room Thames | email_export |
| `member_of` | entity only | Ali Khan | proposal |
| `member_of` | entity only | Ali Khan | proposal |
| `member_of` | entity only | Hira Siddiqui | proposal |
| `member_of` | entity only | Hira Siddiqui | proposal |
| `member_of` | entity only | Zara Hussain | proposal |
| `member_of` | entity only | Zara Hussain | proposal |
| `milestone_status` | not extracted | agreed the proposal scope | meeting_notes |
| `project_status` | not extracted | waiting for brand assets from the client | meeting_notes |
| `project_status` | span boundary | backend API complete; web client about 60% complete | status_report |
| `project_status` | span boundary | integration testing started late | status_report |
| `project_status` | span boundary | red: two critical defects open | status_report |
| `project_title` | entity only | StudySync: a shared study planner for university groups | proposal |
| `project_title` | entity only | StudySync: a shared study planner for university groups | proposal |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Elena Petrova | risk_register |
| `supervised_by` | entity only | Hannah Whitfield | risk_register |
| `supervised_by` | entity only | Dr. Imran Qureshi | syllabus |
| `supervised_by` | entity only | Dr. Imran Qureshi | syllabus |
| `supervised_by` | entity only | Dr. Imran Qureshi | syllabus |
| `supervised_by` | entity only | Elena Petrova | work_order |
| `supervised_by` | entity only | Elena Petrova | work_order |
| `supervised_by` | entity only | Elena Petrova | work_order |
| `supervised_by` | entity only | Tom Fletcher | work_order |
| `topic_of` | not extracted | a single notebook and a two-page report | assignment_brief |
| `topic_of` | not extracted | a single notebook and a two-page report | assignment_brief |
| `topic_of` | not extracted | unit, integration and regression testing | assignment_brief |
| `topic_of` | not extracted | unit, integration and regression testing | assignment_brief |
| `topic_of` | span boundary | £84,000 | client_brief |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | Teams of three | event_plan |
| `topic_of` | entity only | Data Platform team | letter |
| `topic_of` | not extracted | self-service billing | meeting_minutes |
| `topic_of` | not extracted | £500 | policy |
| `topic_of` | not extracted | £750 | policy |
| `topic_of` | not extracted | BLP | project_plan |
| `topic_of` | not extracted | lecture slides and the weekly practice sheets | reading_list |
| `topic_of` | entity only | three clinics in Leith | requirements |
| `topic_of` | span boundary | three clinics in Leith | requirements |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `works_on` | entity only | Felix Moreau | contract |
| `works_on` | entity only | Sam O'Brien | meeting_notes |
| `works_on` | entity only | Tom Fletcher | meeting_notes |
| `works_on` | entity only | the backend API and the scheduling service | proposal |
| `works_on` | entity only | the web client | proposal |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | Sam O'Brien | work_order |

### Dates

Missed dates: 17; false-positive dates: 0 ().

| Kind | Predicate or reason | Text | Predicted | Gold |
|---|---|---|---|---|
| missed | `event_time` | Saturday 7 March 2026, 10:00 | – | 2026-03-07T10:00:00+05:00 |
| missed | `event_time` | Monday 18 May 2026, 09:00 | – | 2026-05-18T09:00:00+05:00 |
| missed | `event_time` | Monday 15 June 2026 | – | 2026-06-15 |
| missed | `due_date` | 27 February | – | 2026-02-27 |
| missed | `event_time` | Saturday 14 March 2026, 10:00 | – | 2026-03-14T10:00:00+05:00 |
| missed | `event_time` | Monday 18 May 2026, 09:00 | – | 2026-05-18T09:00:00+05:00 |
| missed | `has_deadline` | one week before the event | – | 2026-03-21 |
| missed | `event_time` | Jumeraat 12 March, shaam 4 baje | – | 2026-03-12T16:00:00+05:00 |
| missed | `has_deadline` | Wednesday 4 February 2026, 11:00 | – | 2026-02-04T11:00:00+05:00 |
| missed | `has_deadline` | Thursday 23 April 2026 | – | 2026-04-23 |
| missed | `due_date` | Friday 12 June 2026, 17:00 | – | 2026-06-12T17:00:00+05:00 |
| missed | `due_date` | Friday 27 March 2026, 17:00 | – | 2026-03-27T17:00:00+00:00 |
| missed | `due_date` | Friday 20 March 2026, 17:00 | – | 2026-03-20T17:00:00+00:00 |
| missed | `event_time` | Monday 20 April 2026 | – | 2026-04-20 |
| missed | `has_deadline` | Jumma 20 March, shaam 5 baje | – | 2026-03-20T17:00:00+00:00 |
| missed | `due_date` | Friday 3 April 2026, 17:00 | – | 2026-04-03T17:00:00+01:00 |
| missed | `due_date` | Friday 10 April 2026, 17:00 | – | 2026-04-10T17:00:00+01:00 |

### Missed commitments (12)

- meeting_notes: revise the project charter
- personal_note: Reply to Nexa Labs about the internship offer before 27 February
- personal_note: Keep evenings free for FYP work in the week before the midterm evaluation
- chat_summary: Hira demo script Jumma tak likhegi
- chat_summary: Zara Hussain slides banayegi
- chat_summary: Ali Khan backend ka demo dega
- meeting_notes: Maryam will share the revision schedule with the study group
- meeting_notes: The group will rehearse the demo once before the evaluation
- personal_note: Pair the new starter with Aisha Rahman for the first two weeks
- chat_summary: Aisha regression report Peer tak bhejegi
- email_export: Raise the CloudForge renewal decision with Marcus before the notice date
- meeting_minutes: The team will demo the billing flow at the next steering meeting


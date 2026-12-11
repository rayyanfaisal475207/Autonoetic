### Missed claims (false negatives) by predicate

| Predicate | Gold | Found | Missed | Recall | Main reasons |
|---|---|---|---|---|---|
| `supervised_by` | 35 | 23 | 12 | 0.66 | entity only 11, not extracted 1 |
| `topic_of` | 35 | 14 | 21 | 0.40 | not extracted 17, span boundary 3, entity only 1 |
| `works_on` | 20 | 5 | 15 | 0.25 | entity only 15 |
| `email_of` | 19 | 16 | 3 | 0.84 | not extracted 2, entity only 1 |
| `event_location` | 18 | 12 | 6 | 0.67 | entity only 4, not extracted 2 |
| `assessment_weight` | 14 | 13 | 1 | 0.93 | not extracted 1 |
| `project_status` | 9 | 4 | 5 | 0.44 | span boundary 4, not extracted 1 |
| `member_of` | 6 | 6 | 0 | 1.00 |  |
| `event_time` | 4 | 4 | 0 | 1.00 |  |
| `project_title` | 2 | 0 | 2 | 0.00 | entity only 2 |
| `milestone_status` | 1 | 0 | 1 | 0.00 | not extracted 1 |

Reasons, all missed claims (66): entity only 34, not extracted 25, span boundary 7

### Missed claims by document kind

| Document kind | Missed |
|---|---|
| syllabus | 11 |
| work_order | 8 |
| proposal | 7 |
| meeting_notes | 6 |
| project_plan | 5 |
| contract | 5 |
| assignment_brief | 4 |
| status_report | 4 |
| itinerary | 4 |
| requirements | 3 |
| policy | 2 |
| meeting_minutes | 2 |
| reading_list | 1 |
| letter | 1 |
| chat_summary | 1 |
| client_brief | 1 |
| email_export | 1 |

### False-positive claims

34 in all: wrong kind 13, not in gold 12, span boundary 9

| Reason | Predicted value span | Predicate | Document kind |
|---|---|---|---|
| not in gold | All changes to milestones need sign-off from both product owners | topic_of | project_plan |
| not in gold | All changes to milestones need sign-off from both product owners. | topic_of | project_plan |
| not in gold | Brightline | member_of | meeting_minutes |
| not in gold | Hira Siddiqui | supervised_by | status_report |
| not in gold | after the class vote | has_deadline | syllabus |
| not in gold | bias and variance, regularisation and cross-validation | topic_of | lecture_notes |
| not in gold | moved one week after the critical defects in UAT | milestone_status | project_plan |
| not in gold | moved one week to absorb the design-freeze slip | milestone_status | project_plan |
| not in gold | official class timetable | topic_of | syllabus |
| not in gold | out of scope this year | topic_of | proposal |
| not in gold | rescheduled | milestone_status | syllabus |
| not in gold | test design, code review, static analysis and quality metrics | topic_of | syllabus |
| span boundary | 10% | assessment_weight | syllabus |
| span boundary | Leith | event_location | requirements |
| span boundary | about 60% complete | project_status | status_report |
| span boundary | complete | project_status | status_report |
| span boundary | in progress | topic_of | status_report |
| span boundary | integration testing started late, so the group has asked for more freq | topic_of | status_report |
| span boundary | red | project_status | status_report |
| span boundary | signed off | topic_of | status_report |
| span boundary | £84,000, fixed price | project_status | client_brief |
| wrong kind | Aisha Rahman | member_of | personal_note |
| wrong kind | Ali Khan | works_on | proposal |
| wrong kind | Brightline portal rebuild | project_title | project_plan |
| wrong kind | Dr. Sana Javed | supervised_by | assignment_brief |
| wrong kind | Dr. Sana Javed | supervised_by | assignment_brief |
| wrong kind | Edinburgh | event_location | personal_note |
| wrong kind | Hira Siddiqui | works_on | proposal |
| wrong kind | Hira Siddiqui | works_on | proposal |
| wrong kind | Peer | works_on | chat_summary |
| wrong kind | Seminar Room B | event_location | personal_note |
| wrong kind | Zara Hussain | works_on | proposal |
| wrong kind | Zara Hussain | works_on | proposal |
| wrong kind | revision schedule | topic_of | meeting_notes |

### Missed claims, each

| Predicate | Reason | Gold quote | Document kind |
|---|---|---|---|
| `assessment_weight` | not extracted | 30% | syllabus |
| `email_of` | not extracted | felix.moreau@cloudforge.example.com | email_export |
| `email_of` | entity only | se-office@example.edu | meeting_notes |
| `email_of` | not extracted | se-office@example.edu | project_plan |
| `event_location` | not extracted | library | chat_summary |
| `event_location` | entity only | Edinburgh Airport | itinerary |
| `event_location` | entity only | Harbour View Hotel, Leith | itinerary |
| `event_location` | entity only | London Heathrow | itinerary |
| `event_location` | entity only | Northwind Health, Leith | itinerary |
| `event_location` | not extracted | the main examination hall | syllabus |
| `milestone_status` | not extracted | agreed the proposal scope | meeting_notes |
| `project_status` | not extracted | waiting for brand assets from the client | meeting_notes |
| `project_status` | span boundary | backend API complete; web client about 60% complete | status_report |
| `project_status` | span boundary | integration testing started late | status_report |
| `project_status` | span boundary | red: two critical defects open | status_report |
| `project_status` | span boundary | requirements signed off; migration in progress | status_report |
| `project_title` | entity only | StudySync: a shared study planner for university groups | proposal |
| `project_title` | entity only | StudySync: a shared study planner for university groups | proposal |
| `supervised_by` | not extracted | James Carter | meeting_minutes |
| `supervised_by` | entity only | Dr. Kamran Aslam | meeting_notes |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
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
| `topic_of` | entity only | Data Platform team | letter |
| `topic_of` | not extracted | self-service billing | meeting_minutes |
| `topic_of` | not extracted | £500 | policy |
| `topic_of` | not extracted | £750 | policy |
| `topic_of` | not extracted | BLP | project_plan |
| `topic_of` | not extracted | lecture slides and the weekly practice sheets | reading_list |
| `topic_of` | not extracted | Clinic dashboards for daily capacity | requirements |
| `topic_of` | not extracted | Online booking and rescheduling for patients | requirements |
| `topic_of` | span boundary | three clinics in Leith | requirements |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `topic_of` | span boundary | 10% per day | syllabus |
| `works_on` | entity only | Felix Moreau | contract |
| `works_on` | entity only | Sam O'Brien | meeting_notes |
| `works_on` | entity only | Tom Fletcher | meeting_notes |
| `works_on` | entity only | the Android mobile client | proposal |
| `works_on` | entity only | the backend API and the scheduling service | proposal |
| `works_on` | entity only | the backend API and the scheduling service | proposal |
| `works_on` | entity only | the web client | proposal |
| `works_on` | entity only | the web client | proposal |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | Sam O'Brien | work_order |

### Dates

Missed dates: 18; false-positive dates: 0 ().

| Kind | Predicate or reason | Text | Predicted | Gold |
|---|---|---|---|---|
| missed | `event_time` | Saturday 7 March 2026, 10:00 | – | 2026-03-07T10:00:00+05:00 |
| missed | `event_time` | Monday 18 May 2026, 09:00 | – | 2026-05-18T09:00:00+05:00 |
| missed | `due_date` | Tuesday 10 March | – | 2026-03-10 |
| missed | `due_date` | 27 February | – | 2026-02-27 |
| missed | `event_time` | Saturday 14 March 2026, 10:00 | – | 2026-03-14T10:00:00+05:00 |
| missed | `event_time` | Monday 18 May 2026, 09:00 | – | 2026-05-18T09:00:00+05:00 |
| missed | `has_deadline` | one week before the event | – | 2026-03-21 |
| missed | `event_time` | Jumeraat 12 March, shaam 4 baje | – | 2026-03-12T16:00:00+05:00 |
| missed | `has_deadline` | Tuesday 26 May 2026, 14:00 | – | 2026-05-26T14:00:00+05:00 |
| missed | `has_deadline` | Wednesday 4 February 2026, 11:00 | – | 2026-02-04T11:00:00+05:00 |
| missed | `has_deadline` | Thursday 23 April 2026 | – | 2026-04-23 |
| missed | `due_date` | Friday 12 June 2026, 17:00 | – | 2026-06-12T17:00:00+05:00 |
| missed | `event_time` | Saturday 14 March 2026, 10:00 | – | 2026-03-14T10:00:00+05:00 |
| missed | `event_time` | Monday 18 May 2026, 09:00 | – | 2026-05-18T09:00:00+05:00 |
| missed | `due_date` | Friday 20 March 2026, 17:00 | – | 2026-03-20T17:00:00+00:00 |
| missed | `has_deadline` | Jumma 20 March, shaam 5 baje | – | 2026-03-20T17:00:00+00:00 |
| missed | `due_date` | Friday 3 April 2026, 17:00 | – | 2026-04-03T17:00:00+01:00 |
| missed | `due_date` | Friday 10 April 2026, 17:00 | – | 2026-04-10T17:00:00+01:00 |

### Missed commitments (10)

- meeting_notes: revise the project charter
- personal_note: Reply to Nexa Labs about the internship offer before 27 February
- personal_note: Keep evenings free for FYP work in the week before the midterm evaluation
- chat_summary: Hira demo script Jumma tak likhegi
- chat_summary: Zara Hussain slides banayegi
- chat_summary: Ali Khan backend ka demo dega
- meeting_notes: Maryam will share the revision schedule with the study group
- meeting_notes: The group will rehearse the demo once before the evaluation
- chat_summary: Aisha regression report Peer tak bhejegi
- email_export: Raise the CloudForge renewal decision with Marcus before the notice date


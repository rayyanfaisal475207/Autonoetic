### Missed claims (false negatives) by predicate

| Predicate | Gold | Found | Missed | Recall | Main reasons |
|---|---|---|---|---|---|
| `supervised_by` | 35 | 30 | 5 | 0.86 | entity only 4, not extracted 1 |
| `topic_of` | 35 | 7 | 28 | 0.20 | not extracted 25, span boundary 2, entity only 1 |
| `works_on` | 20 | 12 | 8 | 0.60 | entity only 8 |
| `email_of` | 19 | 18 | 1 | 0.95 | not extracted 1 |
| `event_location` | 18 | 17 | 1 | 0.94 | entity only 1 |
| `assessment_weight` | 14 | 10 | 4 | 0.71 | not extracted 4 |
| `project_status` | 9 | 9 | 0 | 1.00 |  |
| `member_of` | 6 | 6 | 0 | 1.00 |  |
| `event_time` | 4 | 4 | 0 | 1.00 |  |
| `project_title` | 2 | 1 | 1 | 0.50 | entity only 1 |
| `milestone_status` | 1 | 0 | 1 | 0.00 | not extracted 1 |

Reasons, all missed claims (49): not extracted 32, entity only 15, span boundary 2

### Missed claims by document kind

| Document kind | Missed |
|---|---|
| syllabus | 11 |
| requirements | 7 |
| assignment_brief | 5 |
| meeting_notes | 4 |
| contract | 4 |
| project_plan | 3 |
| meeting_minutes | 2 |
| work_order | 2 |
| risk_register | 2 |
| policy | 2 |
| reading_list | 1 |
| letter | 1 |
| flyer | 1 |
| proposal | 1 |
| event_plan | 1 |
| itinerary | 1 |
| email_export | 1 |

### False-positive claims

16 in all: wrong kind 6, span boundary 5, not in gold 5

| Reason | Predicted value span | Predicate | Document kind |
|---|---|---|---|
| not in gold | Migrate the existing appointment records into the new scheduling datab | topic_of | work_order |
| not in gold | regularisation and cross-validation | topic_of | study_notes |
| not in gold | standard class | topic_of | policy |
| not in gold | the mobile client is out of scope this year | topic_of | proposal |
| not in gold | top priority for the first release | project_status | meeting_minutes |
| span boundary | 10% of the final grade | topic_of | syllabus |
| span boundary | Leith | member_of | requirements |
| span boundary | Leith | member_of | requirements |
| span boundary | backend API | works_on | status_report |
| span boundary | web client | works_on | status_report |
| wrong kind | Aisha Rahman | supervised_by | personal_note |
| wrong kind | Seminar Room B | event_location | personal_note |
| wrong kind | backend ka demo | works_on | chat_summary |
| wrong kind | before 27 February | has_deadline | personal_note |
| wrong kind | next steering meeting | project_status | meeting_minutes |
| wrong kind | the week before the midterm evaluation | has_deadline | personal_note |

### Missed claims, each

| Predicate | Reason | Gold quote | Document kind |
|---|---|---|---|
| `assessment_weight` | not extracted | 20% | syllabus |
| `assessment_weight` | not extracted | 20% | syllabus |
| `assessment_weight` | not extracted | 30% | syllabus |
| `assessment_weight` | not extracted | 30% | syllabus |
| `email_of` | not extracted | finance@larkspur.example.com | policy |
| `event_location` | entity only | Meeting Room Thames | email_export |
| `milestone_status` | not extracted | agreed the proposal scope | meeting_notes |
| `project_title` | entity only | StudySync: a shared study planner for university groups | proposal |
| `supervised_by` | not extracted | Grace Liu | meeting_minutes |
| `supervised_by` | entity only | Dr. Kamran Aslam | meeting_notes |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Elena Petrova | risk_register |
| `supervised_by` | entity only | Hannah Whitfield | risk_register |
| `topic_of` | not extracted | a single notebook and a two-page report | assignment_brief |
| `topic_of` | not extracted | a single notebook and a two-page report | assignment_brief |
| `topic_of` | not extracted | unit, integration and regression testing | assignment_brief |
| `topic_of` | not extracted | unit, integration and regression testing | assignment_brief |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | 50% | contract |
| `topic_of` | not extracted | Teams of three | event_plan |
| `topic_of` | not extracted | the top three teams | flyer |
| `topic_of` | not extracted | Two nights | itinerary |
| `topic_of` | entity only | Data Platform team | letter |
| `topic_of` | not extracted | self-service billing | meeting_minutes |
| `topic_of` | not extracted | £750 | policy |
| `topic_of` | not extracted | BLP | project_plan |
| `topic_of` | not extracted | BLP | project_plan |
| `topic_of` | not extracted | lecture slides and the weekly practice sheets | reading_list |
| `topic_of` | not extracted | Clinic dashboards for daily capacity | requirements |
| `topic_of` | not extracted | Clinic dashboards for daily capacity | requirements |
| `topic_of` | not extracted | Online booking and rescheduling for patients | requirements |
| `topic_of` | not extracted | Online booking and rescheduling for patients | requirements |
| `topic_of` | not extracted | SMS appointment reminders | requirements |
| `topic_of` | span boundary | three clinics in Leith | requirements |
| `topic_of` | span boundary | three clinics in Leith | requirements |
| `topic_of` | not extracted | 10% per day | syllabus |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `topic_of` | not extracted | supervised and unsupervised learning, model evaluation and responsible | syllabus |
| `works_on` | entity only | Ali Khan | assignment_brief |
| `works_on` | entity only | Sam O'Brien | meeting_notes |
| `works_on` | entity only | Tom Fletcher | meeting_notes |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | Sam O'Brien | work_order |

### Dates

Missed dates: 7; false-positive dates: 1 (value 1).

| Kind | Predicate or reason | Text | Predicted | Gold |
|---|---|---|---|---|
| missed | `due_date` | 27 February | – | 2026-02-27 |
| missed | `has_deadline` | one week before the event | – | 2026-03-21 |
| missed | `due_date` | Friday 27 March | – | 2026-03-27 |
| missed | `has_deadline` | Jumma 20 March, shaam 5 baje | – | 2026-03-20T17:00:00+00:00 |
| missed | `due_date` | Friday 10 April 2026, 17:00 | – | 2026-04-10T17:00:00+01:00 |
| missed | `has_deadline` | Friday 22 May 2026 | – | 2026-05-22 |
| missed | `has_deadline` | Tuesday 30 June 2026 | – | 2026-06-30 |
| false positive | value | 20 March | 2026-03-20 | 2026-03-20T17:00:00+00:00 |

### Missed commitments (11)

- meeting_notes: revise the project charter
- personal_note: Reply to Nexa Labs about the internship offer before 27 February
- personal_note: Keep evenings free for FYP work in the week before the midterm evaluation
- chat_summary: Hira demo script Jumma tak likhegi
- chat_summary: Zara Hussain slides banayegi
- chat_summary: Ali Khan backend ka demo dega
- meeting_notes: The group will rehearse the demo once before the evaluation
- personal_note: Pair the new starter with Aisha Rahman for the first two weeks
- chat_summary: Aisha regression report Peer tak bhejegi
- meeting_notes: Sam will document the deployment runbook before go-live
- meeting_minutes: James will update the API contract before UAT starts

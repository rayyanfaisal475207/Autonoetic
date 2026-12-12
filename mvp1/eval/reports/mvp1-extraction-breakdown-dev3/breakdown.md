### Missed claims (false negatives) by predicate

| Predicate | Gold | Found | Missed | Recall | Main reasons |
|---|---|---|---|---|---|
| `supervised_by` | 35 | 13 | 22 | 0.37 | entity only 20, not extracted 2 |
| `topic_of` | 35 | 5 | 30 | 0.14 | not extracted 25, span boundary 4, entity only 1 |
| `works_on` | 20 | 10 | 10 | 0.50 | entity only 10 |
| `email_of` | 19 | 18 | 1 | 0.95 | not extracted 1 |
| `event_location` | 18 | 13 | 5 | 0.72 | entity only 5 |
| `assessment_weight` | 14 | 10 | 4 | 0.71 | not extracted 4 |
| `project_status` | 9 | 5 | 4 | 0.56 | span boundary 4 |
| `member_of` | 6 | 6 | 0 | 1.00 |  |
| `event_time` | 4 | 4 | 0 | 1.00 |  |
| `project_title` | 2 | 0 | 2 | 0.00 | span boundary 1, entity only 1 |
| `milestone_status` | 1 | 0 | 1 | 0.00 | not extracted 1 |

Reasons, all missed claims (79): entity only 37, not extracted 33, span boundary 9

### Missed claims by document kind

| Document kind | Missed |
|---|---|
| syllabus | 18 |
| project_plan | 9 |
| requirements | 7 |
| assignment_brief | 6 |
| contract | 5 |
| itinerary | 5 |
| meeting_notes | 4 |
| status_report | 4 |
| work_order | 4 |
| meeting_minutes | 3 |
| proposal | 2 |
| client_brief | 2 |
| risk_register | 2 |
| policy | 2 |
| reading_list | 1 |
| letter | 1 |
| flyer | 1 |
| event_plan | 1 |
| email_export | 1 |
| checklist | 1 |

### False-positive claims

49 in all: not in gold 22, span boundary 18, wrong kind 9

| Reason | Predicted value span | Predicate | Document kind |
|---|---|---|---|
| not in gold | Academic integrity rules apply to all assessed work | – | syllabus |
| not in gold | All changes to milestones need sign-off from both product owners. | – | project_plan |
| not in gold | Brightline | – | meeting_minutes |
| not in gold | Client data export quality | – | risk_register |
| not in gold | Dr. Ayesha Malik | – | status_report |
| not in gold | Migrate the existing appointment records into the new scheduling datab | – | work_order |
| not in gold | Payment gateway certification delay | – | risk_register |
| not in gold | UAT moved one week to absorb the design-freeze slip. | – | project_plan |
| not in gold | UAT moved one week to absorb the design-freeze slip. | – | project_plan |
| not in gold | agreed with the client | – | checklist |
| not in gold | before the final review | – | lecture_notes |
| not in gold | could slip | – | meeting_notes |
| not in gold | faster | – | client_brief |
| not in gold | go-live moved one week after the critical defects in UAT. | – | project_plan |
| not in gold | in the course reader | – | lecture_notes |
| not in gold | moves | – | meeting_notes |
| not in gold | need sign-off from both product owners. | – | project_plan |
| not in gold | regularisation and cross-validation | – | study_notes |
| not in gold | standard class | – | policy |
| not in gold | tested in staging | – | checklist |
| not in gold | the mobile client is out of scope this year | – | proposal |
| not in gold | top priority for the first release | – | meeting_minutes |
| span boundary | 10% | – | syllabus |
| span boundary | 10% | – | syllabus |
| span boundary | 10% | – | syllabus |
| span boundary | 10% of the final grade | – | syllabus |
| span boundary | Leith | – | requirements |
| span boundary | Leith | – | requirements |
| span boundary | StudySync | – | proposal |
| span boundary | about 60% complete | – | status_report |
| span boundary | amber | – | status_report |
| span boundary | backend API | – | status_report |
| span boundary | complete | – | status_report |
| span boundary | complete | – | status_report |
| span boundary | in progress | – | status_report |
| span boundary | red | – | status_report |
| span boundary | signed off | – | status_report |
| span boundary | started | – | status_report |
| span boundary | web client | – | status_report |
| span boundary | workshop done | – | status_report |
| wrong kind | Aisha Rahman | – | personal_note |
| wrong kind | Dr. Sana Javed | – | assignment_brief |
| wrong kind | Dr. Sana Javed | – | assignment_brief |
| wrong kind | Seminar Room B | – | personal_note |
| wrong kind | backend ka demo | – | chat_summary |
| wrong kind | before 27 February | – | personal_note |
| wrong kind | next steering meeting | – | meeting_minutes |
| wrong kind | slides | – | chat_summary |
| wrong kind | the week before the midterm evaluation | – | personal_note |

### Missed claims, each

| Predicate | Reason | Gold quote | Document kind |
|---|---|---|---|
| `assessment_weight` | not extracted | 20% | syllabus |
| `assessment_weight` | not extracted | 20% | syllabus |
| `assessment_weight` | not extracted | 30% | syllabus |
| `assessment_weight` | not extracted | 30% | syllabus |
| `email_of` | not extracted | finance@larkspur.example.com | policy |
| `event_location` | entity only | Meeting Room Thames | email_export |
| `event_location` | entity only | Edinburgh Airport | itinerary |
| `event_location` | entity only | Harbour View Hotel, Leith | itinerary |
| `event_location` | entity only | London Heathrow | itinerary |
| `event_location` | entity only | Northwind Health, Leith | itinerary |
| `milestone_status` | not extracted | agreed the proposal scope | meeting_notes |
| `project_status` | span boundary | amber: design freeze at risk | status_report |
| `project_status` | span boundary | backend API complete; web client about 60% complete | status_report |
| `project_status` | span boundary | migration complete; pilot preparation started | status_report |
| `project_status` | span boundary | requirements signed off; migration in progress | status_report |
| `project_title` | entity only | StudySync: a shared study planner for university groups | proposal |
| `project_title` | span boundary | StudySync: a shared study planner for university groups | proposal |
| `supervised_by` | entity only | Bilal Ahmed | assignment_brief |
| `supervised_by` | entity only | Marcus Bell | checklist |
| `supervised_by` | entity only | Grace Liu | client_brief |
| `supervised_by` | not extracted | Grace Liu | meeting_minutes |
| `supervised_by` | not extracted | James Carter | meeting_minutes |
| `supervised_by` | entity only | Dr. Kamran Aslam | meeting_notes |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Dr. Ayesha Malik | project_plan |
| `supervised_by` | entity only | Grace Liu | project_plan |
| `supervised_by` | entity only | Grace Liu | project_plan |
| `supervised_by` | entity only | Hannah Whitfield | project_plan |
| `supervised_by` | entity only | Hannah Whitfield | project_plan |
| `supervised_by` | entity only | Elena Petrova | risk_register |
| `supervised_by` | entity only | Hannah Whitfield | risk_register |
| `supervised_by` | entity only | Dr. Imran Qureshi | syllabus |
| `supervised_by` | entity only | Dr. Imran Qureshi | syllabus |
| `supervised_by` | entity only | Dr. Imran Qureshi | syllabus |
| `supervised_by` | entity only | Dr. Sana Javed | syllabus |
| `supervised_by` | entity only | Dr. Sana Javed | syllabus |
| `supervised_by` | entity only | Elena Petrova | work_order |
| `supervised_by` | entity only | Tom Fletcher | work_order |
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
| `topic_of` | span boundary | 10% per day | syllabus |
| `topic_of` | span boundary | 10% per day | syllabus |
| `works_on` | entity only | Ali Khan | assignment_brief |
| `works_on` | entity only | James Carter | client_brief |
| `works_on` | entity only | Felix Moreau | contract |
| `works_on` | entity only | Sam O'Brien | meeting_notes |
| `works_on` | entity only | Tom Fletcher | meeting_notes |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | Ali Khan | syllabus |
| `works_on` | entity only | James Carter | work_order |
| `works_on` | entity only | Sam O'Brien | work_order |

### Dates

Missed dates: 9; false-positive dates: 1 (value 1).

| Kind | Predicate or reason | Text | Predicted | Gold |
|---|---|---|---|---|
| missed | `due_date` | 27 February | – | 2026-02-27 |
| missed | `has_deadline` | one week before the event | – | 2026-03-21 |
| missed | `event_time` | Jumeraat 12 March, shaam 4 baje | – | 2026-03-12T16:00:00+05:00 |
| missed | `due_date` | Friday 27 March | – | 2026-03-27 |
| missed | `due_date` | Friday 20 March 2026, 17:00 | – | 2026-03-20T17:00:00+00:00 |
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

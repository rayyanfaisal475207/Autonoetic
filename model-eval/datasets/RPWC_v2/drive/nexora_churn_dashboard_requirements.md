---
doc_id: nexora_churn_dashboard_requirements
version: 1
title: Churn Dashboard v1 - Requirements
owner: Bilal Nadeem (Nexora Analytics)
authority: authoritative_issuer
created: 2026-10-01
modified: 2026-11-18
---

# Churn Dashboard v1 - Requirements

## Views
1. Churn KPI view: monthly churn rate, active subscribers.
2. Retention cohort chart (added on 2026-11-18): retention by signup month for the last 12 months.
3. ARPU segmentation view: ARPU by plan tier and tenure band.

## Non-functional requirements
- Page load under 3 seconds for the 100,000-row anonymised sample.
- CSV export of every table.
- Demo data: use only telco_sample_anon_v3.csv.

## Acceptance
The client accepts the dashboard after the sprint review if all three views load within the time limit.

## Change log
- 2026-11-18: retention cohort chart added to scope.

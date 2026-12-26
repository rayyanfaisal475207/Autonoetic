# Behaviour observations (MVP3 M3-07)

| Field | Value |
|---|---|
| Requirements | SRS 4.14 (REQ-4.14-01 to -11), REQ-4.6-06, SAFE-05; SDS 5.1.12 (C37), Table 14 (`/observations`) |
| Code | `services/backend/autonoetic/behaviour/`, `autonoetic/api/routes_observations.py` |
| Schema | migration `0042_behaviour_observations`: `activity_events`, `behaviour_features`, `feature_support`, `behaviour_observations`, `behaviour_suppressions`, `behaviour_preferences` |
| Configuration | `config/behaviour/behaviour-v1.yaml` (path `AUTONOETIC_BEHAVIOUR_CONFIG`), `config/behaviour/observation-templates-v1.yaml`, `config/behaviour/forbidden-labels-v1.yaml` |
| Jobs | `nightly_features` (03:00 local) and `behaviour_refresh` (hourly, pulled forward after a change) in `config/scheduling/schedules-v1.yaml` |
| Tests | `tests/unit/test_behaviour.py` (TC-4.14-01 to -03), `tests/integration/test_behaviour.py` (TC-4.14-04, -05) |

Values the SRS does not give are marked PROPOSED in the configuration files and are not in the SRS.

## The pipeline

1. **Normalize** (`ingest.py`, `normalize.py`). The approved sources are read under the user's tenant, and only while a source is eligible for the `planning` purpose. Each event is one allow-listed type with its times, the user's zone, a duration and its kind, links to the user's own goal, project or task, and a per-user deduplication key. No content text is kept.
   - **Calendar:** timed events that ended, not cancelled and not declined by the user. They count only toward `calendar_load`, never as work.
   - **Drive:** the newest version of a file, when the user is its last author.
   - **App:** signed-in sessions of at least 2 minutes. Their duration kind is `none`, because active time is not measured.
   - **Tasks (M3-02) and repositories (M3-04):** these arrive through `ingest.record`.
   - **Not read:** Gmail, uploads, the browser extension and anything else.
2. **Features** (`features.py`). Windowed features over 90 days, one row per feature and subject. Each feature uses one duration kind, and mixing kinds raises an error. `feature_support` lists the events behind each feature and the items those events came from.
3. **Rules** (`rules.py`). Only the allow-listed rules run: `preferred_work_window`, `recurring_project_sessions` and `task_completion_pattern`. A pattern becomes an observation only when it has the minimum support and enough distinct ISO weeks.
4. **Lifecycle** (`lifecycle.py`). Confidence is support × consistency × recency, and each factor is stored. The states are:
   - `active` from 0.5;
   - `weakening` when a once-active observation falls below 0.5;
   - `stale` after 45 days without reinforcement;
   - `expired` after 90 days;
   - `user_corrected` while a correction blocks it.

   New support revives a stale or expired observation. Only an `active`, unsuppressed observation is usable for scheduling (`service.scheduling_observations`, for M3-06 and M3-12).
5. **Text** (`templates.py`). Text is rendered only from the declared parameters of a template. `python -m autonoetic.behaviour.template_lint` runs in CI. It fails on any forbidden label in any `*templates*` file under `config/`, on a template with no time window, and on an undeclared placeholder.

## What the user can do

| Action | Effect |
|---|---|
| Correct | The stated preference is stored and wins. The observation becomes `user_corrected` and cannot be reactivated for 30 days. A corrected work window also sets `preferred_work_times`. |
| Suppress | The observation stays visible but is never used (a `suppress` rule). |
| Delete | The observation is removed and not derived again (a `delete` rule). |
| Lift a rule | The observation can be used again, or derived again at once. |

## Deletion and triggers

- A document deletion removes the item's activity events and feature support and then recomputes the user's features and observations (`cleanup.remove_item_activity`, called from the deletion coordinator). An observation left under-supported goes back to `candidate`.
- `behaviour_residue` is part of the coordinator's Postgres residue check, so a deletion that leaves behaviour rows behind is not verified.
- `source_item.changed`, `source_item.deleted` and `task.changed` events from an approved source pull the user's `behaviour_refresh` forward to 60 s from now (`triggers.py`).
- Every row stores its `retention_expires_at` (SRS 6.6). This column is proposed and not in the SRS.

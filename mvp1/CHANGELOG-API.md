# API changelog (`/api/v1`)

Additive changes are minor and are listed here (implementation plan, *Versioning*); a breaking change needs a new major version, served beside the old one for at least four weeks. Newest first. Each entry names its epic; `packages/api-client` (`openapi.json` and the generated client) is regenerated in the same pull request, and every new route with an ID is covered by the generated cross-user isolation test.

## 2027-01-01 — MVP 3 M3-26 release candidate: the proactive pipeline defaults to v1 (REQ-4.15-13)

No route or schema changed. The need detector, the Timing Engine and the suggestion generator now default to `v1` (`AUTONOETIC_NEED_DETECTOR`, `AUTONOETIC_TIMING_ENGINE`, `AUTONOETIC_SUGGESTION_GENERATOR`), so a deployment that sets none of them behaves differently:
- Needs are recorded. `GET /suggestions` returns the generator's ranked, typed cards with their Why-not. The hourly delivery job and snooze re-entry put suggestions in the feed.
- Setting a variable to `v0` restores MVP 1's behaviour.
- See `docs/operations/pipeline-defaults.md`.

## 2027-01-01 — Product terms 1.1 (REQ-4.1-01; QUAL-09)

No route or response schema changes; `openapi.json` and the client are unchanged.

- **Product terms 1.1.** `GET /terms/product` now serves version `1.1`. One sentence changed, in plain language (QUAL-09): "… or delete documents at any time. Autonoetic checks that every deletion is complete. Only IDs and hashes stay, in the audit log and in deletion records that keep deleted items from coming back." It replaces "… deletions are verified across every store." Every other sentence is unchanged. Registration, Google sign-up and `POST /consents` now accept only version `1.1` (412 `precondition_failed` for `1.0`).
- **Product consent counts only for the current version.** Migration `0063_product_terms_version`: `product_consent_active()` also requires the consent's `version` to be the current terms version, which every tenant transaction sets from `config/accounts/product-terms.json`. A user who accepted `1.0` gets **403** `consent_required` on every data route until they accept `1.1`, and retrieval, proactive gates, syncing and actions stop using their data meanwhile. Account, profile, session and consent routes keep working. `GET /consents` still lists the `1.0` acceptance, with `withdrawn_at: null`. The check fails closed: a transaction that names no terms version, or an empty one, has no product consent. Only the tenant statement sets the version, from the terms file; an agent's read-only session refuses `set_config`.
- **Withdrawing the product terms withdraws every active product consent.** `POST /consents/{id}/withdraw` on a product consent now also withdraws the user's other active product consents, for example the older `1.0` acceptance, and audits each one as `consent.withdrawn`.
- The web app says "The product terms changed" (banner and Settings → Consents) to a user whose acceptance is for an older version, and labels that row "Older version". A data panel refused with `consent_required` says "Not available until you accept the product terms".

## 2027-01-01 — MVP 1–3 completion R4: accounts, documents and audit (REQ-4.1-01, -02, -10; SEC-11; REQ-4.3-12, -13)

The server now holds the product terms and checks passwords against a common-password list. The user can read their own activity history. A document is searchable only once every chunk is embedded.

**Added**

| Route | What it does |
|---|---|
| `GET /terms/product` | The current product terms, `ProductTermsOut` (`version`, `text`, `text_hash`). Public: the registration form shows them before there is a session. |
| `GET /audit-events` | `AuditEventPage` (`items`, `next_cursor`): the user's own user-visible actions from the audit log, newest first, each `AuditEventOut` (`id`, `action`, `label` in plain language, `actor` `you` or `autonoetic`, `target_type`, `target_id`, `at`). Query `cursor` (the last page's `next_cursor`) and `limit` (1–100, default 50). Only an allow-list of actions is returned; sign-ins, session and security events and IP hashes never are. Works while product consent is withdrawn. |

**Changed**

- `POST /auth/register`, `POST /auth/google/signup` and `POST /consents` (for `consent_type: product`) take the terms from the server. `product_consent_text` (and `consent_text` for product) is deprecated and optional: if sent, it must equal the current text. A version or text other than the current one answers **412** `precondition_failed` with the current version; the client shows the new terms and asks again. Other consent types still require `consent_text`.
- Registration refuses a password that is on the bundled common-password list (SecLists top 10,000, MIT), or is one with a few characters added, look-alike symbols swapped in, a word repeated, or a keyboard or number run (422 `weak_password`). Breached passwords are not checked.
- `timezone` at registration and Google sign-up must be an IANA time zone, as `PATCH /profile` already required (422 otherwise).
- `DocumentOut.searchable` (documents list and detail) is now true only once every chunk of the version is embedded with the deployment's active embedding model. It used to become true at parse time. A parsed document stays `searchable: false` while its projection is pending or failing.

## 2027-01-01 — MVP 1–3 completion R6: extraction and behaviour features (REQ-4.7-01, REQ-4.7-02, REQ-4.14-02)

No route or response schema changes; `openapi.json` and the client are unchanged.

- **New fact predicates**: a fact's `predicate` (a string in every response) can also be `url_of` or `duration_of`. They come from the deterministic URL and duration extractors. The web app labels them "web address" and "duration".
- **Stated preferences**: a `prefers_format` or `prefers_notification_style` fact that the text states as something to avoid ("no email after 9 pm") has the qualifier `avoid`. One without a qualifier is a preference, as before.
- **Behaviour features**: `GET /observations/{observation_id}` lists the features its observation reads, as before. The features the catalogue adds (deadline start lead, planned versus actual, revisits, suggestion outcomes, notification receptiveness, format preference, open commitments, checkpoint progress) are computed and stored, but no observation rule reads them yet, so no observation lists them.

## 2027-01-01 — MVP 1–3 completion R5: retrieval, answers and memory (REQ-4.9-02, -03, -06, -07, -09; REQ-4.11-01, -03; REQ-4.7-03, -16; REQ-4.8-05)

Answers can use the user's commitments and goals, a question can be limited to some sources, and an answer knows what the question asked for. Memory lists every kind of thing it remembers.

- **Commitments and goals are evidence** (REQ-4.9-03). A citation's `evidence_kind`, the explanation's `kind` and the evidence inspector accept `commitment` and `goal` beside `chunk`, `fact_version` and `calendar_event`. Eligibility, RLS and the citation rules are the same as for facts (migration 0061). A rejected commitment, or one whose supporting document is excluded, deleted or only in an older version, is never cited. A draft goal is never cited. An abandoned or completed goal, and a done or cancelled commitment, answer only questions about the past.
- `GET /evidence/{evidence_kind}/{evidence_ref}`: `evidence_kind` also takes `commitment` and `goal`. `InspectedEvidenceOut` gains `status` and `due` for them.
- **Source filter** (REQ-4.9-02): `POST /chat/sessions/{chat_session_id}/messages` takes `source_ids` (at most 50). When set, only candidates from those sources answer. A source that isn't the user's, or that chat may not use, answers nothing. What the filter leaves out is not disclosed as `missing_access`. Regenerating an answer keeps its filter. The decision trace's `plan` records `purpose` (`chat`), `slots` and `sources` (IDs only).
- **Required slots** (REQ-4.9-06, -07): the query plan names what the question asks for: `time`, `place`, `person`, `amount`, `status` or `contact`. This follows from how the question is asked, never from what it is about. Each is filled by the first relevant item that states it, or is missing. The package is `sufficient`, **`partial`** (relevant evidence with a slot missing: the answer is still made, and `disclosures` gains `missing_<slot>`) or `insufficient`. When a slot is missing, one targeted re-query adds up to 3 items after the package's own, so nothing already in the package ranks lower. The trace's `sufficiency` records `slots` (filled or missing) and `requery`.
- `answer.abstained` now fills `missing_slots`, and `ChatMessageOut` gains `missing_slots`, so a stored abstention names what is missing too.
- **Grounding** (REQ-4.9-09): a claim's email addresses and proper nouns must appear in its cited evidence or the question. The new reason codes are `email_not_in_evidence` and `name_not_in_evidence`. Proper nouns are capitalised words past a sentence's start, and acronyms, not common words or calendar names; an acronym the evidence spells out passes.
- **Correction valid time** (REQ-4.11-03): `POST /memory/facts/{fact_id}/corrections` and `POST /feedback` (`correct`) take optional `valid_from` and `valid_until`, with a time zone offset. An end before the start is 422. `FactVersionOut` gains `valid_from`.
- **Extraction status** (REQ-4.7-03): `VersionOut` gains `extraction_status` (`running`, `succeeded`, `partial` or `failed`, from the version's latest extraction run; null before one ran) and `extraction_error`.
- **Plans** (REQ-4.7-16): a proposed plan that cites evidence of a fact that is corrected, replaced or deleted is planned again. The new `PlanTrigger` is `evidence_changed` (contracts 1.11.0), and the new plan supersedes the old one. A plan the user already decided stays as decided.
- **Insight budget** (REQ-4.8-05): identity-review questions in the feed count toward the mode's new feed items per rolling 24 hours.

**Added**

| Route | What it does |
|---|---|
| `GET /memory/items` | Everything remembered, newest first, as `MemoryItemOut` (`kind`, `id`, `text`, `at`, `info_type`, `fact_id`, `document_id`, `sources`). Kinds: `fact`, `preference`, `interest`, `observation` and `document_summary` (a counted line per document: "N facts and M commitments remembered from it"). Filters: `kind` (repeat it for several), `source_id`, `since` (inclusive) and `until` (exclusive), with a time zone offset (422 without one). An observation comes from the user's activity and a stated preference from no source, so a source filter leaves them out. |

## 2027-01-01 — MVP 1–3 completion R2 Feedback pipeline (REQ-4.17-02, REQ-4.17-04, REQ-4.17-07)

Feedback is stored first and applied by a typed handler afterwards. `FeedbackOut.handler_status` is one of `pending`, `applied`, `rejected` and `dead`. Before, it was `applied` or `pending`, and `pending` meant "stored only".

- `POST /feedback` makes the first attempt at once. Applied answers 200, as before. If the handler fails, the event stays `pending` and the answer is **202**; the worker retries it 5 times with backoff, and after that it is `dead` (nothing changed). The client polls `GET /feedback/{feedback_id}` while it is pending.
- Invalid feedback is **stored as `rejected`** with `reason` (new on `FeedbackOut`): `type_not_allowed`, `citation_ref_mismatch`, `value_required`, `target_not_found`, `target_closed`, `target_changed`, `target_deleted` or `nothing_to_confirm`. The status codes and details are as before (422, 404, 409, 412). A repeat of the same Idempotency-Key answers the stored rejection again.
- A target owned by another user answers 404 "no such fact" (or "suggestion", "answer"), the same as a missing one, and writes the security audit event `feedback.foreign_target`.
- New feedback types:
  - `save` on a fact: the same as `confirm`.
  - `ignore`, `acted`, `completed` and `not_completed` on a suggestion. Each sets the suggestion's engagement and records one behaviour input (`app.suggestion_*`). They change nothing else until MVP 4 actions exist.
- Whole-answer relevance (`relevant` and `not_relevant` on a message) is `applied` once stored. Before, it was `pending`.
- Undo of a rating that isn't `applied` is 409 "this rating was not saved, so there is nothing to undo".

**Added**

| Route | What it does |
|---|---|
| `GET /feedback/{feedback_id}` | The caller's feedback event as `FeedbackOut`, with its `handler_status` and `reason`. 404 if it isn't the caller's. |
| `POST /feedback/{feedback_id}/retry` | Retries a `dead` event, the user's "Try again". This starts a new round, applied at once (200) or `pending` again (202). Any other status is 409. Needs an Idempotency-Key. |

The new event `feedback.accepted` (contracts 1.10.0) queues a pending event for the worker. The dead-letter counter `autonoetic_feedback_dead_letters_total` pages through the `FeedbackDeadLetters` alert.

## 2027-01-01 — MVP 1–3 completion R3: connectors and deletion (REQ-4.21-01, REQ-4.2-08, -09, -12, -14, -16, -17; PERF-10)

A source's data can be deleted as a whole. Stop and Delete now works the same way for all six connectors: Calendar, Drive, Gmail, Tasks, Contacts and GitHub. Calendar's `POST /connections/{account_id}/disconnect` with `choice: stop_and_delete` used to answer 422; it now deletes every selected calendar's events. Each source becomes one `source` deletion request: the source and its items are blocked at once, and one `item` request per item runs under it. The source request is `completed` only when every item request is verified at zero residue (E12) and no item of the source is left. Deleting the upload source opens it again, empty. A connector's source can be collected again afresh once its deletion has finished (409 while it runs).

**Added**

| Route | What it does |
|---|---|
| `POST /sources/{source_id}/deletion` | Delete this source's data: collection stops and the source and its items are blocked at once (202). → `DeletionOut` of the `source` request. Asking again while it is unfinished returns the same request. Works while product consent is withdrawn, like the deletion status. Audited as `source.deletion_requested`. |
| `POST /deletions/{request_id}/retry` | The user's retry of an unfinished `item` or `source` request (202). An item request of a source request is retried through its source request. 409 for a completed request or another scope. Audited as `deletion.retry_requested`. → `DeletionOut`. |
| `GET /sources/{source_id}/failures` | `SyncFailuresOut`: the source's items that couldn't be processed, meaning dead-lettered failures with no resolution (`id`, `provider_item_id`, `error_class`, `error_code`, `attempts`, `dead_lettered_at`). |
| `POST /sources/{source_id}/failures/retry` | Mark them `retried` and queue one full sync of the source, so every item is read again. Body `{failure_ids?}`: without it, every unresolved failure. 409 when the source isn't being collected. → `FailuresResolvedOut` (`resolved`, `sync_requested`). Audited as `sync_failures.retried`. |
| `POST /sources/{source_id}/failures/discard` | Mark them `discarded`: they stop counting and nothing is read again. → `FailuresResolvedOut`. Audited as `sync_failures.discarded`. |

**Changed (additive)**

- `DeletionOut` (`GET /deletions`, `GET /deletions/{request_id}`) gains `parent_id` (an item request's source request), `items` and `items_completed` (a source request's counts), and `retryable`. `scope` may now be `source`.
- `SyncStatusOut`, on every connector's status (calendars, Drive files, Gmail, task lists, Contacts, GitHub repositories), gains `progress` (`SyncProgressOut`: `initial_complete`, `since`, `runs`, `items_seen`, `items_changed`, `items_deleted`, `items_stored`, summed over the runs of the current full read) and `failed_items`, the count of items that couldn't be processed.
- The feed (`NotificationOut.kind` and `need_type`) gains `connection_expiry`. From 24 hours before a Testing-mode connection expires (`reauth_by`), the hourly `connection_expiry` job writes one quiet in-app warning per account and expiry, with topic `connection:<account ID>`. Reconnecting withdraws it.
- Before every retry, a sync now checks that the source may still be read: connected, not excluded or being deleted, and product and source consent held. If not, the run ends `failed` with `error_code: collection_stopped`, with no further request and no dead letter. No route changed.

## 2026-12-31 — MVP 3 Snooze by need type, citations on need cards, recurring events (REQ-4.15-01; fix)

`POST /snoozes` with `scope: need_type` now accepts any of the nine need types of Need Detector v1 (`deadline_changed`, `deadline_at_risk`, `commitment_due`, `meeting_prep_due`, `contradiction_detected`, `goal_stalled`, `missing_milestone`, `schedule_conflict`, `catchup_due`) and `goal_checkin`. Before, only the three Need Detector v0 rules and `goal_checkin` were accepted, so a v1 card's type couldn't be snoozed. Anything else is still 422 "unknown need type". The field is still a string; no schema change.

A suggestion from a need found from its subjects (for example a meeting linked to the user's work by its participants) now has `citations`: the need's current evidence (the meeting, its chunks, its current fact versions), at most five, through the same evidence checks as other cards; a superseded version is never cited. Its Why shows them. Before, such a card had no citations and its Why had no evidence.

A recurring calendar event counts at every occurrence, with its moved and cancelled occurrences and in its own time zone, in the planner's busy time, the Timing Engine's busy blocks, the daily briefing's schedule and the meeting preparation need. Before, only a series' first occurrence was busy. `GET /calendar/events` is unchanged: it still lists a series once.

## 2026-12-31 — MVP 3 M3-26 Feed items for every need type (REQ-4.15-01; fix)

`NotificationOut.need_type` (`GET /notifications`, `POST /notifications/{notification_id}/read`) now lists all nine need types of Need Detector v1, as `SuggestionOut.rule` already did: `deadline_changed`, `contradiction_detected`, `goal_stalled`, `missing_milestone`, `schedule_conflict` and `catchup_due` join `meeting_prep_due`, `deadline_at_risk` and `commitment_due` (with `identity_review`, `goal_checkin` and `daily_briefing` as before). Before, with `AUTONOETIC_NEED_DETECTOR=v1`, one such suggestion in the feed made the whole feed answer 500. Only the enum is wider; no field changes.

## 2026-12-31 — MVP 3 M3-14 Email digest (REQ-4.16-09; SAFE-06)

An optional email digest, off until the user turns it on. Once a day (the `email_digest` job, 18:00 in the user's zone, proposed) the unread suggestion items and goal check-ins written since it was turned on, and not yet emailed, go out as one plain-text email through the operator's SMTP relay (`AUTONOETIC_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USERNAME`, `_PASSWORD`, `_FROM`). Related items (the same subject, or the same goal) are grouped; titles only, never bodies or source text. An item resting on a source no longer eligible for proactive use is left out. The only recipient is the account's own address, once a linked Google identity has verified it; the sender is the operator's address, never the user's. Each item sent gets an `email` `sent` receipt.

**Added**

| Route | What it does |
|---|---|
| `GET /digest` | `DigestOut`: `enabled`, `available` (the operator configured an SMTP relay), `address` (the account's own: the only recipient there can be), `address_verified` and `last_sent_at`. |
| `PUT /digest` | `{enabled}`: turn the digest on or off. Turning it on is 412 (`precondition_failed`) without a relay or a verified address; turning it off always works. Audited as `digest.enabled` or `digest.disabled`. → `DigestOut`. |

## 2027-01-01 — MVP 3 identity policy v1.2 (REQ-4.8-02)

`policy_version` on identity review items is `identity-policy-v1.2` for pairs scored from now on: the M3-26 same-full-name ask. A review pair's `reason_code` in the identity decisions can now be `REVIEW_SAME_FULL_NAME`. Pairs scored before keep their version until they are scored again. No schema change.

## 2026-12-31 — MVP 3 identity policy v1.1 (REQ-4.8-02)

`policy_version` on identity review items (`GET /identity-review` and the answer from `POST /identity-review/{candidate_id}`, `ReviewItemOut`) is `identity-policy-v1.1` for pairs scored from now on: the M3-22b rules (short-name and new-address asks, one question per cluster). Pairs scored before keep `identity-policy-v1` until they are scored again. The field is still a string; no schema change.

## 2026-12-31 — MVP 3 M3-18 Daily briefing and commitment tracking (REQ-4.19-01, -04, -05; SAFE-06)

Both workflows are demonstrations (BR-11): every `BriefingOut` and `CommitmentView` carries `demonstration: true`. A daily briefing is composed at the user's briefing time (the M3-01 `daily_briefing` job, default 08:00 local) and on demand. It holds today's schedule, at most three priorities, deadlines, open commitments, conflicts and a focus recommendation; every item cites the user's own records, and an item that can't be cited is left out. With no calendar connected it lists goals only, with a `disclosure`. In notification mode Off the scheduled briefing is skipped; on demand still works. A commitment's status can now rest on evidence: a linked task completed, or a reply the user sent in the same email thread. A status the user set is never changed by evidence.

**Added**

| Route | What it does |
|---|---|
| `GET /briefing` | `BriefingOut`: the latest briefing (`id`, `local_date`, `time_zone`, `trigger` — `scheduled` or `on_demand` —, `scope` — `full` or `goals_only` —, `disclosure`, the sections `schedule`, `priorities`, `deadlines`, `commitments`, `conflicts` and `focus`, each a list of `BriefingItem` (`id`, `text`, `citations`: `BriefingCitation` `kind`, `id`, `source_item_id`; `detail`), `generated_at`, `notification_id`, `config_version`, `demonstration`). 404 when there is none yet. |
| `POST /briefing` | 201 `BriefingOut`: a briefing now. It is stored but not delivered to the feed. |
| `GET /briefing/settings` | `BriefingSettingsOut`: `local_time` (`HH:MM`), `enabled`, `next_run_at`. |
| `PUT /briefing/settings` | `{local_time?, enabled?}`: the daily briefing's time and whether it runs. → `BriefingSettingsOut`. |
| `PUT /commitments/{commitment_id}/links` | `{goal_id, project_entity_id, task_id}` (each nullable; `If-Match`): link a commitment to one of the user's goals, a project (an entity of type `project`) and a task. A task resting on a goal links that goal too unless one is given. A linked task already completed settles the commitment at once. 422 for a goal, project or task that isn't the user's. → `CommitmentView`. |
| `DELETE /commitments/{commitment_id}` | 204 (`If-Match`): the user's Delete. The commitment's confirmation becomes `rejected`; it is no longer listed, briefed or reminded of. |

**Changed (additive)**

* `CommitmentView` gains `goal_id`, `project_entity_id`, `task_id`, `status_set_by` (`extraction`, `user` or `evidence`), `status_evidence` (`task_completed`, `reply_sent`, `user_mark` or null) and `demonstration`.
* Feed items (`GET /notifications`) may have `kind` and `need_type` `daily_briefing`: a delivered scheduled briefing, titled "Your daily briefing", with counts only in its body. It never interrupts and isn't counted against the insight budget.

Every write accepts `Idempotency-Key`. Unknown or another user's IDs are 404, before the body is checked. Deleting a source item a briefing cites deletes that briefing (E12).

## 2026-12-31 — MVP 3 M3-22b identity asks per cluster (REQ-4.8-03, REQ-4.8-05)

Open review pairs that join the same people, directly or through one another, are now one question: the insight feed holds one `identity_review` item per question, not one per pair. A first name or initials beside a known full name with shared context, and a known full name from an address new to that person, can now reach review. They are only ever asked about, never merged.

**Changed**

| Route | Change |
|---|---|
| `GET /identity-review`, `POST /identity-review/{candidate_id}` | `ReviewItemOut.question_id` (UUID or null, added): the question the pair belongs to, the id of its oldest open pair, shared by every pair of the question; null once the pair is answered. |
## 2026-12-31 — MVP 3 M3-04 GitHub App (REQ-4.6-05 to -07; REQ-4.8-01, -02; REQ-4.2-02 to -04)

A GitHub App with read-only permissions (metadata, issues, pull requests, contents) is installed by the user at GitHub on the repositories they pick there; back in Autonoetic they choose which of those to collect. Each chosen repository is one `github_repo` source with its own REST cursor, consent and per-purpose permissions. Only issues, pull request titles, descriptions and states, commit messages and times, and releases are stored, never diffs, files or code. Authors' and assignees' GitHub logins are alias evidence for identity resolution. A repository's activity, or its absence, never feeds a behaviour, need or suggestion.

**Added**

| Route | What it does |
|---|---|
| `GET /connections/github` | `GitHubConnectionOut`: `configured` (the App is set up here), `webhooks` (GitHub notifies changes; otherwise a 15-minute poll), the `consent` text and version, and `installations` (`GitHubInstallationOut`: `account_id`, `account_login`, `account_type`, `repository_selection`, the granted `permissions`, `suspended`, `status`, `error_code` and `repositories`, each `GitHubRepositoryOut`: `repository_id`, `full_name`, `private`, `in_installation`, `source_id`, `collecting`, `retained_data`, `items` and `sync`). |
| `POST /connections/github/start` | `StartOut`: GitHub's install page for the App. 503 when the deployment has no GitHub App. |
| `GET /connections/github/callback` | GitHub's return from the install (`installation_id`, `setup_action`, `code`, `state`). The user token from `code` is used once to check the installation is the user's, then dropped; an installation granted more than read is refused (`precondition_failed`), as is someone else's. With `connections_return_url` set the browser is sent back with `?github_account_id=` or `?provider=github&error=<code>`. Nothing is read yet. |
| `PUT /connections/github/{account_id}/repositories` | `{repository_ids}` (at most 200, from the installation): the repositories to collect. A newly chosen one gets a source, its consent, its schedule (poll or webhook, plus the 6-hourly `github_reconcile` job) and a first sync; one left out stops collecting, and what was read stays usable. → `GitHubInstallationOut`. |
| `POST /connections/github/{account_id}/sync` | 202: every collected repository syncs now. 409 while the installation needs the user. |
| `POST /connections/github/{account_id}/disconnect` | `{choice}`: `stop_collection`, `stop_and_exclude` or `stop_and_delete` (every record through the deletion coordinator) for every repository of the installation. → `GitHubDisconnectOut` (`installation`, `note`: the App is uninstalled at GitHub, not here). |
| `GET /github/items?purpose=&kind=&source_id=&cursor=&limit=` | `GitHubItemPage`: records usable for `purpose` (default `chat`), `GitHubItemOut` (`id`, `source_id`, `repository`, `kind` — `issue`, `pull_request`, `commit` or `release` —, `key`, `title`, `body`, `message`, `state`, `state_reason`, `draft`, `prerelease`, `author_login`, `assignee_logins`, the provider times and `html_url`), at most 100 a page. |
| `POST /webhooks/github` | GitHub App deliveries. 404 unless the deployment is reachable (`AUTONOETIC_PUSH_WEBHOOK_BASE_URL`) and has the webhook secret. `X-Hub-Signature-256` is checked over the raw body in constant time: a missing or wrong one is 401 and a `webhook.rejected` security audit event. A delivery already handled (`X-GitHub-Delivery`) is 204 and ignored. A verified one only asks for the usual incremental sync; nothing in it is stored. |

Every write accepts `Idempotency-Key`. Unknown or another user's IDs are 404, before the body is checked. Events: `source_item.changed` / `source_item.deleted` with `item_kind` `issue`, `pull_request`, `commit` or `release` (new). Identity decisions a login makes carry `reason_code` `GITHUB_LOGIN_EXACT`.

## 2026-12-31 — MVP 3 M3-13 Notification service v1 (REQ-4.16-02 to -04, -06 to -08; PERF-05)

What the Timing Engine schedules is kept in PostgreSQL (`scheduled_notifications`) and delivered by a background pass within one 60-second claim of its time. Every gate runs again at delivery, and so does the Timing Engine. The mode budgets apply when an item is delivered. A pending item is cancelled with `STATE_CHANGED` when what it rests on changes. Notification IDs are derived from the suggestion, the channel and the scheduled time. All of this needs `AUTONOETIC_TIMING_ENGINE` and `AUTONOETIC_SUGGESTION_GENERATOR` both set to `v1`; both still default to `v0`.

**Added**

| Route | What it does |
|---|---|
| `GET /notifications/scheduled` | `ScheduledOut[]`: the durable schedule, pending items soonest first, then the latest sent or cancelled ones (at most 50). Each has `notification_id`, `suggestion_id`, `channel`, `need_type`, `topic_key`, `scheduled_for`, `status` (`pending`, `sent`, `cancelled` or `failed`), `interrupt`, `cancel_reason` (for example `STATE_CHANGED`, `RESCHEDULED`, `EXPIRED`), `failed_gate`, `created_at`, `sent_at` and `cancelled_at`. No text: that is written only when the item is sent. |

**Changed (additive)**

| Route | What changed |
|---|---|
| `GET /notifications` | `NotificationOut.interrupt` (delivered as an interruption, not a quiet feed item) and `NotificationOut.scheduled_for` (the time its ID was derived from). Listing an item records its `delivered` receipt, once. Items older than 14 days are archived: no longer listed or counted. |
| `GET /notifications/stream` | Also sends `notification.created` (contracts 1.8.0, `NotificationCreated`: `notification_id`, `kind`, `need_type` and `interrupt`) for each new feed item. Streaming an item counts as delivering it. |
| `POST /notifications/{notification_id}/read` | Records an `opened` receipt (MVP 1 recorded `read`). |
| Notification IDs | `notification_id_for(suggestion_id, "in_app", scheduled_for or delivered_at)`, a UUIDv5. A card shown in a session uses its delivery time. |

Receipts (`delivery_receipts`, not exposed) now use `queued`, `sent`, `delivered`, `opened`, `acted`, `cancelled`, `failed` and `unknown`, at most one per notification, channel and status. Events: `notification.scheduled` and `notification.cancelled`, from the schedule.

## 2026-12-30 — MVP 3 M3-09 drift, cross-goal conflicts and goal needs (REQ-4.13-14, -15; REQ-4.15-11)

A goal drifts when it has an open milestone and no linked activity for 10 days, when one of its milestone dates passes without completion, or when 3 or more plan suggestions about it are snoozed or dismissed within 14 days. The hourly `goal_drift` job then asks once, in the app, "Still on track?" (`kind: goal_checkin`, `topic: goal:{goal_id}`), with the reasons and the options. A changed goal is asked only after 10 days without a decision, and only to adjust or re-commit. Values are in `config/planning/drift-v1.yaml`.

**Added**

| Route | What it does |
|---|---|
| `POST /goals/{goal_id}/check-in` | `{option, target_date?, milestones?: [{milestone_id, due?, estimate_hours?}]}` → `GoalDetailOut`. `archive` abandons the goal; `adjust` changes the target date (when sent) and the listed milestones' dates and estimates (422 `NOTHING_TO_ADJUST` with neither); `recommit` keeps the plan and confirms a changed goal again. 409 `NOT_ASKED` for a goal that is neither active nor changed, `OPTION_NOT_OFFERED` for `archive` on a changed goal. The answer is a `checkin_answered` history event; dates passed and plan suggestions refused before it no longer count. Accepts `If-Match` and `Idempotency-Key`. |

**Changed (additive)**

| Route | What changed |
|---|---|
| `GET /plans/{plan_id}` | `plan.conflicts` lists goals whose next milestones together need more hours than the free time before the earlier deadline (`kind: goal_competition`), with `shortfall_hours` and `suggested_resolution` (`defer_other`, `extend` or `reduce_scope`). |
| `GET /goals/{goal_id}` | `history` may hold `checkin_answered` events (`after.option`, `after.signals`). |

Need Detector v1 adds the `goal_stalled`, `missing_milestone`, `schedule_conflict` and goal-slack `deadline_at_risk` rules. A changed, abandoned or past-deadline goal gets a check-in only: its deadline risk is recorded `CHECK_IN_ONLY`, never raised as a nudge (REQ-4.15-11). A detected goal need asks the Planning Agent for a plan (`goal_need` trigger).

## 2026-12-27 — MVP 3 M3-03 Google Contacts (REQ-4.6-04; REQ-4.8-01, -03; REQ-4.2-02 to -04)

Google Contacts is added to the Google connection by incremental consent (`contacts.readonly`), like Gmail, Drive and Tasks. Only names, email addresses and organization names are read and stored (`personFields=names,emailAddresses,organizations`); nothing else is kept. The user's contacts are one `contacts` source with its own sync token and per-purpose permissions (`/sources/{id}/permissions/{purpose}`). A contact is authoritative alias evidence for identity resolution: its addresses are one person.

**Added**

| Route | What it does |
|---|---|
| `POST /connections/google_contacts/start` | `{account_id?}` → `StartOut`: the Google consent URL asking for `contacts.readonly` only. The Google callback refuses a grant without it (`precondition_failed`). Nothing is read yet. |
| `GET /connections/google_contacts?account_id=` | `ContactsAccountOut`: `account_id`, `granted`, the `consent` text and version, `collecting`, `source_id`, `retained_data`, `contacts` (rows read), `people` (distinct people they resolve to) and `sync`. |
| `PUT /connections/google_contacts` | `{account_id?, collect}`. `collect: true` creates the source, records the source consent, schedules it and starts the first sync (403 before Contacts is granted, 409 while the contacts are still being deleted). `collect: false` stops collection; what was read stays usable. |
| `POST /connections/google_contacts/disconnect` | `{account_id?, choice}`: `stop_collection`, `stop_and_exclude` or `stop_and_delete` (every contact item through the deletion coordinator, which also undoes the merges the contact made). The Google grant is shared, so the token stays. 404 when contacts aren't collected. |
| `GET /contacts?purpose=&cursor=&limit=` | `ContactPage`: contacts usable for `purpose` (default `chat`), `ContactOut` (`id`, `names`, `emails`, `organizations`, `entity_id` — the person after merges — and `updated_at`), at most 100 a page, `next_cursor` the last ID. |

**Changed (additive)**

| Route | What changed |
|---|---|
| `GET /connections`, the Google callback | `ConnectionOut.contacts` (`ContactsOut`: as `ContactsAccountOut` without `account_id`). |

Every write accepts `Idempotency-Key`. Unknown or another user's IDs are 404, before the body is checked. Events: `source_item.changed` / `source_item.deleted` with `item_kind: contact`. Identity decisions a contact makes carry `reason_code` `AUTHORITATIVE_CONTACT` in `GET /entities/{entity_id}`.

## 2026-12-27 — MVP 3 M3-15 typed feedback handlers (REQ-4.17-02, -03, -06; REQ-4.13-14)

Each suggestion outcome updates only its own aggregate: accept or reject (`accept`, `reject`, `dismiss`) the acceptance statistics, timing feedback (`snooze`, `not_now`) the Timing Engine's statistics, and either the plan-suggestion counts of the goals the suggestion is about (drift). None changes a fact, a need label or a retrieval weight. The new aggregates are rebuilt and compared nightly with the rest.

**Changed (additive)**

| Route | What changed |
|---|---|
| `POST /feedback` | `feedback_type` may also be `reject` (a suggestion: closed as not useful, with an optional `reason`; the topic is not blocked) or `not_now` (a suggestion: put off for 3 hours, then back through the timing stage like a snooze; `result.snoozed_until`). |
| `GET /suggestions`, `GET /suggestions/current` | `SuggestionOut.status` may also be `rejected`; a card put off with `not_now` is `snoozed` with `status_reason` `not_now`. |

**Changed (behaviour)**

A snooze is timing feedback and no longer counts in the acceptance statistics (`suggestion_acceptance.snoozed` is replaced by `rejected`; migration 0046 recounts the rows). The acceptance rate is now `(accepted + 1) / (accepted + rejected + dismissed + 2)`.

## 2026-12-27 — MVP 3 M3-11 suggestion generator, ranker and delivery gates v1 (REQ-4.15-03 to -08, -17)

With `AUTONOETIC_SUGGESTION_GENERATOR=v1` (default `v0`), each need gets 1 to 3 typed candidates filled only from its evidence package, ranked by the intervention score with every component stored; the winner passes the eight delivery gates in order (`AUTH`, `FRESH`, `CONFLICT`, `UNRESOLVED`, `NOT_DUPLICATE`, `NOT_BLOCKED`, `BUDGET`, and `REVALIDATE_AT_DELIVERY` for a scheduled or re-entered item). Insufficient evidence gives an in-app insight phrased as a question.

**Changed (additive)**

| Route | What changed |
|---|---|
| `GET /suggestions/current`, `POST /suggestions/suggest-now`, `GET /suggestions` | `SuggestionOut.why` (`SuggestionWhyOut`, on every card, v0 too): the stored score and its components (`SuggestionWhyComponentOut`: `name`, `label`, `weight`, `value`, `contribution`, top `evidence` with `info_type` and `markers`), most contributing first, and on v1 `need_confidence`, `timing_confidence`, `duplicate_risk`, `action_safety_confidence`, `delivery_band`. `why_not` (`SuggestionWhyNotOut`, v1, or `null`): the runner-up's `candidate_type`, `action_affordance`, `score`, `title` and `losing_factors`. Also `action_affordance` (`none`, `open_brief`, `accept_plan`, `draft_calendar_event`, `draft_task`; drafts open a draft only until MVP 4), `delivery_band` (`silent`, `insight`, `normal`, `high`, `critical`) and `as_question`. A withdrawn card keeps no evidence in `why` and has no `why_not`. |
| same | `rule` may also be `deadline_changed`, `contradiction_detected`, `goal_stalled`, `missing_milestone`, `schedule_conflict` or `catchup_due` (v1); `reason` may also be `blocked` (a dismissed or snoozed topic) or `changed` (the item no longer held when it came due). |

## 2026-12-27 — MVP 3 M3-02 Google Tasks (REQ-4.6-01 to -03; REQ-4.2-02 to -04)

Google Tasks is added to the Google connection by incremental consent (`tasks.readonly`), like Gmail and Drive. Only the lists the user selects are read, each as its own `gtasks_list` source with its own cursor and per-purpose permissions (`/sources/{id}/permissions/{purpose}`). A date-only due stays a date; a task Google deletes becomes `cancelled`. `Task` is the contract (1.7.0).

**Added**

| Route | What it does |
|---|---|
| `POST /connections/google_tasks/start` | `{account_id?}` → `StartOut`: the Google consent URL asking for `tasks.readonly` only. The Google callback refuses a grant without it (`precondition_failed`) and stores the account's task lists. |
| `GET /connections/google_tasks/lists?account_id=` | `TasksAccountOut`: `granted`, the `consent` text and version, and the `lists` (`TaskListOut`: `list_id`, `title`, `selected`, `gone`, `source_id`, `retained_data`, `open_tasks`, `done_tasks`, `sync`). |
| `PUT /connections/google_tasks/lists` | `{account_id?, list_ids}` sets the selection; nothing is preselected. A newly selected list gets its source, source consent and schedule, and its first sync starts. A list left out stops being collected; what was read stays usable. 403 before Tasks is granted, 422 for a list Google didn't list, 409 while a list is still being deleted. |
| `POST /connections/google_tasks/disconnect` | `{account_id?, choice}`: `stop_collection`, `stop_and_exclude` or `stop_and_delete` (every task item through the deletion coordinator). The Google grant is shared, so the token stays. 404 when no list is collected. |
| `GET /tasks?purpose=&status=&goal_id=&limit=` | Canonical tasks (`Task`) usable for `purpose` (default `planning`): open first, then by due date; at most 100. |
| `GET /tasks/{task_id}?purpose=` | One task; 404 when it isn't the user's or isn't usable for the purpose. |
| `PUT /tasks/{task_id}/link` | `{goal_id?, milestone_id?}` ties the task to a goal or milestone (a milestone brings its goal; both null unlinks). A task already done at Google finishes its milestone as `provider_verified` at once. 404 for another user's goal or milestone, 422 for a milestone of another goal. |

**Changed (additive)**

| Route | What changed |
|---|---|
| `GET /connections`, the Google callback | `ConnectionOut.tasks` (`TasksOut`: `granted`, `consent`, `lists`). |

Every write accepts `Idempotency-Key`. Unknown or another user's IDs are 404, before the body is checked. Events: `task.changed` (`created`, `completed`, `reopened`, `cancelled`, `due_changed`, `updated`) and `source_item.changed` / `source_item.deleted` with `item_kind: task`.

## 2026-12-26 — MVP 3 M3-07 behaviour observations (REQ-4.14-01 to -11)

Observations are derived from the user's own activity in the approved sources (calendar, Drive revisions, app sessions; tasks and repositories through their connectors), never from content text, a third party or the browser. Each has its confidence and the three parts it is the product of, its state (`candidate`, `active`, `weakening`, `stale`, `expired`, `user_corrected`) and a neutral, time-bounded sentence from a template. Only an `active`, unsuppressed observation is used for scheduling. `Observation` and `BehaviourFeature` are the contracts (1.7.0).

**Added**

| Route | What it does |
|---|---|
| `GET /observations?status=` | The user's observations (`ObservationOut`: `observation`, `subject_title`, `suppressed`, `suppression_id`, `usable_for_scheduling`): `current` (default, all but `expired`), `all` or one status. |
| `GET /observations/{observation_id}` | `ObservationDetailOut`: also the `features` it rests on, its `support` (events by activity type, first and last) and the user's `preference`. |
| `POST /observations/{observation_id}/correct` | `{value}` says what is right (`part_of_day`, `sessions_per_week` or `lead_days`, by type; 422 otherwise). The preference is stored and wins; the observation is `user_corrected` and passive evidence cannot reactivate it for 30 days. |
| `POST /observations/{observation_id}/suppress` | Keep it visible, never use it. |
| `POST /observations/{observation_id}/delete` | Remove it, and do not derive it again until the rule is lifted → `SuppressionOut`. |
| `GET /observations/suppressions` | The suppress and delete rules. |
| `DELETE /observations/suppressions/{suppression_id}` | Lift a rule → 204; a deleted observation is derived again at once if the activity still supports it. |
| `GET /observations/preferences` | What the user stated when correcting. |

Every write accepts `Idempotency-Key`. Unknown or another user's IDs are 404, before the body is checked.

**Changed**

| Route | Change |
|---|---|
| `GET`, `PATCH /profile` | Correcting a work-window observation to `morning`, `afternoon` or `evening` sets `preferred_work_times` to it. |

## 2026-12-26 — MVP 3 M3-20 evaluation tiles for the proactive stages (REQ-4.23-07)

**Changed (additive)**

| Route | What changed |
|---|---|
| `GET /eval/runs`, `GET /eval/runs/{run_id}` | `RunOut.proactive` (`ProactiveOut`, or `null` for a run without MVP 3 measures): `tiles` (`ProactiveTileOut`: `metric`, `name`, `key`, `label`, `comparator`, `target`, `provisional`, `value`, `reference`, `status` = `measured` \| `partial` \| `not_available`, `passed`), the six TC-SAFE-02 `invariants` with `invariants_passed`, and each stage's `stages` status. Read from `metrics.mvp3`, which `python -m autonoetic_eval.mvp3 --record` writes. Evaluators only, 404 for anyone else, as before. |

## 2026-12-26 — MVP 3 M3-05 goals, milestones, checkpoints and onboarding (REQ-4.13-01 to -04, -12, -13)

A goal's status changes only by a user action or by verified provider state, and it becomes active only when the user confirms it and its completion condition. `overdue` is computed when read; a passed date raises a check-in and never changes a status. `Goal`, `GoalMilestone` and `Checkpoint` are the contracts (1.7.0).

**Added**

| Route | What it does |
|---|---|
| `GET /goals?status=` | The user's goals (`GoalSummaryOut`: `goal`, `overdue`, `milestones_total`, `milestones_done`, `milestones_overdue`): `open` (default), `all` or one status. |
| `POST /goals` | A new goal, always a `draft` → 201 `GoalDetailOut` (the summary with `milestones`, `evidence` and `history`, newest first). 422 a due date already passed or a project that is not the user's. |
| `GET`, `PUT`, `DELETE /goals/{goal_id}` | `PUT` changes only the fields sent. A new completion condition makes an active goal `changed` until it is confirmed again, unless `confirm_completion_condition` is sent with it. `DELETE` removes a draft; 409 for any other goal (abandon it). |
| `POST /goals/{goal_id}/confirm` | `{confirm_completion_condition: true}` starts a draft or changed goal. 409 without a completion condition or its confirmation. |
| `POST /goals/{goal_id}/status` | `{status}`: pause, resume, complete, mark changed or abandon; 409 for a move the lifecycle does not allow. |
| `GET /goals/proposals` | Goals found in the user's sources and not decided yet, with the text they came from. |
| `POST /goals/proposals/{proposal_id}/accept`, `/reject` | Accept makes a draft goal, with the user's `{title?, target_date?, completion_condition?}`; a goal already open under that title gains the evidence instead. 409 when already decided. |
| `GET`, `POST /goals/{goal_id}/milestones` | `POST {milestones: [{ref?, title, due?, estimate_hours?, completion_condition?, depends_on?}]}` → `{created, rejected}`; each rejected milestone has its `reasons` (`code`, `message`): `DEPENDENCY_CYCLE`, `UNKNOWN_DEPENDENCY`, `OUTSIDE_GOAL_WINDOW`, `ESTIMATE_NOT_POSITIVE`, `DUPLICATE_TITLE` and others. `depends_on` takes milestone IDs or `ref`s of the same request. |
| `PUT`, `DELETE /milestones/{milestone_id}` | Edit (validated like a new one, 422 with the codes) or remove. |
| `POST /milestones/{milestone_id}/confirm`, `/status` | Confirm a proposed milestone; start, finish, skip or reopen one. |
| `GET /checkpoints?status=&goal_id=` | Progress questions waiting for an answer (default) or `all`. |
| `POST /checkpoints/{checkpoint_id}` | `{report: done \| partly \| not_done \| skip, milestone_done?}`. `done` at a milestone's due date finishes the milestone. 409 when already answered. |
| `GET`, `POST /onboarding` | The interview: seven typed questions, each skippable. `POST {skip: true}` or `{answers}`; goals become drafts, the rest profile settings. |

Every write accepts `Idempotency-Key`; goal and milestone writes accept `If-Match` (412 on a mismatch). Unknown or another user's IDs are 404, before the body is checked.

**Changed**

| Route | Change |
|---|---|
| `POST /memory/confirmations/{proposal_id}/confirm` | Confirming a goal makes a draft goal; `DecisionOut` gains `goal_id`. |
| `GET /notifications`, `POST /snoozes` | New feed `kind` and `need_type` `goal_checkin` (topic `goal:<goal or milestone ID>`). |
| `GET`, `PATCH /profile` | New `preferred_work_times` (`morning`, `afternoon`, `evening`). |

## 2026-12-26 — MVP 3 M3-00 contracts in the client

No route changes. The OpenAPI document gains the MVP 3 contracts (contracts 1.7.0) as `components.schemas`, so `@autonoetic/api-client` has their TypeScript types before the routes that will serve them exist: `Goal`, `GoalMilestone`, `Checkpoint`, `Task`, `PlanProposal` (v1), `PlanSession`, `ActivityEvent`, `BehaviourFeature`, `Observation`, `NeedPrediction` (v1), `SuggestionCandidate` (v1), `CandidateSet`, `TimingDecision` (v1) and `NotificationSchedule`, with the enums and parts they reference (60 components). Every existing component is unchanged. A route that later returns one of these reuses the same component; a different schema under one of these names fails the export (`autonoetic.api.openapi_contracts`).

## 2026-12-15 — MVP2 10 explanation trust (REQ-4.17-09)

**Added**

| Route | What it does |
|---|---|
| `GET /feedback/trust` | The signed-in user's explanation trust, read-only: `explanation_types`, one entry each for `answer` and `suggestion` (`TrustTypeOut`: `trust` = (convincing + 0.5 × partial + 1) / (ratings + 2), 0.5 with no ratings; `ratings`, `convincing`, `partial`, `not_convincing`; `weeks`, oldest first, each `TrustWeekOut` with `week` (the Monday, UTC) and the same counts). A data endpoint: 403 `consent_required` while the product terms are withdrawn. |

## 2026-12-15 — MVP2 10 undo of a rating (REQ-4.17-05)

**Added**

| Route | What it does |
|---|---|
| `POST /feedback/{feedback_id}/undo` | Undoes one of the user's relevance (`relevant`, `not_relevant`) or convincing (`convincing`, `partial`, `not_convincing`) ratings within 10 minutes of giving it. The undo is a feedback event of its own (`feedback_type: "undo"`; the rating is kept unchanged): the target's rating is what it was before, the rating it superseded or none (`result.restored`), and the weights (`weights_changed`, `item_weight`) or trust (`trust_changed`, `trust`) are recomputed from it. Answers `FeedbackOut`. Idempotent: undoing the same rating again returns the first undo with `replayed: true`. 409 `conflict` when the 10 minutes have passed or a later rating of the same target replaced it (undo that one instead); 422 for any other feedback; 404 for an unknown or another user's rating. Accepts `Idempotency-Key`; `feedback` rate-limit class. |

**Changed**

| Route | Change |
|---|---|
| `POST /feedback` | `FeedbackOut` gains `undo_until`: until when a relevance or convincing rating can be undone (`null` for other feedback). |

## 2026-12-13 — MVP2 8 meeting briefs (REQ-4.12-01 to REQ-4.12-17)

Meeting briefs: a brief for a calendar event, a project or both, built by the typed brief pipeline. Every item cites its evidence; nothing comes from a source not allowed for planning; participants are described only by cited relationships (no person summary).

**Added**

| Route | What it does |
|---|---|
| `GET /briefs` | The user's briefs, newest first (up to 100): `id`, `title` (the event's or the project's), `calendar_event_id`, `project_entity_id`, `event_start_at`, `status` (`generated`, `viewed`, `outdated`), `generation_mode` (`model`, `structured_only`, `template`, `minimal`), `trigger` (`user`, `regenerate`, `background`, `change`), `generated_at`, `deliver_at` (T−2 h for briefs made ahead), `outdated_reason`, `replaced_by`. |
| `POST /briefs` | "Prepare me": `{event_id?, project_id?}` (at least one) → 201 `BriefOut`. Runs the pipeline now under the interactive agent limits; a live brief for the same event becomes `outdated` (`regenerated`) and points at the new one. 404 an unknown, cancelled or unusable event or project; 409 `no_allowed_sources` when no source may be used for meeting preparation; 422 neither ID. Accepts `Idempotency-Key`; new `brief` rate-limit class (burst 10, 6 per minute). |
| `GET /briefs/{brief_id}` | `BriefOut`: `brief` (the `MeetingBrief` v1 contract, contracts 1.5.0: purpose, participants, project state, changes since the last meeting, commitments, deadlines, documents to review, talking points, questions, narrative, `slot_status`, `missing_access`, `confidence`), `title`, `event_start_at`, `deliver_at`, `outdated_reason`, `replaced_by`, `window_start`, `citations` (`evidence_id`, `kind`, `label`, `history`; each opens with `GET /evidence/{kind}/{ref}`) and the `feedback` summary. Every evidence ID is checked again: items citing something no longer usable are not shown and the brief becomes `outdated` (`evidence_unavailable`). Opening marks the brief `viewed`. |
| `POST /briefs/{brief_id}/feedback` | `{kind: section_usefulness \| citation_relevance \| convincing \| missing, section?, rating?, evidence_id?, relevant?, convincing?, note?}` → 201 `{id, kind, created_at}`. Section ratings are 1–5; `citation_relevance` must name one of the brief's citations; `missing` needs a `note` (up to 1000 characters). Append-only; the latest answer of each kind is shown. 422 a body that doesn't fit its kind. Accepts `Idempotency-Key`; `feedback` rate-limit class. |

Unknown or another user's IDs are 404, before the body is checked. Rate-limit policy `2026-12-13.2` adds the `brief` class.

**Changed behaviour.** A correction, an undo, a superseding value or a deletion of a fact a brief cites marks that brief `outdated` (TC-4.7-07), and so does a new version of a cited document or a new fact about the meeting's project within 72 hours of the meeting (it is then regenerated). Briefs made ahead (hourly, for meetings in the next 24 hours with another participant) are delivered at T−2 h through the `meeting_prep_due` suggestion: its title reads "Your brief for … is ready" and its action (`action_href` `/briefs/{id}`) opens the brief; before T−2 h such a meeting gets no card unless the user asks ("Suggest now"). Meetings without a brief keep the 24 h document card.

## 2026-12-13 — MVP2 6 hybrid retrieval and explanations (REQ-4.8-09, REQ-4.10-05 to -07)

Condition C retrieves with the graph too: from the entities a question names, at most two hops through Neo4j or, when it is off or down, the PostgreSQL fallback (flagged `graph_unavailable`), fused with the other retrievers by RRF (k = 60) and grouped by origin.

**Added**

| Route | What it does |
|---|---|
| `GET /answers/{message_id}/explanation` | Why this answer: `claims` (text, evidence labels, `flagged_only`, never true), `evidence` (each packaged item revalidated now: label, kind, ref, `cited`, title, version, source type, authority, freshness, retrievers, reason codes, `flagged`, `untrusted`, `warning: injection_flagged`), `withheld` (items no longer eligible, counted only), `paths` (graph paths with node names and a revalidated citation on every edge; `via` neo4j or postgres) and `paths_dropped`, `retrievers`, `flags` (`graph_unavailable`), `disclosures`, `blocked`, `why_not` links and `model_calls` (always 0). 404 for no such answer of the user's. |
| `GET /why-not/{evidence_kind}/{evidence_ref}` | The recorded alternatives to one item: for a fact version, the fact's other versions (`relation` replaced, runner_up or current, the recorded `reason_code`, value, validity, `by_you`, and up to three eligible source chunks); for a chunk, the same passage in the document's other versions (`NEWER_DOCUMENT_VERSION`). `chosen` describes the item itself; `model_calls` is always 0. 404 when the item is not eligible or nothing was recorded (no Why-not link). |

**Changed**

| Route | Change |
|---|---|
| `POST /chat/sessions/{chat_session_id}/messages` | Two optional booleans, `graph` and `temporal`, for the evaluation's ablations (C−graph, C−temporal): `false` switches the graph retriever or temporal memory off for this question. Like `condition`, accepted only outside production environments (422 there); left out, both are on. The answer's `trace` records `switches`, the `retrievers` that ran, each retrieved item's `retrievers`, `ranks` and `independence_group`, and `graph` (`source`, `status`, `flags`) when the graph retriever ran. A regenerated answer keeps its question's switches. |
| `GET /chat/messages/{message_id}`, `GET /chat/sessions/{chat_session_id}/messages` | Each message gains `disclosures` (`missing_access`: some of the user's sources are withheld from retrieval; `stale`, `conflicting`: about the evidence the answer cites) and `flags` (`graph_unavailable` when the graph retriever answered from PostgreSQL, REQ-4.8-09). The answer's `trace` gains `package`, the evidence package v2: items with source type, authority, reliability, evidence time, freshness, independence group, retrievers and ranks, reason codes and graph paths (IDs and codes only), `conflicts`, `sufficiency`, `blocked` (`{reason, unit, count}`, never IDs or content) and `flags`. |

## 2026-12-13 — MVP2 7 conflict cards (REQ-4.11-07, REQ-4.19-03)

Contradiction review: one card per fact whose values disagreed, built from its latest conflict group (MVP2 2). An answer becomes a user correction and keeps the history.

**Added**

| Route | What it does |
|---|---|
| `GET /conflicts?status=` | `{cards, open_count, resolved_count}`; `status`: `open`, `resolved` or omitted for both (open first). A card has the subject, predicate and qualifier; `status`, `kind`, `needs_review`, the opening and resolution reason codes; every version with its value, sources (copies of one origin counted together), authority, evidence time and evidence text; `current_version_id` and `current_reason_code` (none while disputed); `can_keep` and `choosable_version_ids`; the fact's earlier episodes (`history`) and the user's answers (`resolutions`); `undo_correction_id` and `undo_until`; `row_version`. |
| `GET /conflicts/{conflict_id}` | One card (the ID is the conflict group's), with an `ETag`. |
| `POST /conflicts/{conflict_id}/resolve` | `{choice: keep \| choose \| both_wrong, version_id?, value?, note?}` → the fact's card as it is now. The answer becomes a `user_correction` (a user-confirmed version; every other version kept as superseded) and can be undone for ten minutes with `POST /memory/corrections/{id}/undo`. 409 when a newer episode replaced the card, there is no current value to keep, or the version isn't on the card; 422 a missing `choice`, `version_id` (choose) or `value` (both wrong); 412 an `If-Match` that isn't the card's `row_version`. Accepts `Idempotency-Key`; `feedback` rate-limit class. |

Unknown or another user's IDs are 404.

## 2026-12-13 — MVP2 7 commitments (REQ-4.12-08, REQ-4.19-04, REQ-4.19-05)

Commitments with owners, due dates and the user's confirmation point. An uncertain owner is never assigned silently, and nobody but the user is ever contacted.

**Added**

| Route | What it does |
|---|---|
| `GET /commitments?view=&status=` | Commitments with `state` (`owner_unclear`, `mine`, `awaiting_others`, `not_mine`), owner and `owner_confidence`, `owner_confirmed`, `uncertain`, counterparty, due date with `due_precision` and `due_confirmed`, `status`, `confirmation`, `reminders` (whether a reminder may ever be made for it), `owner_choices` (the user first) and the evidence text. `view`: `all` (default) or a state; `status`: `open` (default), `done`, `cancelled`, `all`. Rejected commitments and those with no usable evidence are not listed. |
| `POST /commitments/{commitment_id}/confirm` | `{owner_entity_id?, owner_is_me?, due?}` → the commitment: confirmed owner (`mine` or `awaiting_others`) and, with `due`, a confirmed due date. 409 `owner_required` when the owner is uncertain and none is named; 422 someone who isn't one of the user's people, or a due date that can't be read. |
| `POST /commitments/{commitment_id}/not-mine` | `{owner_entity_id?}` → the commitment: `not_mine`, or with an owner (never the user) `awaiting_others`. Records the user's view only; nobody is contacted. |
| `PATCH /commitments/{commitment_id}` | `{status: open \| done \| cancelled}` → the commitment. A status the user sets is never changed back by later evidence. 422 without `status`. |

All writes accept `Idempotency-Key` and `If-Match` (the commitment's `row_version`, 412 on a mismatch) and return an `ETag`; unknown or another user's IDs are 404. The three writes are in the `feedback` rate-limit class (policy unchanged).

**Changed behaviour.** The `commitment_due` suggestion is made only for the user's own confirmed commitment whose owner is not uncertain: none for an unconfirmed owner, and none for a commitment someone else owes (MVP 1 reminded about any confirmed commitment). `GET /memory/commitments` is unchanged.

## 2026-12-13 — AU1 Google Sign-In (REQ-4.1-15, ADR 008)

Google Sign-In (OpenID Connect, authorization code with PKCE) as an identity separate from connector authorization. Sign-in asks for `openid email profile` only and grants no connector scope or token.

**Added**

| Route | What it does |
|---|---|
| `POST /auth/google/start` | `{next?}` → `{authorization_url}`; sets the short-lived `autonoetic_google_flow` cookie (HttpOnly, SameSite=Lax, path `/api/v1/auth/google`). |
| `POST /auth/google` | `{code, state}` from the web app's callback page → `{outcome, email?, display_name?, next?}`. `signed_in` sets the session and CSRF cookies; `signup_required` and `link_required` set the `autonoetic_google_pending` cookie. 400 an expired attempt or a `state` that doesn't match; 401 an ID token that fails a check (issuer, audience, expiry, signature, nonce, `email_verified`); 409 the Google account is linked elsewhere; 503 Google unreachable or Sign-In not configured. |
| `POST /auth/google/signup` | `{display_name, timezone, accept_product_consent: true, product_consent_version, product_consent_text, data_class?}` → 201 `{user_id}`: a new account for the pending Google identity, with the same product consent as email sign-up; signed in. 409 the email has an account; 422 a real-data account while the gate is closed. |
| `POST /auth/google/link` | `{password}` → 204: links the pending Google identity to the existing account with that email, after its password, and signs in. 401 a wrong password (counts towards the sign-in lockout). |
| `POST /auth/google/link/start` | Signed in. `{password}` → `{authorization_url}`: link Google from Settings after reauthentication. 401 wrong password; 409 already linked. |
| `GET /auth/sign-in-methods` | Signed in. `{password_set, google: [{id, email, linked_at, last_sign_in_at}]}`. |
| `POST /auth/google/identities/{identity_id}/unlink` | Signed in. `{password}` → 204. 404 not the caller's; 409 the account has no password; 401 wrong password. Accepts `Idempotency-Key`. |

**Rate limits (SEC-08).** New route class `auth_google` (20 burst, 10 per minute): per client IP before sign-in, per user after. Policy version `2026-12-13`.

**Unchanged.** Email and password sign-in, sessions, and the connector routes: Calendar, Drive and Gmail still start from `POST /connections/google/start` with their own OAuth client and consent.

## 2026-12-13 — MVP2 2 conflicts and relationships (REQ-4.3-17, REQ-4.7-16)

- `PUT /api/v1/documents/{item_id}/authority` — body `{"authority_tag": "authoritative" | "normal" | null}`.
  Tags an upload as authoritative (a syllabus), or as normal, or removes the tag, then chooses again the
  current value of every fact the document states. Response: the document, with
  `authority_tag`. 404 when the document isn't the user's; 422 for any other tag value
  (REQ-4.3-17, TC-4.3-07).
- `POST /api/v1/documents` — new optional form field `authority_tag` (`authoritative` or
  `normal`; anything else is 422), the same tag given at upload. Replacing a document keeps its tag.
- `GET /api/v1/documents/{item_id}` and the document list — new field `authority_tag`.
- `POST /api/v1/memory/corrections/{correction_id}/undo` — undoes the user's correction within
  10 minutes: the values it replaced come back and every dependent is re-evaluated. 404 when
  the correction isn't the user's; 409 when the window has passed or the fact has changed
  since (REQ-4.7-16).
- `GET /api/v1/memory/facts` — new fields `undo_correction_id` and `undo_until` on a fact whose
  latest correction can still be undone.

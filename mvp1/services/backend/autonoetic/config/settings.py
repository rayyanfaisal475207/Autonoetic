"""Runtime settings, read from environment variables prefixed with ``AUTONOETIC_``."""

from functools import lru_cache
from typing import TYPE_CHECKING, Literal, get_args
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from autonoetic.db.roles import LoginRole


class LlmRouteSetting(BaseModel):
    """One entry of ``AUTONOETIC_LLM_ROUTES`` (JSON): which adapter and model serve a route."""

    adapter: str  # "stub", "ollama", "local", "hosted" or "anthropic"
    model: str
    max_tokens: int = Field(default=1024, ge=1, le=128_000)
    # Optional generation settings. Unset, the provider's own default applies. Adapters send
    # only what their API understands (for example Claude takes no sampling settings).
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    seed: int | None = None
    num_ctx: int | None = Field(default=None, ge=512, le=1_048_576)  # Ollama context window
    think: bool | None = None  # Ollama: false turns a reasoning model's thinking off
    reasoning_effort: str | None = None  # OpenAI-compatible APIs: e.g. "none", "low"


class RateLimitSetting(BaseModel):
    """One route class of ``AUTONOETIC_RATE_LIMITS`` (JSON): a token bucket."""

    capacity: int = Field(ge=1)  # requests allowed in a burst
    per_minute: float = Field(gt=0)  # refill rate


# SRS SEC-08, provisional; RATE_LIMIT_POLICY_VERSION in autonoetic.api.rate_limits names them.
DEFAULT_RATE_LIMITS: dict[str, RateLimitSetting] = {
    "auth": RateLimitSetting(capacity=20, per_minute=20),  # per client IP
    # Google Sign-In (AU1): a sign-in takes two or three requests (start, callback, then the
    # terms or the password); per client IP before sign-in, per user after.
    "auth_google": RateLimitSetting(capacity=20, per_minute=10),
    # Counted per file: a burst of 100 is one full batch (REQ-4.3-01, PERF-08).
    "upload": RateLimitSetting(capacity=100, per_minute=30),
    "chat": RateLimitSetting(capacity=20, per_minute=20),
    "connector_sync": RateLimitSetting(capacity=6, per_minute=6),
    "feedback": RateLimitSetting(capacity=60, per_minute=60),
    # Per push channel (Calendar, Drive) or per client IP (Pub/Sub), before verification.
    "webhook": RateLimitSetting(capacity=60, per_minute=60),
    # Identity review answers, merge, unmerge and person deletion (MVP2 1).
    "identity": RateLimitSetting(capacity=60, per_minute=60),
    # "Prepare me" (MVP2 8): each request runs the brief pipeline with up to two model calls.
    "brief": RateLimitSetting(capacity=10, per_minute=6),
    "default": RateLimitSetting(capacity=300, per_minute=300),
}


ExtractionStep = Literal[
    "roles",
    "spans",
    "exclusions",
    "names",
    "tables",
    "dates",
    "dedupe",
    "status",
    "values",
    "objects",
]
# Steps measured on DEV but not yet adopted: selectable, off unless named. None at present:
# "values" and "objects" were adopted with the value pass (M3-21, team decision 2026-12-30).
TRIAL_STEPS: frozenset[str] = frozenset()


GUARD_MIN_MIXED = 8  # characters, with two or more character classes
GUARD_MIN_ANY = 12  # characters, any classes except letters only


def _classes(value: str) -> int:
    return sum(
        (
            any(c.isalpha() for c in value),
            any(c.isdigit() for c in value),
            any(not c.isalnum() for c in value),
        )
    )


def guarded_secret(value: str) -> bool:
    """Whether the model gateway refuses a prompt that contains this secret (REQ-4.22-07).

    A rule about the value's shape, the same for every setting, so only values that cannot
    occur in ordinary text are guarded:

    * 12 characters or more; or 8 or more mixing two or more character classes (letters,
      digits, other symbols);
    * never letters only, at any length: a word such as a weak development password
      ("postgres") would refuse every document that names the product it is for.

    Whitespace is not allowed in a guarded value either: a secret with spaces is a phrase.
    A value that is not guarded still never reaches a prompt from code (prompts are built
    from the user's evidence and the versioned prompt files); the guard catches a secret
    that was copied into a document or a reply by mistake.
    """
    if not value or value.isalpha() or any(c.isspace() for c in value):
        return False
    return len(value) >= GUARD_MIN_ANY or (len(value) >= GUARD_MIN_MIXED and _classes(value) >= 2)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTONOETIC_", extra="ignore")

    environment: Literal["local", "test", "staging", "demo", "eval", "pilot"] = "local"
    # Synthetic-first development: real personal data is refused unless this is explicitly
    # enabled for an environment that has passed the real-data security gate.
    allow_real_data: bool = False

    # Prometheus (MC6). The API serves /metrics on its own port; the workers serve theirs.
    metrics_enabled: bool = True
    worker_metrics_port: int = 9101
    relay_metrics_port: int = 9102
    scheduler_metrics_port: int = 9103

    # The API connects as a member of app_rw (RLS applies). Migrations use the owner URL.
    database_url: str = (
        "postgresql+psycopg://autonoetic_api:autonoetic_api@localhost:55432/autonoetic"
    )
    owner_database_url: str = (
        "postgresql+psycopg://autonoetic:autonoetic@localhost:55432/autonoetic"
    )
    relay_database_url: str = (
        "postgresql+psycopg://autonoetic_relay:autonoetic_relay@localhost:55432/autonoetic"
    )
    sync_database_url: str = (
        "postgresql+psycopg://autonoetic_sync:autonoetic_sync@localhost:55432/autonoetic"
    )
    # The evaluation login (eval_ro): only the internal evaluation view reads eval_runs with it.
    # Unset, the view answers 503.
    eval_database_url: str | None = None
    redis_url: str = "redis://localhost:56379/0"

    # OAuth token encryption: "kid1:<base64url 32-byte key>,kid2:..." (AES-256-GCM).
    token_keys: SecretStr | None = None
    active_token_key_id: str = "k1"  # noqa: S105 - a key ID, not a secret

    # Google OAuth client and endpoints (tests point these at the mock provider).
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = "http://localhost:8000/api/v1/connections/google/callback"
    google_authorize_url: str = "https://accounts.google.com/o/oauth2/v2/auth"
    google_token_url: str = "https://oauth2.googleapis.com/token"  # noqa: S105 - a URL
    google_revoke_url: str = "https://oauth2.googleapis.com/revoke"
    google_calendar_api_base: str = "https://www.googleapis.com/calendar/v3"
    google_drive_api_base: str = "https://www.googleapis.com/drive/v3"
    # Google Tasks read (MVP3 M3-02; docs/connectors/google-tasks-checklist.md).
    google_tasks_api_base: str = "https://tasks.googleapis.com/tasks/v1"
    # Google Contacts read through the People API (MVP3 M3-03;
    # docs/connectors/google-contacts-checklist.md).
    google_people_api_base: str = "https://people.googleapis.com/v1"
    # GitHub App, read only (MVP3 M3-04; docs/connectors/github-checklist.md). The App ID, its
    # slug and private key (PEM) sign the App's JWT; installation tokens are minted per sync
    # and never stored. The OAuth client of the App only confirms, at install, that the
    # installation is the signed-in user's. Webhooks reach <base>/api/v1/webhooks/github only
    # where ``push_webhook_base_url`` and the webhook secret are both set; elsewhere the
    # connector polls (TBD1, D-13). Tests point the bases at the mock provider.
    github_app_id: int | None = None
    github_app_slug: str | None = None
    github_app_private_key: SecretStr | None = None
    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None
    github_webhook_secret: SecretStr | None = None
    github_api_base: str = "https://api.github.com"
    github_web_base: str = "https://github.com"
    github_redirect_uri: str = "http://localhost:8000/api/v1/connections/github/callback"
    # The operator's SMTP relay (SRS 3.3; MVP3 M3-14): the optional email digest, sent only to
    # the account holder's own verified address (REQ-4.16-09, SAFE-06). Unset host or sender:
    # no email is ever sent and the digest switch is unavailable. ``starttls`` (port 587) or
    # ``tls`` (465); ``none`` only in local development and tests, against the mock relay.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None  # e.g. "Autonoetic <digest@example.org>"
    smtp_timeout_s: float = 20.0
    # Google Picker for Drive (MVP2 4; docs/connectors/google-drive-checklist.md): a browser API
    # key restricted by referrer to our web origins and https://docs.google.com/*, and the Cloud
    # project number as the Picker's app ID. The key is public by design (the browser sends
    # it), so it is not a secret. ``google_picker_url`` is the mock Picker stub for development
    # and CI; leave it unset with real Google.
    google_picker_api_key: str | None = None
    google_cloud_project_number: str | None = None
    google_picker_url: str | None = None
    # OAuth consent screen publishing status. Testing: refresh tokens expire after 7 days.
    google_oauth_mode: Literal["testing", "internal", "production"] = "testing"
    provider_timeout_s: float = 20.0
    calendar_window_days: int = 90  # provisional minimization window (days of history)
    # Gmail (MVP2 5; docs/connectors/gmail-checklist.md). All provisional until the staging
    # proof, calibrated on VAL in MVP2 9 and frozen at MVP 5 (mvp2/README.md §11); the policy
    # version (connectors/gmail/policy.py) is recorded with every sync run.
    google_gmail_api_base: str = "https://gmail.googleapis.com/gmail/v1"
    gmail_window_days: int = 90  # initial sync: newer_than:90d
    gmail_message_cap: int = 2000  # initial sync: at most this many messages
    gmail_label_grace_days: int = 30  # label removed: excluded now, deleted after this
    # Quota units per minute per account (Google allows 6,000 per user; headroom for polls).
    gmail_quota_per_minute: int = 5000
    gmail_resync_every_hours: int = 24  # a history 404 resync: at most one per account per day
    # Push channels (MVP2 11). Off unless the public base URL Google can reach is set: only
    # staging has one (D-13), so local and CI poll. Webhooks are served at
    # <base>/api/v1/webhooks/google (Calendar and Drive channels). Polling stays on beside
    # push, and hourly reconciliation catches a missed push. Lifetimes are provisional until
    # the staging proof: Google caps what it grants, and the app keeps what Google returned.
    push_webhook_base_url: str | None = None
    push_channel_ttl_hours: int = Field(default=168, ge=1)  # asked for; Drive caps changes at 7 d
    push_renew_before_hours: int = Field(default=24, ge=1)  # renew this long before expiry
    # Gmail push (MVP2 11) also needs the Pub/Sub topic Gmail publishes to (Gmail's service
    # account gmail-api-push@system.gserviceaccount.com may publish to it) and the push
    # subscription's service account, whose OIDC token signs each push to
    # <base>/api/v1/webhooks/pubsub. The token's audience is that URL unless set here. Without
    # the topic and the service account, Gmail polls even where Calendar and Drive push.
    gmail_pubsub_topic: str | None = None  # projects/<project>/topics/<topic>
    pubsub_push_service_account: str | None = None
    pubsub_audience: str | None = None
    google_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    # Where the browser goes after the OAuth callback (the web app's connections page).
    # Unset: the callback answers with JSON (no web app yet, MVP1 0).
    connections_return_url: str | None = None

    # Google Sign-In (AU1, REQ-4.1-15, ADR 008): an OpenID Connect sign-in client that is
    # separate from the connector client above and asks for "openid email profile" only, so
    # signing in grants no Calendar, Drive or Gmail scope. Unset client ID: Google Sign-In is
    # off (its routes answer 503). Tests point the issuer at the mock identity provider.
    google_signin_client_id: str | None = None
    google_signin_client_secret: SecretStr | None = None
    google_signin_issuer: str = "https://accounts.google.com"
    # Where the backend fetches the discovery document. Unset: <issuer>/.well-known/...
    # (set it when the backend reaches the provider by another address, e.g. in Compose).
    google_signin_discovery_url: str | None = None
    # The web app's callback page, which posts the code to POST /api/v1/auth/google.
    google_signin_redirect_uri: str = "http://localhost:3000/auth/google/callback"
    # AES-256-GCM key (base64url, 32 bytes) sealing the short-lived sign-in cookies (state,
    # nonce, PKCE verifier; the verified identity while sign-up or linking waits). Required
    # outside local and test, where a random key per process is used when unset.
    google_signin_flow_key: SecretStr | None = None

    # Login-role passwords, used only by ``python -m autonoetic.db.bootstrap``.
    api_db_password: SecretStr | None = None
    eval_db_password: SecretStr | None = None
    relay_db_password: SecretStr | None = None
    sync_db_password: SecretStr | None = None

    # Insight-feed badge stream (MC5): how often it checks the unread count, and how long one
    # stream stays open before the browser's EventSource reconnects.
    notification_poll_s: float = 2.0
    notification_stream_s: float = 55.0

    # Object storage (ADR 003): filesystem backend in MVP 1.
    object_store_root: str = ".local/objects"

    # Derived stores (MVP1 3). The hashing embedder is for development and CI only.
    chroma_url: str = "http://localhost:58000"
    # Derived graph store (MVP2 3, ADR 006): Neo4j 5 Community, Compose profile world-model.
    # Off unless enabled (capability.graph); off or unreachable, the app keeps working and the
    # graph is reported degraded. One credential, held only by the API and the workers.
    graph_enabled: bool = False
    neo4j_url: str = "bolt://localhost:57687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr | None = None
    neo4j_database: str = "neo4j"
    # Connection and retry budget per call; after a failure Neo4j is skipped this long.
    neo4j_timeout_s: float = Field(default=5.0, gt=0)
    neo4j_retry_after_s: float = Field(default=15.0, ge=0)
    # Nightly reconciliation of the derived stores (REQ-4.8-10, MVP2 3): the scheduler
    # requests one per user at this UTC hour, listing them with sync_user_ids() (0032).
    reconcile_nightly_hour_utc: int = Field(default=2, ge=0, le=23)
    # Durable per-user scheduled jobs (MVP3 M3-01): the scheduler claims due jobs every 60 s
    # and sends their runs to queue "maintenance". The schedules themselves are versioned
    # configuration, config/scheduling/schedules-v1.yaml (AUTONOETIC_SCHEDULING_CONFIG).
    scheduled_jobs_enabled: bool = True
    # Need Detector (MVP3 M3-10): "v0" is MVP 1's three rules, run when the app asks for its
    # card; "v1" (suggestions/needs/) evaluates the nine allow-listed types with confidence and
    # independence, also on schedule ticks and change events, and picks the meetings that get a
    # background brief. v1 is the default since the M3-26 release candidate (REQ-4.15-13; team
    # decision 2027-01-01); v0 stays selectable (AUTONOETIC_NEED_DETECTOR=v0) so runs recorded
    # with it reproduce. v1's thresholds: config/proactive/needs-v1.yaml (AUTONOETIC_NEEDS_CONFIG).
    need_detector: Literal["v0", "v1"] = "v1"
    # Timing stage (MVP3 M3-12): "v0" is MVP 1's fixed lead windows, delivering the top
    # eligible need now; "v1" is the Timing Engine (timing/), which decides deliver_now,
    # schedule_at, bundle_into, in_app_only or suppress from quiet hours, mode, busy events,
    # the latest useful time, lead times and the budget, and brings snoozed items back to it at
    # the snooze end. v1 is the default since the M3-26 release candidate (REQ-4.15-13); v0
    # stays selectable (AUTONOETIC_TIMING_ENGINE=v0).
    # v1's values: config/proactive/timing-v1.yaml (AUTONOETIC_TIMING_CONFIG).
    timing_engine: Literal["v0", "v1"] = "v1"
    # Suggestion generator (MVP3 M3-11): "v0" is MVP 1's one card per need; "v1"
    # (suggestions/generator.py, ranker.py) drafts 1 to 3 typed candidates per need from its
    # evidence package, ranks them by the intervention score with every component stored, keeps
    # the runner-up with its losing factors (Why-not), applies the v1 gates in order (AUTH ...
    # BUDGET, and REVALIDATE_AT_DELIVERY when a scheduled or re-entered item comes due) and the
    # delivery bands, and asks a question when the evidence is not sufficient. v1 is the
    # default since the M3-26 release candidate (REQ-4.15-13); v0 stays selectable
    # (AUTONOETIC_SUGGESTION_GENERATOR=v0). v1's templates and values:
    # config/proactive/suggestions-v1.yaml (AUTONOETIC_SUGGESTION_TEMPLATES).
    suggestion_generator: Literal["v0", "v1"] = "v1"
    # "ollama" (POST /api/embed), "openai" (an OpenAI-compatible /embeddings, e.g. Gemini),
    # or "http" (Hugging Face text-embeddings-inference). "openai" sends text off the machine,
    # so it is refused while real data is allowed.
    embedder: Literal["hash", "http", "ollama", "openai"] = "hash"
    embed_server_url: str | None = None  # server root (ollama, http) or API base (openai)
    embed_model_version: str | None = None  # the exact model name; every vector records it
    embed_dimension: int = 768
    embed_api_key: SecretStr | None = None
    embed_send_dimensions: bool = False  # openai: ask the API for embed_dimension-sized vectors

    # Answer pipeline and injection defence (MVP 1 close-out). Each keeps the earlier
    # behaviour selectable, so earlier results can be reproduced:
    # - answer prompt v2 (the default): before the explicit instruction hierarchy; v3 adds it.
    #   On DEV v2 is as good or better on every number, and with the detector on every chunk
    #   E29 is 0 with either (eval/reports/mvp1-dev-qwen-ablate-answer-v2);
    # - grounding judge prompt v2: evidence undelimited; v3: in an <evidence> block; v4: also
    #   given the question (a value stated for something else, or an instruction, is false);
    # - injection_scan "all" (the default since 2026-12-12, MC8 team decision): injected text in
    #   any chunk is removed from the evidence the models see, and no extracted fact rests on it
    #   (E29 0 on Qwen; on DEV the detector flags only the planted injections); "email": the
    #   detector checks email chunks only (E29 28 on Qwen), the MVP 1 behaviour before it;
    # - unsupported claims "regenerate": any unsupported claim regenerates the answer; "drop":
    #   unsupported claims are dropped, and the answer regenerates only when none is left;
    # - past filter "1": "moved / rescheduled from" sentences only; "2": also corrected,
    #   updated, revised and replaced values (MVP 1's record setting); "3" (the default since
    #   2026-12-23, team decision): also "X was A" when the same answer says "X is B" (on DEV,
    #   E10 obsolete-value use 0.000 in every run against 0.056 with "2");
    # - release "batch": the answer is sent once every claim is checked; "first_claim" (with
    #   "drop"): the first claim is judged alone and sent as soon as it is grounded, the rest
    #   are judged in a second call (PERF-03);
    # - sufficiency judge "on": a model call decides whether the evidence can answer before the
    #   answer is generated; "off": the rules alone decide, and the answer model abstains itself
    #   (one model call fewer, PERF-03; a team decision, not a default);
    # - event binding "off": the MVP 1 behaviour, where only exam and quiz questions bind a
    #   value to its event; "dates" (C1, M9; the default since 2026-12-23, team decision): a
    #   date or time answering a "when" question must be stated, in its paragraph, table row or
    #   fact, for what the question asks about, not for a related event in the same source
    #   (DEV-02 c022 fixed; it fired in no other DEV or VAL-01 case).
    # - abstain retry "judged" (R8, 2026-12-25): when the answer model abstains although the
    #   sufficiency judge named the items that answer, it is asked once more, told which items
    #   those are; grounding checks the new claims as any other. "off": the abstention stands.
    #   A model that abstains by itself (qwen3.5:9b did in 31 DEV answers, 4B in none) needs it.
    answer_prompt_version: Literal["2", "3", "4"] = "2"
    grounding_judge_prompt_version: Literal["2", "3", "4", "5", "6"] = "5"
    injection_scan: Literal["email", "all"] = "all"
    answer_unsupported_claims: Literal["regenerate", "drop"] = "drop"
    answer_past_filter: Literal["1", "2", "3"] = "3"
    answer_release: Literal["batch", "first_claim"] = "batch"
    answer_sufficiency_judge: Literal["on", "off"] = "on"
    answer_event_binding: Literal["off", "dates"] = "dates"
    answer_abstain_retry: Literal["off", "judged"] = "judged"
    # Keyword retrieval rank (R8): "cover" is ts_rank_cd over all the question's terms; "idf"
    # weights each term by its rarity among the user's chunks, so a name repeated in many
    # chunks does not drown the rarer words asked about.
    retrieval_keyword_rank: Literal["cover", "idf"] = "cover"
    # Extraction prompt (M9): "2" is the MVP 1 prompt; "3" adds the DS2 annotation rules
    # (role cue words, what is not a claim, whole values) and a second example; "4" also asks
    # for every stated date first (v3 lost dates). Prompts 3 and 4 write more claims: their
    # extraction route needs max_tokens 4096 (2048 cuts a long syllabus's reply).
    extraction_prompt_version: Literal["2", "3", "4", "5"] = "2"
    # Deterministic steps after the extraction model (M9), each selectable so earlier results
    # can be reproduced. The first seven are the default since 2026-12-12 (MC8 team decision;
    # claim F1 on DEV 0.568 -> 0.764), "status" since 2026-12-24 (G13);
    # AUTONOETIC_EXTRACTION_STEPS='[]' is the MVP 1 behaviour before it. JSON list in the
    # environment, e.g. AUTONOETIC_EXTRACTION_STEPS='["roles","spans"]':
    # - "roles": a person named with a DS2 role cue word whom no claim links gets the claim;
    # - "spans": a value is extended to the whole phrase the DS2 rules span (a status phrase,
    #   "10% per day", "£2,400 a month");
    # - "exclusions": claims the DS2 rules exclude (policy wording, change descriptions,
    #   authorship and address lines, fragments with no value) are dropped;
    # - "names": an entity name written with other punctuation than the text ("ABC-12 Roof
    #   Works" for "ABC-12: Roof Works") is re-anchored to the text, so its claims are kept;
    # - "tables": a row of a table with a date and a place column is an event, so its date
    #   and place get a subject when the model listed none;
    # - "dates": a date written with other separators than its quote ("... 2026 at 10:00" for
    #   "... 2026, 10:00") takes the quote's own wording, so the verifier keeps it;
    # - "dedupe": a later claim repeating an earlier one's value (or part of it) where their
    #   quotes overlap is dropped (one statement, one claim; for the value pass's merge).
    # - "status" (G13, 2026-12-24): a "Status:" line, or in a status report a line starting
    #   with a listed project's name and a colon, gives that project's project_status claim.
    # - "values" (M3-21, on since 2026-12-30): a word claim whose value is a commitment's
    #   own description (a task, not a topic), or a topic_of whose value starts with a
    #   person's name (a role statement), is dropped. For the value pass's claims.
    # - "objects" (M3-21, on since 2026-12-30): a member_of, works_on or supervised_by the
    #   model gave with no other party takes the one its own quote names.
    extraction_steps: frozenset[ExtractionStep] = frozenset(
        s for s in get_args(ExtractionStep) if s not in TRIAL_STEPS
    )
    # One more extraction call per batch for the value predicates (topic_of, weights, places,
    # statuses, titles), prompt memory-extraction-values v1, merged into the main answer. On
    # (team decision 2026-12-30, reversing MC8 of 2026-12-12): with the steps "values" and
    # "objects", live claim F1 over three runs per DEV world went from 0.721 / 0.697 / 0.748 to
    # 0.744 / 0.748 / 0.765, at about 70% more extraction time (eval report m3-21-dev-live-repeats).
    extraction_value_pass: bool = True
    # Email-aware extraction (M11), each selectable so earlier results can be reproduced:
    # - email section "off": the MVP 1 prompt for every document; "1": an email's prompt also
    #   says who "I" is (the From line), that the subject, header lines, greeting and sign-off
    #   are not facts, that a forwarded copy is read once as stated (its own From and Date),
    #   and that quoted lines are not extracted (prompt memory-extraction-email v1).
    extraction_email_section: Literal["off", "1"] = "off"
    # - relations "off": relationships are only the main answer's supervised_by, member_of and
    #   works_on claims (MVP 1); "1": one more call per batch lists the relationships between
    #   the entities with their owner (the subject) and status (prompt memory-relations v1).
    #   Returned to the caller and recorded in the run's trace; R4 stores them as claims with a
    #   relation predicate through apply_relation (extraction.relations.as_claim), no
    #   migration. "2" (relations/v2): the predicate follows the role word before the person's
    #   name (DS2 rule 2), and the person is the subject of works_on and member_of and the
    #   object of supervised_by. Off by default (decided 2026-12-14, D-20).
    extraction_relations: Literal["off", "1", "2"] = "off"
    # - commitments "1": the MVP 1 commitment rule, where any owner the model names is the
    #   owner; "2": the owner the text names (not always the writer), how clearly it names
    #   them (owner_confidence) and the status it states (open, done or cancelled). Both feed
    #   R7's owner policy (commitments.owner): an owner below OWNER_CONFIDENCE_MIN, or none,
    #   makes the commitment uncertain (a separate flag), never assigned silently
    #   (prompt memory-extraction-commitments v2, REQ-4.12-08; R7's design, 2026-12-15).
    extraction_commitments: Literal["1", "2"] = "1"
    # Meeting briefs (M12): the prompts the brief pipeline (MVP2 8) calls, on the "brief" and
    # "brief_judge" routes. Versioned so a brief can be reproduced with the prompt it was made
    # with: "brief" v1 composes MeetingBriefDraft from the evidence pack (values copied, refs
    # mapped to evidence IDs); "judge_brief" v1 checks each cited text against its evidence.
    # "brief" v2: a value that is not current is never written, and only a listed change's
    # before value is named, in that change (E21's forbidden claims). "judge_brief" v2 judges
    # only the items that state something: questions and participant roles are not judged.
    # Defaults decided 2026-12-15 (D-20): brief v2 (the only version with 0 forbidden claims);
    # judge_brief v1 until the DS5 human labels show whether v2's lower support on VAL is the
    # judge's or the briefs'.
    # R8's pipeline (MVP2 8) calls the same setting: "meeting-brief-v1" is R8's own prompt
    # (briefs.generate), kept selectable; "1" and "2" are the prompts above, wired into R8
    # on 2026-12-15. The eval's scorecard takes "1" or "2" only.
    brief_prompt_version: Literal["meeting-brief-v1", "1", "2"] = "2"
    brief_judge_prompt_version: Literal["1", "2"] = "1"

    # Model gateway (F5; MVP3 R1). Routes come from the model registry
    # (config/models/registry.yaml, AUTONOETIC_MODEL_REGISTRY) for this profile: "stub" (the
    # default: every route on the deterministic stub, nothing leaves the machine, nothing costs
    # money) or "local" (the recorded champions and fallbacks on the evaluation PC's Ollama).
    # AUTONOETIC_LLM_ROUTES overrides a route's champion; the route keeps its fallback.
    llm_profile: str = Field(default="stub", pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    llm_routes: dict[str, LlmRouteSetting] = Field(default_factory=dict)
    # An Ollama server on our own machines, native API (adapter "ollama"): the server root,
    # e.g. http://localhost:11434 or the evaluation PC's tunnel address.
    llm_ollama_base_url: str | None = None
    llm_ollama_api_key: SecretStr | None = None  # only if a proxy in front of it wants one
    llm_local_base_url: str | None = None  # an OpenAI-compatible server (llama.cpp, vLLM)
    llm_local_api_key: SecretStr | None = None
    llm_timeout_s: float = 120.0
    # Hosted models (synthetic data only, D-04) are off unless this is true. The Claude key is
    # read from llm_anthropic_api_key, or by the SDK from ANTHROPIC_API_KEY.
    llm_hosted_enabled: bool = False
    llm_anthropic_api_key: SecretStr | None = None
    # Any OpenAI-compatible hosted API (adapter "hosted"): the API base including its version
    # path, e.g. https://generativelanguage.googleapis.com/v1beta/openai (Gemini),
    # https://api.groq.com/openai/v1 or https://openrouter.ai/api/v1.
    llm_hosted_base_url: str | None = None
    llm_hosted_api_key: SecretStr | None = None
    # Prices per million tokens for hosted models the built-in table doesn't know, as JSON:
    # {"gemini-2.5-flash": {"input_per_mtok": 0, "output_per_mtok": 0}} (0 on a free tier).
    # A hosted model with no price is refused, so the spend cap always applies.
    llm_hosted_prices: dict[str, dict[str, float]] = Field(default_factory=dict)
    # Free tiers limit requests per minute: wait at least this long between hosted requests,
    # and retry a 429 or 503 this many times (honouring Retry-After).
    llm_hosted_min_interval_s: float = Field(default=0.0, ge=0.0)
    llm_hosted_max_retries: int = Field(default=3, ge=0, le=10)
    # Hosted spending allowed per gateway (one process or one evaluation run), in US dollars.
    llm_hosted_spend_cap_usd: float = Field(default=2.0, ge=0.0)

    # Document status SSE stream.
    sse_poll_interval_s: float = 1.0
    sse_max_duration_s: float = 60.0

    session_cookie_name: str = "autonoetic_session"
    # CSRF protection (SRS SEC-07): the double-submit cookie, and the browser origins allowed
    # to send unsafe requests (JSON list, e.g. ["https://staging.example.org"]).
    csrf_cookie_name: str = "autonoetic_csrf"
    web_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    # Sliding session expiry: every authenticated request moves it this far ahead (SRS
    # REQ-4.1-04, 14 days, provisional).
    session_ttl_hours: int = Field(default=336, ge=1)
    # Sign-in lockout (SRS REQ-4.1-05, provisional): this many failures inside the window lock
    # the account for ``login_lockout_minutes``.
    login_max_failures: int = Field(default=10, ge=1)
    login_failure_window_minutes: int = Field(default=15, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    # Rate limits (SRS SEC-08): token buckets per route class, per user (per client IP for
    # sign-in and registration). Entries given here replace the defaults class by class.
    rate_limits: dict[str, RateLimitSetting] = Field(
        default_factory=lambda: dict(DEFAULT_RATE_LIMITS)
    )
    # "redis" shares buckets across API processes; "memory" is per process. Unset: memory in
    # the test environment, Redis everywhere else.
    rate_limit_store: Literal["redis", "memory"] | None = None
    # Trusted proxies in front of the API that append to X-Forwarded-For. 0: use the socket
    # peer address. Never count the web app's proxy, which passes a client's header through.
    forwarded_for_hops: int = Field(default=0, ge=0, le=5)
    # Secure cookies everywhere except plain-HTTP local development.
    cookie_secure: bool | None = None

    @field_validator("need_detector", "timing_engine", "suggestion_generator", mode="before")
    @classmethod
    def _empty_is_the_default(cls, value: object, info: ValidationInfo) -> object:
        """Compose passes ``${VAR:-}``, empty when unset: the default here then applies, so the
        pipeline defaults live in this file only (M3-26)."""
        if value == "" and info.field_name is not None:
            return cls.model_fields[info.field_name].default
        return value

    @field_validator("rate_limits")
    @classmethod
    def _keep_default_classes(
        cls, value: dict[str, RateLimitSetting]
    ) -> dict[str, RateLimitSetting]:
        return {**DEFAULT_RATE_LIMITS, **value}

    @model_validator(mode="after")
    def _push_base_is_an_origin(self) -> "Settings":
        """The webhook base is an origin Google can call: HTTPS (plain HTTP only in local
        development and tests, against the mock), with no path, query or fragment."""
        if self.push_webhook_base_url:
            parts = urlsplit(self.push_webhook_base_url)
            https = parts.scheme == "https" or (
                parts.scheme == "http" and self.environment in ("local", "test")
            )
            if not https or not parts.netloc or parts.path not in ("", "/") or parts.query:
                raise ValueError("AUTONOETIC_PUSH_WEBHOOK_BASE_URL must be an https:// origin")
        return self

    @model_validator(mode="after")
    def _google_signin_is_complete(self) -> "Settings":
        """Outside local development and tests, Google Sign-In needs HTTPS endpoints and its
        own cookie key (a per-process key would break sign-in across API processes)."""
        if self.google_signin_client_id and self.environment not in ("local", "test"):
            urls = [self.google_signin_issuer, self.google_signin_redirect_uri]
            if self.google_signin_discovery_url:
                urls.append(self.google_signin_discovery_url)
            if any(urlsplit(url).scheme != "https" for url in urls):
                raise ValueError("Google Sign-In URLs must be https:// outside local and test")
            key = self.google_signin_flow_key
            if key is None or not key.get_secret_value().strip():
                raise ValueError("set AUTONOETIC_GOOGLE_SIGNIN_FLOW_KEY to enable Google Sign-In")
        return self

    @model_validator(mode="after")
    def _smtp_is_encrypted(self) -> "Settings":
        """Mail leaves in the clear only to a local relay in development and tests."""
        local = self.environment in ("local", "test")
        if self.smtp_host and self.smtp_security == "none" and not local:
            raise ValueError("AUTONOETIC_SMTP_SECURITY=none is for local and test only")
        return self

    @property
    def smtp_enabled(self) -> bool:
        """The operator configured a relay and a sender address."""
        return bool(self.smtp_host and self.smtp_from)

    @property
    def google_signin_enabled(self) -> bool:
        return bool(self.google_signin_client_id)

    @property
    def push_enabled(self) -> bool:
        """Push channels are opened only when the public webhook base URL is set."""
        return bool(self.push_webhook_base_url)

    @property
    def github_enabled(self) -> bool:
        """The GitHub App is configured: its ID, slug, private key and OAuth client."""
        key = self.github_app_private_key
        return bool(
            self.github_app_id
            and self.github_app_slug
            and key is not None
            and key.get_secret_value().strip()
            and self.github_client_id
        )

    @property
    def github_webhooks_enabled(self) -> bool:
        """GitHub delivers webhooks only where it can reach us and they can be verified; the
        connector polls everywhere else (TBD1, D-13)."""
        secret = self.github_webhook_secret
        return bool(
            self.github_enabled
            and self.push_webhook_base_url
            and secret is not None
            and secret.get_secret_value()
        )

    @property
    def rate_limit_backend(self) -> Literal["redis", "memory"]:
        if self.rate_limit_store is not None:
            return self.rate_limit_store
        return "memory" if self.environment == "test" else "redis"

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment not in ("local", "test")

    def secret_values(self) -> list[str]:
        """The secret settings' values the model gateway keeps out of prompts (REQ-4.22-07,
        TC-4.22-03): every ``SecretStr`` setting and the password of each ``*_url`` setting,
        where ``guarded_secret`` says the value cannot occur in ordinary text."""
        from urllib.parse import unquote, urlsplit

        values = []
        for name in type(self).model_fields:
            value = getattr(self, name)
            if isinstance(value, SecretStr):
                values.append(value.get_secret_value().strip())
            elif isinstance(value, str) and name.endswith("_url") and "@" in value:
                password = urlsplit(value).password  # a database or broker URL's password
                if password:
                    values.append(unquote(password))
            elif name == "google_picker_api_key" and isinstance(value, str):
                values.append(value.strip())
        return sorted({v for v in values if guarded_secret(v)})

    def login_role_passwords(self) -> "dict[LoginRole, str]":
        from autonoetic.db.roles import API_LOGIN, EVAL_LOGIN, RELAY_LOGIN, SYNC_LOGIN

        values = {
            API_LOGIN: self.api_db_password,
            EVAL_LOGIN: self.eval_db_password,
            RELAY_LOGIN: self.relay_db_password,
            SYNC_LOGIN: self.sync_db_password,
        }
        missing = [role.login for role, secret in values.items() if secret is None]
        if missing:
            raise ValueError(f"set passwords for login roles: {', '.join(missing)}")
        return {role: secret.get_secret_value() for role, secret in values.items() if secret}


@lru_cache
def get_settings() -> Settings:
    return Settings()

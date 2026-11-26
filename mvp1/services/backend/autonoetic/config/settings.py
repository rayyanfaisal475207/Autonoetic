"""Runtime settings, read from environment variables prefixed with ``AUTONOETIC_``."""

from functools import lru_cache
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from autonoetic.db.roles import LoginRole


class LlmRouteSetting(BaseModel):
    """One entry of ``AUTONOETIC_LLM_ROUTES`` (JSON): which adapter and model serve a route."""

    adapter: str  # "stub", "local" or "anthropic"
    model: str
    max_tokens: int = Field(default=1024, ge=1, le=128_000)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTONOETIC_", extra="ignore")

    environment: Literal["local", "test", "staging", "demo", "eval", "pilot"] = "local"
    # Synthetic-first development: real personal data is refused unless this is explicitly
    # enabled for an environment that has passed the real-data security gate.
    allow_real_data: bool = False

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
    # OAuth consent screen publishing status. Testing: refresh tokens expire after 7 days.
    google_oauth_mode: Literal["testing", "internal", "production"] = "testing"
    provider_timeout_s: float = 20.0
    calendar_window_days: int = 90  # provisional minimization window (days of history)
    # Where the browser goes after the OAuth callback (the web app's connections page).
    # Unset: the callback answers with JSON (no web app yet, MVP1 0).
    connections_return_url: str | None = None

    # Login-role passwords, used only by ``python -m autonoetic.db.bootstrap``.
    api_db_password: SecretStr | None = None
    eval_db_password: SecretStr | None = None
    relay_db_password: SecretStr | None = None
    sync_db_password: SecretStr | None = None

    # Object storage (ADR 003): filesystem backend in MVP 1.
    object_store_root: str = ".local/objects"

    # Derived stores (MVP1 3). The hashing embedder is for development and CI only.
    chroma_url: str = "http://localhost:58000"
    embedder: Literal["hash", "http"] = "hash"
    embed_server_url: str | None = None
    embed_model_version: str | None = None
    embed_dimension: int = 768

    # Model gateway (F5). Unset, every route uses the deterministic stub: nothing leaves the
    # machine and nothing costs money.
    llm_routes: dict[str, LlmRouteSetting] = Field(default_factory=dict)
    llm_local_base_url: str | None = None  # an OpenAI-compatible server (Ollama, llama.cpp, vLLM)
    llm_local_api_key: SecretStr | None = None
    llm_timeout_s: float = 120.0
    # Hosted models (synthetic data only, D-04) are off unless this is true. The key is read
    # from llm_anthropic_api_key, or by the SDK from ANTHROPIC_API_KEY.
    llm_hosted_enabled: bool = False
    llm_anthropic_api_key: SecretStr | None = None
    # Hosted spending allowed per gateway (one process or one evaluation run), in US dollars.
    llm_hosted_spend_cap_usd: float = Field(default=2.0, ge=0.0)

    # Document status SSE stream.
    sse_poll_interval_s: float = 1.0
    sse_max_duration_s: float = 60.0

    session_cookie_name: str = "autonoetic_session"
    session_ttl_hours: int = 168
    # Secure cookies everywhere except plain-HTTP local development.
    cookie_secure: bool | None = None

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment not in ("local", "test")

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

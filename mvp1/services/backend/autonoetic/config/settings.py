"""Runtime settings, read from environment variables prefixed with ``AUTONOETIC_``."""

from functools import lru_cache
from typing import TYPE_CHECKING, Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from autonoetic.db.roles import LoginRole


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
    redis_url: str = "redis://localhost:56379/0"

    # Login-role passwords, used only by ``python -m autonoetic.db.bootstrap``.
    api_db_password: SecretStr | None = None
    eval_db_password: SecretStr | None = None
    relay_db_password: SecretStr | None = None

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
        from autonoetic.db.roles import API_LOGIN, EVAL_LOGIN, RELAY_LOGIN

        values = {
            API_LOGIN: self.api_db_password,
            EVAL_LOGIN: self.eval_db_password,
            RELAY_LOGIN: self.relay_db_password,
        }
        missing = [role.login for role, secret in values.items() if secret is None]
        if missing:
            raise ValueError(f"set passwords for login roles: {', '.join(missing)}")
        return {role: secret.get_secret_value() for role, secret in values.items() if secret}


@lru_cache
def get_settings() -> Settings:
    return Settings()

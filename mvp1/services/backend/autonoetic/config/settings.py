"""Runtime settings, read from environment variables prefixed with ``AUTONOETIC_``."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTONOETIC_", extra="ignore")

    environment: Literal["local", "test", "staging", "demo", "eval", "pilot"] = "local"
    # Synthetic-first development: real personal data is refused unless this is explicitly
    # enabled for an environment that has passed the real-data security gate.
    allow_real_data: bool = False
    database_url: str = "postgresql+psycopg://autonoetic:autonoetic@localhost:55432/autonoetic"
    redis_url: str = "redis://localhost:56379/0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
